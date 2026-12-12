"""Eğitim çiftleri: (ham daire görünümlü raster, sağlayıcının maskesi).

Etiket, Carbon Mapper'ın v3/v3a ürününde yayımladığı tüy maskesidir. Yer gerçeği değildir: sağlayıcının
kendi algoritmasının çıktısıdır. O ürünlerde arka plan silinmiş, ham ürünlerde (v3b+) maske yayımlanmamış.
Bu yüzden çift, gerçek bir tüy ile BAŞKA bir sahadaki gerçek arka planın birleştirilmesiyle kurulur.
"""
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import tifffile
from scipy import ndimage

KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KOK / "api"))
from tuyolcer.ag import kareye, normalle  # noqa: E402
from tuyolcer.bolutle import SEKIZ_KOMSU, arka_plan, bolutle  # noqa: E402
from tuyolcer.fizik import KIRPMA_M  # noqa: E402
from tuyolcer.indir import HAM, KUTU  # noqa: E402
from tuyolcer.raster import Raster, oku, utm  # noqa: E402

KARE = 128
ORTA = KARE // 2
HUCRE_DERECE = 5.0  # doğrulama, 5°×5° hücreler (yaklaşık bölge/küçük ülke) halinde ayrılır
EN_AZ_KM = 5.0  # iki küme arasında ve bir tüy ile arka planı arasında en az uzaklık
ZEMIN_K = 1.0  # arka plandan eski tüyü silerken kullanılan eşik
EN_AZ_MASKE, EN_AZ_ZEMIN = 8, 150  # piksel
SATIR, SUTUN = np.indices((KARE, KARE))
UZAKLIK = np.hypot(SATIR - ORTA, SUTUN - ORTA)


@dataclass
class Tuy:
    kayit: dict
    raster: Raster

    @property
    def konum(self) -> tuple[float, float]:
        return self.kayit["boylam"], self.kayit["enlem"]


@dataclass
class Tuval:
    """Köken ortada, 128×128. Tüyde maske = tüy pikselleri; arka planda maske = geçerli pikseller."""
    ppm: np.ndarray
    maske: np.ndarray
    yaricap: float  # tüyde en uzak piksel, arka planda boşluksuz dairenin yarıçapı (piksel)
    konum: tuple[float, float]
    cihaz: str
    sigma: float = 0.0


def oku_dunya(yol: Path, koken: tuple[float, float]) -> Raster:
    """tuyolcer.raster.oku yalnızca kuzey yarıküreyi okur; güneyde yalnızca köken hesabı değişir."""
    if koken[1] >= 0:
        return oku(yol, koken)
    with tifffile.TiffFile(yol) as tif:
        sayfa = tif.pages[0]
        ham = sayfa.asarray().astype(float)
        etiket = {t.name: t.value for t in sayfa.tags.values()}
    anahtar = np.reshape(etiket["GeoKeyDirectoryTag"], (-1, 4))
    epsg = int(anahtar[anahtar[:, 0] == 3072][0, 3])
    guney = 32701 <= epsg <= 32760
    x, y = utm(*koken, epsg - (32700 if guney else 32600))
    piksel = float(etiket["ModelPixelScaleTag"][0])
    x0, y0 = etiket["ModelTiepointTag"][3:5]
    gecerli = np.isfinite(ham) & (ham != 0)
    return Raster(np.where(gecerli, ham, 0.0), gecerli, piksel,
                  ((x - x0) / piksel, (y0 - y - (10_000_000 if guney else 0)) / piksel),
                  str(etiket["GDAL_NODATA"]).strip("\x00 ") == "0")


def yukle(klasor: Path) -> list[Tuy]:
    """Dünya verisi katalog.jsonl, mevcut Türkiye verisi katalog.json kullanır. Okunamayan raster atlanır."""
    if (klasor / "katalog.jsonl").exists():
        kayitlar = [json.loads(s) for s in (klasor / "katalog.jsonl").read_text(encoding="utf-8").splitlines()]
    else:
        kayitlar = json.loads((klasor / "katalog.json").read_text(encoding="utf-8"))["tuyler"]
    tuyler, bozuk = [], 0
    for k in kayitlar:
        try:
            tuyler.append(Tuy(k, oku_dunya(klasor / f"{k['id']}.tif", (k["boylam"], k["enlem"]))))
        except (OSError, ValueError, KeyError, IndexError, tifffile.TiffFileError):
            bozuk += 1
    if bozuk:
        print(f"uyarı: {bozuk} raster okunamadı, atlandı")
    return tuyler


# --- kümelere ayırma ---

def uzaklik_km(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """(n, 2) ve (m, 2) boylam-enlem dizileri arasında büyük daire uzaklığı."""
    a, b = np.radians(np.reshape(a, (-1, 2))), np.radians(np.reshape(b, (-1, 2)))
    d_boylam, d_enlem = (a[:, None, i] - b[None, :, i] for i in (0, 1))
    h = np.sin(d_enlem / 2) ** 2 + np.cos(a[:, None, 1]) * np.cos(b[None, :, 1]) * np.sin(d_boylam / 2) ** 2
    return 2 * 6371 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


def sinama_bolgesi_mi(konum: tuple[float, float]) -> bool:
    """Türkiye'yi ve çevresini kapsayan kutu. İçindeki hiçbir tüy eğitime giremez."""
    bati, guney, dogu, kuzey = KUTU
    return bati <= konum[0] <= dogu and guney <= konum[1] <= kuzey


def ayir(tuyler: list[Tuy], pay: float = 0.15, derece: float = HUCRE_DERECE,
         tohum: int = 2053) -> tuple[list[Tuy], list[Tuy]]:
    """Coğrafi hücreye göre eğitim / doğrulama. Doğrulamaya 5 km'den yakın eğitim tüyü atılır."""
    def hucre(konum: tuple[float, float]) -> tuple[int, int]:
        return int(konum[0] // derece), int(konum[1] // derece)

    hucreler = sorted({hucre(t.konum) for t in tuyler})
    sayi = {h: sum(hucre(t.konum) == h for t in tuyler) for h in hucreler}
    secilen, toplam = set(), 0
    for i in np.random.default_rng(tohum).permutation(len(hucreler)):
        if toplam >= pay * len(tuyler):
            break
        secilen.add(hucreler[i])
        toplam += sayi[hucreler[i]]
    dogrulama = [t for t in tuyler if hucre(t.konum) in secilen]
    egitim = [t for t in tuyler if hucre(t.konum) not in secilen]
    if dogrulama and egitim:
        km = uzaklik_km([t.konum for t in egitim], [t.konum for t in dogrulama]).min(1)
        egitim = [t for t, d in zip(egitim, km) if d >= EN_AZ_KM]
    return egitim, dogrulama


# --- tuvaller ---

def _tuvale(r: Raster) -> tuple[np.ndarray, np.ndarray]:
    ppm, gecerli = kareye(r.ppm_m, r.koken_px, KARE)[0], kareye(r.gecerli, r.koken_px, KARE)[0]
    gecerli &= UZAKLIK * r.piksel_m <= KIRPMA_M
    return np.where(gecerli, ppm, 0), gecerli


def tuy_tuvali(t: Tuy) -> Tuval | None:
    ppm, m = _tuvale(t.raster)
    if m.sum() < EN_AZ_MASKE:
        return None
    return Tuval(ppm.astype(np.float32), m, float(UZAKLIK[m].max()), t.konum, t.kayit["cihaz"])


def zemin_tuvali(t: Tuy) -> Tuval | None:
    """Ham daireden eski tüyü siler, boşluğu dairenin karşı tarafındaki ya da rastgele arka planla doldurur."""
    ppm, gecerli = _tuvale(t.raster)
    kare = Raster(ppm, gecerli, t.raster.piksel_m, (ORTA + 0.5, ORTA + 0.5), False)
    if gecerli.sum() < EN_AZ_ZEMIN:
        return None
    eski = ndimage.binary_dilation(bolutle(kare, ZEMIN_K), SEKIZ_KOMSU, iterations=2)
    dolu = gecerli & ~eski
    if 2 * dolu.sum() < gecerli.sum():
        return None
    sonuc, tamam = np.where(dolu, ppm, 0), dolu.copy()
    for ceyrek in (1, 2, 3):
        donmus, donmus_dolu = np.rot90(np.where(dolu, ppm, 0), ceyrek), np.rot90(dolu, ceyrek)
        ekle = gecerli & ~tamam & donmus_dolu
        sonuc[ekle], tamam[ekle] = donmus[ekle], True
    bos = gecerli & ~tamam
    sonuc[bos] = np.random.default_rng(2053).choice(ppm[dolu], bos.sum())
    ic = float(UZAKLIK[~gecerli].min()) - 1
    return Tuval(sonuc.astype(np.float32), gecerli, ic, t.konum, t.kayit["cihaz"], arka_plan(sonuc[gecerli])[1])


# --- örnek üretimi ---

def yapay_zemin(rng: np.random.Generator, sigma: float, cihaz: str) -> np.ndarray:
    """Gerçek arka plan yetmediğinde: ilişkili Gauss gürültüsü.

    Komşu piksel ilişkisi mevcut 46 arka plandan ölçüldü (%10–90): Tanager 0,34–0,74, EMIT 0,13–0,33.
    Gauss süzgecinin σ'sı ile ilişki ρ arasında ρ = exp(−1 / 4σ²) bağıntısı vardır.
    """
    ro = rng.uniform(0.34, 0.74) if cihaz == "tan" else rng.uniform(0.13, 0.33)
    alan = ndimage.gaussian_filter(rng.standard_normal((KARE, KARE)), np.sqrt(-1 / (4 * np.log(ro))), mode="wrap")
    return alan / alan.std() * sigma


def seritler(rng: np.random.Generator, sigma: float) -> np.ndarray:
    """Dedektör şeridi: uçuş yönüne paralel sabit kaymalar. Mevcut arka planlarda belirgin değil; dayanıklılık için."""
    aci = rng.uniform(0, np.pi)
    sira = np.round(SATIR * np.cos(aci) + SUTUN * np.sin(aci)).astype(int)
    sira -= sira.min()
    return rng.normal(0, rng.uniform(0.1, 0.5) * sigma, sira.max() + 1)[sira]


def _cevir(rng: np.random.Generator, *diziler: np.ndarray) -> list[np.ndarray]:
    ceyrek, ayna = rng.integers(4), rng.random() < 0.5
    cikti = [np.rot90(d, ceyrek) for d in diziler]
    return [d[:, ::-1] for d in cikti] if ayna else cikti


class Uretici:
    """Tüy ve arka plan havuzundan sınırsız eğitim örneği üretir."""

    def __init__(self, tuyler: list[Tuy]):
        self.tuyler = [c for t in tuyler if t.raster.hazir_maskeli and (c := tuy_tuvali(t))]
        self.zeminler = [c for t in tuyler if not t.raster.hazir_maskeli and (c := zemin_tuvali(t))]
        if not self.tuyler:
            raise ValueError("maskesi hazır tüy yok; eğitim çifti kurulamaz")
        self.sigmalar = [z.sigma for z in self.zeminler] or [340.0]  # mevcut arka planların medyanı

    def _zemin(self, rng: np.random.Generator, tuy: Tuval) -> tuple[np.ndarray, np.ndarray, float]:
        uygun = [z for z in self.zeminler if z.cihaz == tuy.cihaz and z.yaricap >= tuy.yaricap]
        if uygun and rng.random() < 0.8:
            z = uygun[rng.integers(len(uygun))]
            if uzaklik_km(tuy.konum, z.konum)[0, 0] >= EN_AZ_KM:
                return (*_cevir(rng, z.ppm, z.maske), z.sigma)
        sigma = self.sigmalar[rng.integers(len(self.sigmalar))]
        return yapay_zemin(rng, sigma, tuy.cihaz), np.ones((KARE, KARE), bool), sigma

    def ornek(self, rng: np.random.Generator, sade: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(normallenmiş girdi, maske, geçerli pikseller). sade=True: bozma yok, doğrulama için."""
        sans = (lambda p: False) if sade else (lambda p: rng.random() < p)
        tuy = self.tuyler[rng.integers(len(self.tuyler))]
        ppm, maske = _cevir(rng, tuy.ppm, tuy.maske)
        zemin, dolu, sigma = self._zemin(rng, tuy)
        medyan = float(np.median(zemin[dolu]))
        fark = zemin - medyan
        if sans(0.5):
            fark = fark * np.exp(rng.uniform(np.log(0.7), np.log(1.4)))
        if sans(0.2):
            fark = fark + seritler(rng, sigma)

        # Zayıf tüyler: derişim ölçeklenir, ölçeklemenin sildiği gürültü geri eklenir.
        olcek = np.exp(rng.uniform(np.log(0.5), np.log(1.3))) if sans(0.5) else 1.0
        tuy_ici = olcek * ppm + np.sqrt(max(0.0, 1 - olcek**2)) * fark
        # Sağlayıcının kestiği kenarda keskin basamak oluşur; ağ onu ezberlemesin diye örneklerin yarısına hale eklenir.
        if rng.random() < 0.5:
            fark = fark + ndimage.gaussian_filter(np.where(maske, olcek * ppm, 0), rng.uniform(0.6, 1.5))
        sonuc = np.where(maske, tuy_ici, medyan + fark)

        # Sağlayıcının dairesi tüyün boyu kadardır. Yarısında büyütülür ki ağ boyu yalnızca daireden okumasın;
        # hepsinde büyütmek küçük ve dolu daireleri eğitimden siliyor, ağ onlarda hiç maske çıkaramıyordu.
        gecerli = dolu & (UZAKLIK <= tuy.yaricap * (rng.uniform(1.0, 1.5) if sans(0.5) else 1.0))
        gecerli |= maske
        return normalle(sonuc, gecerli), maske, gecerli

    def yigin(self, rng: np.random.Generator, adet: int, sade: bool = False) -> tuple[np.ndarray, ...]:
        x, y, g = zip(*(self.ornek(rng, sade) for _ in range(adet)))
        return tuple(np.stack(d)[:, None].astype(np.float32) for d in (x, y, g))
