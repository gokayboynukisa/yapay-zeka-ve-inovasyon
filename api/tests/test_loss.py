"""Kayıp motoru, rakam kartındaki "beklenen" değerleri %0,5 içinde yeniden üretmeli."""
import pytest

from app.card import CARD, constant
from app.contracts import LossRequest
from app.evidence import seymen_reconciliation
from app.loss import price_loss

EXPECTED = CARD["beklenen"]


def near(value: float):
    return pytest.approx(value, rel=0.005)


def run(scenario: str, basis: str = "ptf", site_id: str = "seymen"):
    return price_loss(LossRequest(site_id=site_id, scenario=scenario, price_basis=basis))


def card_values() -> dict[str, float]:
    """Karttaki her beklenen anahtar için motorun ürettiği değer."""
    site = seymen_reconciliation()
    back_ptf, back_yekdem = (run("geri_donus_2023", b).results for b in ("ptf", "yekdem"))
    one_ptf, one_yekdem = (run("artis_1ts", b).results for b in ("ptf", "yekdem"))
    return {
        "M01_yakalanan_t_saat.deger": site["captured_t_h"].value,
        "M01_yakalanan_t_saat.alt": site["captured_t_h"].low,
        "M01_yakalanan_t_saat.ust": site["captured_t_h"].high,
        "S05_kf_2025": site["capacity_factor"].value,
        "S07_bos_mw": site["idle_mw"].value,
        "I02_bos_mw_90": site["idle_mw_90"].value,
        "V02_gwh_brut_1ts": one_ptf["energy_gross_mwh"].value / 1e3,
        "V03_mtl": one_ptf["gross_tl"].value / 1e6,
        "V03n_mtl": one_ptf["net_tl"].value / 1e6,
        "V04_mtl": one_yekdem["gross_tl"].value / 1e6,
        "V04n_mtl": one_yekdem["net_tl"].value / 1e6,
        "A01n_mwh": back_ptf["energy_net_mwh"].value,
        "A02_mtl": back_ptf["gross_tl"].value / 1e6,
        "A02n_mtl": back_ptf["net_tl"].value / 1e6,
        "A03_brut_mtl": back_yekdem["gross_tl"].value / 1e6,
        "A03_net_mtl": back_yekdem["net_tl"].value / 1e6,
        "A04_tco2e.alt": back_ptf["co2e_t"].low,
        "A04_tco2e.ust": back_ptf["co2e_t"].high,
    }


def flat_expected() -> dict[str, float]:
    flat = {}
    for key, value in EXPECTED.items():
        if isinstance(value, dict):
            flat |= {f"{key}.{part}": v for part, v in value.items()}
        else:
            flat[key] = value
    return flat


def test_every_expected_value_is_covered():
    assert card_values().keys() == flat_expected().keys()


@pytest.mark.parametrize("key", flat_expected())
def test_engine_reproduces_card(key):
    assert card_values()[key] == near(flat_expected()[key])


def test_money_uses_net_series_and_methane_uses_gross_series():
    results = run("geri_donus_2023").results
    gross, net = CARD["seymen"]["brut_uretim_mwh"], CARD["seymen"]["net_uretim_mwh"]
    assert results["gross_tl"].value == pytest.approx((net["2023"] - net["2025"]) * constant("P01"))
    burned_t = (gross["2023"] - gross["2025"]) / constant("K_LHV_MWH_T") / constant("K_ETA")
    assert results["ch4_t_h"].value == pytest.approx(burned_t / 8760)


@pytest.mark.parametrize("scenario", ["geri_donus_2023", "artis_1ts", "teorik_tavan"])
def test_result_shape_and_bands(scenario):
    results = run(scenario).results
    assert set(results) == {"energy_gross_mwh", "energy_net_mwh", "gross_tl", "net_tl", "co2e_t", "ch4_t_h", "households"}
    for num in results.values():
        assert num.source
        if num.low is not None:
            assert num.low <= num.value <= num.high


def test_ceiling_is_labelled_as_unreachable():
    result = run("teorik_tavan")
    assert "ulaşılabilir bir hedef değildir" in result.notes[0]
    assert all(num.confidence == "dusuk" for num in result.results.values())


@pytest.mark.parametrize("site_id", ["karabuk", "harmandali"])
def test_no_meter_means_no_money(site_id):
    result = run("geri_donus_2023", site_id=site_id)
    assert result.results == {}
    assert "sayaç verisi yok" in result.notes[0]
