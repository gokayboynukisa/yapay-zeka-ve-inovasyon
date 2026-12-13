"""Yerel, ince ayarlı dil modeliyle koşu. Biçimler: egitim/dil/SOZLESME.md

Model küçük işler yapar: belirsiz isteği yönlendirir, iş emrinin cümlelerini yazar ve (CEVAP_GOREVI açıksa) soruyu cevaplar.
Soruya önce model cevap verir; kod cevabı denetler (cevap_coz, cevap_denetimi.py), geçmezse ya da model yanıt veremezse
kodun kanıttan kurduğu cevap gösterilir (soru.py). Araçları çağırmak, rakamları yerine koymak ve kuralları uygulamak kodun
işidir. Model bağlıysa canlı yazar; bağlı değilse ya da meşgulse bu kanıt için daha önce yazdığı iş emri metni kullanılır
(onbellek.py). Yanıt düzelmezse KosuHatasi yükselir, koşu yedek moda geçer; konu dışı istekte KapsamDisi yükselir, geçmez.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Literal, NoReturn

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import cevap_denetimi, cumle_denetimi, istek, onbellek, soru
from ..config import CEVAP_GOREVI, LLM_MODEL, LLM_SOKET, LLM_URL
from .araclar import VARSAYILAN_BUTCE_TL
from .kanit_listesi import TANIK_DURUMU, Kanit, doldur, kanit_listesi, kisa_saha, yer_tutucular
from .kosu import BosPlan, KapsamDisi, Kosu, KosuHatasi, ornek_butce_notu
from .sayilar import tr_para, yaziyla_yazilmis

LLM_GRAMER = os.getenv("LLM_GRAMER", "1") == "1"  # llama.cpp'ye özgü; başka sunucuda 0 yapılır
YONLENDIR_S = float(os.getenv("LLM_YONLENDIR_S", "30"))
YAZ_S = float(os.getenv("LLM_YAZ_S", "75"))
CEVAP_S = float(os.getenv("LLM_CEVAP_S", "25"))
SESSIZLIK_S = 15  # model bu kadar süre tek belirteç göndermezse bağlantı kopmuş sayılır
DENEME = 2
EN_COK_CANLI = 2  # aynı anda canlı yazılan koşu; llama-server'ın yuva sayısı (-np 2)
DURUM_S = 5  # modelin açık olup olmadığı bu kadar süre yeniden sorulmaz

SISTEM = ("Sen SIFIR KAÇAK iş emri asistanısın. Yalnızca verilen kanıtları kullanır, rakam yazmaz, "
          "istenen biçimde yanıt verirsin.")
KAPSAM_DISI = ("Bu istek düzenli depolama sahalarındaki metan kaybıyla ilgili görünmüyor; bu yüzden iş emri yazmadım. "
               "Seçili saha hakkında soru sorabilir (örneğin “Ne kadar metan kaçıyor?”) ya da bütçenize göre iş emri taslağı "
               "isteyebilirsiniz.")
ETIKETLER = (("BAŞLIK", "Başlık"), ("ÖZET", "Özet"), ("GEREKÇE", "Gerekçe"))  # (yanıttaki, ekrandaki)
EN_AZ_SATIR, EN_COK_SATIR = 4, 7  # başlık + özet + 2–5 gerekçe
EN_COK_CUMLE = 3  # sorunun cevabı
log = logging.getLogger(__name__)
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


def _metin_grameri(kok: str, kanit_sayisi: int) -> str:
    numaralar = " | ".join(f'"{n}"' for n in range(1, kanit_sayisi + 1))
    return "\n".join([
        f"root ::= {kok}",
        r'metin ::= harf+ ("{K" no "}" ayrac harf*)*',  # yer tutucudan sonra ek gelemez
        r'harf ::= [ -/:-z|~ -ɏ‐-…₂₄]',  # Latin harfleri ve noktalama; 0-9 ve {} yok
        r'ayrac ::= [ .,;:)]',
        f'no ::= {numaralar}',
    ])


def yaz_grameri(kanit_sayisi: int) -> str:
    return _metin_grameri(r'"BAŞLIK: " harf+ "\nÖZET: " metin ("\nGEREKÇE: " metin){2,5}', kanit_sayisi)


def cevap_grameri(kanit_sayisi: int) -> str:
    return _metin_grameri('"CEVAP: " metin', kanit_sayisi)


# --- modele giden mesajlar -------------------------------------------------------------------------------

def _saha_satiri(kanit: dict) -> str:
    durum = {w["key"]: TANIK_DURUMU[w["status"]] for w in kanit["witnesses"]}
    return f"SAHA: {kisa_saha(kanit['saha'])} | sayaç: {durum['sayac']} | uydu: {durum['uydu']} | model: {durum['model']}"


def yonlendir_mesaji(kanit: dict, istem: str) -> str:
    return f"GÖREV: yönlendir\n{_saha_satiri(kanit)}\nİSTEK: {' '.join(istem.split())}"


def cevap_mesaji(kanit: dict, istem: str, kanitlar: list[Kanit]) -> str:
    """Görev 3. Konu dışı istekte araçlar çalışmaz; liste o zaman yalnızca saha kanıtının satırlarıdır."""
    return "\n".join(["GÖREV: soruyu cevapla", _saha_satiri(kanit), "KANITLAR:", *(k.satir for k in kanitlar),
                      f"SORU: {' '.join(istem.split())}"])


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


def metni_denetle(metin: str, tip: str, kanit: cumle_denetimi.Kanit, baslik: bool = False) -> None:
    """Rakam, yer tutucu ve kanıtla çelişki denetimi; ilk sorunda YanitHatasi. kanit: {"K1": (etiket, değer)}"""
    numaralar = yer_tutucular(metin)
    duz = re.sub(r"\{K\d+\}", "", metin)
    if not duz.strip(" .,"):
        raise YanitHatasi("boş satır var")
    if re.search(r"\d", duz):
        raise YanitHatasi("metinde rakam var; rakam yerine yer tutucu yazılır")
    if re.search(r"[{}]", duz) or (baslik and numaralar):
        raise YanitHatasi("yer tutucu yanlış yerde ya da bozuk")
    if yok := {n for n in numaralar if f"K{n}" not in kanit}:
        raise YanitHatasi(f"K{min(yok)} kanıt listesinde yok")
    if re.search(r"\}['’\w]", metin):
        raise YanitHatasi("yer tutucuya ek getirilmiş")
    if yazi := yaziyla_yazilmis(duz):
        raise YanitHatasi(f"miktar yazıyla yazılmış: {yazi[0]}")
    if tip == "olcum" and re.search(cumle_denetimi.PARA, metin):
        raise YanitHatasi("ölçüm iş emrinde para tutarından söz edilmez")
    for cumle in cumle_denetimi.cumleler(metin):
        if sorunlar := cumle_denetimi.cumle_sorunlari(cumle, kanit) + cumle_denetimi.anlam_sorunlari(cumle, kanit):
            raise YanitHatasi(sorunlar[0])


def cevap_coz(yanit: str, tip: str, kanitlar: list[Kanit]) -> dict:
    """Görev 3 yanıtı: tek satır "CEVAP: ...", en çok üç cümle. {'text', 'refs'} döner."""
    yanit = yanit.strip()
    if not yanit.startswith("CEVAP: ") or "\n" in yanit:
        raise YanitHatasi("yanıt tek satırlık 'CEVAP: ' biçiminde değil")
    metin = yanit.removeprefix("CEVAP: ").strip()
    if len(cumle_denetimi.cumleler(metin)) > EN_COK_CUMLE:
        raise YanitHatasi("cevap üç cümleyi geçiyor")
    metni_denetle(metin, tip, {f"K{k.no}": (k.etiket, k.deger) for k in kanitlar})
    return doldur(metin, kanitlar)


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
        metni_denetle(metin, self.tip, self.kanit, baslik=no == 0)
        self.ham.append(metin)
        self.satirlar.append(doldur(metin, self.kanitlar))
        return f"{ekranda}: {self.satirlar[-1]['text']}"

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
    return httpx.AsyncClient(base_url=LLM_URL, timeout=httpx.Timeout(None, connect=1, read=SESSIZLIK_S), trust_env=False,
                             transport=httpx.AsyncHTTPTransport(uds=LLM_SOKET) if LLM_SOKET else None)


_durum = (float("-inf"), False)  # (ne zaman soruldu, açık mı)
_canli = 0


async def model_acik() -> bool:
    """Model sunucusu şu an yanıt veriyor mu? En çok 1 saniye beklenir, sonuç DURUM_S saniye hatırlanır."""
    global _durum
    if not LLM_URL:
        return False
    if time.monotonic() - _durum[0] > DURUM_S:
        try:
            async with asyncio.timeout(1), istemci_olustur() as istemci:
                acik = (await istemci.get("models")).status_code == 200
        except (TimeoutError, httpx.HTTPError):
            acik = False
        _durum = (time.monotonic(), acik)
    return _durum[1]


async def _canli_engeli(kosu: Kosu) -> str:
    """Bu koşu modele canlı yazdıramıyorsa nedeni, yazdırabiliyorsa boş."""
    if not await model_acik():
        return "Modelimiz şu an bağlı değil"
    if not kosu.model_izinli:
        return "Canlı yazım sınırı doldu"
    return "Modelimiz şu an başka koşularla meşgul" if _canli >= EN_COK_CANLI and not kosu.oncelikli else ""


@contextmanager
def _canli_yuva() -> Iterator[None]:
    global _canli
    _canli += 1
    try:
        yield
    finally:
        _canli -= 1


async def _sor(istemci: httpx.AsyncClient | None, mesaj: str, *, gramer: str, en_cok: int, sure: float, deneme: int,
               satir: Callable[[str], None] | None = None) -> str:
    """Tek akışlı istek; ikinci denemede istem aynı kalır, yalnızca sıcaklık artar. Tamamlanan her satır geldiği anda 'satir' işlevine verilir."""
    if istemci is None:
        raise KosuHatasi("Modelimiz şu an bağlı değil.")
    govde: dict[str, Any] = {
        "model": LLM_MODEL, "stream": True, "max_tokens": en_cok,
        "temperature": 0 if deneme == 0 else 0.5, "seed": deneme,  # aynı yanıtı yinelemesin
        "messages": [{"role": "system", "content": SISTEM}, {"role": "user", "content": mesaj}],
        "chat_template_kwargs": {"enable_thinking": False},  # model düşünme kapalı eğitildi
    }
    if LLM_GRAMER:
        govde["grammar"] = gramer
    global _durum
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
        _durum = (time.monotonic(), False)  # sonraki koşular bekletilmez
        raise KosuHatasi("Yerel dil modeli süre sınırında yanıt vermedi.") from None
    except (httpx.HTTPError, ValueError):
        _durum = (time.monotonic(), False)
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


def _tip(kanit: dict) -> str:
    """İş emri tipini konuşan tanık sayısı belirler."""
    return "olcum" if kanit["tanik_ozeti"]["ok"] < 2 else kanit["work_order_type"]


async def _yonlendir(kosu: Kosu, istemci: httpx.AsyncClient, kanit: dict) -> Karar:
    """Konusu açık isteği kod okur (istek.py), belirsiz isteği model okur."""
    # Kodun tanıdığı soru ya da öneri isteği ("Ne yapalım?") konu içidir; modele yönlendirtilmez.
    if soru.konu_ici(kosu) or istek.konu(kosu.istem, kosu.saha_id) == "acik":
        return Karar.model_validate({"is": _tip(kanit), "butce_tl": None, "fiyat": istek.fiyat(kosu.istem), "belge_sorgusu": None})
    if istemci is None:
        raise KosuHatasi("İsteğin konusu açık değil; bunu yorumlayacak modelimiz şu an bağlı değil.")
    neden = ""
    for deneme in range(DENEME):
        try:
            return karar_coz(await _sor(istemci, yonlendir_mesaji(kanit, kosu.istem), gramer=YONLENDIR_GRAMERI,
                                        en_cok=160, sure=YONLENDIR_S, deneme=deneme))
        except YanitHatasi as e:
            neden = str(e)
    raise KosuHatasi(f"Yerel dil modeli isteği yönlendiremedi: {neden}.")


def _tip_sec(kosu: Kosu, karar: Karar, kanit: dict) -> str:
    """Modelin önerisi tanık sayısıyla uyuşmuyorsa kod düzeltir ve bunu gösterir."""
    tip = _tip(kanit)
    if karar.is_ != tip:
        kosu.yay("progress", text=f"Model {IS_ADI[karar.is_]} önerdi; konuşan tanık sayısı {kanit['tanik_ozeti']['ok']} "
                                  f"olduğu için kod bunu {IS_ADI[tip]} olarak düzeltti.")
    else:
        kosu.yay("progress", text=f"İstek okundu: {IS_ADI[tip]}.")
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
    elif istenen is None:
        kosu.yay("progress", text=ornek_butce_notu(butce))
    return await _arac(kosu, "mudahale_sec", budget_tl=butce, idle_case="kullanilabilir")


async def _teslim(kosu: Kosu, taslak: Taslak) -> str:
    """Taslağı doğrulayıcıya gönderir; kabul edilirse boş, edilmezse ret nedenini döner."""
    _, cikti, tamam = await kosu.arac("is_emri_gonder", taslak.bitir())
    if tamam:
        return ""
    return "; ".join(s["problem"].rstrip(".") for s in cikti.get("sorunlar", [])[:2]) or cikti["hata"].rstrip(".")


async def _canli_yaz(kosu: Kosu, istemci: httpx.AsyncClient, tip: str, kanitlar: list[Kanit], mesaj: str) -> str:
    """Modele yazdırır. Kabul edilirse boş, iki deneme de reddedilirse son nedeni döner."""
    neden = ""
    for deneme in range(DENEME):
        if neden:
            kosu.yay("progress", text=f"Taslak yeniden yazılıyor: {neden}.")
        taslak = Taslak(tip, kanitlar)
        try:
            metin = await _sor(istemci, mesaj, gramer=yaz_grameri(len(kanitlar)), en_cok=450, sure=YAZ_S,
                               deneme=deneme, satir=lambda s: kosu.yay("progress", text=taslak.ekle(s)))
            neden = await _teslim(kosu, taslak)
        except YanitHatasi as e:
            neden = str(e)
        if not neden:
            onbellek.ekle(mesaj, "\n".join(s.strip() for s in metin.splitlines() if s.strip()))
            return ""
    return neden


async def _yaz(kosu: Kosu, istemci: httpx.AsyncClient | None, tip: str, saha: str) -> None:
    """Model bağlıysa canlı yazar; değilse ya da yazamazsa aynı kanıta daha önce yazdığı metin yeniden denetlenip kullanılır."""
    kanitlar = kanit_listesi(kosu.ciktilar, tip)
    mesaj = yaz_mesaji(tip, saha, kanitlar)
    hazir, neden = onbellek.bul(mesaj), kosu.hazir_nedeni
    if istemci and not (hazir and kosu.once_hazir):
        try:
            if not (neden := await _canli_yaz(kosu, istemci, tip, kanitlar, mesaj)):
                return
            neden = f"Yerel dil modelinin taslağı iki kez reddedildi: {neden}"
        except KosuHatasi as e:
            neden = str(e).rstrip(".")
        if not hazir:
            raise KosuHatasi(f"{neden}.")
    if not hazir:
        raise KosuHatasi(f"{neden or 'Modelimiz şu an canlı yazamıyor'}; bu kanıt için daha önce yazdığı bir metin de yok.")
    kosu.yay("progress", hazir=True, text=(f"{neden}. " if neden else "") + "Modelimiz bu kanıt için metni daha önce yazdı; "
             "rakamlar şimdi yerleştirilip denetleniyor.")
    taslak = Taslak(tip, kanitlar)
    try:
        for satir in hazir.splitlines():
            kosu.yay("progress", text=taslak.ekle(satir))
        neden = await _teslim(kosu, taslak)
    except YanitHatasi as e:
        neden = str(e)
    if neden:
        raise KosuHatasi(f"Modelimizin daha önce yazdığı metin bugünkü denetimden geçmedi: {neden}.")


@dataclass
class ModelCevabi:
    """Görev 3'ün sonucu: denetimden geçen cevap ya da neden gösterilmediği."""
    cevap: dict | None = None
    red: str = ""    # cevap geldi ama denetimden geçmedi: nedeni
    hata: str = ""   # model yanıt veremedi (bağlantı, süre): nedeni
    yanit: str = ""  # modelin ham yanıtı; koşu satırında saklanır

    def notu(self, kod_cevabi: bool = True) -> str:
        son = "kanıttan derlenen cevap gösteriliyor" if kod_cevabi else "soruya ayrıca cevap yazılmadı"
        if self.red:
            return f"Modelin cevabı denetimden geçmedi ({self.red}); {son}."
        return f"{self.hata or 'Modelimiz cevap veremedi'}; {son}."


def _yerler(kosu: Kosu, kanit: dict) -> list[str]:
    """Cevapta adı geçebilecek yerler: seçili sahanın adı, ili, işletmecisi ve bilinen konumu."""
    bilgi = " ".join(v for v in soru.SAHA_BILGISI.get(kosu.saha_id, {}).values() if isinstance(v, str))
    return [kanit["il"], *re.findall(r"\w[\w-]*", kanit["saha"]), *re.findall(r"[A-ZÇĞİÖŞÜ][\w-]+", bilgi)]


async def _model_cevabi(kosu: Kosu, istemci: httpx.AsyncClient, kanit: dict, tip: str) -> ModelCevabi:
    """Görev 3: modele "soruyu cevapla" sorulur; yanıt cevap_coz'dan ve cevap_denetimi'nden geçerse cevap döner."""
    kanitlar = kanit_listesi(kosu.ciktilar, tip)
    sonuc = ModelCevabi()
    try:
        sonuc.yanit = await _sor(istemci, cevap_mesaji(kanit, kosu.istem, kanitlar), gramer=cevap_grameri(len(kanitlar)),
                                 en_cok=220, sure=CEVAP_S, deneme=0)
        cevap = cevap_coz(sonuc.yanit, tip, kanitlar)
    except YanitHatasi as e:
        sonuc.red = str(e)
        return sonuc
    except KosuHatasi as e:
        sonuc.hata = str(e).rstrip(".")
        return sonuc
    ham = sonuc.yanit.strip().removeprefix("CEVAP: ").strip()
    tablo = {f"K{k.no}": (k.etiket, k.deger) for k in kanitlar}
    sorunlar = cevap_denetimi.cevap_sorunlari(ham, cevap["text"], tablo, tur=soru.niyet(kosu).tur, tip=tip, istem=kosu.istem,
                                              yerler=_yerler(kosu, kanit))
    if sorunlar:
        log.info("Modelin cevabı gösterilmedi (%s): %s", sorunlar[0], sonuc.yanit)
        sonuc.red = sorunlar[0]
        return sonuc
    sonuc.cevap = {**cevap, "kaynak": "model", "tur": soru.niyet(kosu).tur}
    if not_ := _ornek_butce_notu(kosu, cevap["refs"]):
        sonuc.cevap["ornek_butce"] = not_
    return sonuc


def _ornek_butce_notu(kosu: Kosu, refs: list[dict]) -> str:
    """Cevap, istekte bütçe yokken örnek bütçeyle kurulan planın rakamını kullanıyorsa bunu söyleyen not."""
    for r in refs:
        cikti = kosu.ciktilar.get(r["tool_call_id"], {})
        if "items" in cikti and cikti.get("butce_varsayim"):
            return (f"Plan rakamları örnek bütçeyle ({tr_para(cikti['butce']['value'])}) hesaplandı; istekte bütçe yoktu, "
                    "kendi bütçenizi yazarsanız plan ona göre kurulur.")
    return ""


async def soru_cevapla(kosu: Kosu, istemci: httpx.AsyncClient | None = None) -> None:
    """Soru yolu, iş emri yazılmaz. CEVAP_GOREVI açık ve model bağlıysa cevabı önce model yazar, kod denetler. Model bağlı
    değilse, meşgulse, süresinde yanıt vermezse ya da cevabı denetimden geçmezse kodun kanıttan kurduğu cevap gösterilir."""
    if not CEVAP_GOREVI:
        return await soru.yalniz_cevapla(kosu)
    if istemci is None and LLM_URL:
        if not (engel := await _canli_engeli(kosu)):
            with _canli_yuva():
                async with istemci_olustur() as yeni:
                    return await soru_cevapla(kosu, yeni)
        kosu.hazir_nedeni = engel
    if istemci is None:
        neden = kosu.hazir_nedeni or "Modelimiz şu an bağlı değil"
        return await soru.yalniz_cevapla(kosu, giris=f"İstek bir soru. {neden}; cevap kanıttan derleniyor, iş emri yazılmıyor.",
                                         model_notu=f"{neden}; cevap kanıttan derlendi.")
    kosu.yay("progress", text="İstek bir soru: cevabı modelimiz yazıyor, kod denetliyor; iş emri yazılmıyor.")
    kanit = await _arac(kosu, "saha_kaniti")
    tip = _tip(kanit)
    # Modelin kanıt listesi iş emri akışındakiyle aynıdır; araç hatası cevabı durdurmaz, yalnızca o kanıt satırı eksik kalır.
    if tip == "yakalama":
        butce = istek.butce_tl(kosu.istem)
        await kosu.arac("kayip_fiyatla", {"scenario": "geri_donus_2023", "price_basis": istek.fiyat(kosu.istem)})
        await kosu.arac("mudahale_sec", {"budget_tl": VARSAYILAN_BUTCE_TL if butce is None else butce, "idle_case": "kullanilabilir"})
    else:
        await kosu.arac("olcum_planla", {})
        await kosu.arac("belge_ara", {"sorgu": f"{kanit['il']} il geneli atık miktarı ton/ay"})
    sonuc = await _model_cevabi(kosu, istemci, kanit, tip)
    if sonuc.cevap:
        if yon := soru.yonlendirme(kosu):
            sonuc.cevap["yonlendirme"] = yon
        soru.yay_cevap(kosu, sonuc.cevap)
        return
    kosu.yay("progress", text=sonuc.notu(), model_yaniti=sonuc.yanit)
    await soru.yalniz_cevapla(kosu, giris=None, model_reddi=sonuc.red, model_notu=sonuc.notu())


async def _soru_cevabi(kosu: Kosu, istemci: httpx.AsyncClient | None, kanit: dict, tip: str) -> None:
    """İş emri isteğinde ayrıca bir soru varsa cevabı: önce model (CEVAP_GOREVI), geçmezse tanınan soruda kodun cevabı."""
    if not soru.soru_var(kosu):
        return
    if not (CEVAP_GOREVI and istemci):
        soru.ek_cevap(kosu)
        return
    sonuc = await _model_cevabi(kosu, istemci, kanit, tip)
    if sonuc.cevap:
        soru.yay_cevap(kosu, sonuc.cevap)
        return
    if not soru.ek_cevap(kosu, model_reddi=sonuc.red, model_notu=sonuc.notu()):
        kosu.yay("progress", text=sonuc.notu(kod_cevabi=False), model_yaniti=sonuc.yanit)


def _geri_cevir(metin: str) -> NoReturn:
    """Konu dışı ya da başka yer isteği: kodun açıklaması gösterilir (dostça, örnek soruyla). Model sorulmaz: denemede
    yazdığı açıklamalar sık sık yanlış iddia içeriyordu ("yalnızca Seymen için kuruldu", "saha raporu hazırlarız")."""
    raise KapsamDisi(metin)


async def yerel_kosu(kosu: Kosu, istemci: httpx.AsyncClient | None = None) -> None:
    """Kanıt -> yönlendirme -> araçlar -> cevap -> yazım -> doğrulayıcı. istemci: testlerin ve betiklerin bağlantısı."""
    if istemci is None and LLM_URL:
        if not (engel := await _canli_engeli(kosu)):
            with _canli_yuva():
                async with istemci_olustur() as yeni:
                    return await yerel_kosu(kosu, yeni)
        kosu.hazir_nedeni = engel

    if aciklama := istek.baska_tesis(kosu.istem) or istek.baska_saha(kosu.istem, kosu.saha_id):
        _geri_cevir(aciklama)
    kanit = await _arac(kosu, "saha_kaniti")
    # Model tek başına karar vermez: ilgili isteği geri çevirebiliyor, kısa ve ilgisiz soruyu da kaçırabiliyor.
    if not soru.konu_ici(kosu) and istek.konu(kosu.istem, kosu.saha_id) == "disi":
        _geri_cevir(KAPSAM_DISI)
    karar = await _yonlendir(kosu, istemci, kanit)
    if karar.is_ == "kapsam_disi":
        _geri_cevir(KAPSAM_DISI)
    kosu.konu_ici = True
    tip = _tip_sec(kosu, karar, kanit)
    if tip == "yakalama":
        await _arac(kosu, "kayip_fiyatla", scenario="geri_donus_2023", price_basis=karar.fiyat)
        plan = await _mudahale_sec(kosu, karar)
        if not plan["items"]:
            raise BosPlan("Bütçe hiçbir iş paketine yetmiyor; durumu kural planı açıklıyor.")
    else:
        await _arac(kosu, "olcum_planla")
        await _arac(kosu, "belge_ara", sorgu=karar.belge_sorgusu or f"{kanit['il']} il geneli atık miktarı ton/ay")
    await _soru_cevabi(kosu, istemci, kanit, tip)  # istekte ayrıca soru varsa cevabı iş emrinden önce gelir
    await _yaz(kosu, istemci, tip, kanit["saha"])
