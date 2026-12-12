"""Üç tanık ve veri anlık görüntüsü."""
import json
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app import evidence
from app.card import CARD
from app.config import DATA
from app.routers import sahalar

app = FastAPI()
app.include_router(sahalar.router, prefix="/api")
client = TestClient(app)


def load(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def statuses(site_id: str) -> dict[str, str]:
    return {w.key: w.status for w in evidence.get_site(site_id).witnesses}


def test_seymen_has_three_witnesses_and_a_capture_order():
    detail = evidence.get_site("seymen")
    assert statuses("seymen") == {"sayac": "ok", "uydu": "ok", "model": "ok"}
    assert detail.summary.witness_count == 3
    assert detail.work_order_type == "yakalama"
    assert set(detail.reconciliation) == {
        "captured_t_h", "uncaptured_t_h", "generated_t_h", "captured_share", "capacity_factor", "idle_mw", "idle_mw_90"}


def test_seymen_reconciliation_matches_design_notes():
    values = evidence.get_site("seymen").reconciliation
    generated, share = values["generated_t_h"], values["captured_share"]
    assert (generated.low, generated.value, generated.high) == pytest.approx((8.3, 10.8, 12.6), abs=0.05)
    assert (share.low, share.value, share.high) == pytest.approx((0.39, 0.47, 0.60), abs=0.006)


def test_order_type_follows_the_number_of_ok_witnesses():
    witnesses = evidence.get_site("seymen").witnesses
    silent = [w.model_copy(update={"status": "eksik"}) for w in witnesses]
    assert evidence.is_emri_tipi(witnesses) == "yakalama"
    assert evidence.is_emri_tipi([silent[0], *witnesses[1:]]) == "yakalama"
    assert evidence.is_emri_tipi([*silent[:2], witnesses[2]]) == "olcum"


def test_witness_status_rules():
    plumes = evidence.get_site("seymen").plumes
    hidden = [p for p in plumes if p.emission_kg_h is None]
    assert [evidence.uydu_durumu(p) for p in (plumes, hidden, [])] == ["ok", "dusuk_guven", "eksik"]
    assert [evidence.sayac_durumu(u) for u in ({"2025": 1.0}, {})] == ["ok", "eksik"]
    models = evidence.get_site("karabuk").witnesses[2].details
    assert [evidence.model_durumu(m) for m in (models, models[:1], [])] == ["dusuk_guven", "ok", "eksik"]


def test_karabuk_refuses_to_price_and_orders_a_measurement():
    detail = evidence.get_site("karabuk")
    assert statuses("karabuk") == {"sayac": "eksik", "uydu": "eksik", "model": "dusuk_guven"}
    assert detail.summary.witness_count == 0
    assert detail.work_order_type == "olcum"
    assert detail.reconciliation == {}
    assert detail.plumes == []
    assert detail.summary.emission_t_h is None


def test_karabuk_shows_three_models_side_by_side_without_picking_one():
    model = evidence.get_site("karabuk").witnesses[2]
    assert model.value is None
    climate_trace, at1, tier1 = model.details
    assert (climate_trace.value, at1.value, tier1.low, tier1.high) == (556, 1140, 2700, 3380)
    assert "556, 1.140 ve 2.700–3.380" in model.statement


def test_hidden_plumes_never_carry_a_number():
    plumes = evidence.get_site("seymen").plumes
    raw_hidden = {p["id"] for p in load("plumes.json")["seymen"] if p["emission_kg_h"] is None}
    assert len(plumes) == 10 and len(raw_hidden) == 4
    for plume in plumes:
        assert (plume.emission_kg_h is None) == (plume.id in raw_hidden)
        assert (plume.uncertainty_kg_h is None) == (plume.id in raw_hidden)


def test_snapshot_agrees_with_card():
    assert [check for check in load("meta.json")["denetim"] if not check["uyumlu"]] == []


def test_plume_images_exist_and_background_is_transparent():
    for plume in evidence.get_site("seymen").plumes:
        image = Image.open(DATA / plume.image.lstrip("/"))
        scene = Image.open(DATA / plume.scene_image.lstrip("/"))
        assert image.mode == "RGBA" and image.size == scene.size
        histogram = image.getchannel("A").histogram()
        assert histogram[0] > histogram[255] > 0


def test_own_estimate_is_filled_only_when_the_file_has_it(monkeypatch):
    plume_id = "tan20261108t102056c74s4001-A"
    monkeypatch.setattr(evidence, "_own_estimates", lambda: {plume_id: {"q_kg_h": 1.0, "low": 0.5, "high": 1.5}})
    by_id = {p.id: p for p in evidence.get_site("seymen").plumes}
    assert (by_id[plume_id].own_estimate_kg_h, by_id[plume_id].own_low, by_id[plume_id].own_high) == (1.0, 0.5, 1.5)
    assert all(p.own_estimate_kg_h is None for i, p in by_id.items() if i != plume_id)


def test_own_estimate_is_null_without_the_file(monkeypatch, tmp_path):
    for name in ("sites.json", "plumes.json", "meta.json"):
        (tmp_path / name).write_text((DATA / name).read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(evidence, "DATA", tmp_path)
    assert all(p.own_estimate_kg_h is None for p in evidence.get_site("seymen").plumes)


def test_national_list_is_ranked_and_named():
    sites = evidence.list_sites()
    assert len(sites) == 26 and len({s.id for s in sites}) == 26
    assert sites[0].id == "seymen" and sites[-1].id == "karabuk"
    rates = [s.emission_t_h for s in sites if s.emission_t_h is not None]
    assert rates == sorted(rates, reverse=True) and len(rates) == 23
    assert all(s.province != "bilinmiyor" for s in sites)
    mamak = next(s for s in sites if s.id == "mamak")
    assert mamak.emission_t_h is None and mamak.witness_count == 0
    assert {s.id for s in sites if s.has_detail} == {"seymen", "karabuk"}


def test_polygon_is_a_closed_ring_around_the_source():
    detail = evidence.get_site("seymen")
    ring = detail.polygon["geometry"]["coordinates"][0]
    assert ring[0] == ring[-1]
    lons, lats = zip(*ring)
    assert min(lons) < detail.summary.lon < max(lons) and min(lats) < detail.summary.lat < max(lats)


def test_production_series_keeps_gross_and_net_apart():
    last = evidence.get_site("seymen").production[-1]
    assert (last.year, last.gross_mwh, last.net_mwh) == (2025, 217732.0, 203282)


def test_no_text_calls_a_satellite_value_an_annual_inventory():
    for site_id in ("seymen", "karabuk"):
        text = evidence.get_site(site_id).model_dump_json()
        for match in re.finditer("yıllık envanter", text):
            assert text[match.end():].startswith(" değildir")


def test_http_endpoints():
    assert len(client.get("/api/sites").json()) == 26
    assert client.get("/api/sites/seymen").json()["summary"]["name"] == "Seymen Atık Bertaraf Tesisi"
    assert client.get("/api/sites/harmandali").status_code == 404
    assert client.get("/api/sites/yok").status_code == 404
    assert client.post("/api/loss", json={"site_id": "karabuk"}).json()["results"] == {}
    net = client.post("/api/loss", json={"price_basis": "yekdem"}).json()["results"]["net_tl"]["value"]
    assert net / 1e6 == pytest.approx(CARD["beklenen"]["A03_net_mtl"], rel=0.005)
    assert client.post("/api/loss", json={"site_id": "yok"}).status_code == 404
    assert client.post("/api/loss", json={"scenario": "uydurma"}).status_code == 422
