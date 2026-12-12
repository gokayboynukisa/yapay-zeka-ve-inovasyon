"""Üç model ve saha-gruplu çapraz doğrulama.

Model 0: ATBD fiziği, katsayısız.   Model A: fizik × tek katsayı.   Model B: Ridge (log uzayında).
Eşik çarpanı k bölütlemenin tek ayarıdır; yalnızca eğitim katlarında seçilir.
"""
from dataclasses import dataclass

import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.stats import spearmanr
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .fizik import debi_kg_saat

K_IZGARA = (0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0)
SAHA_KM = 2.0
KAT = 5
MODELLER = {
    "Model 0": "Yayımlanmış fizik, kalibrasyonsuz",
    "Model A": "Fizik × tek katsayı",
    "Model B": "Ridge: log IME, log L, log U10, cihaz",
}


@dataclass
class Tablo:
    """Satır = tüy. ime ve boy'un sütunları K_IZGARA'ya karşılık gelir; maske çıkmadıysa NaN."""
    ime: np.ndarray
    boy: np.ndarray
    ruzgar: np.ndarray
    tanager: np.ndarray
    kendi_maske: np.ndarray
    saha: np.ndarray
    q: np.ndarray

    def sec(self, satirlar) -> "Tablo":
        return Tablo(*(getattr(self, a)[satirlar] for a in self.__dataclass_fields__))

    def fizik(self, ki: int) -> np.ndarray:
        return debi_kg_saat(self.ime[:, ki], self.boy[:, ki], self.ruzgar)

    def ozellik(self, ki: int) -> np.ndarray:
        return np.c_[np.log(self.ime[:, ki]), np.log(self.boy[:, ki]), np.log(self.ruzgar), self.tanager]


@dataclass
class Egitilmis:
    ki: int
    katsayi: float
    ridge: object

    def tahmin(self, t: Tablo) -> dict[str, np.ndarray]:
        fizik, x = t.fizik(self.ki), t.ozellik(self.ki)
        var = np.isfinite(fizik)
        b = np.full(len(fizik), np.nan)
        if var.any():
            b[var] = np.exp(self.ridge.predict(x[var]))
        return dict(zip(MODELLER, (fizik, fizik * self.katsayi, b)))

    def ridge_usleri(self) -> dict[str, float]:
        """Ridge'in öğrendiği üsler. Fizik IME¹ · L⁻¹ · U¹ der."""
        olcek, ridge = self.ridge[0], self.ridge[-1]
        return dict(zip(("IME", "L", "U10"), (ridge.coef_ / olcek.scale_).round(2).tolist()))


def saha_no(boylam: np.ndarray, enlem: np.ndarray) -> np.ndarray:
    """2 km'den yakın tüy kökenleri zincirleme olarak aynı sahaya yazılır."""
    km = np.c_[boylam * 111.32 * np.cos(np.radians(enlem.mean())), enlem * 110.57]
    return fcluster(linkage(km, "single"), SAHA_KM, "distance")


def _log_katsayi(t: Tablo, ki: int) -> tuple[float, float]:
    """(log katsayı, o katsayıyla kalan medyan mutlak log hata)"""
    fark = np.log(t.q) - np.log(t.fizik(ki))
    merkez = np.nanmedian(fark)
    return merkez, float(np.median(np.nan_to_num(np.abs(fark - merkez), nan=np.inf)))


def egit(t: Tablo) -> Egitilmis:
    kendi = t.sec(t.kendi_maske)  # k yalnızca kendi bölütlediğimiz tüyleri etkiler
    ki = min(range(len(K_IZGARA)), key=lambda i: _log_katsayi(kendi, i)[1])
    var = np.isfinite(t.ime[:, ki])
    ridge = make_pipeline(StandardScaler(), Ridge(alpha=1.0)).fit(t.ozellik(ki)[var], np.log(t.q[var]))
    return Egitilmis(ki, float(np.exp(_log_katsayi(t, ki)[0])), ridge)


def capraz_dogrula(t: Tablo) -> tuple[dict[str, np.ndarray], list[Egitilmis], np.ndarray]:
    """Her tüyün tahmini, o tüyün sahasını hiç görmemiş bir modelden gelir."""
    tahmin = {m: np.full(len(t.q), np.nan) for m in MODELLER}
    katlar, kat_no = [], np.zeros(len(t.q), int)
    for i, (egitim, test) in enumerate(GroupKFold(KAT).split(t.q, groups=t.saha)):
        model = egit(t.sec(egitim))
        for ad, deger in model.tahmin(t.sec(test)).items():
            tahmin[ad][test] = deger
        katlar.append(model)
        kat_no[test] = i
    return tahmin, katlar, kat_no


def olcut(tahmin: np.ndarray, gercek: np.ndarray, saha: np.ndarray) -> dict:
    """Maske çıkarılamayan tüy elenmez: tahmini 0, hatası %100 sayılır. Aralık, sahalar yeniden örneklenerek bulunur."""
    t = np.nan_to_num(tahmin, nan=0.0)
    hata = np.abs(t - gercek) / gercek
    gruplar = [hata[saha == s] for s in np.unique(saha)]
    rng = np.random.default_rng(2053)
    secimler = rng.integers(len(gruplar), size=(2000, len(gruplar)))
    dagilim = [np.median(np.concatenate([gruplar[i] for i in secim])) for secim in secimler]
    yuzde = lambda x: round(float(x) * 100, 1)
    return {"mdape": yuzde(np.median(hata)), "mdape_ci95": [yuzde(x) for x in np.percentile(dagilim, [2.5, 97.5])],
            "within30": yuzde(np.mean(hata <= 0.30)), "spearman": round(float(spearmanr(t, gercek)[0]), 3),
            "n": len(gercek)}
