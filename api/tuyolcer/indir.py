"""Carbon Mapper kataloğundan metan tüylerini ve con_tif rasterlerini data/raw/tuyolcer altına indirir.

Kullanım (api/ içinden):  python -m tuyolcer.indir
İmzalı bağlantılar 1 saatte ölür; bu yüzden listeleme ve indirme aynı koşuda yapılır ve
bağlantılar hiçbir dosyaya yazılmaz. Data by Carbon Mapper®, ticari olmayan kullanım.
"""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import numpy as np

HAM = Path(__file__).resolve().parents[2] / "data" / "raw" / "tuyolcer"
API = "https://api.carbonmapper.org/api/v1/catalog/plumes/annotated"
KUTU = (25.6, 35.8, 44.9, 42.2)  # batı, güney, doğu, kuzey

# Kutu Suriye ve Irak'ın kuzeyini de kapsıyor. Türkiye'nin güney sınırı, 36°D'den itibaren
# yarım derecede bir enlem (geoBoundaries ADM1'den okundu).
SINIR_BOYLAM = np.arange(36.0, 45.0, 0.5)
SINIR_ENLEM = [35.94, 36.23, 36.74, 36.68, 36.83, 36.87, 36.71, 36.71, 36.83,
               37.03, 37.12, 37.08, 37.18, 37.14, 37.34, 37.25, 37.32, 37.10]


def turkiye_mi(boylam: float, enlem: float) -> bool:
    return bool(boylam < 36 or enlem >= np.interp(boylam, SINIR_BOYLAM, SINIR_ENLEM))


def nicel_mi(kayit: dict) -> bool:
    """Yalnızca değeri yayımlanmış üretim dönemi metan tüyleri. Değeri gizli tüye sayı üretilmez."""
    return (kayit["gas"] == "CH4" and kayit["mission_phase"] == "production"
            and kayit["emission_auto"] is not None and not kayit["hide_emission"])


def sadelestir(kayit: dict) -> dict:
    """Bağlantı içermeyen, modelin ihtiyacı kadar kayıt."""
    boylam, enlem = kayit["geometry_json"]["coordinates"]
    return {
        "id": kayit["plume_id"], "tarih": kayit["scene_timestamp"][:10], "cihaz": kayit["instrument"],
        "sektor": kayit["sector"], "boylam": boylam, "enlem": enlem, "turkiye": turkiye_mi(boylam, enlem),
        "q_kg_h": kayit["emission_auto"], "q_belirsizlik": kayit["emission_uncertainty_auto"],
        "ruzgar_ms": kayit["wind_speed_avg_auto"], "surum": kayit["emission_version"],
    }


def listele(istemci: httpx.Client) -> list[dict]:
    # bbox dört ayrı parametre ister; "nearby_items" kutu dışıdır ve okunmaz.
    sorgu = [("bbox", v) for v in KUTU] + [("limit", 1000), ("gas", "CH4")]
    yanit = istemci.get(API, params=sorgu).raise_for_status().json()
    if yanit["bbox_count"] > len(yanit["items"]):
        raise RuntimeError("katalog tek sayfaya sığmadı; sayfalama gerekir")
    return yanit["items"]


def katalog_yaz(kayitlar: list[dict], hedef: Path, cekim: str) -> list[dict]:
    """Nicel kayıtları yazar; gizli değerli tüylerden yalnızca sayı tutulur."""
    tuyler = [sadelestir(k) for k in kayitlar if nicel_mi(k)]
    gizli = sum(k["gas"] == "CH4" and k["emission_auto"] is None and turkiye_mi(*k["geometry_json"]["coordinates"])
                for k in kayitlar)
    hedef.mkdir(parents=True, exist_ok=True)
    (hedef / "katalog.json").write_text(
        json.dumps({"cekim": cekim, "gizli_turkiye": gizli, "tuyler": tuyler}, ensure_ascii=False, indent=1))
    return tuyler


def indir(istemci: httpx.Client, hedef: Path) -> list[dict]:
    """Listeler ve eksik rasterleri hemen indirir; diskte olanı yeniden istemez."""
    kayitlar = listele(istemci)
    tuyler = katalog_yaz(kayitlar, hedef, datetime.now(ZoneInfo("Europe/Istanbul")).isoformat(timespec="minutes"))
    baglanti = {k["plume_id"]: k["con_tif"] for k in kayitlar}
    for t in tuyler:
        dosya = hedef / f"{t['id']}.tif"
        if not dosya.exists():
            dosya.write_bytes(istemci.get(baglanti[t["id"]]).raise_for_status().content)
    return tuyler


def main() -> None:
    with httpx.Client(timeout=60, follow_redirects=True) as istemci:
        tuyler = indir(istemci, HAM)
    print(f"{len(tuyler)} nicel tüy, {sum(t['turkiye'] for t in tuyler)} tanesi Türkiye'de → {HAM}")


if __name__ == "__main__":
    main()
