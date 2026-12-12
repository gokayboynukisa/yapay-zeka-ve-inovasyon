"""Ağ ve veri hattı testleri. İnternete çıkmaz; torch ya da onnxruntime yoksa ilgili testler atlanır.

    python -m pytest egitim/goruntu/test_goruntu.py -q
"""
import json

import httpx
import numpy as np
import pytest
import tifffile

import indir
import veri
from tuyolcer import ag, bolutle
from tuyolcer.raster import Raster, utm


# --- indirme ---

def _kayit(i, surum="v3", sektor="6A", konum=None, **fark):
    return {"plume_id": f"t{i}-A", "gas": "CH4", "mission_phase": "production", "emission_auto": 10.0,
            "hide_emission": False, "instrument": "tan", "sector": sektor, "scene_timestamp": "2025-01-01T09:00:00Z",
            "emission_version": surum, "geometry_json": {"coordinates": konum or [-90 + i, 30.0]},
            "con_tif": f"https://ornek/t{i}.tif?imza=gizli", **fark}


def _katalog(kayitlar, istenen, bozuk=()):
    def yanit(istek):
        if istek.url.path.endswith(".tif"):
            istenen.append(istek.url.path)
            return httpx.Response(404 if istek.url.path in bozuk else 200, content=b"raster")
        s = istek.url.params
        assert s["plume_gas"] == "CH4" and int(s["limit"]) <= 100
        uygun = [k for k in kayitlar if s.get("sectors") in (None, k["sector"])]
        bas = int(s.get("offset", 0))
        return httpx.Response(200, json={"total_count": len(uygun), "items": uygun[bas:bas + int(s["limit"])]})
    return httpx.Client(transport=httpx.MockTransport(yanit))


def test_indirme_kotaya_uyar_ve_kaldigi_yerden_surer(tmp_path):
    kayitlar = [_kayit(i, surum=("v3", "v3e")[i % 2], sektor=("6A", "1B2")[i // 2 % 2]) for i in range(160)]
    for i, k in enumerate(kayitlar):
        k["geometry_json"] = {"coordinates": [-120 + i / 2, 30.0]}
    istenen = []
    sayac = indir.indir(_katalog(kayitlar, istenen), tmp_path, 20)
    assert sayac == {("atik", "maskeli"): 8, ("atik", "ham"): 5, ("diger", "maskeli"): 4, ("diger", "ham"): 3}
    assert len(istenen) == 20
    indir.indir(_katalog(kayitlar, istenen), tmp_path, 20)
    assert len(istenen) == 20  # ikinci koşu hiçbir şey istemez
    indir.indir(_katalog(kayitlar, istenen), tmp_path, 40)
    assert len(istenen) == len(set(istenen)) == 40


def test_indirme_turkiyeyi_gizliyi_ve_bozugu_almaz(tmp_path):
    kayitlar = [_kayit(0), _kayit(1, konum=[28.14, 41.21]), _kayit(2, konum=[43.9, 36.2]),
                _kayit(3, emission_auto=None, hide_emission=True), _kayit(4)]
    istenen = []
    indir.indir(_katalog(kayitlar, istenen, bozuk={"/t4.tif"}), tmp_path, 10)
    assert sorted(istenen) == ["/t0.tif", "/t4.tif"]
    defter = (tmp_path / "katalog.jsonl").read_text()
    assert [json.loads(s)["id"] for s in defter.splitlines()] == ["t0-A"]
    assert "http" not in defter and not list(tmp_path.glob("*.part"))
    assert "Data by Carbon Mapper" in (tmp_path / "LISANS.txt").read_text()


def test_tek_saha_kumeyi_doldurmaz(tmp_path):
    istenen = []
    indir.indir(_katalog([_kayit(i, konum=[-90.0, 30.0]) for i in range(50)], istenen), tmp_path, 100)
    assert len(istenen) == indir.SAHA_BASINA


# --- raster ---

def test_guney_yarikure_kokeni(tmp_path):
    boylam, enlem = -58.5, -34.6  # UTM 21 güney
    x, y = utm(boylam, enlem, 21)
    geo = (1, 1, 0, 1, 3072, 0, 1, 32721)
    dizi = np.full((20, 20), np.nan, "float32")
    dizi[5:15, 5:15] = 100
    tifffile.imwrite(tmp_path / "g.tif", dizi, extratags=[
        (33550, "d", 3, (30.0, 30.0, 0.0)),
        (33922, "d", 6, (0.0, 0.0, 0.0, x - 300, y + 10_000_000 + 300, 0.0)),
        (34735, "H", len(geo), geo), (42113, "s", 0, "nan")])
    r = veri.oku_dunya(tmp_path / "g.tif", (boylam, enlem))
    assert r.koken_px == pytest.approx((10, 10), abs=0.01)
    assert r.gecerli.sum() == 100 and not r.hazir_maskeli


# --- kümelere ayırma ---

def _tuy(boylam, enlem, hazir=True, boy=40, yaricap=8, pid="x"):
    rng = np.random.default_rng(int(abs(boylam) * 100))
    y, x = np.indices((boy, boy))
    daire = np.hypot(x - boy // 2, y - boy // 2) <= yaricap
    tuy = daire & (np.abs(y - boy // 2) <= 2) & (x >= boy // 2)
    gecerli = tuy if hazir else daire
    ppm = np.where(gecerli, rng.normal(0, 300, (boy, boy)) + 2500 * tuy, 0)
    kayit = {"id": pid, "boylam": boylam, "enlem": enlem, "cihaz": "tan"}
    return veri.Tuy(kayit, Raster(ppm, gecerli, 30.0, (boy // 2 + 0.5, boy // 2 + 0.5), hazir))


def test_ayirma_saha_ve_hucre_paylasmaz():
    rng = np.random.default_rng(3)
    tuyler = [_tuy(*rng.uniform((-100, 10), (-70, 40))) for _ in range(120)]
    egitim, dogrulama = veri.ayir(tuyler)
    assert egitim and dogrulama
    assert veri.uzaklik_km([t.konum for t in egitim], [t.konum for t in dogrulama]).min() >= veri.EN_AZ_KM


def test_turkiye_sinama_bolgesindedir():
    for konum in ((28.14, 41.21), (32.62, 41.20), (43.4, 37.6)):
        assert veri.sinama_bolgesi_mi(konum)
    assert not veri.sinama_bolgesi_mi((77.2, 28.6))


# --- örnek üretimi ---

def test_ornek_etiketi_saglayici_maskesidir():
    tuyler = [_tuy(-90, 30), _tuy(-80, 35, hazir=False, yaricap=20)]
    u = veri.Uretici(tuyler)
    assert len(u.tuyler) == len(u.zeminler) == 1
    rng = np.random.default_rng(0)
    for _ in range(40):
        x, y, g = u.ornek(rng)
        assert x.shape == (veri.KARE, veri.KARE) and np.isfinite(x).all()
        assert y.sum() == tuyler[0].raster.gecerli.sum()
        assert not (y & ~g).any() and (x[~g] == 0).all()


def test_zeminden_eski_tuy_silinir():
    t = _tuy(-80, 35, hazir=False, yaricap=20)
    z = veri.zemin_tuvali(t)
    assert t.raster.ppm_m.max() > 2500 and np.percentile(z.ppm[z.maske], 99.5) < 1500


def test_yapay_zemin_gercek_gurultuye_benzer():
    z = veri.yapay_zemin(np.random.default_rng(1), 340, "tan")
    iliski = np.corrcoef(z[:, 1:].ravel(), z[:, :-1].ravel())[0, 1]
    assert z.std() == pytest.approx(340) and 0.25 < iliski < 0.8


# --- ag.py ---

@pytest.mark.parametrize("sekil,koken", [((20, 31), (3.2, 18.9)), ((250, 240), (120.0, 130.0)), ((10, 10), (-5.0, 4.0))])
def test_kare_geri_yerlesir(sekil, koken):
    dizi = np.random.default_rng(0).normal(size=sekil)
    kare, (kaynak, hedef) = ag.kareye(dizi, koken, 192)
    assert (kare[hedef] == dizi[kaynak]).all()
    if 0 <= koken[0] < sekil[1]:
        assert kare[96, 96] == dizi[int(koken[1]), int(koken[0])]


def test_normalleme_olcekten_bagimsiz():
    rng = np.random.default_rng(0)
    ppm, g = rng.normal(100, 300, (30, 30)), np.ones((30, 30), bool)
    assert ag.normalle(ppm, g) == pytest.approx(ag.normalle(3 * ppm + 50, g), abs=1e-5)
    assert not ag.normalle(ppm, ~g).any()


def test_bayrak_yontemi_secer(monkeypatch):
    r = _tuy(-80, 35, hazir=False, yaricap=15).raster
    monkeypatch.delenv("TUYOLCER_MASKE", raising=False)
    assert (ag.maske(r, 1.0) == bolutle.maske(r, 1.0)).all()
    monkeypatch.setenv("TUYOLCER_MASKE", "ag")
    monkeypatch.setattr(ag, "bolutle_ag", lambda r: "ağ")
    assert ag.maske(r, 1.0) == "ağ"
    hazir = _tuy(-80, 35).raster
    assert (ag.maske(hazir, 1.0) == bolutle.maske(hazir, 1.0)).all()
    monkeypatch.setenv("TUYOLCER_MASKE", "agg")
    with pytest.raises(ValueError):
        ag.maske(r, 1.0)


def test_koken_kumesi_esik_yontemiyle_ayni():
    r = _tuy(-80, 35, hazir=False, yaricap=18).raster
    medyan, sigma = bolutle.arka_plan(r.ppm_m[r.gecerli])
    aday = r.gecerli & (r.ppm_m > medyan + sigma)
    assert (ag.koken_kumesi(aday, r) == bolutle.bolutle(r, 1.0)).all()


def test_model_yoksa_acik_hata(tmp_path):
    pytest.importorskip("onnxruntime")
    with pytest.raises(FileNotFoundError, match="egit.py"):
        ag.bolutle_ag(_tuy(-80, 35, hazir=False).raster, tmp_path / "yok.onnx")


# --- ağ: eğitim adımı, dışa aktarma, çıkarım ---

def test_egitimden_maskeye_uctan_uca(tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("segmentation_models_pytorch")
    import egit

    u = veri.Uretici([_tuy(-90, 30), _tuy(-80, 35, hazir=False, yaricap=20)])
    model = egit.ag_kur(on_egitimli=False)
    x, y, g = u.yigin(np.random.default_rng(0), 4)
    once = egit.kayip(model(torch.from_numpy(x)), torch.from_numpy(y), torch.from_numpy(g))
    sonuc = egit.egit(model, u, (x, y, g), "cpu", dakika=0.05, yigin=4)
    assert float(once.detach()) > 0 and sonuc["adim"] > 0 and 0 <= sonuc["dogrulama_iou"] <= 1

    yol = tmp_path / "m.onnx"
    egit.disa_aktar(model, yol, {"esik": 0.5, "tur": "duman"})
    r = _tuy(-70, 30, hazir=False, yaricap=18).raster
    p, karar = ag.olasilik(r, yol)
    girdi = ag.kareye(ag.normalle(r.ppm_m, r.gecerli), r.koken_px, ag.CIKARIM_KARE)[0]
    with torch.no_grad():
        beklenen = torch.sigmoid(model(torch.from_numpy(girdi[None, None])))[0, 0].numpy()
    assert karar == 0.5
    assert p[20, 20] == pytest.approx(beklenen[96, 96], abs=1e-4)
    m = ag.bolutle_ag(r, yol)
    assert m.shape == r.ppm_m.shape and m.dtype == bool and not (m & ~r.gecerli).any()
