import json

import httpx
import numpy as np
import pytest
import tifffile
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import DATA
from app.routers import tuyolcer as router_modulu
from tuyolcer import indir
from tuyolcer.bolutle import bolutle, maske
from tuyolcer.fizik import alfa, debi_kg_saat, feret_m, ime_kg
from tuyolcer.modeller import K_IZGARA, Tablo, capraz_dogrula, olcut, saha_no
from tuyolcer.raster import Raster, oku, utm

# Carbon Mapper'ın değerini gizlediği Seymen kayıtları; bunlara hiçbir yerde sayı verilmez.
GIZLI_SEYMEN = {"tan20260224t101631c17s4001-A", "tan20260215t100049c41s4001-B",
                "tan20251125t095222c15s4001-F", "emi20250621t081908p05014-A"}


# --- fizik ---

def test_alfa_atbd_degerini_verir():
    assert alfa() == pytest.approx(6.785e-7, rel=1e-3)


def test_feret_dikdortgenin_kosegenidir():
    m = np.zeros((10, 10), bool)
    m[2:5, 3:7] = True  # 3 × 4 piksel
    assert feret_m(m, 30) == pytest.approx(150)


def test_debi_elle_hesapla_ayni():
    ppm = np.full((2, 2), 1000.0)
    ime = ime_kg(ppm, ppm > 0, 30)
    assert ime == pytest.approx(4 * 1000 * 6.785e-7 * 900, rel=1e-3)
    assert debi_kg_saat(ime=100, boy_m=1000, ruzgar_ms=3) == pytest.approx(1080)


# --- raster ---

def test_utm_bilinen_noktalar():
    assert utm(27, 45, 35) == pytest.approx((500_000, 4_984_944.378 * 0.9996), abs=0.01)
    assert utm(30, 0, 35) == pytest.approx((833_978.557, 0), abs=0.01)


def _tif_yaz(yol, dizi, nodata):
    geo = (1, 1, 0, 1, 3072, 0, 1, 32635)
    tifffile.imwrite(yol, dizi.astype("float32"), extratags=[
        (33550, "d", 3, (30.0, 30.0, 0.0)), (33922, "d", 6, (0.0, 0.0, 0.0, 499_700.0, 4_982_950.4 + 300, 0.0)),
        (34735, "H", len(geo), geo), (42113, "s", 0, nodata)])


def test_iki_urun_bicimi_ayirt_edilir(tmp_path):
    hazir, ham = np.zeros((20, 20)), np.full((20, 20), np.nan)
    hazir[9:12, 9:12], ham[5:15, 5:15] = 900, -50
    _tif_yaz(tmp_path / "hazir.tif", hazir, "0")
    _tif_yaz(tmp_path / "ham.tif", ham, "nan")
    a, b = (oku(tmp_path / f, (27, 45)) for f in ("hazir.tif", "ham.tif"))
    assert a.hazir_maskeli and not b.hazir_maskeli
    assert a.gecerli.sum() == 9 and b.gecerli.sum() == 100
    assert a.koken_px == pytest.approx((10, 10), abs=0.01)


# --- bölütleme ---

def _sentetik_tuy():
    rng = np.random.default_rng(1)
    y, x = np.indices((80, 80))
    tuy = (x >= 40) & (x < 65) & (np.abs(y - 40) <= (x - 40) / 5 + 1)
    uzak = (x - 8) ** 2 + (y - 8) ** 2 < 25  # kökenden uzak, tüyle ilgisiz güçlü leke
    ppm = rng.normal(0, 200, (80, 80)) + 2500 * tuy + 4000 * uzak
    return Raster(ppm, np.ones_like(tuy), 30.0, (40.5, 40.5), False), tuy, uzak


def test_bolutleme_tuyu_bulur_uzak_lekeyi_almaz():
    r, tuy, uzak = _sentetik_tuy()
    m = bolutle(r, 2.0)
    assert (m & tuy).sum() / (m | tuy).sum() > 0.8
    assert not (m & uzak).any()


def test_tuy_yoksa_maske_bostur():
    r, _, _ = _sentetik_tuy()
    assert not bolutle(Raster(np.zeros((80, 80)), r.gecerli, 30.0, r.koken_px, False), 1.0).any()


def test_hazir_maske_2500_metrede_kirpilir():
    r = Raster(np.full((200, 200), 500.0), np.ones((200, 200), bool), 30.0, (100, 100), True)
    assert feret_m(maske(r, 1.0), 30) == pytest.approx(5000, rel=0.02)


# --- modeller ---

def _yapay_tablo(n=60, katsayi=0.8):
    rng = np.random.default_rng(0)
    ime, boy, ruzgar = rng.uniform(50, 3000, n), rng.uniform(200, 4000, n), rng.uniform(1.5, 7, n)
    q = debi_kg_saat(ime, boy, ruzgar) * katsayi
    genis = lambda v: np.repeat(v[:, None], len(K_IZGARA), axis=1)
    return Tablo(genis(ime), genis(boy), ruzgar, rng.integers(0, 2, n).astype(float),
                 np.arange(n) % 2 == 0, np.arange(n) // 4, q)


def test_model_a_katsayiyi_geri_bulur():
    t = _yapay_tablo(katsayi=0.8)
    tahmin, katlar, _ = capraz_dogrula(t)
    assert [m.katsayi for m in katlar] == pytest.approx([0.8] * 5)
    assert olcut(tahmin["Model A"], t.q, t.saha)["mdape"] == 0
    assert olcut(tahmin["Model 0"], t.q, t.saha)["mdape"] == pytest.approx(25, abs=0.1)


def test_ayni_saha_iki_kata_bolunmez():
    t = _yapay_tablo()
    _, _, kat = capraz_dogrula(t)
    assert all(len(set(kat[t.saha == s])) == 1 for s in set(t.saha))


def test_saha_gruplamasi():
    no = saha_no(np.array([28.144, 28.149, 27.07]), np.array([41.211, 41.215, 38.53]))
    assert no[0] == no[1] != no[2]


def test_cikmayan_maske_hata_sayilir():
    o = olcut(np.array([100.0, np.nan, np.nan]), np.array([100.0, 50.0, 70.0]), np.array([1, 2, 3]))
    assert o["mdape"] == 100 and o["within30"] == 33.3 and o["n"] == 3


# --- indirme ---

def _kayit(**fark):
    return {"plume_id": "x-A", "gas": "CH4", "mission_phase": "production", "emission_auto": 10.0,
            "hide_emission": False, "emission_uncertainty_auto": 1.0, "instrument": "tan", "sector": "6A",
            "scene_timestamp": "2026-01-01T09:00:00Z", "wind_speed_avg_auto": 3.0, "emission_version": "v3f",
            "geometry_json": {"coordinates": [28.14, 41.21]}, "con_tif": "https://ornek/x.tif?imza=gizli", **fark}


def test_gizli_ve_uygunsuz_kayitlar_elenir():
    assert indir.nicel_mi(_kayit())
    for fark in ({"emission_auto": None}, {"hide_emission": True}, {"mission_phase": "first_light"}, {"gas": "CO2"}):
        assert not indir.nicel_mi(_kayit(**fark))


def test_katalog_baglanti_icermez(tmp_path):
    indir.katalog_yaz([_kayit(), _kayit(emission_auto=None, hide_emission=True)], tmp_path, "2026-12-12")
    metin = (tmp_path / "katalog.json").read_text()
    assert "http" not in metin and json.loads(metin)["gizli_turkiye"] == 1


def test_listeleme_bbox_ve_nearby_items():
    def yanit(istek):
        assert istek.url.params.get_list("bbox") == ["25.6", "35.8", "44.9", "42.2"]
        return httpx.Response(200, json={"bbox_count": 1, "items": [_kayit()], "nearby_items": [_kayit()] * 3})
    assert len(indir.listele(httpx.Client(transport=httpx.MockTransport(yanit)))) == 1


def test_indirme_gizliyi_atlar_ve_tekrar_istemez(tmp_path):
    istenen = []

    def yanit(istek):
        if istek.url.path.endswith(".tif"):
            istenen.append(istek.url.path)
            return httpx.Response(200, content=b"raster")
        gizli = _kayit(plume_id="gizli-A", con_tif="https://ornek/gizli.tif", emission_auto=None, hide_emission=True)
        return httpx.Response(200, json={"bbox_count": 2, "items": [_kayit(), gizli]})

    istemci = httpx.Client(transport=httpx.MockTransport(yanit))
    for _ in range(2):
        indir.indir(istemci, tmp_path)
    assert istenen == ["/x.tif"]
    assert (tmp_path / "x-A.tif").read_bytes() == b"raster"


@pytest.mark.parametrize("boylam,enlem,beklenen", [
    (28.145, 41.211, True), (32.62, 41.20, True), (37.40, 36.99, True),  # Seymen, Karabük, Gaziantep
    (43.89, 36.19, False), (41.08, 36.14, False)])  # Erbil, Haseke
def test_turkiye_siniri(boylam, enlem, beklenen):
    assert indir.turkiye_mi(boylam, enlem) is beklenen


# --- yayımlanan sonuç ---

@pytest.fixture(scope="module")
def sonuc():
    uygulama = FastAPI()
    uygulama.include_router(router_modulu.router, prefix="/api")
    yanit = TestClient(uygulama).get("/api/tuyolcer")
    assert yanit.status_code == 200
    return yanit.json()


def test_uc_model_ve_kabul_esigi(sonuc):
    assert [m["name"] for m in sonuc["models"]] == ["Model 0", "Model A", "Model B"]
    assert {m["n"] for m in sonuc["models"]} == {sonuc["dataset"]["n"]}
    assert all(m["mdape"] <= 20 for m in sonuc["models_own_mask"])


def test_gizli_degerli_tuye_sayi_yok(sonuc):
    assert len(sonuc["plumes"]) == 6
    assert not GIZLI_SEYMEN & set(sonuc["plumes"])
    assert not any(g in json.dumps(sonuc) for g in GIZLI_SEYMEN)


def test_bant_tahmini_icerir(sonuc):
    for p in sonuc["plumes"].values():
        assert 0 < p["low"] < p["q_kg_h"] < p["high"]


def test_sonuc_dosyasinda_baglanti_yok(sonuc):
    assert "http" not in json.dumps(sonuc)


@pytest.mark.skipif(not (indir.HAM / "katalog.json").exists(), reason="ham veri yok: python -m tuyolcer.indir")
@pytest.mark.parametrize("pid", ["emi20240611t064013p05016-A", "emi20240816t104126p07026-A",
                                 "tan20251125t095222c15s4001-E"])
def test_model0_seymende_saglayiciyi_yeniden_uretir(pid):
    t = next(t for t in json.loads((DATA / "raw/tuyolcer/katalog.json").read_text())["tuyler"] if t["id"] == pid)
    r = oku(indir.HAM / f"{pid}.tif", (t["boylam"], t["enlem"]))
    m = maske(r, 1.0)
    q = debi_kg_saat(ime_kg(r.ppm_m, m, r.piksel_m), feret_m(m, r.piksel_m), t["ruzgar_ms"])
    assert 0.9 < q / t["q_kg_h"] < 1.1
