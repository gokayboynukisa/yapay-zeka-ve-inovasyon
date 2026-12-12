"""İnce ayarlı U-Net ile tüy maskesi. torch gerekmez, onnxruntime yeter.

`maske(r, k)` ile `bolutle.maske(r, k)` aynı imzayı ve aynı biçimde maskeyi döndürür. Hangi yöntemin
çalışacağını ortam değişkeni seçer:  TUYOLCER_MASKE=esik (varsayılan) | ag
"""
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy import ndimage

from . import bolutle as esik
from .fizik import KIRPMA_M, kokene_uzaklik_m
from .raster import Raster

MODEL = Path(__file__).resolve().parents[2] / "egitim" / "goruntu" / "cikti" / "tuy_unet.onnx"
CIKARIM_KARE = 192  # 2.500 m yarıçap, 30 m pikselde 167 piksel eder; U-Net 32'nin katını ister
Z_ALT, Z_UST = -4.0, 16.0


def normalle(ppm_m: np.ndarray, gecerli: np.ndarray) -> np.ndarray:
    """Sahnenin kendi medyanı ve MAD σ'sı ile ölçekler. Daire dışı 0, yani arka plan düzeyidir."""
    if not gecerli.any():
        return np.zeros(ppm_m.shape, np.float32)
    medyan, sigma = esik.arka_plan(ppm_m[gecerli])
    z = np.clip((ppm_m - medyan) / max(sigma, 1e-6), Z_ALT, Z_UST) / 4
    return np.where(gecerli, z, 0).astype(np.float32)


def kareye(dizi: np.ndarray, koken_px: tuple[float, float], boy: int) -> tuple[np.ndarray, tuple]:
    """Köken ortada kalacak biçimde boy × boy kare keser. İkinci değer, geri yerleştirme dilimleridir."""
    kare = np.zeros((boy, boy), dizi.dtype)
    d_satir, d_sutun = (boy // 2 - int(np.floor(k)) for k in (koken_px[1], koken_px[0]))
    h, w = dizi.shape
    kaynak = (slice(max(0, -d_satir), max(0, min(h, boy - d_satir))),
              slice(max(0, -d_sutun), max(0, min(w, boy - d_sutun))))
    hedef = tuple(slice(s.start + d, s.stop + d) for s, d in zip(kaynak, (d_satir, d_sutun)))
    kare[hedef] = dizi[kaynak]
    return kare, (kaynak, hedef)


@lru_cache(maxsize=2)
def _oturum(yol: str):
    import onnxruntime  # yalnızca ağ seçildiğinde gerekir

    if not Path(yol).exists():
        raise FileNotFoundError(f"Tüy ağı yok: {yol}. Önce egitim/goruntu/egit.py çalıştırılmalı.")
    oturum = onnxruntime.InferenceSession(yol, providers=["CPUExecutionProvider"])
    return oturum, float(oturum.get_modelmeta().custom_metadata_map["esik"])


def olasilik(r: Raster, yol: Path | None = None) -> tuple[np.ndarray, float]:
    """Rasterin her pikseli için tüy olasılığı ve modelle birlikte saklanan karar eşiği."""
    oturum, karar = _oturum(str(yol or os.environ.get("TUYOLCER_AG_YOL") or MODEL))
    gecerli = r.gecerli & (kokene_uzaklik_m(r.ppm_m.shape, r.koken_px, r.piksel_m) <= KIRPMA_M)
    girdi, (kaynak, hedef) = kareye(normalle(r.ppm_m, gecerli), r.koken_px, CIKARIM_KARE)
    logit = oturum.run(None, {"girdi": girdi[None, None]})[0][0, 0]
    sonuc = np.zeros(r.ppm_m.shape)
    sonuc[kaynak] = 1 / (1 + np.exp(-logit[hedef]))
    return np.where(gecerli, sonuc, 0), karar


def koken_kumesi(aday: np.ndarray, r: Raster) -> np.ndarray:
    """Eşik yöntemindeki kuralın aynısı: kökene en fazla 8 piksel uzaktaki en büyük küme."""
    etiketler, n = ndimage.label(aday, esik.SEKIZ_KOMSU)
    if n == 0:
        return np.zeros_like(aday)
    no = np.arange(1, n + 1)
    uzaklik = kokene_uzaklik_m(aday.shape, r.koken_px, r.piksel_m) / r.piksel_m
    boyut = np.bincount(etiketler.ravel(), minlength=n + 1)[1:]
    uygun = (boyut >= esik.EN_AZ_PIKSEL) & (ndimage.minimum(uzaklik, etiketler, no) <= esik.KOKENE_EN_COK_PX)
    if not uygun.any():
        return np.zeros_like(aday)
    return etiketler == no[np.argmax(np.where(uygun, boyut, 0))]


def bolutle_ag(r: Raster, yol: Path | None = None) -> np.ndarray:
    p, karar = olasilik(r, yol)
    return koken_kumesi(p > karar, r)


def maske(r: Raster, k: float) -> np.ndarray:
    """bolutle.maske yerine geçer. Sağlayıcının maskesi hazırsa iki yöntemde de o kullanılır."""
    yontem = os.environ.get("TUYOLCER_MASKE", "esik")
    if yontem not in ("esik", "ag"):
        raise ValueError(f"TUYOLCER_MASKE 'esik' ya da 'ag' olmalı, '{yontem}' geldi")
    if yontem == "esik" or r.hazir_maskeli:
        return esik.maske(r, k)
    return bolutle_ag(r)
