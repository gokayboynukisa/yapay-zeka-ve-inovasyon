"""Bütün hattı çalıştırır ve data/tuyolcer.json'u yazar.   Kullanım (api/ içinden): python -m tuyolcer.egit"""
import json
import sys
from pathlib import Path

import numpy as np

from .bolutle import maske
from .fizik import feret_m, ime_kg
from .indir import HAM
from .modeller import K_IZGARA, MODELLER, Tablo, capraz_dogrula, egit, olcut, saha_no
from .raster import Raster, oku
from .sekil import bolutleme_sekli
from .sinama import maske_sinamasi

CIKTI = HAM.parents[1] / "tuyolcer.json"
SEYMEN_KUTU = (28.08, 41.17, 28.21, 41.26)
MC_N = 4000
RUZGAR_SAPMA_MS = 1.0  # ATBD: yeniden analiz rüzgârının istasyona göre ortalama sapması ~1 m/s
ALFA_SAPMA = 0.05  # varsayım: sahne basıncı ve sıcaklığı standart koşuldan ±%5
SINIRLAR = [
    "Sağlayıcıyla aynı raster ve aynı rüzgâr kullanılır: açık kodla yeniden hesaptır, bağımsız ölçüm değildir.",
    "Hata oranları sağlayıcının yayımladığı değere göredir; gerçek salıma göre hata daha büyüktür.",
    "Asıl sınama kendi bölütlediğimiz tüylerdir; maskesi hazır tüylerde yalnızca aritmetik doğrulanır.",
    "Anlık debidir, yıllık envanter değildir. Değeri gizli tüyler için sayı üretilmez.",
]


def tablo_kur(tuyler: list[dict], rasterler: list[Raster]) -> Tablo:
    ime, boy = np.full((2, len(tuyler), len(K_IZGARA)), np.nan)
    for i, r in enumerate(rasterler):
        for j, k in enumerate(K_IZGARA):
            m = maske(r, k)
            if m.any() and (toplam := ime_kg(r.ppm_m, m, r.piksel_m)) > 0:
                ime[i, j], boy[i, j] = toplam, feret_m(m, r.piksel_m)
    sutun = lambda ad: np.array([t[ad] for t in tuyler])
    return Tablo(ime, boy, sutun("ruzgar_ms"), (sutun("cihaz") == "tan").astype(float),
                 np.array([not r.hazir_maskeli for r in rasterler]),
                 saha_no(sutun("boylam"), sutun("enlem")), sutun("q_kg_h"))


def bant(t: Tablo, i: int, piksel_m: float, ki: int, katsayilar: list[float]) -> np.ndarray:
    """Model A için Monte Carlo: rüzgâr, α, boyda ±1 piksel, eşik komşuluğu ve katlar arası katsayı."""
    rng = np.random.default_rng(2053)
    komsu = [j for j in range(ki - 2, ki + 3) if 0 <= j < len(K_IZGARA) and np.isfinite(t.ime[i, j])]
    j = rng.choice(komsu, MC_N)
    ruzgar = np.clip(rng.normal(t.ruzgar[i], RUZGAR_SAPMA_MS, MC_N), 0.5, None)
    boy = np.maximum(t.boy[i, j] + rng.uniform(-1, 1, MC_N) * piksel_m, piksel_m)
    q = t.ime[i, j] * ruzgar / boy * 3600 * rng.normal(1, ALFA_SAPMA, MC_N) * rng.choice(katsayilar, MC_N)
    return np.percentile(q, [5, 95])


def satirlar(tahmin: dict, t: Tablo, secim=slice(None)) -> list[dict]:
    return [{"name": m, "desc": aciklama, **olcut(tahmin[m][secim], t.q[secim], t.saha[secim])} for m, aciklama in MODELLER.items()]


def main() -> None:
    if not (HAM / "katalog.json").exists():
        sys.exit("Ham veri yok. Önce: python -m tuyolcer.indir")
    katalog = json.loads((HAM / "katalog.json").read_text())
    tuyler = katalog["tuyler"]
    rasterler = [oku(HAM / f"{t['id']}.tif", (t["boylam"], t["enlem"])) for t in tuyler]
    hepsi = tablo_kur(tuyler, rasterler)

    tr = np.array([t["turkiye"] for t in tuyler])
    t_tr, t_dis = hepsi.sec(tr), hepsi.sec(~tr)
    tahmin, katlar, kat_no = capraz_dogrula(t_tr)
    son = egit(t_tr)
    katsayilar = [m.katsayi for m in katlar]

    tr_tuyler = [t for t in tuyler if t["turkiye"]]
    piksel = [r.piksel_m for r, icerde in zip(rasterler, tr) if icerde]
    bantlar = np.array([bant(t_tr, i, piksel[i], katlar[kat_no[i]].ki, katsayilar) for i in range(len(tr_tuyler))])
    icinde = (bantlar[:, 0] <= t_tr.q) & (t_tr.q <= bantlar[:, 1])

    b, g, d, k = SEYMEN_KUTU
    seymen = {}
    for i, t in enumerate(tr_tuyler):
        if b <= t["boylam"] <= d and g <= t["enlem"] <= k:
            seymen[t["id"]] = {
                "q_kg_h": round(tahmin["Model A"][i]), "low": round(bantlar[i, 0]), "high": round(bantlar[i, 1]),
                "provider_kg_h": round(t["q_kg_h"]), "date": t["tarih"],
                "mask": "tuyolcer" if t_tr.kendi_maske[i] else "saglayici"}

    cikti = {
        "limits": SINIRLAR,
        "units": {"mdape": "%", "within30": "%", "q_kg_h": "kg CH4/saat"},
        "models": satirlar(tahmin, t_tr),
        "models_own_mask": satirlar(tahmin, t_tr, t_tr.kendi_maske),
        "models_provider_mask": satirlar(tahmin, t_tr, ~t_tr.kendi_maske),
        "external_test": satirlar(son.tahmin(t_dis), t_dis),
        "segmentation": {
            "method": "medyan + k·σ (MAD) eşiği, 8 komşulu bağlı bileşen, kökene en fazla 8 piksel",
            "k": K_IZGARA[son.ki], "k_by_fold": [K_IZGARA[m.ki] for m in katlar],
            "n_own_mask": int(t_tr.kendi_maske.sum()),
            "n_no_mask": int(np.isnan(tahmin["Model 0"]).sum()),
            **maske_sinamasi(rasterler, K_IZGARA[son.ki]),
        },
        "plumes": seymen,
        "band": {"model": "Model A", "interval": "5-95", "draws": MC_N,
                 "coverage_pct": round(float(icinde.mean()) * 100, 1)},
        "scatter": [{"provider": round(q), "own": round(a), "own_mask": bool(m)}
                    for q, a, m in zip(t_tr.q, tahmin["Model A"], t_tr.kendi_maske) if np.isfinite(a)],
        "calibration": {"coefficient": round(son.katsayi, 3), "by_fold": [round(x, 3) for x in katsayilar],
                        "ridge_exponents": son.ridge_usleri()},
        "dataset": {"n": int(tr.sum()), "sites": len(set(t_tr.saha)), "date": katalog["cekim"][:10],
                    "external_n": int((~tr).sum()), "external_sites": len(set(t_dis.saha)),
                    "external_own_mask": int(t_dis.kendi_maske.sum()),
                    "hidden_not_estimated": katalog["gizli_turkiye"], "source": "Data by Carbon Mapper®"},
    }
    ham = [(t, r) for t, r in zip(tuyler, rasterler) if t["id"] in seymen and not r.hazir_maskeli]
    bolutleme_sekli([r for _, r in sorted(ham, key=lambda c: c[0]["tarih"])], K_IZGARA[son.ki])
    CIKTI.write_text(json.dumps(cikti, ensure_ascii=False, indent=1) + "\n")
    for ad in ("models", "models_own_mask", "models_provider_mask", "external_test"):
        print(ad, *cikti[ad], sep="\n  ")
    print(cikti["segmentation"], cikti["calibration"], cikti["band"], cikti["dataset"], sep="\n")
    for pid, p in seymen.items():
        print(pid, p)


if __name__ == "__main__":
    main()
