"""Açık veri anlık görüntüsü: canlı kaynaklardan data/ altına küçük, türetilmiş JSON ve PNG yazar.

Çalıştırma:  .venv/bin/python scripts/snapshot.py

Ham yanıtlar data/raw altına iner (git dışında). Rakam kartındaki değerler canlı kaynakla
karşılaştırılır; sonuç data/meta.json içindeki "denetim" listesine yazılır.
"""
from __future__ import annotations

import io
import json
import math
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import openpyxl
from PIL import Image

DATA = Path(__file__).resolve().parents[1] / "data"
RAW = DATA / "raw"
PLUMES = DATA / "plumes"

CARBON_MAPPER = "https://api.carbonmapper.org/api/v1/catalog"
CLIMATE_TRACE = "https://api.climatetrace.org/v6/assets"
OSM_WAY = "https://api.openstreetmap.org/api/0.6/way/150290579"
IBB_DATASET = "https://data.ibb.gov.tr/dataset/ibb-mudurlukleri-enerji-uretim-bilgisi"
IBB_XLSX = (
    "https://data.ibb.gov.tr/dataset/d5581c7f-a352-468a-acc7-ad568bce25be/resource/"
    "97d4cb7f-f792-4e3b-84de-765fc5e73fe5/download/ibb-mudurlukleri-elektrik-enerjisi-uretim-miktarlar_aym-1.xlsx"
)

# Batı, güney, doğu, kuzey
BBOX_TR = (25.6, 35.8, 44.9, 42.2)
BBOX_SEYMEN = (28.08, 41.17, 28.21, 41.26)
BBOX_KARABUK = (32.55, 41.10, 32.75, 41.25)

CT_SEYMEN = [46014589]
CT_KARABUK = [46013776, 46011941]

# Carbon Mapper kaynakları adsızdır; adlar OSM, Climate TRACE ve Nominatim'den eşlendi.
SITE_NAMES = [
    ("seymen", "Seymen Atık Bertaraf Tesisi", "İstanbul", 41.2152, 28.1472),
    ("komurcuoda", "Kömürcüoda Atık Bertaraf Tesisi", "İstanbul", 41.1466, 29.3662),
    ("yenikent", "Yenikent Katı Atık Depolama Alanı", "Bursa", 40.2627, 28.9710),
    ("harmandali", "Harmandalı Depolama Sahası", "İzmir", 38.5311, 27.0661),
    ("izaydas", "İZAYDAŞ Depolama Sahası", "Kocaeli", 40.7855, 30.0195),
    ("ankara-bati", "Ankara Batı Depolama Sahası (Gökler)", "Ankara", 39.9516, 32.4599),
    ("odayeri", "Odayeri Depolama Sahası", "İstanbul", 41.2178, 28.8548),
    ("sofulu", "Sofulu Çöp Arıtma Tesisi", "Adana", 37.0550, 35.3992),
    ("kizilli", "Kızıllı Depolama Sahası", "Antalya", 37.1020, 30.7510),
    ("konya-karatay", "Karatay Atık Sahası (Saraçoğlu)", "Konya", 37.7411, 32.6114),
    ("eskisehir-odunpazari", "Odunpazarı Atık Sahası (Ihlamurkent)", "Eskişehir", 39.7049, 30.5400),
    ("kayseri-bogazkopru", "Kocasinan Atık Sahası (Boğazköprü)", "Kayseri", 38.7810, 35.3120),
    ("manisa-yunusemre", "Yunusemre Atık Sahası (Uzunburun)", "Manisa", 38.6332, 27.2379),
    ("nigde-merkez", "Niğde Merkez Atık Sahası (Nar)", "Niğde", 37.9410, 34.7272),
    ("gaziantep-oguzeli", "Oğuzeli Atık Sahası (Körkün)", "Gaziantep", 36.9862, 37.4026),
    ("denizli", "Denizli Katı Atık Düzenli Depolama Sahası", "Denizli", 37.8616, 29.0534),
    ("aydin-kusadasi", "Kuşadası Atık Sahası (Yaylaköy)", "Aydın", 37.8076, 27.3410),
    ("mardin-yesilli", "Yeşilli Atık Sahası (Zeytinlik)", "Mardin", 37.2195, 40.8231),
    ("samsun-ilkadim", "İlkadım Atık Sahası (Gürgendağ)", "Samsun", 41.2442, 36.2156),
    ("elazig-merkez", "Elazığ Merkez Atık Sahası (Çöteli)", "Elazığ", 38.7510, 38.9927),
    ("batman-merkez", "Batman Merkez Atık Sahası (Yolveren)", "Batman", 37.8020, 41.2577),
    ("kayseri-molu", "Kocasinan Atık Sahası (Molu)", "Kayseri", 38.7880, 35.3278),
    ("samsun-carsamba", "Çarşamba Atık Sahası (Şenyurt)", "Samsun", 41.1707, 36.6886),
    ("mamak", "Mamak Atık Sahası", "Ankara", 39.8791, 32.9298),
    ("kahramanmaras-onikisubat", "Onikişubat Atık Sahası (Kürtül)", "Kahramanmaraş", 37.6558, 36.7036),
]
NAME_MATCH_KM = 1.0
NEAR_BLACK = 8

http = httpx.Client(timeout=60, follow_redirects=True)


def fetch_json(url: str, raw_name: str, params: list[tuple[str, object]] | None = None) -> dict:
    response = http.get(url, params=params)
    response.raise_for_status()
    body = response.json()
    (RAW / raw_name).write_text(json.dumps(without_signatures(body), ensure_ascii=False), encoding="utf-8")
    return body


def without_signatures(value):
    """Görsel bağlantıları bir saatlik imza taşır; imza hiçbir dosyaya yazılmaz."""
    if isinstance(value, str):
        return value.split("?")[0]
    if isinstance(value, dict):
        return {k: without_signatures(v) for k, v in value.items()}
    if isinstance(value, list):
        return [without_signatures(v) for v in value]
    return value


def bbox_params(bbox: tuple[float, float, float, float]) -> list[tuple[str, object]]:
    return [("bbox", edge) for edge in bbox]


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    dy = (lat2 - lat1) * 111.2
    dx = (lon2 - lon1) * 111.2 * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, dy)


def site_identity(lat: float, lon: float) -> tuple[str, str, str]:
    nearest = min(SITE_NAMES, key=lambda s: distance_km(lat, lon, s[3], s[4]))
    if distance_km(lat, lon, nearest[3], nearest[4]) <= NAME_MATCH_KM:
        return nearest[:3]
    return f"kaynak-{lat:.3f}-{lon:.3f}", "Adı doğrulanmamış atık sahası", "bilinmiyor"


def national_sites() -> list[dict]:
    body = fetch_json(
        f"{CARBON_MAPPER}/sources.geojson",
        "cm_sources_tr.json",
        bbox_params(BBOX_TR) + [("sectors", "6A"), ("plume_gas", "CH4")],
    )
    sites = []
    for feature in body["features"]:
        props = feature["properties"]
        if props["country_iso"] != "TUR":
            continue
        lon, lat = feature["geometry"]["coordinates"]
        site_id, name, province = site_identity(lat, lon)
        rate = props["emission_auto"]
        sites.append({
            "id": site_id,
            "name": name,
            "province": province,
            "lon": round(lon, 5),
            "lat": round(lat, 5),
            "emission_t_h": round(rate / 1000, 3) if rate else None,
            "detections": props["detection_date_count"],
            "observations": props["observation_date_count"],
            "first_detection": props["timestamp_min"],
            "last_detection": props["timestamp_max"],
        })
    return sorted(sites, key=lambda s: -(s["emission_t_h"] or 0))


def karabuk_site() -> dict:
    plumes = fetch_json(f"{CARBON_MAPPER}/plumes/annotated", "cm_plumes_karabuk.json",
                        bbox_params(BBOX_KARABUK) + [("limit", 1000)])
    scenes = fetch_json(f"{CARBON_MAPPER}/scenes/annotated", "cm_scenes_karabuk.json",
                        bbox_params(BBOX_KARABUK) + [("limit", 1000)])
    return {
        "id": "karabuk",
        "name": "Karabük – KAR-ÇEV Kaleköy",
        "province": "Karabük",
        "lon": 32.6423,
        "lat": 41.1227,
        "emission_t_h": None,
        "detections": len(plumes["items"]),
        "observations": len(scenes["items"]),
        "first_detection": None,
        "last_detection": None,
        "location_note": "Tesis, Karabük Çevre Durum Raporu'nda geçiyor; haritadaki noktanın bu tesis olduğu doğrulanmadı.",
    }


def transparent_plume(png: bytes) -> Image.Image:
    """plume.png alfa kanalı taşımaz; tüy dışındaki siyah zemini şeffaf yapar."""
    rgb = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    alpha = np.where(rgb.max(axis=2) <= NEAR_BLACK, 0, 255).astype(np.uint8)
    return Image.fromarray(np.dstack([rgb, alpha]))


def seymen_plumes() -> list[dict]:
    body = fetch_json(f"{CARBON_MAPPER}/plumes/annotated", "cm_plumes_seymen.json",
                      bbox_params(BBOX_SEYMEN) + [("plume_gas", "CH4"), ("limit", 1000)])
    plumes = []
    for item in body["items"]:  # nearby_items kutunun dışındadır, kullanılmaz
        if item["gas"] != "CH4":
            continue
        plume_id = item["plume_id"]
        transparent_plume(http.get(item["plume_png"]).raise_for_status().content).save(
            PLUMES / f"{plume_id}.png", optimize=True)
        scene = http.get(item["rgb_png"]).raise_for_status().content
        Image.open(io.BytesIO(scene)).save(PLUMES / f"{plume_id}_sahne.png", optimize=True)

        hidden = item["hide_emission"] or item["emission_auto"] is None
        plumes.append({
            "id": plume_id,
            "date": item["scene_timestamp"][:10],
            "platform": "EMIT (ISS)" if item["instrument"] == "emi" else "Tanager-1",
            "emission_kg_h": None if hidden else round(item["emission_auto"], 1),
            "uncertainty_kg_h": None if hidden else round(item["emission_uncertainty_auto"], 1),
            "wind_ms": round(item["wind_speed_avg_auto"], 2),
            "origin": [round(c, 6) for c in item["geometry_json"]["coordinates"]],
            "bounds": [round(c, 6) for c in item["plume_bounds"]],
            "image": f"/plumes/{plume_id}.png",
            "scene_image": f"/plumes/{plume_id}_sahne.png",
        })
    return sorted(plumes, key=lambda p: p["date"], reverse=True)


def seymen_polygon() -> dict:
    elements = fetch_json(f"{OSM_WAY}/full.json", "osm_seymen.json")["elements"]
    nodes = {e["id"]: [e["lon"], e["lat"]] for e in elements if e["type"] == "node"}
    way = next(e for e in elements if e["type"] == "way")
    return {
        "type": "Feature",
        "properties": {"name": way["tags"]["name"], "osm_way": way["id"], "attribution": "© OpenStreetMap katkıcıları"},
        "geometry": {"type": "Polygon", "coordinates": [[nodes[n] for n in way["nodes"]]]},
    }


def climate_trace_ch4_t(asset_ids: list[int], year: int = 2024) -> float:
    total = 0.0
    for asset_id in asset_ids:
        details = fetch_json(f"{CLIMATE_TRACE}/{asset_id}", f"ct_{asset_id}.json")["EmissionsDetails"]
        total += next(d["EmissionsQuantity"] for d in details if d["Gas"] == "ch4" and d["Year"] == year)
    return total


def ibb_gross_mwh() -> dict[str, float]:
    content = http.get(IBB_XLSX).raise_for_status().content
    (RAW / "ibb_tesisler.xlsx").write_bytes(content)
    sheet = openpyxl.load_workbook(io.BytesIO(content), read_only=True).active
    row = next(r for r in sheet.iter_rows(values_only=True) if r[1] and r[1].startswith("Seymen Enerji"))
    return {str(year): kwh / 1000 for year, kwh in zip(range(2021, 2026), row[3:8])}


def audit(sites: list[dict], plumes: list[dict]) -> list[dict]:
    """Rakam kartını canlı kaynakla karşılaştırır; kartı değiştirmez."""
    card = json.loads((DATA / "rakam_karti.json").read_text(encoding="utf-8"))
    karabuk = next(s for s in sites if s["id"] == "karabuk")
    seymen = next(s for s in sites if s["id"] == "seymen")
    quantified = sorted(int(p["emission_kg_h"] + 0.5) for p in plumes if p["emission_kg_h"] is not None)
    pairs = [
        ("Seymen nicel tüy değerleri (kg/saat)", sorted(card["seymen"]["uydu_kg_saat"]), quantified),
        ("Seymen tespit / gözlem günü", [card["seymen"]["uydu_tespit_gunu"], card["seymen"]["uydu_gozlem_gunu"]],
         [seymen["detections"], seymen["observations"]]),
        ("Seymen Climate TRACE 2024 (t CH4/yıl)", card["seymen"]["climate_trace_t_yil"],
         round(climate_trace_ch4_t(CT_SEYMEN))),
        ("Karabük Climate TRACE 2024 (t CH4/yıl)", card["karabuk"]["climate_trace_t_yil"],
         round(climate_trace_ch4_t(CT_KARABUK))),
        ("Karabük tüy / görüntüleme", [card["karabuk"]["uydu_tuy_sayisi"], card["karabuk"]["uydu_goruntuleme"]],
         [karabuk["detections"], karabuk["observations"]]),
        ("Seymen brüt üretim (GWh)", [round(v / 1000, 1) for v in card["seymen"]["brut_uretim_mwh"].values()],
         [round(v / 1000, 1) for v in ibb_gross_mwh().values()]),
    ]
    return [{"ad": name, "kart": expected, "canli": live, "uyumlu": expected == live} for name, expected, live in pairs]


def write_json(name: str, body: object) -> None:
    (DATA / name).write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    PLUMES.mkdir(parents=True, exist_ok=True)
    taken_at = datetime.now(ZoneInfo("Europe/Istanbul")).isoformat(timespec="minutes")

    sites = national_sites() + [karabuk_site()]
    plumes = seymen_plumes()
    checks = audit(sites, plumes)

    write_json("sites.json", {"sites": sites, "polygons": {"seymen": seymen_polygon()}})
    write_json("plumes.json", {"seymen": plumes})
    write_json("meta.json", {
        "cekim": taken_at,
        "not": "emission_t_h, Carbon Mapper'ın kalıcılık ağırlıklı kaynak değeridir; yıllık envanter değildir.",
        "kaynaklar": {
            "carbon_mapper": {"ad": "Data by Carbon Mapper®", "url": "https://data.carbonmapper.org", "lisans": "Ticari olmayan kullanım, atıf, aynı koşullarla paylaşım"},
            "climate_trace": {"ad": "Climate TRACE", "url": "https://climatetrace.org", "lisans": "CC BY 4.0"},
            "osm": {"ad": "© OpenStreetMap katkıcıları", "url": "https://www.openstreetmap.org/way/150290579", "lisans": "ODbL 1.0"},
            "ibb": {"ad": "İBB Açık Veri Portalı", "url": IBB_DATASET, "lisans": "İBB Açık Veri Lisansı"},
        },
        "denetim": checks,
    })

    print(f"{len(sites)} saha, {len(plumes)} Seymen tüyü, çekim {taken_at}")
    for check in checks:
        print("  uyumlu " if check["uyumlu"] else "  FARKLI ", check["ad"], check["kart"], "|", check["canli"])


if __name__ == "__main__":
    main()
