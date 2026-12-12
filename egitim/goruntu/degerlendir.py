"""Ağ, bugünkü eşik yöntemini geçiyor mu? İki yöntem de aynı girdilerle, yalnızca Türkiye tüylerinde sınanır.

    python egitim/goruntu/degerlendir.py [--model yol.onnx]     → modelin yanına degerlendirme.json

1. Yarı sentetik: maskesi bilinen Türkiye tüyü + başka bir Türkiye sahasının gerçek arka planı.
   "keskin" tuyolcer.sinama ile aynı kurulumdur. "haleli" biçimde maskenin dışına yumuşak geçiş eklenir:
   ağ yalnızca yapıştırma kenarını bulmayı öğrendiyse kazancı burada kaybolur.
2. Gerçek ham daireler: maske etiketi yok; aynı fizikle hesaplanan debi sağlayıcının değeriyle karşılaştırılır.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import onnxruntime
from scipy import ndimage
from sklearn.model_selection import GroupKFold

from veri import EN_AZ_KM, HAM, KOK, Tuy, uzaklik_km, yukle
from tuyolcer.ag import MODEL, bolutle_ag
from tuyolcer.bolutle import bolutle
from tuyolcer.fizik import debi_kg_saat, feret_m, ime_kg
from tuyolcer.modeller import KAT, olcut, saha_no
from tuyolcer.raster import Raster
from tuyolcer.sinama import TANAGER_PIKSEL_M, arka_plan_yamasi, birlestir

# Kabul kuralı sonuç görülmeden yazıldı. Üçü birden sağlanmazsa eşik yöntemi kalır.
EN_COK_MEDYAN_KAYBI = 0.01
EN_COK_MDAPE_KAYBI = 1.0  # yüzde puanı


def debi(r: Raster, maske: np.ndarray, ruzgar: float = 1.0) -> float:
    if not maske.any() or (ime := ime_kg(r.ppm_m, maske, r.piksel_m)) <= 0:
        return np.nan
    return debi_kg_saat(ime, feret_m(maske, r.piksel_m), ruzgar)


def hale_ekle(r: Raster, gercek: np.ndarray) -> Raster:
    disari = ndimage.gaussian_filter(np.where(gercek, r.ppm_m, 0), 1.0)
    return Raster(np.where(gercek | ~r.gecerli, r.ppm_m, r.ppm_m + disari), r.gecerli, r.piksel_m, r.koken_px, False)


def puan(bulunan: np.ndarray, gercek: np.ndarray, r: Raster) -> tuple[float, ...]:
    kesisim = (bulunan & gercek).sum()
    hata = abs(debi(r, bulunan) / debi(r, gercek) - 1)
    return (kesisim / (bulunan | gercek).sum(), kesisim / max(bulunan.sum(), 1), kesisim / gercek.sum(),
            100 * (hata if np.isfinite(hata) else 1.0))


def yari_sentetik(tuyler: list[Tuy], yontemler: dict, k: float, haleli: bool) -> dict:
    """Her tüy, onu kapsayan bütün arka planlarda denenir; tüy başına medyan alınır."""
    otuz = [t for t in tuyler if t.raster.piksel_m == TANAGER_PIKSEL_M]
    zeminler = [(t, z) for t in otuz if not t.raster.hazir_maskeli and (z := arka_plan_yamasi(t.raster, k)) is not None]
    satirlar, karsitlik, konum, deneme = {ad: [] for ad in yontemler}, [], [], 0
    for tuy in (t for t in otuz if t.raster.hazir_maskeli):
        puanlar, guc = {ad: [] for ad in yontemler}, []
        for sahibi, zemin in zeminler:
            if uzaklik_km(tuy.konum, sahibi.konum)[0, 0] < EN_AZ_KM or (cift := birlestir(tuy.raster, zemin)) is None:
                continue
            r, gercek = (hale_ekle(*cift) if haleli else cift[0]), cift[1]
            for ad, yontem in yontemler.items():
                puanlar[ad].append(puan(yontem(r), gercek, r))
            zemin_px = zemin.ppm_m[zemin.gecerli]
            guc.append((r.ppm_m[gercek].mean() - np.median(zemin_px)) / zemin_px.std())
        if guc:
            deneme += len(guc)
            karsitlik.append(np.median(guc))
            konum.append(tuy.konum)
            for ad in yontemler:
                satirlar[ad].append(np.median(puanlar[ad], axis=0))

    tablo = {ad: np.array(s) for ad, s in satirlar.items()}
    zayif = np.array(karsitlik) <= np.percentile(karsitlik, 25)
    saha = saha_no(*np.array(konum).T)
    ozet = {"n_tuy": len(konum), "n_saha": len(set(saha)), "n_zemin": len(zeminler), "n_deneme": deneme}
    for ad, t in tablo.items():
        q1, medyan, q3 = np.percentile(t[:, 0], [25, 50, 75])
        ozet[ad] = {"iou_q1": q1, "iou_medyan": medyan, "iou_q3": q3, "kesinlik": np.median(t[:, 1]),
                    "duyarlilik": np.median(t[:, 2]), "debi_mdape": np.median(t[:, 3]),
                    "zayif_ceyrek_iou": np.median(t[zayif, 0]), "zayif_ceyrek_debi_mdape": np.median(t[zayif, 3])}
        ozet[ad] = {a: round(float(v), 3) for a, v in ozet[ad].items()}
    if {"esik", "ag"} <= set(tablo):
        ozet["fark"] = fark_araligi(tablo["ag"][:, 0], tablo["esik"][:, 0], saha)
    return ozet


def fark_araligi(ag: np.ndarray, esik: np.ndarray, saha: np.ndarray) -> dict:
    """Ağ − eşik; %95 aralık, sahalar yeniden örneklenerek bulunur."""
    rng, gruplar = np.random.default_rng(2053), [np.flatnonzero(saha == s) for s in np.unique(saha)]
    secimler = [np.concatenate([gruplar[i] for i in rng.integers(len(gruplar), size=len(gruplar))]) for _ in range(2000)]
    sonuc = {"ag_daha_iyi_pay": round(float(np.mean(ag > esik)), 3)}
    for ad, q in (("medyan", 50), ("q1", 25)):
        dagilim = [np.percentile(ag[s], q) - np.percentile(esik[s], q) for s in secimler]
        sonuc[ad] = round(float(np.percentile(ag, q) - np.percentile(esik, q)), 3)
        sonuc[f"{ad}_ci95"] = [round(float(v), 3) for v in np.percentile(dagilim, [2.5, 97.5])]
    return sonuc


def gercek_ham(tuyler: list[Tuy], yontemler: dict) -> dict:
    """Debi hatası: Model 0 katsayısız; Model A'nın katsayısı, tüyün sahasını görmeyen katlardan gelir."""
    ham = [t for t in tuyler if not t.raster.hazir_maskeli]
    q = np.array([t.kayit["q_kg_h"] for t in ham])
    saha = saha_no(*np.array([t.konum for t in ham]).T)
    ozet = {"n_tuy": len(ham), "n_saha": len(set(saha))}
    for ad, yontem in yontemler.items():
        model0 = np.array([debi(t.raster, yontem(t.raster), t.kayit["ruzgar_ms"]) for t in ham])
        model_a = np.full(len(ham), np.nan)
        for egitim, sinama in GroupKFold(min(KAT, len(set(saha)))).split(q, groups=saha):
            model_a[sinama] = model0[sinama] * np.exp(np.nanmedian(np.log(q[egitim] / model0[egitim])))
        ozet[ad] = {"maske_cikmayan": int(np.isnan(model0).sum()),
                    "model_0": olcut(model0, q, saha), "model_a": olcut(model_a, q, saha)}
    return ozet


def karar_ver(keskin: dict, haleli: dict, ham: dict) -> dict:
    mdape = {ad: ham[ad]["model_a"]["mdape"] for ad in ("esik", "ag")}
    kosullar = {
        "zayıf uçta kazanç (Q1 farkının %95 alt sınırı > 0, iki kurulumda da)":
            min(keskin["fark"]["q1_ci95"][0], haleli["fark"]["q1_ci95"][0]) > 0,
        "medyan örtüşme gerilemiyor (iki kurulumda da)":
            min(keskin["fark"]["medyan"], haleli["fark"]["medyan"]) >= -EN_COK_MEDYAN_KAYBI,
        "gerçek ham dairelerde debi hatası kötüleşmiyor": mdape["ag"] <= mdape["esik"] + EN_COK_MDAPE_KAYBI,
    }
    kazandi = all(kosullar.values())
    return {"kosullar": kosullar, "ag_kazandi": kazandi, "TUYOLCER_MASKE": "ag" if kazandi else "esik"}


def yazdir(rapor: dict) -> None:
    for ad in ("keskin", "haleli"):
        s = rapor["yari_sentetik"][ad]
        print(f"\nYarı sentetik, {ad} ({s['n_tuy']} tüy, {s['n_zemin']} arka plan, {s['n_deneme']} deneme)")
        for yontem in ("esik", "ag"):
            y = s[yontem]
            print(f"  {yontem:5} IoU {y['iou_medyan']:.2f} [{y['iou_q1']:.2f}–{y['iou_q3']:.2f}]  kesinlik {y['kesinlik']:.2f}  "
                  f"duyarlılık {y['duyarlilik']:.2f}  debi MdAPE %{y['debi_mdape']:.1f}  zayıf çeyrek IoU {y['zayif_ceyrek_iou']:.2f}")
        print(f"  fark  {s['fark']}")
    s = rapor["gercek_ham"]
    print(f"\nGerçek ham daireler ({s['n_tuy']} tüy, {s['n_saha']} saha)")
    for yontem in ("esik", "ag"):
        print(f"  {yontem:5} Model 0 %{s[yontem]['model_0']['mdape']} {s[yontem]['model_0']['mdape_ci95']}  "
              f"Model A %{s[yontem]['model_a']['mdape']} {s[yontem]['model_a']['mdape_ci95']}  "
              f"±%30 içinde %{s[yontem]['model_a']['within30']}  maske çıkmayan {s[yontem]['maske_cikmayan']}")
    print()
    for kosul, tamam in rapor["karar"]["kosullar"].items():
        print(f"  [{'evet' if tamam else 'HAYIR'}] {kosul}")
    print("Sonuç:", "ağ eşik yöntemini geçti" if rapor["karar"]["ag_kazandi"] else "ağ geçemedi, eşik yöntemi kalmalı")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, default=MODEL)
    a = p.parse_args()
    if not a.model.exists():
        raise SystemExit(f"Model yok: {a.model}. Önce: python egitim/goruntu/egit.py")
    tuyler = [t for t in yukle(HAM) if t.kayit["turkiye"]]
    k = json.loads((KOK / "data" / "tuyolcer.json").read_text(encoding="utf-8"))["segmentation"]["k"]
    yontemler = {"esik": lambda r: bolutle(r, k), "ag": lambda r: bolutle_ag(r, a.model)}
    sentetik = {ad: yari_sentetik(tuyler, yontemler, k, ad == "haleli") for ad in ("keskin", "haleli")}
    ham = gercek_ham(tuyler, yontemler)
    bilgi = onnxruntime.InferenceSession(str(a.model)).get_modelmeta().custom_metadata_map
    rapor = {"model": bilgi, "esik_k": k, "yari_sentetik": sentetik, "gercek_ham": ham,
             "karar": karar_ver(sentetik["keskin"], sentetik["haleli"], ham)}
    (a.model.parent / "degerlendirme.json").write_text(
        json.dumps(rapor, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if bilgi["tur"] != "tam":
        print(f"DİKKAT: '{bilgi['tur']}' koşusu; aşağıdaki sayılar yayımlanacak model için kullanılamaz.")
    yazdir(rapor)


if __name__ == "__main__":
    main()
