"""Kayıp motoru: metan, elektrik, TL ve CO2e arasındaki çevrimler ve üç fiyatlama senaryosu.

Brüt/net kuralı: metan brüt sayaç serisinden, TL satılan net MWh'den hesaplanır.
"""
from __future__ import annotations

from typing import NamedTuple

from .card import CARD, HOURS_PER_YEAR, bounds, constant, tr
from .contracts import Guven, LossRequest, LossResult, Num


class Band(NamedTuple):
    mid: float
    low: float
    high: float

    def times(self, factor: float) -> "Band":
        return Band(self.mid * factor, self.low * factor, self.high * factor)


def exact(value: float) -> Band:
    return Band(value, value, value)


def methane_burned_t(gross_mwh: float) -> Band:
    """Motorda bu kadar brüt elektrik üretmek için yakılan metan. Verim arttıkça gereken metan azalır."""
    thermal_t = gross_mwh / constant("K_LHV_MWH_T")
    eta_low, eta_high = bounds("K_ETA")
    return Band(thermal_t / constant("K_ETA"), thermal_t / eta_high, thermal_t / eta_low)


def gross_energy_mwh(methane_t: Band) -> Band:
    lhv = constant("K_LHV_MWH_T")
    eta_low, eta_high = bounds("K_ETA")
    return Band(methane_t.mid * lhv * constant("K_ETA"), methane_t.low * lhv * eta_low, methane_t.high * lhv * eta_high)


def avoided_co2e_t(methane_t: float) -> Band:
    """Yakalanan metan örtüden geçseydi bir kısmı oksitlenecekti; merkez değer bu payı düşer (temkinli uç)."""
    full = methane_t * constant("K_IMHA") * constant("K_GWP100")
    ox_low, ox_high = bounds("K_OX")
    return Band(full * (1 - constant("K_OX")), full * (1 - ox_high), full * (1 - ox_low))


class Scenario(NamedTuple):
    gross_mwh: Band
    net_mwh: Band
    methane_t: Band
    energy_source: str
    confidence: Guven
    note: str


def _return_to_2023(meter: dict) -> Scenario:
    gross = meter["brut_uretim_mwh"]["2023"] - meter["brut_uretim_mwh"]["2025"]
    net = meter["net_uretim_mwh"]["2023"] - meter["net_uretim_mwh"]["2025"]
    return Scenario(
        exact(gross), exact(net), methane_burned_t(gross),
        "2023 ile 2025 sayaç üretimi arasındaki fark (brüt: İBB, net: İSTAÇ)", "orta",
        "Hedef, tesisin 2023'te ulaştığı üretime dönmektir. Ek gazın aksi hâlde atmosfere çıkacağı varsayılır; "
        "yakma bacasından motora kayan gaz metan kazancı sayılmaz.",
    )


def _one_more_tonne(meter: dict) -> Scenario:
    methane = exact(HOURS_PER_YEAR)
    gross = gross_energy_mwh(methane)
    return Scenario(
        gross, gross.times(constant("K_NET_BRUT")), methane,
        "Yıl boyunca saatte 1 t ek metan; bant motor verimi bandıdır", "orta",
        "Birim senaryodur: saatte 1 t ek metan yakalamanın karşılığını gösterir, bir tahmin değildir.",
    )


def _theoretical_ceiling(meter: dict) -> Scenario:
    leak = meter["savunulabilir_kacak_t_saat"]
    methane = Band(leak["deger"], leak["alt"], leak["ust"]).times(HOURS_PER_YEAR)
    gross = gross_energy_mwh(methane)
    return Scenario(
        gross, gross.times(constant("K_NET_BRUT")), methane,
        "Savunulabilir kaçağın tamamı; bant kaçak ve motor verimi bantlarını birleştirir", "dusuk",
        "Teorik tavandır, ulaşılabilir bir hedef değildir: yalnızca ölçeği gösterir ve "
        f"{tr(gross.mid / HOURS_PER_YEAR, 1)} MW sürekli motor gücü ister. "
        "Anlık uydu ölçümlerini yıla yaymak varsayımdır; bu değer yıllık envanter değildir.",
    )


SCENARIOS = {
    "geri_donus_2023": _return_to_2023,
    "artis_1ts": _one_more_tonne,
    "teorik_tavan": _theoretical_ceiling,
}
PRICE_KEYS = {"ptf": "P01", "yekdem": "P02"}


def price_loss(req: LossRequest) -> LossResult:
    meter = CARD.get(req.site_id, {})
    if not meter.get("brut_uretim_mwh"):
        return LossResult(
            site_id=req.site_id, scenario=req.scenario, price_basis=req.price_basis, results={},
            notes=["Bu saha için sayaç verisi yok. Üretim bilinmeden TL ve tCO2e açığı hesaplanmaz; önce ölçüm gerekir."],
        )

    scenario = SCENARIOS[req.scenario](meter)
    price_key = PRICE_KEYS[req.price_basis]
    price, opex = constant(price_key), constant("K_OPEX")
    price_source = CARD["sabitler"][price_key]["kaynak"]
    net = scenario.net_mwh
    co2e = avoided_co2e_t(scenario.methane_t.mid)

    def num(key: str, band: Band, unit: str, source: str, confidence: Guven = scenario.confidence) -> Num:
        has_band = band.low != band.high
        return Num(id=f"{req.scenario}.{key}", value=band.mid, unit=unit, low=band.low if has_band else None,
                   high=band.high if has_band else None, confidence=confidence, source=source)

    return LossResult(
        site_id=req.site_id, scenario=req.scenario, price_basis=req.price_basis,
        results={
            "energy_gross_mwh": num("energy_gross_mwh", scenario.gross_mwh, "MWh/yıl", scenario.energy_source),
            "energy_net_mwh": num("energy_net_mwh", net, "MWh/yıl", scenario.energy_source),
            "gross_tl": num("gross_tl", net.times(price), "TL/yıl", f"Net MWh × fiyat; {price_source}"),
            "net_tl": num("net_tl", net.times(price - opex), "TL/yıl",
                          f"Net MWh × (fiyat − {tr(opex, 0)} TL/MWh işletme gideri varsayımı)"),
            "co2e_t": num("co2e_t", co2e, "t CO2e/yıl",
                          "Merkez motor verimiyle metan × imha verimi × GWP100; bant yalnızca örtüde oksitlenme payıdır"),
            "ch4_t_h": num("ch4_t_h", scenario.methane_t.times(1 / HOURS_PER_YEAR), "t CH4/saat",
                           scenario.energy_source),
            "households": num("households", net.times(1000 / constant("K_MESKEN_KWH")), "mesken",
                              "Net MWh ÷ mesken başına yıllık tüketim, EPDK 2025"),
        },
        notes=[
            scenario.note,
            f"Fiyat: {tr(price, 2)} TL/MWh ({price_source}).",
            "Metan brüt sayaç serisinden, TL satılan net MWh'den hesaplanır. "
            "Şebekede ikame edilen elektriğin karbonu tCO2e'ye eklenmez.",
        ],
    )
