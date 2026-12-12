"""Araç çıktılarını yerel modelin okuduğu K1..Kn kanıt satırlarına çevirir (egitim/dil/SOZLESME.md, Görev 2).

Model yalnızca {K1} gibi yer tutucu yazar. Burada her satırın hangi araç çıktısından geldiği de tutulur;
doldurulan cümle doğrulayıcıya bu kaynaklarla gider. Etiketler eğitim verisindekilerle aynıdır
(egitim/dil/kaliplar/kanitlar.py); biri değişirse öteki de değişir. Etiketlerde rakam yoktur.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .sayilar import tr_para, tr_sayi
from .verifier import yol_coz

TANIK_DURUMU = {"ok": "var", "eksik": "yok", "dusuk_guven": "düşük güvenli"}
TANIK_ADI = {"sayac": "sayaç", "uydu": "uydu", "model": "model"}
FIYAT_ADI = {"ptf": "piyasa fiyatıyla", "yekdem": "YEKDEM fiyatıyla"}
EN_COK_KANIT = 12
_AYLIK_ATIK = re.compile(r"(~?)\s*(\d[\d.,]*)\s*ton/ay")
_YER_TUTUCU = re.compile(r"\{K(\d+)\}")


@dataclass(frozen=True)
class Kanit:
    no: int
    etiket: str
    deger: str          # modelin gördüğü değer, birimi içinde
    tool_call_id: str
    json_path: str
    kaynak: str = ""    # belgeden gelen değerde metne eklenen atıf
    bant: str = ""      # doluysa metne merkez değer yerine bu yazılır

    @property
    def satir(self) -> str:
        return f"K{self.no} | {self.etiket} | {self.deger}"

    @property
    def yazim(self) -> str:
        """İş emrinde yer tutucunun yerine geçen metin."""
        deger = self.bant or self.deger
        return f"{deger} ({self.kaynak})" if self.kaynak else deger

    @property
    def ref(self) -> dict[str, str]:
        return {"tool_call_id": self.tool_call_id, "json_path": self.json_path}


def _hane(x: float) -> int:
    """5,1 · 19,0 · 37.189 · 0,28 · 0,028: küçük değerde iki anlamlı hane kalır."""
    x = abs(x)
    if x >= 100 or float(x).is_integer():
        return 0
    return 1 if x >= 1 else 1 - math.floor(math.log10(x))


def num_goster(num: dict, bant: bool = False) -> str:
    """{'value': 5.109, 'unit': 't CH4/saat'} -> '5,1 t CH₄/saat'"""
    deger, birim = num["value"], num["unit"].replace("CH4", "CH₄").replace("CO2e", "CO₂e")
    if birim == "oran":
        return f"%{tr_sayi(deger * 100, 0)}"
    if birim.startswith("TL") and "/MWh" not in birim:
        return tr_para(deger) + birim.removeprefix("TL")
    alt, ust = num.get("low"), num.get("high")
    # Merkez değer bandın bir ucuysa tek başına yazılmaz, bant yazılır.
    if alt is not None and ust is not None and alt != ust and (bant or deger in (alt, ust)):
        return f"{tr_sayi(alt, _hane(alt))}–{tr_sayi(ust, _hane(ust))} {birim}"
    return f"{tr_sayi(deger, _hane(deger))} {birim}"


def _son(ciktilar: dict[str, dict], alan: str) -> tuple[str, dict]:
    """Bu alanı taşıyan son araç çıktısı; yoksa boş."""
    return next(((k, c) for k, c in reversed(ciktilar.items()) if alan in c), ("", {}))


class _Liste:
    def __init__(self) -> None:
        self.kanitlar: list[Kanit] = []

    def ekle(self, etiket: str, kimlik: str, yol: str, deger: str, kaynak: str = "", bant: str = "") -> None:
        self.kanitlar.append(Kanit(len(self.kanitlar) + 1, etiket, deger, kimlik, yol, kaynak, bant))

    def num(self, etiket: str, kimlik: str, cikti: dict, yol: str, bant: bool = False, metinde_bant: bool = False) -> bool:
        """Yoldaki {value, unit} değerini ekler; değer yoksa satır yazılmaz.

        metinde_bant: model merkez değeri görür, iş emrine bant yazılır.
        """
        dugum, _ = yol_coz(cikti, yol)
        if not isinstance(dugum, dict) or not isinstance(dugum.get("value"), (int, float)):
            return False
        self.ekle(etiket, kimlik, yol, num_goster(dugum, bant), bant=num_goster(dugum, True) if metinde_bant else "")
        return True


def _tanik_durumlari(liste: _Liste, kimlik: str, kanit: dict, hepsi: bool) -> None:
    for n, tanik in enumerate(kanit["witnesses"]):
        if hepsi or tanik["status"] != "ok":
            liste.ekle(f"{TANIK_ADI[tanik['key']]} tanığı", kimlik, f"witnesses[{n}].status", TANIK_DURUMU[tanik["status"]])


def _olculenler(liste: _Liste, kimlik: str, kanit: dict) -> None:
    """Konuşan tanıkların rakamları."""
    yer = {w["key"]: f"witnesses[{n}]" for n, w in enumerate(kanit["witnesses"]) if w["status"] == "ok"}
    if "uydu" in yer:
        liste.num("uydu ölçümlerinin medyanı", kimlik, kanit, "reconciliation.uncaptured_t_h") \
            or liste.num("uydu ölçümlerinin medyanı", kimlik, kanit, f"{yer['uydu']}.value")
    if "sayac" in yer:
        # Sayaçla uydu aynı rakama yuvarlanabiliyor (Seymen: 5,1 ve 5,1). Teyit sanılmasın: sayaç bantla yazılır.
        liste.num("motora giren metan", kimlik, kanit, f"{yer['sayac']}.value", metinde_bant=True)


def _yakalama(liste: _Liste, ciktilar: dict[str, dict], kimlik: str, kanit: dict) -> None:
    """Eğitimdeki istemler en çok EN_COK_KANIT satırdır; bu yüzden iş emrine en çok yarayan değerler seçildi."""
    for etiket, alan in (("yakalanan gazın payı", "captured_share"), ("motorların kapasite faktörü", "capacity_factor"),
                         ("boştaki motor gücü", "idle_mw")):
        liste.num(etiket, kimlik, kanit, f"reconciliation.{alan}")

    kid, kayip = _son(ciktilar, "results")
    fiyat = kayip.get("price_basis", "ptf")
    for etiket, alan in (("geçmiş üretime dönüşte ek net elektrik", "energy_net_mwh"),
                         (f"geçmiş üretime dönüşün net değeri, {FIYAT_ADI[fiyat]}", "net_tl"),
                         ("geçmiş üretime dönüşte önlenebilecek emisyon (varsayım)", "co2e_t")):
        liste.num(etiket, kid, kayip, f"results.{alan}")

    pid, plan = _son(ciktilar, "items")
    liste.num("bütçe", pid, plan, "butce")
    for etiket, alan in (("seçilen planın yatırımı (varsayım)", "cost_tl"),
                         ("planın ek yakalayacağı metan (varsayım)", "captured_t_h"),
                         (f"planın geri ödeme süresi, {FIYAT_ADI[fiyat]} (varsayım)", f"payback_{fiyat}_years")):
        liste.num(etiket, pid, plan, f"totals.{alan}")


def _olcum(liste: _Liste, ciktilar: dict[str, dict], kimlik: str, kanit: dict) -> None:
    for w, tanik in enumerate(kanit["witnesses"]):
        for d, num in enumerate(tanik["details"]):
            yol = f"witnesses[{w}].details[{d}]"
            if num["id"].endswith("ipcc_tier1"):
                liste.num("IPCC yönteminin yıllık tahmin bandı", kimlik, kanit, yol, bant=True)
            elif num["id"].endswith("goruntuleme"):
                liste.num("uydu görüntüleme sayısı", kimlik, kanit, yol)

    oid, olcum = _son(ciktilar, "model_degerleri")
    liste.num("Climate TRACE modelinin yıllık tahmini", oid, olcum, "model_degerleri.climate_trace")
    liste.num("YSEPA yönteminin yıllık tahmini", oid, olcum, "model_degerleri.ysepa_at1")

    bid, belge = _son(ciktilar, "hits")
    for n, hit in enumerate(belge.get("hits", [])):
        if m := _AYLIK_ATIK.search(hit["passage"]):
            miktar = tr_sayi(float(m.group(2).rstrip(".,").replace(".", "").replace(",", ".")), 0)
            liste.ekle("il geneli atık miktarı (resmî belge)", bid, f"hits[{n}].passage",
                       f"{'yaklaşık ' if m.group(1) else ''}{miktar} ton/ay",
                       kaynak=f"{hit['title'].split(' (')[0]}, s. {hit['page']}")
            break
    liste.num("il kurulunun kurulması için kalan süre", oid, olcum, "kurul.kalan_gun")


def kanit_listesi(ciktilar: dict[str, dict], tip: str) -> list[Kanit]:
    """Kosu.ciktilar ve iş emri tipinden ('yakalama' | 'olcum') kanıt satırları. Değeri olmayan satır atlanır."""
    kimlik, kanit = _son(ciktilar, "witnesses")
    liste = _Liste()
    _tanik_durumlari(liste, kimlik, kanit, hepsi=tip == "olcum")
    _olculenler(liste, kimlik, kanit)
    if tip == "yakalama":
        _yakalama(liste, ciktilar, kimlik, kanit)
    else:
        _olcum(liste, ciktilar, kimlik, kanit)
    return liste.kanitlar[:EN_COK_KANIT]


def yer_tutucular(metin: str) -> list[int]:
    return [int(n) for n in _YER_TUTUCU.findall(metin)]


def doldur(metin: str, kanitlar: list[Kanit]) -> dict:
    """'saatte {K1} metan' -> {'text': 'saatte 5,1 t CH₄/saat metan', 'refs': [...]}; bilinmeyen K: KeyError."""
    tablo = {k.no: k for k in kanitlar}
    kullanilan = [tablo[n] for n in dict.fromkeys(yer_tutucular(metin))]
    return {"text": _YER_TUTUCU.sub(lambda m: tablo[int(m.group(1))].yazim, metin), "refs": [k.ref for k in kullanilan]}


def kisa_saha(ad: str) -> str:
    """'Seymen Atık Bertaraf Tesisi' -> 'Seymen', 'Karabük – KAR-ÇEV Kaleköy' -> 'Karabük'"""
    return re.split(r"\s+(?:–|Katı Atık|Atık|Çöp|Düzenli Depolama|Depolama)(?:\s|$)", ad)[0]
