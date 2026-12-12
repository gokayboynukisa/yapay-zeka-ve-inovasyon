"""docs/tuyolcer_bolutleme.png: Seymen'in ham rasterleri (üst) ve çıkarılan maske (alt)."""
import numpy as np
from PIL import Image
from scipy import ndimage

from .bolutle import maske
from .indir import HAM
from .raster import Raster

SEKIL = HAM.parents[2] / "docs" / "tuyolcer_bolutleme.png"
KENAR = 420
ZEMIN, TUY, CIZGI = (16, 24, 32), np.array([255, 196, 64]), (64, 224, 208)


def _gri(r: Raster) -> np.ndarray:
    tavan = np.percentile(r.ppm_m[r.gecerli], 99)
    ton = np.clip(r.ppm_m / tavan, 0, 1)[..., None]
    return np.where(r.gecerli[..., None], 40 + ton * 215, ZEMIN).astype(np.uint8)


def _buyut(g: np.ndarray) -> np.ndarray:
    return np.array(Image.fromarray(g).resize((KENAR, KENAR), Image.Resampling.NEAREST))


def bolutleme_sekli(rasterler: list[Raster], k: float) -> None:
    sutunlar = []
    for r in rasterler:
        m = maske(r, k)
        ham = _buyut(_gri(r))
        boyali = _gri(r)
        boyali[m] = (boyali[m] / 255 * TUY).astype(np.uint8)
        alt = _buyut(boyali)
        buyuk = np.array(Image.fromarray(m).resize((KENAR, KENAR), Image.Resampling.NEAREST))
        alt[buyuk & ~ndimage.binary_erosion(buyuk, iterations=2)] = CIZGI
        bosluk = np.full((12, KENAR, 3), 255, np.uint8)
        sutunlar += [np.vstack([ham, bosluk, alt]), np.full((2 * KENAR + 12, 12, 3), 255, np.uint8)]
    Image.fromarray(np.hstack(sutunlar[:-1])).save(SEKIL, optimize=True)
