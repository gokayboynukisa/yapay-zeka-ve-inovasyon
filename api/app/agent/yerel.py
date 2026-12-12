"""Yerel, ince ayarlı dil modeliyle koşu. Biçimler: egitim/dil/SOZLESME.md

Model iki küçük iş yapar: isteği yönlendirir ve iş emrinin cümlelerini yazar. Araçları çağırmak, rakamları
yerine koymak ve kuralları uygulamak kodun işidir. Yanıt düzelmezse KosuHatasi yükselir, koşu yedek moda geçer.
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

from . import cumle_denetimi
from .araclar import VARSAYILAN_BUTCE_TL, istem_butcesi
from .kanit_listesi import TANIK_DURUMU, Kanit, doldur, kanit_listesi, kisa_saha, yer_tutucular
from .kosu import Kosu, KosuHatasi
from .kural import baska_saha_denetle, konu_gecmiyor
from .sayilar import _oku, tr_para, yaziyla_yazilmis

LLM_URL = os.getenv("LLM_URL", "http://127.0.0.1:8080/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "SifirKacak-4B")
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


# --- istemdeki tutarlar ------------------------------------------------------------------------------------

_SAYI_ADI = {"bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10,
             "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50, "altmış": 60, "yetmiş": 70, "seksen": 80, "doksan": 90}
_OLCEK = re.compile(r"(?:(milyar|milyon|bin)(?:[ıiuü]|[ae]|l[ae]|l[ıiuü]k\w*)?|(mlr|mr)|(mln|mio|mn|m)|(k|b))")
_OLCEK_DEGERI = {"milyar": 10**9, "milyon": 10**6, "bin": 1000}


def _olcek(sozcuk: str) -> int:
    m = _OLCEK.fullmatch(sozcuk)
    return _OLCEK_DEGERI.get(m[1]) or (10**9 if m[2] else 10**6 if m[3] else 1000) if m else 0


def _sayi_oku(s: list[str], i: int) -> tuple[float | None, int]:
    """i'den başlayan sayı ("25", "yüz elli", "iki buçuk") ve bittiği yer."""
    if s[i][0].isdigit():
        deger, i = _oku(s[i])[0], i + 1
    elif s[i] == "yarım":
        return 0.5, i + 1
    else:
        deger, bas = 0, i
        while i < len(s) and (s[i] == "yüz" or s[i] in _SAYI_ADI):
            deger = max(deger, 1) * 100 if s[i] == "yüz" else deger + _SAYI_ADI[s[i]]
            i += 1
        if i == bas:
            return None, i
    return (deger + 0.5, i + 1) if i < len(s) and s[i] == "buçuk" else (deger, i)


def tutar_adaylari(istem: str) -> set[int]:
    """İstemde geçen bütün tutarlar: '25 mn', 'kırk milyonluk', '12 milyon 500 bin'. Hangisinin bütçe olduğunu
    model seçer; bu küme yalnızca modelin seçtiği tutarın istemde gerçekten geçtiğini denetler."""
    s = re.findall(r"\d+(?:[.,]\d+)*|[^\W\d_]+|[$€]", istem.replace("İ", "i").replace("I", "ı").lower())
    adaylar, i = set(), 0
    while i < len(s):
        deger, j = _sayi_oku(s, i)
        if deger is None:
            i += 1
            continue
        toplam, onceki = 0.0, 10**12
        while deger is not None and j < len(s) and 0 < (olcek := _olcek(s[j])) < onceki:
            toplam, onceki, i = toplam + deger * olcek, olcek, j + 1
            deger, j = _sayi_oku(s, i) if i < len(s) else (None, i)
        if not toplam:
            toplam, i = deger, j
        if toplam >= 10_000 and not (i < len(s) and re.match(r"dolar|avro|euro|usd|eur|[$€]", s[i])):
            adaylar.add(round(toplam))
    return adaylar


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
        kosu.yay("progress", text=f"Model isteği konu dışı buldu; istekte sahayla ilgili söz ya da bütçe geçtiği için kod sürdürdü: {IS_ADI[tip]}.")
    elif karar.is_ != tip:
        kosu.yay("progress", text=f"Model {IS_ADI[karar.is_]} önerdi; konuşan tanık sayısı {kanit['tanik_ozeti']['ok']} "
                                  f"olduğu için kod bunu {IS_ADI[tip]} olarak düzeltti.")
    else:
        kosu.yay("progress", text=f"Model isteği okudu: {IS_ADI[tip]}.")
    return tip


async def _mudahale_sec(kosu: Kosu, karar: Karar) -> dict:
    """Modelin okuduğu bütçe istemde geçiyorsa onunla, geçmiyorsa kodun okuduğu bütçeyle plan yapılır."""
    istenen = istem_butcesi(kosu.istem)
    kodun = VARSAYILAN_BUTCE_TL if istenen is None else istenen
    if karar.butce_tl not in (None, kodun):
        if karar.butce_tl in tutar_adaylari(kosu.istem):
            _, plan, tamam = await kosu.arac("mudahale_sec", {"budget_tl": karar.butce_tl, "idle_case": "kullanilabilir"})
            if tamam:
                return plan
        kosu.yay("progress", text=f"Modelin okuduğu bütçe ({tr_para(karar.butce_tl)}) istemle doğrulanamadı; "
                                  f"{tr_para(kodun)} kullanılıyor.")
    return await _arac(kosu, "mudahale_sec", budget_tl=kodun, idle_case="kullanilabilir")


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
    """Kanıt -> yönlendirme -> araçlar -> yazım -> doğrulayıcı. Kapsam dışı istekte iş emri olmadan döner."""
    if istemci is None:
        async with istemci_olustur() as yeni:
            return await yerel_kosu(kosu, yeni)

    baska_saha_denetle(kosu.istem, kosu.saha_id)
    kanit = await _arac(kosu, "saha_kaniti")
    karar = await _yonlendir(kosu, istemci, kanit)
    if karar.is_ == "kapsam_disi" and konu_gecmiyor(kosu.istem):  # ilgili isteği geri çevirmemek için ikisi de aynı şeyi söylemeli
        kosu.yay("progress", text=KAPSAM_DISI, kapsam_disi=True)
        return
    tip = _tip_sec(kosu, karar, kanit)
    if tip == "yakalama":
        await _arac(kosu, "kayip_fiyatla", scenario="geri_donus_2023", price_basis=karar.fiyat)
        plan = await _mudahale_sec(kosu, karar)
        if not plan["items"]:  # eğitim verisinde boş plan yok; bu durumu kural planı gerekçesiyle yazar
            raise KosuHatasi("Bütçe hiçbir iş paketine yetmiyor; iş emrini kural planı yazıyor.")
    else:
        await _arac(kosu, "olcum_planla")
        await _arac(kosu, "belge_ara", sorgu=karar.belge_sorgusu or f"{kanit['il']} il geneli atık miktarı ton/ay")
    await _yaz(kosu, istemci, tip, kanit["saha"])
