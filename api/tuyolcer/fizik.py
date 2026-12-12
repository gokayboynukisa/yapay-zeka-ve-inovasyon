"""Model 0: Carbon Mapper L3/L4 ATBD v3.0.1'deki yayımlanmış IME fiziği, kalibrasyonsuz.

Q = IME · U10 / L,   IME = α · Σ Ω · A
"""
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.distance import pdist

M_CH4_KG_MOL = 0.016043
R_GAZ = 8.314462
BASINC_PA, SICAKLIK_K = 101_325, 288.15  # ATBD standart koşulu; sağlayıcı sahneye özel değer kullanır
KIRPMA_M = 2500


def alfa(basinc_pa: float = BASINC_PA, sicaklik_k: float = SICAKLIK_K) -> float:
    """ppm·m → kg/m² dönüşümü. Standart koşulda 6,785×10⁻⁷."""
    return 1e-6 * M_CH4_KG_MOL * basinc_pa / (R_GAZ * sicaklik_k)


def feret_m(maske: np.ndarray, piksel_m: float) -> float:
    """Maskenin en uzak iki noktası arasındaki mesafe (azami Feret çapı).

    Piksel merkezleri değil köşeleri kullanılır: merkezden ölçmek boyu bir piksel kısaltır
    ve küçük tüylerde Q'yu yaklaşık %10 büyütür.
    """
    y, x = np.nonzero(maske)
    koseler = np.concatenate([np.c_[x + dx, y + dy] for dx in (0, 1) for dy in (0, 1)]).astype(float)
    return float(pdist(koseler[ConvexHull(koseler).vertices]).max() * piksel_m)


def kokene_uzaklik_m(sekil: tuple[int, int], koken_px: tuple[float, float], piksel_m: float) -> np.ndarray:
    satir, sutun = np.indices(sekil)
    return np.hypot(sutun + 0.5 - koken_px[0], satir + 0.5 - koken_px[1]) * piksel_m


def ime_kg(ppm_m: np.ndarray, maske: np.ndarray, piksel_m: float) -> float:
    return float(alfa() * ppm_m[maske].sum() * piksel_m**2)


def debi_kg_saat(ime: float, boy_m: float, ruzgar_ms: float) -> float:
    return ime * ruzgar_ms / boy_m * 3600
