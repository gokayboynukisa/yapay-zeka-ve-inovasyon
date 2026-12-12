"""Görüntü bölütleme: konsantrasyon rasterinden tüy maskesi (eşik + bağlı bileşen)."""
import numpy as np
from scipy import ndimage

from .fizik import KIRPMA_M, kokene_uzaklik_m
from .raster import Raster

EN_AZ_PIKSEL = 3  # ATBD: 3 pikselden küçük kümeler gürültü sayılır
KOKENE_EN_COK_PX = 8  # ATBD: tüy kümesi kökene en fazla 8 piksel uzakta olmalı
SEKIZ_KOMSU = np.ones((3, 3))


def arka_plan(degerler: np.ndarray) -> tuple[float, float]:
    """Sağlam arka plan: medyan ve MAD tabanlı σ. Tüyün kendisi uç değer olduğu için ortalama kullanılmaz."""
    medyan = float(np.median(degerler))
    return medyan, float(1.4826 * np.median(np.abs(degerler - medyan)))


def bolutle(r: Raster, k: float) -> np.ndarray:
    """medyan + k·σ üstündeki pikselleri kümeler, kökene yakın kümelerden en büyüğünü döndürür."""
    uzaklik = kokene_uzaklik_m(r.ppm_m.shape, r.koken_px, r.piksel_m)
    aday = r.gecerli & (uzaklik <= KIRPMA_M)
    medyan, sigma = arka_plan(r.ppm_m[aday])
    etiketler, n = ndimage.label(aday & (r.ppm_m > medyan + k * sigma), SEKIZ_KOMSU)
    if n == 0:
        return np.zeros_like(aday)

    no = np.arange(1, n + 1)
    boyut = ndimage.sum_labels(np.ones_like(uzaklik), etiketler, no)
    yakinlik = ndimage.minimum(uzaklik, etiketler, no) / r.piksel_m
    uygun = (boyut >= EN_AZ_PIKSEL) & (yakinlik <= KOKENE_EN_COK_PX)
    if not uygun.any():
        return np.zeros_like(aday)
    return etiketler == no[np.argmax(np.where(uygun, boyut, 0))]


def maske(r: Raster, k: float) -> np.ndarray:
    """Sağlayıcının maskesi rasterde hazırsa onu, değilse kendi bölütlememizi kullanır."""
    if r.hazir_maskeli:
        return r.gecerli & (kokene_uzaklik_m(r.ppm_m.shape, r.koken_px, r.piksel_m) <= KIRPMA_M)
    return bolutle(r, k)
