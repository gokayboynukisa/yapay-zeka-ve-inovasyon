"""Eğitim verisi: dünya genelinden metan tüyü rasterleri → data/raw/tuyolcer_dunya (repoya girmez).

    python egitim/goruntu/indir.py               # en çok 3.000 raster, yaklaşık 60 MB
    python egitim/goruntu/indir.py --adet 5      # deneme
    python egitim/goruntu/indir.py --agirlik     # ImageNet ResNet-18 ağırlığı, yaklaşık 45 MB

Anahtar istemez. İmzalı bağlantılar 1 saatte öldüğü için her sayfa listelenir listelenmez indirilir ve
bağlantılar hiçbir dosyaya yazılmaz. Yarıda kesilirse aynı komut kaldığı yerden sürer.
Türkiye ve komşu kutusundaki (tuyolcer.indir.KUTU) hiçbir tüy indirilmez: orası yalnızca sınamadır.
"""
import argparse
import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx
import numpy as np

KOK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KOK / "api"))
from tuyolcer.indir import API, KUTU, nicel_mi  # noqa: E402

HEDEF = KOK / "data" / "raw" / "tuyolcer_dunya"
SAYFA = 100
ES_ZAMANLI = 4
SAHA_BASINA = 8  # tek bir büyük saha kümeyi doldurmasın
MASKELI_SURUM = ("v3", "v3a")  # yalnızca tüy pikselleri dolu; sonraki sürümler ham daire
# Katalog yeniden eskiye sıralı: baştan alınan 3.000 kaydın neredeyse hepsi ham daire olurdu.
PAY = {("atik", "maskeli"): 0.40, ("atik", "ham"): 0.25, ("diger", "maskeli"): 0.20, ("diger", "ham"): 0.15}
LISANS = """Data by Carbon Mapper®
Kaynak: https://data.carbonmapper.org   Koşullar: https://carbonmapper.org/terms
Ticari olmayan kullanım; atıf zorunlu; türetilen veri aynı koşullarla paylaşılır.
Bu verilerle eğitilen model ağırlıkları da aynı sınırla kullanılmalıdır. Çekim tarihi: {tarih}
"""


def getir(istemci: httpx.Client, url: str, **secenek) -> httpx.Response:
    """Sunucu yoğunsa bekleyip yeniden dener."""
    for deneme in range(4):
        try:
            yanit = istemci.get(url, **secenek)
            if yanit.status_code != 429 and yanit.status_code < 500:
                return yanit.raise_for_status()
        except httpx.TransportError:
            pass
        time.sleep(2**deneme)
    raise RuntimeError("katalog yanıt vermiyor; aynı komutla sonra sürdürülebilir")


def sadelestir(k: dict) -> dict:
    boylam, enlem = k["geometry_json"]["coordinates"]
    return {"id": k["plume_id"], "tarih": k["scene_timestamp"][:10], "cihaz": k["instrument"], "sektor": k["sector"],
            "boylam": boylam, "enlem": enlem, "surum": k["emission_version"]}


def kutuda_mi(boylam: float, enlem: float) -> bool:
    bati, guney, dogu, kuzey = KUTU
    return bati <= boylam <= dogu and guney <= enlem <= kuzey


def sinif(kayit: dict) -> tuple[str, str]:
    return ("atik" if kayit["sektor"] == "6A" else "diger", "maskeli" if kayit["surum"] in MASKELI_SURUM else "ham")


def saha_anahtari(kayit: dict) -> tuple:
    return round(kayit["boylam"], 1), round(kayit["enlem"], 1)


def sayfalar(istemci: httpx.Client, sektor: str | None, rng: np.random.Generator):
    """Sayfaları rastgele sırayla verir: tarih ve coğrafya dengeli örneklenir."""
    sorgu = [("plume_gas", "CH4"), ("instruments", "tan"), ("instruments", "emi")]
    sorgu += [("sectors", sektor)] if sektor else []
    toplam = getir(istemci, API, params=[*sorgu, ("limit", 1)]).json()["total_count"]
    for bas in rng.permutation(np.arange(0, toplam, SAYFA)):
        yield getir(istemci, API, params=[*sorgu, ("limit", SAYFA), ("offset", int(bas))]).json()["items"]


def indir(istemci: httpx.Client, hedef: Path, adet: int, tohum: int = 2053) -> Counter:
    hedef.mkdir(parents=True, exist_ok=True)
    (hedef / "LISANS.txt").write_text(LISANS.format(tarih=date.today().isoformat()), encoding="utf-8")
    defter = hedef / "katalog.jsonl"
    var = [json.loads(s) for s in defter.read_text(encoding="utf-8").splitlines()] if defter.exists() else []
    gorulen, sayac, saha = {k["id"] for k in var}, Counter(map(sinif, var)), Counter(map(saha_anahtari, var))
    kota = {s: int(np.ceil(adet * pay)) for s, pay in PAY.items()}
    rng = np.random.default_rng(tohum)

    def eksik(tur: str) -> bool:
        return sum(sayac.values()) < adet and any(sayac[s] < kota[s] for s in kota if s[0] == tur)

    def raster(is_: tuple[dict, str]) -> dict | None:
        kayit, baglanti = is_
        try:
            icerik = getir(istemci, baglanti).content
        except httpx.HTTPStatusError:
            return None
        gecici = hedef / f"{kayit['id']}.part"
        gecici.write_bytes(icerik)
        gecici.rename(hedef / f"{kayit['id']}.tif")
        return kayit

    with ThreadPoolExecutor(ES_ZAMANLI) as havuz, defter.open("a", encoding="utf-8") as f:
        for tur, sektor in (("atik", "6A"), ("diger", None)):
            if not eksik(tur):
                continue
            for sayfa in sayfalar(istemci, sektor, rng):
                isler = []
                for ham in sayfa:
                    if not nicel_mi(ham) or not ham["con_tif"]:
                        continue
                    k = sadelestir(ham)
                    s, yer = sinif(k), saha_anahtari(k)
                    if (s[0] != tur or k["id"] in gorulen or kutuda_mi(k["boylam"], k["enlem"])
                            or sayac[s] >= kota[s] or saha[yer] >= SAHA_BASINA or sum(sayac.values()) >= adet):
                        continue
                    gorulen.add(k["id"])
                    sayac[s] += 1
                    saha[yer] += 1
                    isler.append((k, ham["con_tif"]))
                for (k, _), sonuc in zip(isler, havuz.map(raster, isler)):
                    if sonuc is None:
                        sayac[sinif(k)] -= 1
                    else:
                        f.write(json.dumps(k, ensure_ascii=False) + "\n")
                f.flush()
                print(f"\r{sum(sayac.values())}/{adet}", end="", flush=True)
                if not eksik(tur):
                    break
    print()
    return sayac


def agirlik_indir() -> None:
    """Kodlayıcının ImageNet ağırlığını Hugging Face önbelleğine alır; egit.py ağa çıkmaz."""
    import segmentation_models_pytorch as smp

    smp.encoders.get_encoder("resnet18", weights="imagenet")
    print("ResNet-18 ImageNet ağırlığı önbellekte")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--adet", type=int, default=3000)
    p.add_argument("--hedef", type=Path, default=HEDEF)
    p.add_argument("--agirlik", action="store_true")
    a = p.parse_args()
    if a.agirlik:
        return agirlik_indir()
    with httpx.Client(timeout=90, follow_redirects=True) as istemci:
        sayac = indir(istemci, a.hedef, min(a.adet, 3000))
    for (tur, bicim), n in sorted(sayac.items()):
        print(f"{tur:6} {bicim:8} {n}")


if __name__ == "__main__":
    main()
