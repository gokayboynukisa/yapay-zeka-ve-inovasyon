"""Üç tanık: tesis sayacı, uydu tüyleri ve emisyon modeli. Tanıkları yan yana koyar ve uzlaştırır."""
from __future__ import annotations

import json
from functools import lru_cache
from statistics import median

from .card import CARD, ENGINE_AVAILABILITY, HOURS_PER_YEAR, bounds, constant, tr
from .config import DATA
from .contracts import IsEmriTipi, Num, Plume, SiteDetail, SiteSummary, TanikDurum, Witness, YearPoint
from .loss import methane_burned_t

METHANE_RATE = "t CH4/saat"
METHANE_YEAR = "t CH4/yıl"
CLIMATE_TRACE_ASSET = "https://api.climatetrace.org/v6/assets/{}"

EN_AZ_TANIK = 2          # yakalama iş emri için konuşması gereken tanık sayısı
EN_COK_MODEL_FARKI = 2   # varsayım: yöntemler bundan fazla kat ayrışıyorsa modele güvenilmez


def sayac_durumu(uretim: dict[str, float]) -> TanikDurum:
    return "ok" if uretim else "eksik"


def uydu_durumu(tuyler: list[Plume]) -> TanikDurum:
    """Görüntüde tüy olup debisi açıklanmamışsa tanık konuşmuş ama rakam vermemiştir."""
    if any(t.emission_kg_h is not None for t in tuyler):
        return "ok"
    return "dusuk_guven" if tuyler else "eksik"


def model_durumu(degerler: list[Num]) -> TanikDurum:
    """Sahaya özel tahminler birbirini tutuyorsa ok. Uyduyla ayrışması kusur değil, bulgudur."""
    if not degerler:
        return "eksik"
    alt = min(d.value if d.low is None else d.low for d in degerler)
    ust = max(d.value if d.high is None else d.high for d in degerler)
    return "ok" if ust <= EN_COK_MODEL_FARKI * alt else "dusuk_guven"


def is_emri_tipi(witnesses: list[Witness]) -> IsEmriTipi:
    """Sistemin temel kuralı: ikiden az tanık konuşuyorsa para hesabı yapılmaz, ölçüm istenir."""
    return "yakalama" if sum(w.status == "ok" for w in witnesses) >= EN_AZ_TANIK else "olcum"


@lru_cache
def _data(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def _own_estimates() -> dict:
    """TüyÖlçer sonucu ayrı bir adımda üretilir; dosya yoksa tüyler kendi tahminimiz olmadan döner."""
    path = DATA / "tuyolcer.json"
    return json.loads(path.read_text(encoding="utf-8")).get("plumes", {}) if path.exists() else {}


def _plumes(site_id: str) -> list[Plume]:
    own = _own_estimates()
    plumes = []
    for record in _data("plumes.json").get(site_id, []):
        estimate = own.get(record["id"], {})
        plumes.append(Plume(**record, own_estimate_kg_h=estimate.get("q_kg_h"),
                            own_low=estimate.get("low"), own_high=estimate.get("high")))
    return plumes


def seymen_reconciliation() -> dict[str, Num]:
    card = CARD["seymen"]
    gross_2025 = card["brut_uretim_mwh"]["2025"]
    average_mw = gross_2025 / HOURS_PER_YEAR
    capacity = card["S01_isletmedeki_guc_mw"]
    capacity_mw = capacity["deger"]

    captured = methane_burned_t(gross_2025).times(1 / HOURS_PER_YEAR)
    leak = card["savunulabilir_kacak_t_saat"]
    ox_low, ox_high = bounds("K_OX")
    # Örtüde oksitlenen pay uyduya görünmez; üretilen gaza geri eklenir.
    surfaced = leak["deger"] / (1 - constant("K_OX"))
    surfaced_low, surfaced_high = leak["alt"] / (1 - ox_low), leak["ust"] / (1 - ox_high)

    def num(key: str, value: float, unit: str, source: str, low: float | None = None, high: float | None = None,
            confidence: str = "orta") -> Num:
        return Num(id=f"seymen.{key}", value=value, unit=unit, low=low, high=high, confidence=confidence, source=source)

    return {
        "captured_t_h": num("captured_t_h", captured.mid, METHANE_RATE,
                            "2025 brüt sayaç üretimi ÷ (metanın ısıl değeri × motor verimi); bant verim bandıdır",
                            captured.low, captured.high),
        "uncaptured_t_h": num("uncaptured_t_h", leak["deger"], METHANE_RATE,
                              "Nicel uydu ölçümlerinin medyanı; bant savunulabilir aralıktır", leak["alt"], leak["ust"]),
        "generated_t_h": num("generated_t_h", captured.mid + surfaced, METHANE_RATE,
                             "Yakalanan + kaçan ÷ (1 − örtüde oksitlenme)",
                             captured.low + surfaced_low, captured.high + surfaced_high),
        "captured_share": num("captured_share", captured.mid / (captured.mid + surfaced), "oran",
                              "Yakalanan ÷ üretilen; bacada yakılan gaz bilinmediği için dahil değildir",
                              captured.low / (captured.low + surfaced_high),
                              captured.high / (captured.high + surfaced_low)),
        "capacity_factor": num("capacity_factor", average_mw / capacity_mw, "oran",
                               "2025 ortalama güç ÷ işletmedeki güç", confidence="yuksek"),
        "idle_mw": num("idle_mw", capacity_mw - average_mw, "MW",
                       f"İşletmedeki güç − 2025 ortalama güç; {capacity['kaynak']}", confidence="yuksek"),
        "idle_mw_90": num("idle_mw_90", capacity_mw * ENGINE_AVAILABILITY - average_mw, "MW",
                          f"Aynı hesap, motorların %{ENGINE_AVAILABILITY * 100:.0f} kullanılabilir olduğu varsayımıyla"),
    }


def _seymen_witnesses(reconciliation: dict[str, Num], plumes: list[Plume]) -> list[Witness]:
    card = CARD["seymen"]
    sources = _data("meta.json")["kaynaklar"]
    gross = card["brut_uretim_mwh"]
    capacity = card["S01_isletmedeki_guc_mw"]
    ceiling = card["S10_lisans_tavani_mw"]
    captured = reconciliation["captured_t_h"]

    readings = card["uydu_kg_saat"]
    satellite = Num(id="seymen.uydu_medyan", value=median(readings) / 1000, unit=METHANE_RATE,
                    low=min(readings) / 1000, high=max(readings) / 1000, confidence="yuksek",
                    source=f"Carbon Mapper, {len(readings)} nicel ölçümün medyanı; bant en düşük ve en yüksek ölçümdür")
    model = Num(id="seymen.climate_trace", value=card["climate_trace_t_yil"] / HOURS_PER_YEAR, unit=METHANE_RATE,
                confidence="dusuk", source="Climate TRACE 2024 yıllık model değeri ÷ 8.760 saat")
    model_gap = Num(id="seymen.uydu_model_orani", value=satellite.value / model.value, unit="kat", confidence="orta",
                    source="Uydu medyanı ÷ model değeri")
    detected, observed = card["uydu_tespit_gunu"], card["uydu_gozlem_gunu"]

    return [
        Witness(
            key="sayac", title="Tesis sayacı", status=sayac_durumu(gross), value=captured,
            statement=f"2025'te {tr(gross['2025'], 0)} MWh brüt elektrik üretildi; bu, motorlara saatte "
                      f"{tr(captured.low)}–{tr(captured.high)} ton metan girdiği anlamına gelir.",
            details=[
                Num(id="seymen.brut_2025", value=gross["2025"], unit="MWh/yıl", confidence="yuksek",
                    source="İBB tesis tablosu, brüt"),
                Num(id="seymen.brut_2023", value=gross["2023"], unit="MWh/yıl", confidence="yuksek",
                    source="İBB tesis tablosu, brüt"),
                Num(id="seymen.isletmedeki_guc", value=capacity["deger"], unit="MW", confidence=capacity["guven"],
                    source=capacity["kaynak"]),
                Num(id="seymen.lisans_tavani", value=ceiling["deger"], unit="MW", confidence=ceiling["guven"],
                    source=ceiling["kaynak"]),
            ],
            source_url=sources["ibb"]["url"], as_of="2025",
        ),
        Witness(
            key="uydu", title="Uydu tüyleri", status=uydu_durumu(plumes), value=satellite,
            statement=f"Carbon Mapper {observed} gözlem gününün {detected} tanesinde tüy gördü; {len(readings)} nicel "
                      f"ölçümün medyanı saatte {tr(satellite.value)} ton. Bunlar anlık ölçümdür, yıllık envanter değildir.",
            details=[
                Num(id=f"seymen.tuy.{p.id}", value=p.emission_kg_h / 1000, unit=METHANE_RATE,
                    low=(p.emission_kg_h - p.uncertainty_kg_h) / 1000, high=(p.emission_kg_h + p.uncertainty_kg_h) / 1000,
                    confidence="yuksek", source=f"{p.platform}, {p.date}")
                for p in plumes if p.emission_kg_h is not None
            ],
            source_url=sources["carbon_mapper"]["url"], as_of=max(p.date for p in plumes),
        ),
        Witness(
            key="model", title="Emisyon modeli", status=model_durumu([model]), value=model,
            statement=f"Climate TRACE saatte {tr(model.value, 2)} ton hesaplıyor; uydu medyanı bunun "
                      f"{tr(model_gap.value)} katı.",
            details=[
                Num(id="seymen.climate_trace_yil", value=card["climate_trace_t_yil"], unit=METHANE_YEAR,
                    confidence="dusuk", source="Climate TRACE v6, 2024"),
                model_gap,
            ],
            source_url=CLIMATE_TRACE_ASSET.format(46014589), as_of="2024",
        ),
    ]


def _seymen() -> SiteDetail:
    card = CARD["seymen"]
    reconciliation = seymen_reconciliation()
    plumes = _plumes("seymen")
    witnesses = _seymen_witnesses(reconciliation, plumes)
    share = reconciliation["captured_share"]
    gross = card["brut_uretim_mwh"]
    drop = 1 - gross["2025"] / gross["2023"]
    return SiteDetail(
        summary=_detail_summary("seymen", witnesses),
        witnesses=witnesses,
        reconciliation=reconciliation,
        verdict=f"Üç tanık da konuşuyor. Sayaç motora giren gazı, uydu havaya çıkan gazı ölçer. Uydu medyanı yıl boyunca "
                f"geçerliyse (varsayım), üretilen gazın kabaca yarısı (%{tr(share.low * 100, 0)}–{tr(share.high * 100, 0)}) enerjiye dönüşüyor. "
                f"Motorların {tr(reconciliation['idle_mw'].value)} MW'ı boştayken üretim 2023'e göre "
                f"%{tr(drop * 100, 0)} geriledi: veriler darboğazın motorda değil, gaz toplamada olduğuna işaret ediyor.",
        work_order_type=is_emri_tipi(witnesses),
        plumes=plumes,
        production=[
            YearPoint(year=int(year), gross_mwh=value, net_mwh=card["net_uretim_mwh"].get(year),
                      capacity_mw=card["isletmedeki_guc_yillik_mw"].get(year))
            for year, value in gross.items()
        ],
        polygon=_data("sites.json")["polygons"]["seymen"],
    )


def _karabuk() -> SiteDetail:
    card = CARD["karabuk"]
    site = site_record("karabuk")
    sources = _data("meta.json")["kaynaklar"]
    tier1 = card["ipcc_tier1_t_yil"]
    models = [
        Num(id="karabuk.climate_trace", value=card["climate_trace_t_yil"], unit=METHANE_YEAR, confidence="dusuk",
            source="Climate TRACE 2024, bölgedeki iki saha toplamı"),
        Num(id="karabuk.ysepa_at1", value=card["ysepa_at1_t_yil"], unit=METHANE_YEAR, confidence="dusuk",
            source="YSEPA AT1 emisyon faktörü × il atık miktarı; atığın tamamının bu sahaya gittiği varsayılır"),
        Num(id="karabuk.ipcc_tier1", value=(tier1["alt"] + tier1["ust"]) / 2, unit=METHANE_YEAR, low=tier1["alt"],
            high=tier1["ust"], confidence="dusuk",
            source="IPCC Tier 1 denge yaklaşımı; sonuç tek sayı değil, banttır"),
    ]
    spread = tier1["ust"] / card["climate_trace_t_yil"]
    witnesses = [
        Witness(key="sayac", title="Tesis sayacı", status=sayac_durumu(card["sayac"] or {}),
                statement="Sahanın gaz ya da elektrik sayacına ait kamuya açık veri yok."),
        Witness(key="uydu", title="Uydu tüyleri", status=uydu_durumu(_plumes("karabuk")),
                statement=f"Carbon Mapper kataloğunda bu bölge için tüy kaydı yok; bölge yalnızca {card['uydu_goruntuleme']} kez "
                          "görüntülendi. Bu, sahada kaçak olmadığı anlamına gelmez.",
                details=[
                    Num(id="karabuk.tuy_sayisi", value=card["uydu_tuy_sayisi"], unit="tüy", confidence="yuksek",
                        source="Carbon Mapper kataloğu"),
                    Num(id="karabuk.goruntuleme", value=card["uydu_goruntuleme"], unit="görüntüleme",
                        confidence="yuksek", source="Carbon Mapper sahne kataloğu"),
                ],
                source_url=sources["carbon_mapper"]["url"], as_of=_data("meta.json")["cekim"][:10]),
        Witness(key="model", title="Emisyon modeli", status=model_durumu(models),
                statement=f"Üç yöntem yılda {tr(models[0].value, 0)}, {tr(models[1].value, 0)} ve "
                          f"{tr(tier1['alt'], 0)}–{tr(tier1['ust'], 0)} ton metan diyor; aralarında {tr(spread, 0)} kata "
                          f"varan fark var. {site['location_note']}",
                details=models, source_url=CLIMATE_TRACE_ASSET.format(46011941), as_of="2024"),
    ]
    return SiteDetail(
        summary=_detail_summary("karabuk", witnesses),
        witnesses=witnesses,
        reconciliation={},
        verdict="Karabük'te sayaç ve uydu tanığı yok, modeller de birbirini tutmuyor. Bu veriyle TL ya da tCO2e açığı "
                "hesaplanmaz; doğru ilk adım ölçüm iş emridir.",
        work_order_type=is_emri_tipi(witnesses),
    )


DETAILS = {"seymen": _seymen, "karabuk": _karabuk}


def site_record(site_id: str) -> dict:
    return next(site for site in _data("sites.json")["sites"] if site["id"] == site_id)


def _summary(record: dict, witness_count: int, has_detail: bool) -> SiteSummary:
    fields = {key: record[key] for key in SiteSummary.model_fields if key in record}
    return SiteSummary(**fields, witness_count=witness_count, has_detail=has_detail)


def _detail_summary(site_id: str, witnesses: list[Witness]) -> SiteSummary:
    return _summary(site_record(site_id), sum(w.status == "ok" for w in witnesses), has_detail=True)


def list_sites() -> list[SiteSummary]:
    summaries = []
    for record in _data("sites.json")["sites"]:
        if record["id"] in DETAILS:
            summaries.append(get_site(record["id"]).summary)
        else:
            # Ayrıntısı işlenmemiş sahada tek tanık, nicel değeri varsa, uydudur.
            summaries.append(_summary(record, int(record["emission_t_h"] is not None), has_detail=False))
    return summaries


def get_site(site_id: str) -> SiteDetail:
    """Ayrıntısı işlenmemiş ya da bilinmeyen saha için KeyError."""
    return DETAILS[site_id]()
