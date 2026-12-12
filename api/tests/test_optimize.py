from itertools import product

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.card import CARD
from app.contracts import OptimizeRequest
from app.optimize import BUTCE, KATALOG, LISTE, MOTOR, Band, IsPaketi, binding_constraint, build_packages, idle_mw, optimize, solve
from app.routers.optimize import router


def plan(budget_tl: float, **kw):
    return optimize(OptimizeRequest(budget_tl=budget_tl, **kw))


def paket(kod: str, blok: int, tl: float, t_h: float, kw: float) -> IsPaketi:
    return IsPaketi(kod, kod, blok, 1.0, Band(tl, tl, tl), Band(t_h, t_h, t_h), kw)


def test_idle_capacity_matches_number_card():
    seymen, beklenen = CARD["seymen"], CARD["beklenen"]
    assert idle_mw(seymen, "kagit") == pytest.approx(beklenen["S07_bos_mw"], abs=0.01)
    assert idle_mw(seymen, "kullanilabilir") == pytest.approx(beklenen["I02_bos_mw_90"], abs=0.01)


def test_plan_respects_budget_and_engine_limit():
    for butce in (25e6, 60e6, 100e6, 300e6, 600e6):
        r = plan(butce)
        assert r.status == "OPTIMAL"
        assert sum(i.cost_tl for i in r.items) <= butce
        assert r.totals["used_mw"].value <= r.totals["idle_mw"].value
        assert r.totals["cost_tl"].value == pytest.approx(sum(i.cost_tl for i in r.items), abs=len(r.items))
        assert r.totals["captured_t_h"].value == pytest.approx(sum(i.captured_t_h for i in r.items), abs=1e-3)


def test_bigger_budget_never_captures_less():
    ek = [plan(b).totals["captured_t_h"].value for b in (25e6, 60e6, 100e6, 300e6, 600e6)]
    assert ek == sorted(ek) and ek[0] < ek[-1]


def test_budget_below_cheapest_returns_explained_empty_plan():
    r = plan(5e6)
    ucuz = min(p.maliyet_tl.mid for p in build_packages("seymen"))
    assert r.status == "BOS_PLAN" and r.items == []
    assert r.totals["cheapest_tl"].value == pytest.approx(ucuz, abs=1)
    assert "En ucuzu" in r.reason and "20,4 milyon TL" in r.reason


@pytest.mark.parametrize("butce", [-1.0, 0.0, float("nan"), float("inf"), 1e300])
def test_extreme_budgets_do_not_crash(butce):
    assert plan(butce).status in {"OPTIMAL", "BOS_PLAN"}


def test_site_without_meter_is_refused():
    for saha in ("karabuk", "bilinmeyen", "beklenen"):
        r = plan(1e9, site_id=saha)
        assert r.status == "VERI_YETERSIZ" and r.items == [] and r.totals == {}


def test_binding_constraint_is_named():
    assert plan(60e6).binding_constraint == BUTCE
    assert plan(2e9).binding_constraint == LISTE
    paketler = [paket("A", 1, 10e6, 0.1, 500), paket("B", 2, 10e6, 0.2, 900)]
    secim = solve(paketler, 100e6, 1000)
    assert [p.kod for p in secim] == ["B"]
    assert binding_constraint(paketler, secim, 100e6, 1000) == MOTOR


def test_solver_matches_brute_force_where_greedy_fails():
    # Kazanç/maliyet sırasına göre seçim önce A'yı alır ve B+C'ye yer bırakmaz.
    paketler = [
        paket("A", 1, 60e6, 0.66, 600), paket("B", 2, 50e6, 0.50, 500),
        paket("C", 3, 50e6, 0.50, 400), paket("D", 3, 20e6, 0.10, 300),
    ]
    butce, kw = 100e6, 1000

    def uygun(secim):
        bloklar = [p.blok for p in secim]
        return (sum(p.maliyet_tl.mid for p in secim) <= butce and sum(p.guc_kw for p in secim) <= kw
                and len(bloklar) == len(set(bloklar)))

    adaylar = ([p for p, sec in zip(paketler, bitler) if sec] for bitler in product((0, 1), repeat=4))
    en_iyi = max(sum(p.ek_t_h.mid for p in s) for s in adaylar if uygun(s))
    secim = solve(paketler, butce, kw)
    assert uygun(secim) and sum(p.ek_t_h.mid for p in secim) == pytest.approx(en_iyi)
    assert {p.kod for p in secim} == {"B", "C"}


def test_one_intervention_per_block():
    paketler = [paket("A", 1, 1e6, 0.1, 10), paket("B", 1, 1e6, 0.2, 10), paket("C", 2, 1e6, 0.1, 10)]
    assert {p.kod for p in solve(paketler, 1e9, 1e6)} == {"B", "C"}


def test_same_request_gives_same_plan():
    assert plan(150e6).model_dump() == plan(150e6).model_dump()


def test_unpriced_interventions_never_enter_the_plan():
    fiyatli = {m["kod"] for m in KATALOG["mudahaleler"] if m["durum"] == "fiyatli"}
    r = plan(2e9)
    assert {i.code for i in r.items} == fiyatli
    assert all(i.assumption for i in r.items)
    for kod in {m["kod"] for m in KATALOG["mudahaleler"]} - fiyatli:
        assert kod in r.reason


def test_plan_says_it_depends_on_the_central_assumptions():
    r = plan(25e6)
    assert "motor verimi %30 ya da %41,3 veya kaçak saatte 4,0 ya da 6,0 ton" in r.reason
    assert r.items[0].code == "M2" and "bantlara göre 0–28 ha" in r.items[0].quantity
    sure = r.totals["payback_ptf_years"]
    assert sure.low < sure.value < sure.high


def test_item_that_loses_money_is_explained():
    """Bütçe büyüyünce nakit azalabilir: amaç en çok metandır. Okuyana bu söylenir."""
    kucuk, buyuk = plan(25e6), plan(60e6)
    assert buyuk.totals["captured_t_h"].value > kucuk.totals["captured_t_h"].value
    assert buyuk.totals["cash_ptf_tl"].value < kucuk.totals["cash_ptf_tl"].value
    assert "M1 paketi piyasa fiyatıyla kendini ödemez" in buyuk.reason and "kendini ödemez" not in kucuk.reason


def test_endpoint():
    app = FastAPI()
    app.include_router(router, prefix="/api")
    body = TestClient(app).post("/api/optimize", json={"site_id": "seymen", "budget_tl": 60_000_000}).json()
    assert body["status"] == "OPTIMAL" and body["items"]
