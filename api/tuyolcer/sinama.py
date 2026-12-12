"""Bölütlemenin sağlayıcı maskesiyle karşılaştırılması (yarı sentetik sınama).

Sağlayıcı, maskesi hazır rasterlerde arka planı silmiş; ham rasterlerde ise maskesini yayımlamamış.
Bu yüzden ikisi birleştirilir: maskesi bilinen gerçek bir tüy, başka sahnelerin gerçek arka planına
yerleştirilir ve bölütlemenin maskeyi geri bulup bulmadığına bakılır.
"""
import numpy as np
from scipy import ndimage

from .bolutle import SEKIZ_KOMSU, bolutle
from .fizik import kokene_uzaklik_m
from .raster import Raster

TANAGER_PIKSEL_M = 30.0


def arka_plan_yamasi(r: Raster, k: float) -> Raster | None:
    """Ham rasterden tüyü çıkarır; boşluğu aynı rasterin dönmüş ya da rastgele arka plan pikselleriyle doldurur.

    Dairenin yarısından azı arka plansa yama güvenilmez sayılır ve None döner.
    """
    tuy = ndimage.binary_dilation(bolutle(r, k), SEKIZ_KOMSU, iterations=2)
    zemin, dolu = np.where(tuy, 0, r.ppm_m), r.gecerli & ~tuy
    if 2 * dolu.sum() < r.gecerli.sum():
        return None
    sonuc, tamam = zemin.copy(), dolu.copy()
    for ceyrek in (1, 2, 3):
        donmus, donmus_dolu = np.rot90(zemin, ceyrek), np.rot90(dolu, ceyrek)
        ekle = r.gecerli & ~tamam & donmus_dolu
        sonuc[ekle], tamam[ekle] = donmus[ekle], True
    bos = r.gecerli & ~tamam
    sonuc[bos] = np.random.default_rng(2053).choice(zemin[dolu], bos.sum())
    return Raster(sonuc, r.gecerli, r.piksel_m, r.koken_px, False)


def birlestir(tuy: Raster, zemin: Raster) -> tuple[Raster, np.ndarray] | None:
    """Tüyü kökenler çakışacak biçimde zemine koyar. Zemin tüyü kapsamıyorsa None."""
    satir, sutun = np.nonzero(tuy.gecerli)
    d_sutun, d_satir = (round(z - t) for z, t in zip(zemin.koken_px, tuy.koken_px))
    sutun2, satir2 = sutun + d_sutun, satir + d_satir
    h, w = zemin.ppm_m.shape
    if min(sutun2.min(), satir2.min()) < 0 or sutun2.max() >= w or satir2.max() >= h:
        return None
    if not zemin.gecerli[satir2, sutun2].all():
        return None

    ppm = zemin.ppm_m.copy()
    gercek = np.zeros((h, w), bool)
    ppm[satir2, sutun2], gercek[satir2, sutun2] = tuy.ppm_m[satir, sutun], True
    # Sağlayıcının ham ürünü de tüyü saran bir daire; aynı kırpma burada da uygulanır.
    uzaklik = kokene_uzaklik_m((h, w), zemin.koken_px, zemin.piksel_m)
    gecerli = zemin.gecerli & (uzaklik <= uzaklik[gercek].max())
    return Raster(np.where(gecerli, ppm, 0), gecerli, zemin.piksel_m, zemin.koken_px, False), gercek


def maske_sinamasi(rasterler: list[Raster], k: float) -> dict:
    """Her maskeli Tanager tüyü onu kapsayan bütün arka planlarda denenir; tüy başına medyan alınır."""
    otuz = [r for r in rasterler if r.piksel_m == TANAGER_PIKSEL_M]
    zeminler = [z for r in otuz if not r.hazir_maskeli and (z := arka_plan_yamasi(r, k)) is not None]
    tuy_basina, deneme = [], 0
    for tuy in (r for r in otuz if r.hazir_maskeli):
        tur = []
        for zemin in zeminler:
            if (cift := birlestir(tuy, zemin)) is None:
                continue
            bulunan, gercek = bolutle(cift[0], k), cift[1]
            kesisim = (bulunan & gercek).sum()
            tur.append((kesisim / (bulunan | gercek).sum(), kesisim / max(bulunan.sum(), 1), kesisim / gercek.sum()))
        if tur:
            deneme += len(tur)
            tuy_basina.append(np.median(tur, axis=0))

    iou, kesinlik, duyarlilik = np.transpose(tuy_basina)
    alt, ust = np.percentile(iou, [25, 75])
    return {"test": "yarı sentetik: maskesi bilinen gerçek tüy + başka sahnenin gerçek arka planı",
            "n_plumes": len(iou), "n_backgrounds": len(zeminler), "n_trials": deneme,
            "iou_median": round(float(np.median(iou)), 2), "iou_q1": round(float(alt), 2), "iou_q3": round(float(ust), 2),
            "precision_median": round(float(np.median(kesinlik)), 2),
            "recall_median": round(float(np.median(duyarlilik)), 2)}
