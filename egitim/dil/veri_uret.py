"""Dil modelinin eğitim, doğrulama ve test verisini üretir. Hiçbir dil modeli çağrılmaz.

    python egitim/dil/veri_uret.py                         # dört JSONL dosyasını yeniden yazar
    python egitim/dil/veri_uret.py --insan birinci.csv ikinci.csv   # ekibin elle yazdığı istekleri test_insan.jsonl yapar
    python egitim/dil/veri_uret.py --ek                    # Görev 3 (soruyu cevapla): egitim_ek, dogrulama_ek, test_cevap, test_cevap_urun
    python egitim/dil/veri_uret.py --belirtec KLASOR       # örnek uzunluklarını gerçek belirteçleyiciyle de ölçer

Rakamlar ürünün kendi motorundan gelir (app.evidence, app.loss, app.optimize); sayaç ve uydu girdileri rastgele
seçilmiş TEMSİLÎ değerlerdir, adı geçen tesisler hakkında bilgi değildir. Cümleler kaliplar/ klasöründeki elle
yazılmış kalıplardan kurulur. Ürünün iki gerçek sahası (Seymen, Karabük) eğitime girmez: gerçek araçlarla kurulan
istemleri test_urun.jsonl içindedir.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import csv
import json
import math
import re
import sys
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from random import Random

DIL = Path(__file__).resolve().parent
KOK = DIL.parents[1]
sys.path[:0] = [str(DIL), str(KOK / "api")]

from app import evidence, optimize  # noqa: E402
from app.agent import yerel  # noqa: E402
from app.agent.istek import butce_tl  # noqa: E402
from app.agent.kanit_listesi import kanit_listesi as urun_kaniti  # noqa: E402
from app.agent.kosu import Kosu  # noqa: E402
from app.agent.sayilar import tr_para, tr_sayi  # noqa: E402
from app.card import CARD  # noqa: E402
from app.contracts import LossRequest, OptimizeRequest  # noqa: E402
from app.loss import price_loss  # noqa: E402
from degerlendir import cevap_puanla, yaz_puanla  # noqa: E402
from kaliplar import cevap_egitim, cevap_test, istek_egitim, istek_test, sahalar, tutar, yaz_egitim, yaz_test  # noqa: E402
from kaliplar.bicim import TANIK_ADI, TANIKLAR, cevap_mesaji, sohbet, yaz_mesaji, yaz_yaniti, yonlendir_mesaji, yonlendir_yaniti  # noqa: E402
from kaliplar.kanitlar import BELGE_SORGUSU, CELDIRICI_EGITIM, CELDIRICI_TEST, KANITLAR  # noqa: E402

TOHUM = 2053
ADETLER = {"egitim": 5000, "dogrulama": 300, "test_uretilen": 400}
YONLENDIR_PAYI = 0.45
URUN_PAYI = 0.45  # kanıt listesi ürünün gönderdiği düzende olan iş emirlerinin payı
SITELER = {s["id"]: s for s in json.loads((KOK / "data/sites.json").read_text(encoding="utf-8"))["sites"]}


# --- kalıp seçimi -----------------------------------------------------------------

class Kume:
    """Bir bölümün kalıpları. En az 4 kalıbı olan her gruptan en az biri doğrulamaya ayrılır, eğitimde hiç geçmez."""

    def __init__(self, bolum: str):
        self.bolum = bolum
        test = bolum == "test_uretilen"
        self.istek, self.yaz = (istek_test, yaz_test) if test else (istek_egitim, yaz_egitim)
        self.onek = "T" if test else "E"
        self.celdirici = CELDIRICI_TEST if test else CELDIRICI_EGITIM

    def sec(self, ad: str, kalipler: list[str]) -> list[tuple[str, str]]:
        """Bu bölümün kullanabileceği (kalıp kimliği, kalıp) çiftleri."""
        hepsi = [(f"{self.onek}.{ad}.{i}", k) for i, k in enumerate(kalipler)]
        if self.onek == "T" or len(hepsi) < 4:
            return hepsi
        ayrilan = hepsi[3::7]
        return ayrilan if self.bolum == "dogrulama" else [k for k in hepsi if k not in ayrilan]

    def yedek(self, ad: str, kalipler: list[str]) -> list[tuple[str, str]]:
        """Ayrılan kalıplardan hiçbiri eldeki kanıta uymazsa doğrulama, eğitim kalıplarını kullanır."""
        return [(f"{self.onek}.{ad}.{i}", k) for i, k in enumerate(kalipler)] if self.bolum == "dogrulama" else []

    def saha(self, rng: Random) -> str:
        test = self.onek == "T"
        if rng.random() < 0.55:
            adlar = sahalar.GERCEK_TEST if test else sahalar.GERCEK_EGITIM
            kimlik = rng.choice(list(adlar))
            return rng.choice([adlar[kimlik], adlar[kimlik], SITELER[kimlik]["name"]])
        ad = rng.choice(sahalar.UYDURMA_TEST if test else sahalar.UYDURMA_EGITIM)
        return f"{ad} {rng.choice(sahalar.TUR_TEST if test else sahalar.TUR_EGITIM)}"


def secenek(rng: Random, kalip: str) -> str:
    """(a|b|c) -> rastgele biri. İçinde | olmayan ayraçlar olduğu gibi kalır."""
    return re.sub(r"\(([^()]*\|[^()]*)\)", lambda m: rng.choice(m[1].split("|")), kalip)


def es_anlam(rng: Random, metin: str, kumeler: list[list[str]]) -> str:
    """Kümenin ilk söyleyişi cümlede geçiyorsa yarı olasılıkla eş anlamlısını koyar; her cümlede en çok iki değişiklik."""
    kalan = 2
    for asil, *digerleri in rng.sample(kumeler, len(kumeler)):
        if kalan and rng.random() < 0.5 and (m := re.search(rf"(?<!\w){re.escape(asil)}(?!\w)", metin)):
            metin, kalan = metin[:m.start()] + rng.choice(digerleri) + metin[m.end():], kalan - 1
    return metin


# --- kanıt değerleri ---------------------------------------------------------------

@contextmanager
def temsili_kart(rng: Random):
    """Motoru başka bir sahanın temsilî girdileriyle çalıştırmak için kartın 'seymen' kaydını geçici olarak değiştirir."""
    asil, alan = CARD["seymen"], optimize.KATALOG["saha_alani"]["seymen"]
    kart = copy.deepcopy(asil)
    guc, kf = round(rng.uniform(4, 60), 3), rng.uniform(0.38, 0.8)
    brut = guc * 8760 * kf
    zirve = min(brut / rng.uniform(0.72, 0.94), guc * 8760 * 0.95)
    yakalanan = brut / 13.8889 / 0.35 / 8760
    kacak = yakalanan * 0.9 * rng.uniform(0.55, 2.4)
    kart["S01_isletmedeki_guc_mw"]["deger"] = guc
    for yil, deger in (("2023", zirve), ("2024", (zirve + brut) / 2), ("2025", brut)):
        kart["brut_uretim_mwh"][yil] = round(deger, 1)
        kart["net_uretim_mwh"][yil] = round(deger * 0.934)
    kart["savunulabilir_kacak_t_saat"] = {"deger": round(kacak, 2), "alt": round(kacak * 0.78, 2), "ust": round(kacak * 1.2, 2)}
    kart["climate_trace_t_yil"] = round(kacak * 8760 / rng.uniform(1.6, 7))
    CARD["seymen"] = kart
    optimize.KATALOG["saha_alani"]["seymen"] = alan | {"deger": round(max(8, (yakalanan + kacak) * 12 * rng.uniform(0.6, 1.4)))}
    try:
        yield kart
    finally:
        CARD["seymen"], optimize.KATALOG["saha_alani"]["seymen"] = asil, alan


def _sayi(deger: float, birim: str, alt: float | None = None, ust: float | None = None) -> dict:
    return {"value": deger, "unit": birim, "low": alt, "high": ust}


def santral_olgulari(kart: dict, butce: int) -> dict[str, dict | str]:
    """Sayacı olan sahanın bütün değerleri; hesabı ürünün motoru yapar."""
    uzlasi = {k: n.model_dump() for k, n in evidence.seymen_reconciliation().items()}
    kayip = {f: price_loss(LossRequest(price_basis=f)).model_dump()["results"] for f in ("ptf", "yekdem")}
    plan = optimize.optimize(OptimizeRequest(budget_tl=butce))
    t = {k: n.model_dump() for k, n in plan.totals.items()}
    model = kart["climate_trace_t_yil"] / 8760
    olgu = {
        "yakalanan": uzlasi["captured_t_h"], "uydu": uzlasi["uncaptured_t_h"], "uretilen": uzlasi["generated_t_h"],
        "pay": uzlasi["captured_share"], "kf": uzlasi["capacity_factor"], "bos": uzlasi["idle_mw"],
        "bos_bakim": uzlasi["idle_mw_90"], "guc": _sayi(kart["S01_isletmedeki_guc_mw"]["deger"], "MW"),
        "brut_son": _sayi(kart["brut_uretim_mwh"]["2025"], "MWh/yıl"),
        "brut_zirve": _sayi(kart["brut_uretim_mwh"]["2023"], "MWh/yıl"),
        "model": _sayi(model, "t CH4/saat"), "kat": _sayi(uzlasi["uncaptured_t_h"]["value"] / model, "kat"),
        "geri_mwh": kayip["ptf"]["energy_net_mwh"], "geri_ptf": kayip["ptf"]["net_tl"],
        "geri_yekdem": kayip["yekdem"]["net_tl"], "geri_co2e": kayip["ptf"]["co2e_t"], "butce": _sayi(butce, "TL"),
    }
    if plan.items:
        olgu |= {"plan_maliyet": t["cost_tl"], "plan_metan": t["captured_t_h"], "plan_mw": t["used_mw"],
                 "kisit": plan.binding_constraint.lower()}
        for f in ("ptf", "yekdem"):
            if f"payback_{f}_years" in t and 0.3 < t[f"payback_{f}_years"]["value"] < 30:
                olgu |= {f"plan_nakit_{f}": t[f"cash_{f}_tl"], f"plan_geri_{f}": t[f"payback_{f}_years"]}
        if "Yok" in plan.binding_constraint:
            del olgu["kisit"]
    if olgu["bos_bakim"]["value"] < 0.3:
        del olgu["bos_bakim"]
    return olgu


def uydu_olgulari(rng: Random, kacak: dict) -> dict[str, dict]:
    gozlem = rng.randint(2, 19)
    model = kacak["value"] / rng.uniform(1.6, 7)
    return {"uydu": kacak, "gozlem": _sayi(gozlem, "gün"), "tespit": _sayi(rng.randint(max(1, gozlem // 2), gozlem), "gün"),
            "model": _sayi(model, "t CH4/saat"), "kat": _sayi(kacak["value"] / model, "kat")}


def olcum_olgulari(rng: Random) -> dict[str, dict]:
    """Modellerin ve belgelerin verdiği değerler, temsilî."""
    atik = rng.randrange(12_000, 600_000, 1000)
    ysepa = round(atik * optimize.KATALOG["ysepa_at1"]["emisyon_faktorleri"]["42"]["ch4"])
    iklim = round(ysepa * rng.uniform(0.3, 0.9))
    alt = round(ysepa * rng.uniform(1.4, 2.4), -1)
    ust, goruntu = round(alt * rng.uniform(1.15, 1.5), -1), rng.randint(1, 9)
    return {"model_iklim": _sayi(iklim, "t CH4/yıl"), "model_ysepa": _sayi(ysepa, "t CH4/yıl"),
            "model_ipcc": _sayi((alt + ust) / 2, "t CH4/yıl", alt, ust), "model_fark": _sayi(ust / iklim, "kat"),
            "goruntuleme": _sayi(goruntu, "görüntüleme"), "atik_ay": _sayi(round(atik / 12, -2), "ton/ay"),
            "atik_yil": _sayi(atik, "ton/yıl"), "kalan_gun": _sayi(rng.randint(5, 140), "gün")}


def _hane(x: float) -> int:
    """Ürünün kanıt listesindeki kural: 37.189 · 19,0 · 5,1 · 0,28 · 0,028"""
    if x >= 100 or float(x).is_integer():
        return 0
    return 1 if x >= 1 else 1 - math.floor(math.log10(x))


def sade_yaz(sayi: dict) -> str:
    """Ürünün modele gönderdiği yazım (api/app/agent/kanit_listesi.py, num_goster)."""
    x, alt, ust = sayi["value"], sayi["low"], sayi["high"]
    birim = sayi["unit"].replace("CH4", "CH₄").replace("CO2e", "CO₂e")
    if birim == "oran":
        return f"%{tr_sayi(x * 100, 0)}"
    if birim.startswith("TL"):
        return tr_para(x) + birim.removeprefix("TL")
    if alt is not None and alt != ust and (x in (alt, ust) or birim == "t CH₄/yıl"):
        return f"{tr_sayi(alt, _hane(alt))}–{tr_sayi(ust, _hane(ust))} {birim}"
    return f"{tr_sayi(x, _hane(x))} {birim}"


def deger_yaz(rng: Random, sayi: dict | str, sade: bool = False) -> str:
    """Değerin birimiyle birlikte metni. Dönem ("/saat", "/yıl") her zaman birimin içindedir."""
    if isinstance(sayi, str):
        return sayi
    x, birim, z = sayi["value"], sayi["unit"], rng.random()
    if sade or z < 0.6:
        metin = sade_yaz(sayi)
        return f"yaklaşık {metin}" if birim == "ton/ay" and rng.random() < 0.5 else metin
    if sayi["low"] is not None and x not in (sayi["low"], sayi["high"]) and birim in ("t CH4/saat", "oran") and z < 0.7:
        carpan, hane, on, son = (100, 0, "%", "") if birim == "oran" else (1, _hane(x), "", " t CH₄/saat")
        if hane or birim == "oran":
            orta, alt, ust = (tr_sayi(d * carpan, hane + (birim != "oran")) for d in (x, sayi["low"], sayi["high"]))
            return f"{on}{orta} ({on}{alt}–{ust}){son}"
    if birim == "t CH4/saat":
        if x < 1:
            return f"{tr_sayi(x * 1000, 0)} kg/saat"
        return rng.choice([f"{tr_sayi(x, 2)} t CH₄/saat", f"{tr_sayi(x, 1)} ton/saat", f"{tr_sayi(x * 1000, 0)} kg/saat"])
    if birim == "MWh/yıl" and x >= 10_000:
        return f"{tr_sayi(x / 1000, 1)} GWh/yıl"
    if birim == "t CH4/yıl" and sayi["low"] is None:
        return f"{tr_sayi(x, 0)} ton/yıl"
    if birim == "MW" and x >= 1:
        return f"{tr_sayi(x, 2)} MW"
    return sade_yaz(sayi)


# --- iş emri yazma görevi -----------------------------------------------------------

ESIT_ANLAM = {"geri_tl": "geri", "plan_nakit": "plan_nakit", "plan_geri": "plan_geri"}  # fiyat esasına bağlı yer tutucular
# İş emrinin iskeleti. Her sırada, eldeki kanıtla doldurulabilen ilk grup kullanılır; rastgele olan yalnızca cümlenin yazılışıdır.
ISKELET_YAKALAMA = [["kf_bos", "bos", "kf"],                                             # darboğaz
                    ["geri_mwh_tl", "geri_tl", "geri_mwh", "geri_co2e"],                 # kazanılacak değer
                    ["butce_plan", "butce_tut", "plan_para", "plan", "plan_guc"]]        # bütçe, plan ve geri ödeme
EK_YAKALAMA = ["pay", "gozlem_tekrar", "gozlem", "model", "uretim", "geri_co2e", "plan_guc", "kisit", "bos"]  # yalnızca ürün dışı listelerde
EK_OLCUM = ["model_fark", "goruntuleme", "kurul", "atik_yil", "neden"]
KOSUL = {  # grup -> kanıtta bulunması gereken olgu
    "gozlem_tekrar": lambda o: o.get("tespit", {"value": 0})["value"] >= 2,
    "uyari_plan": lambda o: "plan_maliyet" in o,
}
CELDIRICI_OLCUM = [("bütçe", ["25 milyon TL", "10 milyon TL", "40 milyon TL"]), ("elektrik birim fiyatı", ["3.142 TL/MWh"])]


# Ürünün çalışırken gönderdiği satırlar ve sırası (api/app/agent/kanit_listesi.py)
URUN_DUZENI = {
    "yakalama": ["tanik_sayac", "tanik_uydu", "tanik_model", "uydu", "yakalanan", "pay", "kf", "bos", "geri_mwh", "geri_tl", "geri_co2e",
                 "butce", "plan_maliyet", "plan_metan", "plan_geri"],
    "olcum": ["tanik_sayac", "tanik_uydu", "tanik_model", "uydu", "yakalanan", "goruntuleme", "model_ipcc", "model_iklim",
              "model_ysepa", "atik_ay", "kalan_gun"],
}


class Metin:
    """Kalıpları tek bir örneğin kanıtlarıyla cümleye çevirir."""

    def __init__(self, rng: Random, kume: Kume, saha: str, no: dict[str, str], degerler: dict[str, str], fiyat: str, eksik: str):
        self.rng, self.kume, self.saha, self.no, self.degerler, self.fiyat, self.eksik = rng, kume, saha, no, degerler, fiyat, eksik
        self.izler: list[str] = []

    def anahtar(self, yer: str) -> str:
        return f"{ESIT_ANLAM[yer]}_{self.fiyat}" if yer in ESIT_ANLAM else yer

    def yerler(self, kalip: str) -> set[str]:
        return {self.anahtar(y) for y in re.findall(r"\{(\w+)\}", kalip) if y != "saha"}

    def uygun(self, ad: str, kalipler: list[str], kullanilan: set[str] = frozenset()) -> list[tuple[str, str]]:
        """Bütün yer tutucuları eldeki kanıtlarla doldurulabilen kalıplar."""
        def ele(adaylar: list[tuple[str, str]]) -> list[tuple[str, str]]:
            return [(i, k) for i, k in adaylar if (y := self.yerler(k)) <= self.no.keys() and not y & kullanilan]
        return ele(self.kume.sec(ad, kalipler)) or ele(self.kume.yedek(ad, kalipler))

    def yaz(self, iz: str, kalip: str) -> str:
        self.izler.append(iz)
        m = secenek(self.rng, kalip)
        if ".by." not in iz and ".bo." not in iz:  # başlıklar olduğu gibi kalır
            m = es_anlam(self.rng, m, getattr(self.kume.yaz, "ES_ANLAM", []))

        def deger(yer: str) -> str:
            return self.degerler[self.anahtar(yer)]
        # Birimin zaten söylediği sözcük düşer.
        m = re.sub(r"\{(\w+)\}~metan", lambda e: f"{{{e[1]}}}" + ("" if "CH₄" in deger(e[1]) else " metan"), m)
        m = m.replace("[fiyat]", {"ptf": "piyasa fiyatıyla", "yekdem": "YEKDEM fiyatıyla"}[self.fiyat]).replace("[eksik]", self.eksik)
        m = m.replace("{saha}", self.saha)
        m = re.sub(r"\{(\w+)\}", lambda e: f"{{{self.no[self.anahtar(e[1])]}}}", m)
        return buyuk_harfle(m)


def buyuk_harfle(m: str) -> str:
    return ({"i": "İ", "ı": "I"}.get(m[0], m[0].upper()) + m[1:]) if m else m


def adlari_say(tanikler: list[str]) -> str:
    adlar = [TANIK_ADI[t] for t in tanikler]
    return adlar[0] if len(adlar) == 1 else f"{', '.join(adlar[:-1])} ve {adlar[-1]}"


def eksik_ifade(rng: Random, kume: Kume, durumlar: dict[str, str]) -> tuple[str, str]:
    yok = [t for t in TANIKLAR if durumlar[t] == "yok"]
    zayif = [t for t in TANIKLAR if durumlar[t] == "düşük güvenli"]
    ad = "ikisi" if yok and zayif else "yok" if yok else "zayif"
    iz, kalip = rng.choice(kume.sec(f"eksik_{ad}", kume.yaz.EKSIK_CUMLE[ad]))
    return iz, kalip.replace("[yok]", adlari_say(yok) if yok else "").replace("[zayif]", adlari_say(zayif) if zayif else "")


def urun_duzeni(tur: str, olgu: dict, fiyat: str) -> dict:
    """Olguların ürünün gönderdiği alt kümesi, aynı sırayla."""
    sira = [f"{ESIT_ANLAM[k]}_{fiyat}" if k in ESIT_ANLAM else k for k in URUN_DUZENI[tur]]
    return dict([(k, olgu[k]) for k in sira if k in olgu][:12])


def kanit_listesi(rng: Random, secilen: dict[str, dict | str], celdirici: list, sade: bool) -> tuple[list, dict, dict, dict]:
    """Kanıtları numaralar. 'sade': ürünün sırası ve yazımı; değilse karışık sıra, farklı etiket ve birimler.
    (satırlar, anahtar->K, anahtar->metin, K->ham değer)"""
    satirlar, no, metin, ham = [], {}, {}, {}
    girdiler: list[tuple[str | None, str, object]] = []
    for anahtar, sayi in secilen.items():
        etiketler = KANITLAR[anahtar]["etiket"]
        etiket = etiketler[0] if sade or rng.random() < 0.7 else rng.choice(etiketler)
        girdiler.append((anahtar, etiket, (deger_yaz(rng, sayi, sade), sayi)))
    girdiler += [(None, etiket, (rng.choice(degerler), None)) for etiket, degerler in celdirici]
    if not sade and rng.random() < 0.8:
        rng.shuffle(girdiler)
    numaralar = list(range(1, len(girdiler) + 1))
    if not sade and rng.random() < 0.12:  # arada atlanmış numaralar
        numaralar = sorted(rng.sample(range(1, len(girdiler) + 6), len(girdiler)))
    for n, (anahtar, etiket, (yazi, sayi)) in zip(numaralar, girdiler):
        satirlar.append((f"K{n}", etiket, yazi))
        ham[f"K{n}"] = sayi if sayi is not None else yazi
        if anahtar:
            no[anahtar], metin[anahtar] = f"K{n}", yazi
    return satirlar, no, metin, ham


class Yazar:
    """Bir örneğin cümlelerini iskelet sırasıyla seçer; aynı kanıt iki gerekçede kullanılmaz."""

    def __init__(self, m: Metin, rng: Random, kume: Kume, onek: str, banka: dict, kanit: dict):
        self.m, self.rng, self.kume, self.onek, self.banka, self.kanit = m, rng, kume, onek, banka, kanit
        self.gerekce: list[str] = []
        self.gruplar: list[str] = []
        self.kullanilan: set[str] = set()

    def ozet(self, ad: str, banka: dict, gruplar: list[str]) -> str:
        """İlk doldurulabilen gruptan bir özet cümlesi."""
        for grup in gruplar:
            if adaylar := self.m.uygun(f"{ad}_{grup}", banka[grup]):
                return self.m.yaz(*self.rng.choice(adaylar)) + "."
        raise ValueError(f"{ad}: hiçbir grup doldurulamadı")

    def ekle(self, *gruplar: str) -> bool:
        for grup in gruplar:
            if grup in self.gruplar or not KOSUL.get(grup, lambda _: True)(self.kanit):
                continue
            if adaylar := self.m.uygun(f"{self.onek}_{grup}", self.banka.get(grup, []), self.kullanilan):
                en_cok = max(len(self.m.yerler(k)) for _, k in adaylar)  # önce eldeki kanıtı en çok kullanan kalıplar
                iz, kalip = self.rng.choice([a for a in adaylar if len(self.m.yerler(a[1])) == en_cok])
                self.kullanilan |= self.m.yerler(kalip)
                self.gruplar.append(grup)
                self.gerekce.append(self.m.yaz(iz, kalip) + ".")
                return True
        return False

    def ekler(self, gruplar: list[str], en_cok: int) -> None:
        for grup in self.rng.sample(gruplar, len(gruplar)):
            if len(self.gerekce) < en_cok:
                self.ekle(grup)


_HAVUZ: list[dict] = []


def santral_havuzu(rng: Random, adet: int = 260) -> list[dict]:
    """Motorun temsilî girdilerle ürettiği olgu kümeleri. Optimizasyon pahalı olduğu için bir kez kurulur."""
    while len(_HAVUZ) < adet:
        with temsili_kart(rng) as kart:
            _HAVUZ.append(santral_olgulari(kart, 1_000_000 * rng.choice([3, 5, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 80])))
    return _HAVUZ


def yakalama_ornegi(rng: Random, kume: Kume) -> tuple[str, str, list[str], dict]:
    saha = kume.saha(rng)
    eksik = rng.choices([None, "model", "uydu", "sayac"], [0.55, 0.18, 0.12, 0.15])[0]
    olgu = dict(rng.choice(santral_havuzu(rng)))
    olgu |= {k: v for k, v in uydu_olgulari(rng, olgu["uydu"]).items() if k in ("gozlem", "tespit")}
    fiyat = rng.choice(["ptf", "yekdem"])
    if eksik == "sayac":
        olgu = {k: v for k, v in olgu.items() if k in ("uydu", "gozlem", "tespit", "model", "kat")}
    elif eksik == "uydu":
        olgu = {k: v for k, v in olgu.items() if k not in ("uydu", "gozlem", "tespit", "uretilen", "pay", "kat")}
    elif eksik == "model":
        olgu = {k: v for k, v in olgu.items() if k not in ("model", "kat")}

    cekirdek = [k for k in ("uydu", "yakalanan") if k in olgu]
    digerleri = [k for k in olgu if k not in cekirdek and not (k.endswith(("_ptf", "_yekdem")) and not k.endswith(f"_{fiyat}")
                                                               and rng.random() < 0.8)]
    en_cok = min(12 - bool(eksik), len(olgu))
    adet = rng.randint(min(4, en_cok), en_cok)
    secilen = cekirdek + rng.sample(digerleri, min(len(digerleri), max(0, adet - len(cekirdek))))
    celdirici = rng.sample(kume.celdirici, min(rng.choices([0, 1, 2, 3], [0.35, 0.3, 0.2, 0.15])[0], 12 - len(secilen) - bool(eksik)))
    kanit = {k: olgu[k] for k in secilen}
    if eksik:
        kanit[f"tanik_{eksik}"] = rng.choice(["yok", "yok", "düşük güvenli"]) if eksik == "model" else "yok"
    if urun := rng.random() < URUN_PAYI and eksik != "sayac":  # sayaçsız düzende satır sayısı dördün altında kalır
        kanit, celdirici = urun_duzeni("yakalama", olgu | kanit, fiyat), []
    satirlar, no, metin, ham = kanit_listesi(rng, kanit, celdirici, urun)
    m = Metin(rng, kume, saha, {k: v for k, v in no.items() if not k.startswith("tanik_")}, metin, fiyat, "")
    yanit = yakalama_yaniti(m, rng, kume, kanit, f"{eksik}_{'yok' if kanit[f'tanik_{eksik}'] == 'yok' else 'zayif'}" if eksik else "", urun)
    return yaz_mesaji("yakalama", saha, satirlar), yanit, m.izler, ham


def yakalama_yaniti(m: Metin, rng: Random, kume: Kume, kanit: dict, eksik: str, urun: bool) -> str:
    """Özet: bugünkü durum ve plan. Gerekçe: eksik tanık, darboğaz, kazanılacak değer, bütçe ve geri ödeme, uyarı."""
    b = kume.yaz
    y = Yazar(m, rng, kume, "gy", b.GEREKCE_YAKALAMA, kanit)
    baslik = m.yaz(*rng.choice(kume.sec("by", b.BASLIK["yakalama"])))
    ozet = y.ozet("oy", b.OZET_YAKALAMA, ["iki_akis", "uydu", "sayac"])
    ozet += " " + y.ozet("oy2", b.OZET_YAKALAMA_2, ["plan", "plan_tek", "genel"])
    if eksik:
        y.ekle(eksik)
    for gruplar in ISKELET_YAKALAMA:
        y.ekle(*gruplar)
    if not urun:
        y.ekler(EK_YAKALAMA, rng.randint(3, 5))
    if len(y.gerekce) < 5:
        y.ekle("uyari_plan" if "plan_maliyet" in kanit and rng.random() < 0.4 else "uyari", "uyari")
    return yaz_yaniti(baslik, ozet, y.gerekce)


def olcum_durumlari(rng: Random) -> dict[str, str]:
    var = rng.choices([None, "uydu", "sayac", "model"], [0.42, 0.28, 0.15, 0.15])[0]
    return {t: "var" if t == var else rng.choices(["yok", "düşük güvenli"], [0.35, 0.65] if t == "model" else [0.85, 0.15])[0]
            for t in TANIKLAR}


def olcum_ornegi(rng: Random, kume: Kume) -> tuple[str, str, list[str], dict]:
    saha, durumlar = kume.saha(rng), olcum_durumlari(rng)
    olgu: dict[str, dict | str] = olcum_olgulari(rng)
    if durumlar["model"] == "yok":
        olgu = {k: v for k, v in olgu.items() if not k.startswith("model_")}
    if durumlar["uydu"] == "var":
        kacak = rng.uniform(0.05, 4)
        olgu |= {k: v for k, v in uydu_olgulari(rng, _sayi(kacak, "t CH4/saat", kacak * 0.75, kacak * 1.3)).items()
                 if k in ("uydu", "gozlem", "tespit")}
        del olgu["goruntuleme"]
    if durumlar["sayac"] == "var":
        olgu |= {k: v for k, v in rng.choice(santral_havuzu(rng)).items() if k in ("yakalanan", "brut_son")}
    kanit: dict[str, dict | str] = {f"tanik_{t}": d for t, d in durumlar.items() if d != "var" or rng.random() < 0.7}
    tek = [k for k in ("uydu", "yakalanan") if k in olgu]
    diger = [k for k in olgu if k not in tek]
    adet = rng.randint(max(1, 4 - len(kanit)), max(1, min(len(olgu), 10 - len(kanit))))
    kanit |= {k: olgu[k] for k in tek + rng.sample(diger, min(len(diger), max(0, adet - len(tek))))}
    havuz = CELDIRICI_OLCUM + [c for c in kume.celdirici if c[0] != "elektrik birim fiyatı"]
    celdirici = rng.sample(havuz[:2], 1) if rng.random() < 0.35 else []
    celdirici += rng.sample(havuz[2:], rng.choices([0, 1, 2], [0.5, 0.35, 0.15])[0])
    if urun := rng.random() < URUN_PAYI:
        kanit, celdirici = urun_duzeni("olcum", olgu | {f"tanik_{t}": x for t, x in durumlar.items()}, "ptf"), []
    satirlar, no, metin, ham = kanit_listesi(rng, kanit, celdirici[:max(0, 12 - len(kanit))], urun)
    iz_eksik, eksik = eksik_ifade(rng, kume, durumlar)
    m = Metin(rng, kume, saha, {k: v for k, v in no.items() if not k.startswith("tanik_")}, metin, "ptf", eksik)
    m.izler.append(iz_eksik)
    return yaz_mesaji("olcum", saha, satirlar), olcum_yaniti(m, rng, kume, kanit, durumlar, urun), m.izler, ham


def olcum_yaniti(m: Metin, rng: Random, kume: Kume, kanit: dict, durumlar: dict[str, str], urun: bool) -> str:
    """Özet: eksik tanıklar ve ilk adım. Gerekçe: her eksik tanık, tek güvenilir tanığın değeri, bir model tahmini, resmî belge, sıradaki iş."""
    b = kume.yaz
    y = Yazar(m, rng, kume, "go", b.GEREKCE_OLCUM, kanit)
    baslik = m.yaz(*rng.choice(kume.sec("bo", b.BASLIK["olcum"])))
    ozet = m.yaz(*rng.choice(kume.sec("oo", b.OZET_OLCUM))) + "."
    ozet += " " + y.ozet("oo2", b.OZET_OLCUM_2, ["adim"] if urun or rng.random() < 0.6 else ["rakamli", "adim"])
    for t in TANIKLAR:
        if durumlar[t] == "yok":
            y.ekle(f"{t}_yok")
        elif durumlar[t] == "düşük güvenli":
            y.ekle(*(["model_zayif_rakam"] if t == "model" else []), f"{t}_zayif")
    for t in ("uydu", "sayac"):
        if durumlar[t] == "var":
            y.ekle(f"{t}_tek")
    if durumlar["model"] == "var":
        y.ekle("modeller")
    y.ekle("atik_ay")
    if not urun and len(y.gerekce) < 4:
        y.ekler(EK_OLCUM, 4)
    if len(y.gerekce) < 5:
        y.ekle("adim")
    return yaz_yaniti(baslik, ozet, y.gerekce)


def yaz_ornegi(rng: Random, kume: Kume) -> tuple[str, str, list[str]]:
    """Kurala uymayan ya da doğrulayıcıdan geçmeyen metin hedef olamaz; üretim hatasıysa durur."""
    ornek_kur = yakalama_ornegi if rng.random() < 0.55 else olcum_ornegi
    while True:
        istem, yanit, izler, ham = ornek_kur(rng, kume)
        # Rastgele seçilen kanıt, üç farklı değer ya da plan içermeyen bir iş emrine yetmeyebilir; o liste atılır.
        if 4 <= len(ham) <= 12 and yaz_puanla(istem, yanit)[0]["icerik"]:
            break
    for dugumler in (ham, None):  # önce motorun yuvarlanmamış değerleriyle, sonra istemdeki yazımla
        sonuc, sorunlar = yaz_puanla(istem, yanit, dugumler)
        if not all(sonuc.values()):
            raise ValueError(f"Hedef kurala uymuyor: {sorunlar}\n{izler}\n{istem}\n---\n{yanit}")
    return istem, yanit, izler


# --- yönlendirme görevi --------------------------------------------------------------

def yonlendir_durumlari(rng: Random) -> tuple[dict[str, str], str]:
    """Tanık durumları ve bunlardan çıkan iş. Yalnızca 'var' olan tanık sayılır."""
    if rng.random() < 0.5:
        eksik = rng.choices([None, *TANIKLAR], [0.5, 0.15, 0.15, 0.2])[0]
        var = [t for t in TANIKLAR if t != eksik]
    else:
        var = [t for t in [rng.choices([None, *TANIKLAR], [0.4, 0.15, 0.3, 0.15])[0]] if t]
    durumlar = {t: "var" if t in var else rng.choices(["yok", "düşük güvenli"], [0.72, 0.28])[0] for t in TANIKLAR}
    return durumlar, "yakalama" if len(var) >= 2 else "olcum"


def istek_doldur(rng: Random, kalip: str, saha: str, butce: int | None = None, aralik: dict[str, str] | None = None) -> str:
    def deger(e: re.Match) -> str:
        ad, _, hal = e[1].partition(":")
        match ad:
            case "b":
                return tutar.tutar_yaz(rng, butce, hal)
            case "d":
                return tutar.tutar_yaz(rng, tutar.tutar_sec(rng), hal, parasiz=False)
            case "ton":
                return rng.choice(["7", "12", "0,5", "3,4", "25", "9", "1,2", "40"])
            case "doviz":
                return tutar.doviz_yaz(rng)
            case "saha":
                return saha
            case "yil":
                return rng.choice(["2027", "2027", "2028", "2026"])
        return aralik[ad]
    return re.sub(r"\{([\w:]+)\}", deger, secenek(rng, kalip))


AKSANSIZ = str.maketrans("çğıöşüÇĞİÖŞÜâî", "cgiosuCGIOSUai")
KORUNAN = tutar.SAYI_SOZCUKLERI | {"yekdem", "ptf", "sabit", "tarife", "piyasa", "bütçe", "bütçemiz", "epiaş"}
KOMSU = {"a": "s", "e": "r", "i": "u", "ı": "o", "k": "l", "l": "k", "m": "n", "n": "m", "r": "t", "t": "r", "s": "a", "d": "f"}


def yazim_hatasi(rng: Random, metin: str) -> str:
    """Bir ya da iki sözcükte harf düşmesi, yer değişimi ya da komşu tuş. Tutar ve fiyat sözcüklerine dokunmaz."""
    sozcukler = metin.split(" ")
    adaylar = [i for i, s in enumerate(sozcukler) if len(s) >= 5 and s.isalpha() and tutar_disi(s)]
    for i in rng.sample(adaylar, min(len(adaylar), rng.choice([1, 1, 2]))):
        s, j = sozcukler[i], rng.randint(1, len(sozcukler[i]) - 2)
        sozcukler[i] = rng.choice([s[:j] + s[j + 1:], s[:j] + s[j + 1] + s[j] + s[j + 2:], s[:j] + KOMSU.get(s[j], s[j]) + s[j + 1:]])
    return " ".join(sozcukler)


def tutar_disi(sozcuk: str) -> bool:
    s = sozcuk.replace("İ", "i").replace("I", "ı").lower()
    return not any(s.startswith(k) for k in KORUNAN if len(k) > 3) and s not in KORUNAN


def kirlet(rng: Random, metin: str) -> tuple[str, str]:
    """Gerçek kullanıcı yazımı: küçük harf, Türkçe karaktersiz, yazım hatalı, büyük harfli."""
    z = rng.random()
    if z < 0.50:
        return metin, "duz"
    kucult = metin.replace("İ", "i").replace("I", "ı").lower()
    if z < 0.64:
        return kucult.rstrip(".?"), "kucuk"
    if z < 0.78:
        return (kucult if rng.random() < 0.7 else metin).translate(AKSANSIZ).rstrip("."), "aksansiz"
    if z < 0.93:
        m = yazim_hatasi(rng, metin if rng.random() < 0.5 else kucult)
        return (m.translate(AKSANSIZ) if rng.random() < 0.3 else m), "hatali"
    return metin.replace("i", "İ").replace("ı", "I").upper(), "buyuk"


def yonlendir_ornegi(rng: Random, kume: Kume) -> tuple[str, str, list[str]]:
    saha = kume.saha(rng)
    b = kume.istek
    durumlar, is_ = yonlendir_durumlari(rng)
    butce, konu, fiyat, izler = None, "genel", "ptf", []
    parcalar: list[str] = []

    def al(ad: str, liste: list[str]) -> str:
        iz, kalip = rng.choice(kume.sec(ad, liste))
        izler.append(iz)
        return kalip

    def butce_ekle() -> str:
        nonlocal butce
        z = rng.random()
        if z < 0.72:
            butce = tutar.tutar_sec(rng)
            return istek_doldur(rng, al("butce", b.BUTCE), saha, butce)
        if z < 0.84:
            aralik, butce = tutar.aralik_yaz(rng)
            return istek_doldur(rng, al("aralik", b.BUTCE_ARALIK), saha, aralik=aralik)
        return istek_doldur(rng, al("butce_degil", b.BUTCE_DEGIL), saha)

    tur = rng.choices(["cekirdek", "butunlesik", "tuzak", "kapsam_disi"], [0.43, 0.14, 0.10, 0.33] if kume.onek == "T" else [0.52, 0.17, 0.12, 0.19])[0]
    if tur == "kapsam_disi":
        is_ = "kapsam_disi"
        if rng.random() < 0.15:
            butce = tutar.tutar_sec(rng)
            parcalar.append(istek_doldur(rng, al("kapsam_butceli", b.KAPSAM_DISI_BUTCELI), saha, butce))
        else:
            parcalar.append(istek_doldur(rng, al("kapsam", b.KAPSAM_DISI), saha))
    elif tur == "butunlesik":
        butce = tutar.tutar_sec(rng)
        yekdem = rng.random() < 0.2
        fiyat = "yekdem" if yekdem else "ptf"
        kalip = al("butunlesik_yekdem", b.BUTUNLESIK_YEKDEM) if yekdem else al("butunlesik", b.BUTUNLESIK)
        parcalar.append(istek_doldur(rng, kalip, saha, butce))
    else:
        if tur == "tuzak":
            parcalar.append(istek_doldur(rng, al("tuzak", b.TUZAK), saha))
            if rng.random() < 0.35:
                parcalar.insert(rng.randint(0, 1), istek_doldur(rng, al("cekirdek_genel", b.CEKIRDEK["genel"]), saha))
        else:
            konu = rng.choices(list(BELGE_SORGUSU), [0.42, 0.16, 0.09, 0.09, 0.09, 0.07, 0.08])[0]
            parcalar.append(istek_doldur(rng, al(f"cekirdek_{konu}", b.CEKIRDEK[konu]), saha))
        if rng.random() < (0.5 if tur == "cekirdek" else 0.25):
            parcalar.insert(rng.choice([0, len(parcalar)]), butce_ekle())
    if tur in ("cekirdek", "butunlesik", "tuzak") and fiyat == "ptf" and rng.random() < 0.34:
        fiyat = rng.choices(["yekdem", "ptf"], [0.65, 0.35])[0]
        parcalar.append(istek_doldur(rng, al(f"fiyat_{fiyat}", b.FIYAT_YEKDEM if fiyat == "yekdem" else b.FIYAT_PTF), saha))

    metin = birlestir(rng, parcalar)
    if rng.random() < 0.18:
        metin = f"{al('acilis', b.ACILIS)} {metin[0].lower() if metin[0] not in 'Iİ' and not metin[:2].isupper() and rng.random() < 0.3 else metin[0]}{metin[1:]}"
    if rng.random() < 0.10:
        metin = f"{metin}{'' if metin[-1] in '.?!' else '.'} {al('kapanis', b.KAPANIS)}"
    metin, yazim = kirlet(rng, metin)
    izler.append(f"yazim-{yazim}")
    sorgu = BELGE_SORGUSU[konu] if is_ == "olcum" else None
    return yonlendir_mesaji(saha, durumlar, metin), yonlendir_yaniti(is_, butce, fiyat, sorgu), izler


def birlestir(rng: Random, parcalar: list[str]) -> str:
    """Parçaları noktayla ya da virgülle bağlar."""
    metin = buyuk_harfle(parcalar[0]) if rng.random() < 0.8 else parcalar[0]
    for p in parcalar[1:]:
        if metin[-1] in ".?!":
            metin += " " + buyuk_harfle(p)
        else:
            metin += rng.choice([". " + buyuk_harfle(p), ", " + p])
    if metin[-1] not in ".?!" and rng.random() < 0.5:
        metin += "."
    return metin


# --- ürünün gerçek istemleri --------------------------------------------------------------

URUN_ISTEKLERI = [  # arayüzdeki hazır cümleler (web/src/components/Ajan.tsx) ve sahnede denenebilecek benzerleri
    ("seymen", "Seymen için 25 milyon TL bütçeyle en çok metanı hangi müdahale yakalar? İş emri taslağı yaz.", 25_000_000, "ptf"),
    ("seymen", "Seymen'de kaçan metanın yıllık bedelini çıkar ve 60 milyon TL bütçeyle iş emri taslağı yaz.", 60_000_000, "ptf"),
    ("seymen", "2027 için 25 milyon lira ayırdık, en hızlı dönen işler hangileri?", 25_000_000, "ptf"),
    ("seymen", "Seymen santrali YEKDEM'de, 40 milyon TL ile ne yapmalıyız?", 40_000_000, "yekdem"),
    ("seymen", "Seymen için iş emri hazırla", None, "ptf"),
    ("karabuk", "Karabük için 25 milyon TL bütçeyle iş emri taslağı yaz.", 25_000_000, "ptf"),
    ("karabuk", "Karabük'te metan kaçağı var mı? Kanıtı değerlendir ve yapılması gereken işi yaz.", None, "ptf"),
    ("karabuk", "Karabük için iş emri hazırla", None, "ptf"),
    ("seymen", "Yarın Karabük'te hava nasıl olacak?", None, "kapsam_disi"),
]
URUN_BUTCELERI = (25, 30, 40, 50, 60)  # milyon TL; daha azı hiçbir iş paketine yetmez, o durumda modele yazdırılmaz


async def _urun_kosusu(saha: str, istem: str, fiyat: str) -> Kosu:
    kosu = Kosu(istem, saha, "yerel")
    adimlar = [("saha_kaniti", {})]
    if saha == "seymen":
        butce = butce_tl(istem)
        adimlar += [("kayip_fiyatla", {"scenario": "geri_donus_2023", "price_basis": fiyat}),
                    ("mudahale_sec", {"budget_tl": butce, "idle_case": "kullanilabilir"})]
    else:
        adimlar += [("olcum_planla", {}), ("belge_ara", {"sorgu": f"Karabük {BELGE_SORGUSU['genel']}"})]
    for ad, girdi in adimlar:
        _, cikti, tamam = await kosu.arac(ad, girdi)
        if not tamam:
            raise ValueError(f"{saha}: {cikti['hata']}")
    return kosu


def urun_istemi(saha: str, butce_milyon: int | str = 25, fiyat: str = "ptf") -> tuple[str, dict[str, str]]:
    """Ürünün modele göndereceği iş emri istemi, gerçek araçların çıktısından; ve etiket -> K tablosu."""
    tip = "yakalama" if saha == "seymen" else "olcum"
    kosu = asyncio.run(_urun_kosusu(saha, f"Bütçe {butce_milyon} milyon TL", fiyat))
    kanitlar = urun_kaniti(kosu.ciktilar, tip)
    return yerel.yaz_mesaji(tip, next(iter(kosu.ciktilar.values()))["saha"], kanitlar), {k.etiket: (f"K{k.no}", k.deger) for k in kanitlar}


def urun_testi() -> list[dict]:
    """Ürünün iki gerçek sahası için istemler. Yanıtlar test kalıplarıyla kurulur; puanlamada kullanılmaz."""
    rng, kume, ornekler = Random(f"{TOHUM}-urun"), Kume("test_uretilen"), []
    for i, (saha, istek, butce, fiyat) in enumerate(URUN_ISTEKLERI, 1):
        disi = fiyat == "kapsam_disi"
        is_ = "kapsam_disi" if disi else "yakalama" if saha == "seymen" else "olcum"
        kanit = next(iter(asyncio.run(_urun_kosusu(saha, "Bütçe 25 milyon TL", "ptf")).ciktilar.values()))
        yanit = yonlendir_yaniti(is_, butce, "ptf" if disi else fiyat, BELGE_SORGUSU["genel"] if is_ == "olcum" else None)
        ornekler.append({"messages": sohbet(yerel.yonlendir_mesaji(kanit, istek), yanit), "gorev": "yonlendir", "kimlik": f"urun-yonlendir-{i:02d}"})
    anahtar = {KANITLAR[k]["etiket"][0]: k for k in KANITLAR}
    for i, (saha, butce, fiyat) in enumerate([*(("seymen", b, f) for b in URUN_BUTCELERI for f in ("ptf", "yekdem")), ("karabuk", 25, "ptf")], 1):
        istem, tablo = urun_istemi(saha, butce, fiyat)
        no = {anahtar[e]: k for e, (k, _) in tablo.items()}
        metin = {anahtar[e]: x for e, (_, x) in tablo.items()}
        durumlar = {t: metin.get(f"tanik_{t}", "var") for t in TANIKLAR}
        m = Metin(rng, kume, sahalar.URUN_SAHALARI[saha], {k: v for k, v in no.items() if not k.startswith("tanik_")}, metin, fiyat,
                  eksik_ifade(rng, kume, durumlar)[1] if saha == "karabuk" else "")
        yanit = yakalama_yaniti(m, rng, kume, metin, "", True) if saha == "seymen" else olcum_yaniti(m, rng, kume, metin, durumlar, True)
        sonuc, sorunlar = yaz_puanla(istem, yanit)
        if not sonuc["hepsi"]:
            raise ValueError(f"Ürün istemi için örnek yanıt kurala uymuyor: {sorunlar}\n{istem}\n{yanit}")
        ornekler.append({"messages": sohbet(istem, yanit), "gorev": "yaz", "kimlik": f"urun-yaz-{i:02d}"})
    return ornekler


# --- soruyu cevaplama görevi --------------------------------------------------------------

EK_ADETLER = {"egitim": {"cevap": 3000, "yaz": 900, "yonlendir": 600}, "dogrulama": {"cevap": 120, "yaz": 45, "yonlendir": 35}}
# Salonda en çok sorulan ve cevabı kanıta bağlı olan niyetler daha sık örneklenir.
NIYET_AGIRLIK = {"konu_disi": 2.5, "mudahale": 2, "zarar": 1.5, "kim": 1.5, "durum": 1.5, "boyut": 1.5, "kacak_var": 1.5, "baska_tesis": 1.8, "baska_il": 1.5, "ev_gazi": 1.5, "acil_ilk_is": 1.5, "ates_yasak": 1.3,
                 "durdur": 1.5, "techizat": 1.3, "para": 1.3, "ilk_is": 1.5, "veride_yok": 1.5, "uydu_ne": 1.2, "motor_bos": 1.2}


def cevap_kaniti(rng: Random) -> tuple[dict[str, str], dict, str]:
    """Tanık durumları, ürünün iş emri yazarken gönderdiği kanıtlar ve fiyat esası."""
    if rng.random() < 0.6:
        eksik = rng.choices([None, "model", "uydu", "sayac"], [0.72, 0.12, 0.10, 0.06])[0]
        durumlar = {t: "var" if t != eksik else rng.choice(["yok", "yok", "düşük güvenli"]) for t in TANIKLAR}
        olgu, fiyat = dict(rng.choice(santral_havuzu(rng))), rng.choices(["ptf", "yekdem"], [0.7, 0.3])[0]
        if eksik == "sayac":
            olgu = {"uydu": olgu["uydu"]}
        elif eksik == "uydu":
            olgu = {k: v for k, v in olgu.items() if k not in ("uydu", "uretilen", "pay")}
        tur = "yakalama"
        if eksik:
            olgu[f"tanik_{eksik}"] = durumlar[eksik]
    else:
        tur, fiyat, durumlar, olgu = "olcum", "ptf", olcum_durumlari(rng), olcum_olgulari(rng)
        if durumlar["model"] == "yok":
            olgu = {k: v for k, v in olgu.items() if not k.startswith("model_")}
        if durumlar["uydu"] == "var":
            kacak = rng.uniform(0.05, 4)
            olgu |= {"uydu": _sayi(kacak, "t CH4/saat", kacak * 0.75, kacak * 1.3)}
            del olgu["goruntuleme"]
        if durumlar["sayac"] == "var":
            olgu["yakalanan"] = rng.choice(santral_havuzu(rng))["yakalanan"]
        for k in ("atik_ay", "kalan_gun", "goruntuleme"):
            if rng.random() < 0.15:
                olgu.pop(k, None)
        olgu |= {f"tanik_{t}": d for t, d in durumlar.items()}
    return durumlar, urun_duzeni(tur, olgu, fiyat), fiyat


def cevap_kosulu(ad: str, durumlar: dict[str, str], kanit: dict, fiyat: str) -> bool:
    """Cevap kalıplarının koşulları (kaliplar/cevap_egitim.py)."""
    yakalama = sum(d == "var" for d in durumlar.values()) >= 2
    return {
        "hep": lambda: True, "yakalama": lambda: yakalama, "olcum": lambda: not yakalama,
        "plan": lambda: "plan_maliyet" in kanit, "plan_geri": lambda: f"plan_geri_{fiyat}" in kanit,
        "butce_yetmez": lambda: yakalama and "butce" in kanit and "plan_maliyet" not in kanit,
        "co2e": lambda: "geri_co2e" in kanit, "plansiz_co2e": lambda: yakalama and "butce" in kanit and "plan_maliyet" not in kanit and "geri_co2e" in kanit, "geri": lambda: {"geri_mwh", f"geri_{fiyat}"} <= kanit.keys(),
        "iki_akis": lambda: {"uydu", "yakalanan"} <= kanit.keys(), "uydu_var": lambda: "uydu" in kanit, "sayac_var": lambda: "yakalanan" in kanit,
        "pay_var": lambda: {"yakalanan", "pay"} <= kanit.keys(), "bos_var": lambda: {"bos", "kf"} <= kanit.keys(),
        "uydu_zayif": lambda: durumlar["uydu"] == "düşük güvenli", "sayac_zayif": lambda: durumlar["sayac"] == "düşük güvenli",
        "model_zayif": lambda: durumlar["model"] == "düşük güvenli", "model_yok": lambda: durumlar["model"] == "yok",
        "modeller": lambda: {"model_iklim", "model_ysepa", "model_ipcc"} <= kanit.keys(),
        "kalan": lambda: "kalan_gun" in kanit, "atik_var": lambda: "atik_ay" in kanit,
    }[ad]()


def cevap_sec(rng: Random, kume: Kume, niyet: str, saha: str, durumlar: dict[str, str], no: dict[str, str], metin: dict[str, str],
              fiyat: str) -> tuple[str, str]:
    """(kalıp kimliği, cevap). İlk uyan koşulun, eldeki kanıtla doldurulabilen kalıplarından biri."""
    def anahtar(yer: str) -> str:
        return f"{ESIT_ANLAM[yer]}_{fiyat}" if yer in ESIT_ANLAM else yer
    for kosul, kalipler in cevap_egitim.NIYET[niyet]["cevap"]:
        if not cevap_kosulu(kosul, durumlar, no, fiyat):
            continue
        ad = f"cevap.{niyet}.{kosul}"
        # Test soruları yenidir, cevapları eğitim bankasından gelir; puanlamada kullanılmazlar.
        ayrilan = [(f"E.{ad}.{i}", k) for i, k in enumerate(kalipler)]
        adaylar = ayrilan if kume.onek == "T" else kume.sec(ad, kalipler)
        uygun = [(i, k) for i, k in adaylar if {anahtar(y) for y in re.findall(r"\{(\w+)\}", k) if y != "saha"} <= no.keys()]
        if uygun:
            iz, kalip = rng.choice(uygun)
            m = secenek(rng, kalip).replace("[fiyat]", {"ptf": "piyasa fiyatıyla", "yekdem": "YEKDEM fiyatıyla"}[fiyat]).replace("{saha}", saha)
            m = re.sub(r"\{(\w+)\} metan\b", lambda e: f"{{{e[1]}}}" + ("" if "CH₄" in metin[anahtar(e[1])] else " metan"), m)
            m = re.sub(r"\{(\w+)\}", lambda e: f"{{{no[anahtar(e[1])]}}}", m)
            return iz, buyuk_harfle(m)
    raise ValueError(f"{niyet}: bu kanıtla doldurulabilen cevap yok")


def soru_yaz(rng: Random, kume: Kume, niyet: str, saha: str, kalip: tuple[str, str] | None = None) -> tuple[str, list[str]]:
    test = kume.onek == "T"
    banka = cevap_test if test else cevap_egitim
    iz, kalip = kalip or rng.choice(kume.sec(f"soru.{niyet}", cevap_test.SORU[niyet] if test else cevap_egitim.NIYET[niyet]["soru"]))
    soru = secenek(rng, kalip).replace("{saha}", saha).replace("{il}", rng.choice(banka.ILLER)).replace("{tesis}", rng.choice(banka.TESISLER))
    soru = soru.replace("{ev}", rng.choice(banka.EV_YERLERI)).replace("{hat}", rng.choice(banka.HAT_YERLERI))
    if rng.random() < 0.15:
        soru = f"{rng.choice(banka.ONEK)} {soru}"
    if rng.random() < 0.10:
        soru = f"{soru} {rng.choice(banka.SONEK)}"
    if rng.random() < 0.35:
        soru = buyuk_harfle(soru)
    if rng.random() < 0.25 and niyet not in ("selam", "belirsiz"):
        soru += "?"
    soru, yazim = kirlet(rng, soru)
    return soru, [iz, f"yazim-{yazim}"]


def cevap_ornegi(rng: Random, kume: Kume, niyet: str, kalip: tuple[str, str] | None = None) -> dict:
    saha = kume.saha(rng)
    durumlar, kanit, fiyat = cevap_kaniti(rng)
    satirlar, no, metin, ham = kanit_listesi(rng, kanit, [], sade=rng.random() < 0.8)
    soru, izler = soru_yaz(rng, kume, niyet, saha, kalip)
    iz, cevap = cevap_sec(rng, kume, niyet, saha, durumlar, no, metin, fiyat)
    istem, yanit, zorunlu = cevap_mesaji(saha, durumlar, satirlar, soru), f"CEVAP: {cevap}", cevap_egitim.NIYET[niyet]["zorunlu"]
    for dugumler in (ham, None):
        sonuc, sorunlar = cevap_puanla(istem, yanit, zorunlu, dugumler)
        if not sonuc["hepsi"]:
            raise ValueError(f"Hedef kurala uymuyor: {sorunlar}\n{iz}\n{istem}\n---\n{yanit}")
    return {"messages": sohbet(istem, yanit), "gorev": "cevap", "izler": [*izler, iz], "zorunlu": zorunlu}


def ek_uret(bolum: str, kaynak: list[dict]) -> list[dict]:
    """Yeni görevin örnekleri ve unutulmasın diye eski iki görevden tekrar."""
    adet, rng, kume = EK_ADETLER[bolum], Random(f"{TOHUM}-ek-{bolum}"), Kume(bolum)
    _HAVUZ.clear()
    niyetler = list(cevap_egitim.NIYET)
    agirlik = [NIYET_AGIRLIK.get(n, 1) for n in niyetler]
    gorulen, ornekler = set(), []
    sira = [*niyetler] + rng.choices(niyetler, agirlik, k=max(0, adet["cevap"] - len(niyetler)))  # her niyet en az bir kez
    for i, niyet in enumerate(sira, 1):
        while True:
            o = cevap_ornegi(rng, kume, niyet)
            anahtar = " ".join(o["messages"][1]["content"].lower().split())
            if anahtar not in gorulen:
                break
        gorulen.add(anahtar)
        ornekler.append({"messages": o["messages"], "gorev": "cevap", "kimlik": f"{bolum}-cevap-{i:04d}:{'+'.join(o['izler'])}", "zorunlu": o["zorunlu"]})
    for gorev in ("yaz", "yonlendir"):
        ornekler += rng.sample([o for o in kaynak if o["gorev"] == gorev], adet[gorev])
    rng.shuffle(ornekler)
    return ornekler


def cevap_testi() -> list[dict]:
    """Her test sorusu bir kez, eğitimde geçmeyen sahalarla."""
    rng, kume, ornekler = Random(f"{TOHUM}-ek-test"), Kume("test_uretilen"), []
    _HAVUZ.clear()
    for niyet, sorular in cevap_test.SORU.items():
        for i, soru in enumerate(sorular):
            o = cevap_ornegi(rng, kume, niyet, (f"T.soru.{niyet}.{i}", soru))
            ornekler.append({"messages": o["messages"], "gorev": "cevap", "kimlik": f"test_cevap-{len(ornekler) + 1:03d}:{'+'.join(o['izler'])}", "zorunlu": o["zorunlu"]})
    return ornekler


# Gerçek insan cümlelerinin niyeti. Burada olmayan sınav istekleri iş emri isteğidir; cevapta sahaya ait bir söz aranır.
SALON_NIYETI = {
    "Metan gazı ne ölçüde zararlı": "zarar", "Metan gazına nasıl müdahale edilir": "mudahale", "Metan gazı kaçağı için kimi aramalıyım": "kim",
    "Metan gazını nasıl durdurum": "durdur", "Ne yapmam gerekeni sorarım": "belirsiz", "Ne kadar bilgili olsamda ne yapmalıyım ilk müdahalem ne olur?": "acil_ilk_is",
    "Durum raporu alırım kaçak nerde ne boyutta şuanki durum ne müdahale edilebilir mi veya ne tarz teçhizatlar lazım": "durum",
}
EK_URUN_SORULARI = [  # sahnede ve sitede sorulanlar
    ("seymen", "Karabük Kardemirde metan gazı kaçağı mevcut çözüm önerin nedir", "baska_tesis"), ("karabuk", "Kardemir metan kaçırıyor mu", "baska_tesis"),
    ("seymen", "Motorlar neden boş duruyor?", "motor_bos"), ("seymen", "Kuyu mu açalım kollektör mü döşeyelim?", "kuyu_kollektor"),
    ("seymen", "Seymen'de kaçan gaz kaç lira ediyor", "para"), ("karabuk", "Karabük'te kaçak var mı", "kacak_var"), ("karabuk", "neden TL yazmıyorsun", "neden_tl_yok"),
    ("karabuk", "Metan gazı ne ölçüde zararlı", "zarar"), ("karabuk", "Metan gazını nasıl durdurum", "durdur"), ("seymen", "metan neden kokmaz", "koku"),
    ("seymen", "Uydu ile sayaç neden farklı", "fark"), ("karabuk", "kurul için kaç gün var", "kurul"), ("seymen", "sadece metan mı ölçüyorsunuz", "baska_gaz"), ("seymen", "Orada sigara içilebilir mi", "ates_yasak"), ("karabuk", "evimizde gaz kokusu var ne yapayım", "ev_gazi"),
    ("karabuk", "YİDEP nedir", "yidep"), ("karabuk", "İl iklim kurulunu kim kuruyor", "kurul_nedir"), ("seymen", "PTF ne demek", "fiyat_tanim"), ("seymen", "hangi modelsin sen", "kimsin"),
    ("karabuk", "Çocuğum çöplüğe yakın okulda, zararı olur mu", "saglik_cevre"),
]
GENEL_ZORUNLU = r"metan|iş emri|tasla|plan|ölç|uydu|sayaç"


def cevap_urun_testi() -> list[dict]:
    """Seymen ve Karabük'ün gerçek kanıtıyla, salondaki ve sınavdaki cümleler. Beklenen metin yoktur; kural ve niyetle puanlanır."""
    sorular = []
    for dosya in ("salon_istekleri", "sinav_istekleri"):
        with (DIL / f"veri/{dosya}.csv").open(encoding="utf-8-sig", newline="") as f:
            for s in csv.DictReader(f, delimiter=";"):
                niyet = "konu_disi" if s["is"] == "kapsam_disi" else SALON_NIYETI.get(s["istek"].strip())
                sorular.append(("karabuk" if s["saha"].startswith("Karabük") else "seymen", s["istek"].strip(), niyet))
    ornekler = []
    for i, (saha, soru, niyet) in enumerate([*sorular, *EK_URUN_SORULARI], 1):
        butce = butce_tl(soru) or 25e6
        istem, tablo = urun_istemi(saha, f"{butce / 1e6:g}".replace(".", ","))
        durumlar = {t: "var" if saha == "seymen" else "düşük güvenli" if t == "model" else "yok" for t in TANIKLAR}
        satirlar = [(k, etiket, deger) for etiket, (k, deger) in tablo.items()]
        zorunlu = cevap_egitim.NIYET[niyet]["zorunlu"] if niyet else GENEL_ZORUNLU
        ornekler.append({"messages": sohbet(cevap_mesaji(istem.split("SAHA: ")[1].split("\n")[0], durumlar, satirlar, soru), "CEVAP: (beklenen metin yok)"),
                         "gorev": "cevap", "kimlik": f"cevap-urun-{i:02d}:{niyet or 'is_emri_istegi'}.0", "zorunlu": zorunlu})
    return ornekler


# --- dosyalar --------------------------------------------------------------------------

def uret(bolum: str, adet: int, gorulen: set[str]) -> list[dict]:
    """Aynı istem iki kez üretilmez; 'gorulen' bölümler arasında paylaşılır."""
    rng, kume = Random(f"{TOHUM}-{bolum}"), Kume(bolum)
    _HAVUZ.clear()
    ornekler = []
    yonlendir_adedi = round(adet * YONLENDIR_PAYI)
    for gorev, n, ornek_kur in (("yonlendir", yonlendir_adedi, yonlendir_ornegi), ("yaz", adet - yonlendir_adedi, yaz_ornegi)):
        i = 0
        while i < n:
            istem, yanit, izler = ornek_kur(rng, kume)
            anahtar = " ".join(istem.lower().split())
            if anahtar in gorulen:
                continue
            gorulen.add(anahtar)
            i += 1
            # Kimlik, örneğin hangi kalıplardan kurulduğunu taşır; test_veri.py bölümlerin ayrık olduğunu buradan da sınar.
            ornekler.append({"messages": sohbet(istem, yanit), "gorev": gorev, "kimlik": f"{bolum}-{gorev}-{i:04d}:{'+'.join(izler)}"})
    rng.shuffle(ornekler)
    return ornekler


def yaz_jsonl(yol: Path, ornekler: list[dict]) -> None:
    with yol.open("w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(o, ensure_ascii=False) + "\n" for o in ornekler)


def insan_oku(csv_yolu: Path) -> list[dict]:
    """Sütunlar: saha;sayac;uydu;model;istek;is;butce_tl;fiyat;belge_sorgusu (ayırıcı ; ve UTF-8)"""
    satirlar = []
    with csv_yolu.open(encoding="utf-8-sig", newline="") as f:
        for i, s in enumerate(csv.DictReader(f, delimiter=";"), 1):
            s = {k: (v or "").strip() for k, v in s.items()}
            if s["is"] not in ("yakalama", "olcum", "kapsam_disi") or s["fiyat"] not in ("ptf", "yekdem"):
                sys.exit(f"{csv_yolu.name}, {i}. satır: is ya da fiyat sözleşmedeki değerlerden biri değil")
            if (s["is"] == "olcum") != bool(s["belge_sorgusu"]):
                sys.exit(f"{csv_yolu.name}, {i}. satır: belge_sorgusu yalnızca ölçüm işlerinde ve her ölçüm işinde dolu olmalı")
            satirlar.append(s | {"butce": int(re.sub(r"\D", "", s["butce_tl"])) if s["butce_tl"] else None})
    return satirlar


def insan_kumesi(csv_yolu: Path, cikti: Path, ikinci: Path | None = None) -> int:
    """İkinci tablo, aynı istekleri birinciden bağımsız etiketleyen kişinindir; anlaşmazlık varsa dosya yazılmaz."""
    satirlar = insan_oku(csv_yolu)
    if ikinci:
        diger = {s["istek"]: s for s in insan_oku(ikinci)}
        farkli = [s["istek"] for s in satirlar if s["istek"] not in diger or any(s[a] != diger[s["istek"]][a] for a in ("is", "butce", "fiyat"))]
        print(f"İki etiketleyici {len(satirlar) - len(farkli)}/{len(satirlar)} istekte aynı etiketi verdi.")
        if farkli:
            sys.exit("Şu istekleri konuşup iki tabloda da düzeltin, yukarıdaki ilk uyum oranını not edin:\n  " + "\n  ".join(farkli))
    yaz_jsonl(cikti, [{"messages": sohbet(yonlendir_mesaji(s["saha"], {t: s[t] for t in TANIKLAR}, s["istek"]),
                                          yonlendir_yaniti(s["is"], s["butce"], s["fiyat"], s["belge_sorgusu"] or None)),
                       "gorev": "yonlendir", "kimlik": f"insan-{i:03d}"} for i, s in enumerate(satirlar, 1)])
    return len(satirlar)


def ozet_yaz(bolum: str, ornekler: list[dict]) -> None:
    yon = [json.loads(o["messages"][2]["content"]) for o in ornekler if o["gorev"] == "yonlendir"]
    turler = Counter("yakalama" if "TÜR: yakalama" in o["messages"][1]["content"] else "olcum" for o in ornekler if o["gorev"] == "yaz")
    en_uzun = max(sum(len(m["content"]) for m in o["messages"]) for o in ornekler)
    print(f"{bolum}: {len(ornekler)} örnek | yönlendir {len(yon)} {dict(Counter(y['is'] for y in yon))}, bütçeli "
          f"{sum(y['butce_tl'] is not None for y in yon)}, yekdem {sum(y['fiyat'] == 'yekdem' for y in yon)} | yaz {dict(turler)} "
          f"| en uzun {en_uzun} karakter")


def belirtec_olc(klasor: str, ornekler: list[dict]) -> None:
    from transformers import AutoTokenizer
    t = AutoTokenizer.from_pretrained(klasor)
    uzunluk = [len(t(t.apply_chat_template(o["messages"], tokenize=False, enable_thinking=False), add_special_tokens=False)["input_ids"]) for o in ornekler]
    print(f"belirteç: en uzun {max(uzunluk)}, ortalama {sum(uzunluk) / len(uzunluk):.0f}, 1.024'ü aşan {sum(u > 1024 for u in uzunluk)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Dil modeli verisini üretir.")
    p.add_argument("--cikti", type=Path, default=DIL / "veri")
    p.add_argument("--insan", type=Path, nargs="+", metavar="CSV", help="Elle yazılmış istekler; ikinci dosya ikinci etiketleyicinin")
    p.add_argument("--ek", action="store_true", help="Görev 3 (soruyu cevapla) dosyalarını üretir; öteki dosyalara dokunmaz")
    p.add_argument("--belirtec", help="Yereldeki belirteçleyici klasörü; verilirse örnek uzunlukları ölçülür")
    a = p.parse_args()
    a.cikti.mkdir(parents=True, exist_ok=True)
    if a.ek:
        for bolum in ("egitim", "dogrulama"):
            kaynak = [json.loads(s) for s in (DIL / f"veri/{bolum}.jsonl").read_text(encoding="utf-8").splitlines()]
            ornekler = ek_uret(bolum, kaynak)
            yaz_jsonl(a.cikti / f"{bolum}_ek.jsonl", ornekler)
            print(f"{bolum}_ek: {len(ornekler)} örnek {dict(Counter(o['gorev'] for o in ornekler))}")
        for ad, ornekler in (("test_cevap", cevap_testi()), ("test_cevap_urun", cevap_urun_testi())):
            yaz_jsonl(a.cikti / f"{ad}.jsonl", ornekler)
            print(f"{ad}: {len(ornekler)} soru")
        return
    if a.insan:
        print(f"test_insan.jsonl: {insan_kumesi(a.insan[0], a.cikti / 'test_insan.jsonl', *a.insan[1:2])} örnek")
        return
    gorulen: set[str] = set()
    hepsi = []
    for bolum, adet in ADETLER.items():
        ornekler = uret(bolum, adet, gorulen)
        yaz_jsonl(a.cikti / f"{bolum}.jsonl", ornekler)
        ozet_yaz(bolum, ornekler)
        hepsi += ornekler
    ornekler = urun_testi()
    yaz_jsonl(a.cikti / "test_urun.jsonl", ornekler)
    ozet_yaz("test_urun", ornekler)
    hepsi += ornekler
    if a.belirtec:
        belirtec_olc(a.belirtec, hepsi)


if __name__ == "__main__":
    main()
