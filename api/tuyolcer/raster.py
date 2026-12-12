"""con_tif okuma: metan konsantrasyon rasteri (ppm·m, UTM) ve tüy kökeninin piksel konumu."""
from dataclasses import dataclass
from math import asinh, atan2, atanh, cos, cosh, radians, sin, sinh, sqrt
from pathlib import Path

import numpy as np
import tifffile


@dataclass
class Raster:
    ppm_m: np.ndarray  # geçersiz pikseller 0
    gecerli: np.ndarray
    piksel_m: float
    koken_px: tuple[float, float]  # (sütun, satır)
    hazir_maskeli: bool


def utm(boylam: float, enlem: float, dilim: int) -> tuple[float, float]:
    """WGS84 → UTM kuzey yarıküre (Krüger serisi, milimetre düzeyinde)."""
    a, f, k0 = 6378137.0, 1 / 298.257223563, 0.9996
    n = f / (2 - f)
    A = a / (1 + n) * (1 + n**2 / 4 + n**4 / 64)
    seri = (n / 2 - 2 * n**2 / 3 + 5 * n**3 / 16, 13 * n**2 / 48 - 3 * n**3 / 5, 61 * n**3 / 240)
    s, c = sin(radians(enlem)), 2 * sqrt(n) / (1 + n)
    dl = radians(boylam - (dilim * 6 - 183))
    t = sinh(atanh(s) - c * atanh(c * s))
    xi, eta = atan2(t, cos(dl)), asinh(sin(dl) / sqrt(t * t + cos(dl) ** 2))
    x = eta + sum(k * cos(2 * j * xi) * sinh(2 * j * eta) for j, k in enumerate(seri, 1))
    y = xi + sum(k * sin(2 * j * xi) * cosh(2 * j * eta) for j, k in enumerate(seri, 1))
    return 500_000 + k0 * A * x, k0 * A * y


def oku(yol: Path, koken: tuple[float, float]) -> Raster:
    """Sağlayıcı iki ürün biçimi yayımlıyor; ayıran işaret GDAL_NODATA alanıdır:

    * "0"   (v3, v3a): yalnızca tüy pikselleri dolu, yani sağlayıcının maskesi hazır.
    * "nan" (v3b ve sonrası): köken çevresinde maskesiz daire; maskeyi bizim çıkarmamız gerekir.
    """
    with tifffile.TiffFile(yol) as tif:
        sayfa = tif.pages[0]
        ham = sayfa.asarray().astype(float)
        etiket = {t.name: t.value for t in sayfa.tags.values()}
    piksel = float(etiket["ModelPixelScaleTag"][0])
    x0, y0 = etiket["ModelTiepointTag"][3:5]
    anahtar = np.reshape(etiket["GeoKeyDirectoryTag"], (-1, 4))
    epsg = int(anahtar[anahtar[:, 0] == 3072][0, 3])
    if not 32601 <= epsg <= 32660:
        raise ValueError(f"UTM kuzey bekleniyordu, EPSG:{epsg} geldi")
    x, y = utm(*koken, epsg - 32600)

    gecerli = np.isfinite(ham) & (ham != 0)
    return Raster(
        ppm_m=np.where(gecerli, ham, 0.0),
        gecerli=gecerli,
        piksel_m=piksel,
        koken_px=((x - x0) / piksel, (y0 - y) / piksel),
        hazir_maskeli=str(etiket["GDAL_NODATA"]).strip("\x00 ") == "0",
    )
