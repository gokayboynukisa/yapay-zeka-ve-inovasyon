"""Yerel, ince ayarlı dil modeliyle koşu. Biçimler: egitim/dil/SOZLESME.md

Model iki küçük iş yapar: isteği yönlendirir ve iş emrinin cümlelerini yazar. Araçları çağırmak, rakamları
yerine koymak ve kuralları uygulamak kodun işidir. Yanıt düzelmezse KosuHatasi yükselir, koşu yedek moda geçer; konu dışı istekte KapsamDisi yükselir, geçmez.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from collections.abc import Callable
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import cumle_denetimi, istek
from ..config import LLM_MODEL, LLM_URL
from .araclar import VARSAYILAN_BUTCE_TL
from .kanit_listesi import TANIK_DURUMU, Kanit, doldur, kanit_listesi, kisa_saha, yer_tutucular
from .kosu import KapsamDisi, Kosu, KosuHatasi
from .sayilar import tr_para, yaziyla_yazilmis

LLM_GRAMER = os.getenv("LLM_GRAMER", "1") == "1"  # llama.cpp'ye özgü; başka sunucuda 0 yapılır
YONLENDIR_S = float(os.getenv("LLM_YONLENDIR_S", "30"))
YAZ_S = float(os.getenv("LLM_YAZ_S", "75"))
DENEME = 2

SISTEM = ("Sen SIFIR KAÇAK iş emri asistanısın. Yalnızca verilen kanıtları kullanır, rakam yazmaz, "
          "istenen biçimde yanıt verirsin.")
KAPSAM_DISI = ("Bu istek düzenli depolama sahalarındaki metan kaybıyla ilgili görünmüyor; bu yüzden iş emri yazmadım. "
               "Seçili sahanın kanıtını değerlendirmemi ya da bütçenize göre iş emri taslağı yazmamı isteyebilirsiniz.")
ETIKETLER = (("BAŞLIK", "Başlık"), ("ÖZET", "Özet"), ("GEREKÇE", "Gerekçe"))  # (yanıttaki, ekrandaki)
EN_AZ_SATIR, EN_COK_SATIR = 4, 7  # başlık + özet + 2–5 gerekçe
IS_ADI = {"yakalama": "yakalama iş emri", "olcum": "ölçüm iş emri"}


class YanitHatasi(Exception):
    """Modelin yanıtı sözleşmeye ya da kanıta uymuyor. Metni arayüzde yeniden deneme nedeni olarak görünür."""


class Karar(BaseModel):
    """Görev 1 yanıtı."""
    model_config = ConfigDict(extra="forbid", strict=True)
    is_: Literal["yakalama", "olcum", "kapsam_disi"] = Field(alias="is")
    butce_tl: int | None
    fiyat: Literal["ptf", "yekdem"]
    belge_sorgusu: str | None


# --- gramer (GBNF): llama.cpp yanıtı üretirken biçimi zorlar; kod yanıtı yine de denetler ---------------

YONLENDIR_GRAMERI = r'''
root ::= "{\"is\":\"" is "\",\"butce_tl\":" butce ",\"fiyat\":\"" fiyat "\",\"belge_sorgusu\":" sorgu "}"
is ::= "yakalama" | "olcum" | "kapsam_disi"
butce ::= "null" | [1-9] [0-9]{0,11}
fiyat ::= "ptf" | "yekdem"
sorgu ::= "null" | "\"" [^"\\\x00-\x1F]{3,120} "\""
'''.strip()


def yaz_grameri(kanit_sayisi: int) -> str:
    numaralar = " | ".join(f'"{n}"' for n in range(1, kanit_sayisi + 1))
    return "\n".join([
        r'root ::= "BAŞLIK: " harf+ "\nÖZET: " metin ("\nGEREKÇE: " metin){2,5}',
        r'metin ::= harf+ ("{K" no "}" ayrac harf*)*',  # yer tutucudan sonra ek gelemez
        r'harf ::= [ -/:-z|~ -ɏ‐-…₂₄]',  # Latin harfleri ve noktalama; 0-9 ve {} yok
        r'ayrac ::= [ .,;:)]',
        f'no ::= {numaralar}',
    ])


# --- modele giden mesajlar -------------------------------------------------------------------------------

def yonlendir_mesaji(kanit: dict, istem: str) -> str:
    durum = {w["key"]: TANIK_DURUMU[w["status"]] for w in kanit["witnesses"]}
    return (f"GÖREV: yönlendir\nSAHA: {kisa_saha(kanit['saha'])} | sayaç: {durum['sayac']} | uydu: {durum['uydu']} | "
            f"model: {durum['model']}\nİSTEK: {' '.join(istem.split())}")


def yaz_mesaji(tip: str, saha: str, kanitlar: list[Kanit]) -> str:
    return "\n".join(["GÖREV: iş emri yaz", f"TÜR: {tip}", f"SAHA: {kisa_saha(saha)}", "KANITLAR:",
                      *(k.satir for k in kanitlar)])


# --- yanıtların çözülmesi ---------------------------------------------------------------------------------

def karar_coz(yanit: str) -> Karar:
    try:
        return Karar.model_validate_json(yanit.strip())
    except ValidationError as e:
        alanlar = ", ".join(sorted({str(h["loc"][0]) for h in e.errors() if h["loc"]}))
        raise YanitHatasi(f"JSON sözleşmeye uymuyor ({alanlar or 'okunamadı'})") from None


class Taslak:
    """Görev 2 yanıtını satır satır denetler; ilk bozuk satırda durur. Sözlerin kanıta uyması cumle_denetimi.py'de sınanır."""

    def __init__(self, tip: str, kanitlar: list[Kanit]):
        self.tip, self.kanitlar = tip, kanitlar
        self.kanit = {f"K{k.no}": (k.etiket, k.deger) for k in kanitlar}
        self.ham: list[str] = []  # yer tutucuları doldurulmamış satırlar
        self.satirlar: list[dict] = []

    def ekle(self, ham: str) -> str:
        no = len(self.satirlar)
        if no == EN_COK_SATIR:
            raise YanitHatasi("gerekçe sayısı beşi geçiyor")
        etiket, ekranda = ETIKETLER[min(no, 2)]
        if not ham.startswith(f"{etiket}: "):
            raise YanitHatasi(f"{no + 1}. satır '{etiket}: ' ile başlamıyor")
        metin = ham.removeprefix(f"{etiket}: ").strip()
        self._denetle(metin, baslik=no == 0)
        self.ham.append(metin)
        self.satirlar.append(doldur(metin, self.kanitlar))
        return f"{ekranda}: {self.satirlar[-1]['text']}"

    def _denetle(self, metin: str, baslik: bool) -> None:
        numaralar = yer_tutucular(metin)
        duz = re.sub(r"\{K\d+\}", "", metin)
        if not duz.strip(" .,"):
            raise YanitHatasi("boş satır var")
        if re.search(r"\d", duz):
            raise YanitHatasi("metinde rakam var; rakam yerine yer tutucu yazılır")
        if re.search(r"[{}]", duz) or (baslik and numaralar):
            raise YanitHatasi("yer tutucu yanlış yerde ya da bozuk")
        if yok := set(numaralar) - {k.no for k in self.kanitlar}:
            raise YanitHatasi(f"K{min(yok)} kanıt listesinde yok")
        if re.search(r"\}['’\w]", metin):
            raise YanitHatasi("yer tutucuya ek getirilmiş")
        if yazi := yaziyla_yazilmis(duz):
            raise YanitHatasi(f"miktar yazıyla yazılmış: {yazi[0]}")
        if self.tip == "olcum" and re.search(cumle_denetimi.PARA, metin):
            raise YanitHatasi("ölçüm iş emrinde para tutarından söz edilmez")
        for cumle in cumle_denetimi.cumleler(metin):
            if sorunlar := cumle_denetimi.cumle_sorunlari(cumle, self.kanit) + cumle_denetimi.anlam_sorunlari(cumle, self.kanit):
                raise YanitHatasi(sorunlar[0])

    def bitir(self) -> dict[str, Any]:
        """is_emri_gonder aracının girdisi."""
        if len(self.satirlar) < EN_AZ_SATIR:
            raise YanitHatasi("yanıt eksik: başlık, özet ve en az iki gerekçe gerekir")
        if self.tip == "olcum" and (eksik := cumle_denetimi.soylenmeyen_taniklar(self.ham[1:], self.kanit)):
            raise YanitHatasi(f"eksik tanık açıkça söylenmemiş: {', '.join(eksik)}")
        if sorunlar := cumle_denetimi.icerik_sorunlari(self.tip, self.ham[1:], self.kanit):
            raise YanitHatasi(sorunlar[0])
        baslik, ozet, *gerekce = self.satirlar
        return {"tip": self.tip, "baslik": baslik["text"], "ozet": ozet, "gerekce": gerekce}


# --- sunucu çağrısı ----------------------------------------------------------------------------------------

def istemci_olustur() -> httpx.AsyncClient:
    # trust_env=False: yerel adres, ortamdaki vekil sunucu ayarına takılmasın
    return httpx.AsyncClient(base_url=LLM_URL, timeout=httpx.Timeout(None, connect=3), trust_env=False)


async def _sor(istemci: httpx.AsyncClient, mesaj: str, *, gramer: str, en_cok: int, sure: float, deneme: int,
               satir: Callable[[str], None] | None = None) -> str:
    """Tek akışlı istek; ikinci denemede istem aynı kalır, yalnızca sıcaklık artar. Tamamlanan her satır geldiği anda 'satir' işlevine verilir."""
    govde: dict[str, Any] = {
        "model": LLM_MODEL, "stream": True, "max_tokens": en_cok,
        "temperature": 0 if deneme == 0 else 0.5, "seed": deneme,  # aynı yanıtı yinelemesin
        "messages": [{"role": "system", "content": SISTEM}, {"role": "user", "content": mesaj}],
        "chat_template_kwargs": {"enable_thinking": False},  # model düşünme kapalı eğitildi
    }
    if LLM_GRAMER:
        govde["grammar"] = gramer
    tam, bekleyen, bitis = "", "", None
    try:
        async with asyncio.timeout(sure), istemci.stream("POST", "chat/completions", json=govde) as yanit:
            if yanit.status_code != 200:
                raise KosuHatasi(f"Yerel dil modeli isteği kabul etmedi (HTTP {yanit.status_code}).")
            async for ham in yanit.aiter_lines():
                if not ham.startswith("data:") or (veri := ham[5:].strip()) == "[DONE]":
                    continue
                parca = json.loads(veri)
                if "error" in parca:
                    raise KosuHatasi("Yerel dil modeli yanıtı yarıda kesti.")
                for secenek in parca.get("choices", []):
                    bitis = secenek.get("finish_reason") or bitis
                    metin = (secenek.get("delta") or {}).get("content") or ""
                    tam, bekleyen = tam + metin, bekleyen + metin
                while satir and "\n" in bekleyen:
                    biten, bekleyen = bekleyen.split("\n", 1)
                    if biten.strip():
                        satir(biten.strip())
    except (TimeoutError, httpx.TimeoutException):
        raise KosuHatasi("Yerel dil modeli süre sınırında yanıt vermedi.") from None
    except (httpx.HTTPError, ValueError):
        raise KosuHatasi("Yerel dil modeline ulaşılamadı ya da yanıtı okunamadı.") from None
    if bitis == "length":
        raise YanitHatasi("yanıt uzunluk sınırında kesildi")
    if satir and bekleyen.strip():
        satir(bekleyen.strip())
    return tam


# --- akış -----------------------------------------------------------------------------------------------------

async def _arac(kosu: Kosu, ad: str, **girdi: Any) -> dict:
    _, cikti, tamam = await kosu.arac(ad, girdi)
    if not tamam:
        raise KosuHatasi(cikti["hata"])
    return cikti


async def _yonlendir(kosu: Kosu, istemci: httpx.AsyncClient, kanit: dict) -> Karar:
    neden = ""
    for deneme in range(DENEME):
        try:
            return karar_coz(await _sor(istemci, yonlendir_mesaji(kanit, kosu.istem), gramer=YONLENDIR_GRAMERI,
                                        en_cok=160, sure=YONLENDIR_S, deneme=deneme))
        except YanitHatasi as e:
            neden = str(e)
    raise KosuHatasi(f"Yerel dil modeli isteği yönlendiremedi: {neden}.")


def _tip_sec(kosu: Kosu, karar: Karar, kanit: dict) -> str:
    """İş emri tipini tanık sayısı belirler; modelin önerisi farklıysa kod düzeltir ve bunu gösterir."""
    tip = "olcum" if kanit["tanik_ozeti"]["ok"] < 2 else kanit["work_order_type"]
    if karar.is_ == "kapsam_disi":
        kosu.yay("progress", text=f"Model isteği konu dışı buldu; istekte sahayla ilgili söz geçtiği için kod sürdürdü: {IS_ADI[tip]}.")
    elif karar.is_ != tip:
        kosu.yay("progress", text=f"Model {IS_ADI[karar.is_]} önerdi; konuşan tanık sayısı {kanit['tanik_ozeti']['ok']} "
                                  f"olduğu için kod bunu {IS_ADI[tip]} olarak düzeltti.")
    else:
        kosu.yay("progress", text=f"Model isteği okudu: {IS_ADI[tip]}.")
    return tip


async def _mudahale_sec(kosu: Kosu, karar: Karar) -> dict:
    """Modelin okuduğu bütçe istemde geçiyorsa onunla, geçmiyorsa kodun okuduğu bütçeyle plan yapılır."""
    istenen = istek.butce_tl(kosu.istem)
    butce = VARSAYILAN_BUTCE_TL if istenen is None else istenen
    if karar.butce_tl in istek.tutar_adaylari(kosu.istem):
        butce = karar.butce_tl
    elif karar.butce_tl not in (None, butce):
        kosu.yay("progress", text=f"Modelin okuduğu bütçe ({tr_para(karar.butce_tl)}) istemle doğrulanamadı; "
                                  f"{tr_para(butce)} kullanılıyor.")
    return await _arac(kosu, "mudahale_sec", budget_tl=butce, idle_case="kullanilabilir")


async def _yaz(kosu: Kosu, istemci: httpx.AsyncClient, tip: str, saha: str) -> None:
    kanitlar = kanit_listesi(kosu.ciktilar, tip)
    mesaj, neden = yaz_mesaji(tip, saha, kanitlar), ""
    for deneme in range(DENEME):
        if neden:
            kosu.yay("progress", text=f"Taslak yeniden yazılıyor: {neden}.")
        taslak = Taslak(tip, kanitlar)
        try:
            await _sor(istemci, mesaj, gramer=yaz_grameri(len(kanitlar)), en_cok=450, sure=YAZ_S,
                       deneme=deneme, satir=lambda s: kosu.yay("progress", text=taslak.ekle(s)))
            girdi = taslak.bitir()
        except YanitHatasi as e:
            neden = str(e)
            continue
        _, cikti, tamam = await kosu.arac("is_emri_gonder", girdi)
        if tamam:
            return
        neden = "; ".join(s["problem"].rstrip(".") for s in cikti.get("sorunlar", [])[:2]) or cikti["hata"].rstrip(".")
    raise KosuHatasi(f"Yerel dil modelinin taslağı iki kez reddedildi: {neden}.")


async def yerel_kosu(kosu: Kosu, istemci: httpx.AsyncClient | None = None) -> None:
    """Kanıt -> yönlendirme -> araçlar -> yazım -> doğrulayıcı."""
    if istemci is None:
        async with istemci_olustur() as yeni:
            return await yerel_kosu(kosu, yeni)

    if aciklama := istek.baska_saha(kosu.istem, kosu.saha_id):
        raise KapsamDisi(aciklama)
    kanit = await _arac(kosu, "saha_kaniti")
    karar = await _yonlendir(kosu, istemci, kanit)
    # Model tek başına karar vermez: ilgili isteği geri çevirebiliyor, kısa ve ilgisiz soruyu da kaçırabiliyor.
    if istek.tumuyle_ilgisiz(kosu.istem) or (karar.is_ == "kapsam_disi" and istek.konu_gecmiyor(kosu.istem)):
        raise KapsamDisi(KAPSAM_DISI)
    kosu.konu_ici = True
    tip = _tip_sec(kosu, karar, kanit)
    if tip == "yakalama":
        await _arac(kosu, "kayip_fiyatla", scenario="geri_donus_2023", price_basis=karar.fiyat)
        plan = await _mudahale_sec(kosu, karar)
        if not plan["items"]:  # eğitim verisinde boş plan yok; bu durumu yedek mod yazar
            raise KosuHatasi("Bütçe hiçbir iş paketine yetmiyor; yerel model bu durum için eğitilmedi.")
    else:
        await _arac(kosu, "olcum_planla")
        await _arac(kosu, "belge_ara", sorgu=karar.belge_sorgusu or f"{kanit['il']} il geneli atık miktarı ton/ay")
    await _yaz(kosu, istemci, tip, kanit["saha"])
