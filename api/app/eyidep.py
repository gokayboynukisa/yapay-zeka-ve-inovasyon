"""E-YİDEP için YSEPA AT1 uyumlu taslak satırlar (Katı Atık Yönetimi, Kapsam I).

Sütunlar YSEPA 2024 v01 aracının 'Atik' sayfasını izler; emisyon sütunları araçtaki gibi ton CO2e'dir.
Uydu değeri envantere girmez, yalnızca tutarlılık kontrolüdür.
"""
from __future__ import annotations

import csv
import io
import json
from statistics import median

from .card import CARD, HOURS_PER_YEAR, constant, tr
from .config import DATA
from .loss import methane_burned_t

YSEPA = json.loads((DATA / "mudahaleler.json").read_text(encoding="utf-8"))["ysepa_at1"]
DURUM = "TASLAK – onay yetkilide"
SAHA_ADI = {"seymen": "Seymen Atık Bertaraf Tesisi, İstanbul", "karabuk": "Karabük düzenli depolama sahası"}

KOLONLAR = [
    "Kod", "K", "Sıra", "EF No", "Sınıf", "Faaliyet", "Açıklama", "Notasyon",
    "Miktar", "Birim", "EF Birimi", "EF CO2", "EF CH4 (CO2e)", "EF N2O", "EF CO2e",
    "Emisyon CO2", "Emisyon CH4 (ton CO2e)", "Emisyon N2O", "Toplam (ton CO2e)",
    "Veri Kalitesi", "Faaliyet Veri Kaynağı",
]


def _satir(sira: int, ef_no: str, miktar: float | None, birim: str, aciklama: str, kaynak: str, kalite: str) -> dict:
    ef = YSEPA["emisyon_faktorleri"][ef_no]
    emisyon = None if miktar is None else round(miktar * ef["ch4_co2e"], 1)
    return {
        "Kod": "AT1", "K": "I", "Sıra": sira, "EF No": int(ef_no),
        "Sınıf": ef["sinif"], "Faaliyet": ef["alt_sinif"], "Açıklama": aciklama,
        "Notasyon": "TE - Tahmin Edilemedi / Bilinmiyor" if miktar is None else "",
        "Miktar": miktar, "Birim": birim, "EF Birimi": ef["birim"],
        "EF CO2": None, "EF CH4 (CO2e)": ef["ch4_co2e"], "EF N2O": None, "EF CO2e": ef["ch4_co2e"],
        "Emisyon CO2": None, "Emisyon CH4 (ton CO2e)": emisyon, "Emisyon N2O": None, "Toplam (ton CO2e)": emisyon,
        "Veri Kalitesi": kalite, "Faaliyet Veri Kaynağı": kaynak,
    }


def _ch4_toplam(atik_t: float, geri_kazanim_t: float | None) -> float:
    return atik_t * YSEPA["emisyon_faktorleri"]["42"]["ch4"] - (geri_kazanim_t or 0.0)


def draft_row(site_id: str) -> dict:
    """Bilinmeyen saha için KeyError."""
    atik = YSEPA["depolanan_atik"][site_id]
    saha = CARD[site_id]
    uretim = (saha.get("brut_uretim_mwh") or {}).get(str(atik["yil"]))
    yakilan = None if uretim is None else methane_burned_t(uretim)
    geri = yakilan and yakilan.mid

    satirlar = [
        _satir(1, "42", atik["ton"], "ton atık", "Depolanan atık", atik["kaynak"],
               "D" if atik["yil"] is None else "O"),  # yılı bilinmeyen tonaj düşük kalitelidir
        _satir(
            2, "43", None if geri is None else round(geri, 1), "ton CH4",
            "Geri kazanım: sayaç verisi yok" if geri is None else "Santral sayacından türetilen yakılan metan",
            "Veri yok; işletmeciden sayaç ve baca kaydı istenir" if geri is None
            else f"İBB açık veri, {atik['yil']} brüt üretimi; motor verimi %{tr(constant('K_ETA') * 100, 0)} (varsayım)",
            "" if geri is None else "O",
        ),
    ]

    ch4 = _ch4_toplam(atik["ton"], geri)
    gwp = constant("K_GWP100")
    toplam = {"ch4_t_yil": round(ch4, 1), "co2e_t_yil": round(ch4 * gwp, 1)}
    if yakilan:
        # Çok gaz yakıldıysa net salım düşüktür; bu yüzden uçlar yer değiştirir.
        toplam["ch4_t_yil_alt"] = round(_ch4_toplam(atik["ton"], yakilan.high), 1)
        toplam["ch4_t_yil_ust"] = round(_ch4_toplam(atik["ton"], yakilan.low), 1)
        for uc in ("alt", "ust"):
            toplam[f"co2e_t_yil_{uc}"] = round(toplam[f"ch4_t_yil_{uc}"] * gwp, 1)

    uyarilar = [atik["uyari"], "İlk YİDEP döngüsünün baz yılı 2025'tir; 2025 tonajı gelince satır yenilenir."]
    if geri is None:
        uyarilar.append("Geri kazanılan metan bilinmediği için toplam brüttür. Sayı modeldir, ölçüm değildir.")
        kiyas = saha["ipcc_tier1_t_yil"]
        uyarilar.append(
            f"Üç model farklı sonuç veriyor (t CH4/yıl): Climate TRACE {tr(saha['climate_trace_t_yil'], 0)}; "
            f"YSEPA {tr(ch4, 0)}; IPCC Tier 1 {tr(kiyas['alt'], 0)}-{tr(kiyas['ust'], 0)}. Ölçüm gerekli."
        )
    else:
        uyarilar.append("Bacada yakılan gaz sayaçta görünmez; geri kazanım bu yüzden alt sınırdır.")
        uyarilar.append(
            f"Bu satır saatte yaklaşık {tr(ch4 / HOURS_PER_YEAR)} t metana karşılık gelir; uydu medyanı "
            f"({tr(median(saha['uydu_kg_saat']) / 1000)} t) bunun üstündedir. Yöntemler farklıdır; saha ölçümü gerekir.")
        uyarilar.append("Çöp gazı elektriği bu satırda değil, 'Enerji_Uretimi' sayfasında raporlanır.")

    if saha.get("uydu_kg_saat"):
        uydu = (f"{saha['uydu_gozlem_gunu']} gözlem günü, {saha['uydu_tespit_gunu']} tespit günü. "
                "Anlık ölçümdür, envantere girmez; yalnızca tutarlılık kontrolüdür.")
    else:
        uydu = "Veri yok: Carbon Mapper kataloğunda bu bölge için tüy kaydı yok."

    return {
        "site_id": site_id, "saha": SAHA_ADI[site_id], "durum": DURUM, "baslik": "YSEPA AT1 uyumlu taslak satır",
        "yil": atik["yil"], "arac": YSEPA["arac"], "kolonlar": KOLONLAR, "satirlar": satirlar, "toplam": toplam,
        "gwp100": gwp, "uydu_tutarlilik": uydu, "uyarilar": uyarilar,
        "kaynaklar": [YSEPA["url"], atik["url"]],
    }


def _hucre(value: object) -> str:
    if value is None:
        return ""
    return str(value).replace(".", ",") if isinstance(value, float) else str(value)


def draft_csv(site_id: str) -> str:
    """Excel'in Türkçe ayarında doğrudan açılır: noktalı virgül ayraç, ondalık virgül, BOM."""
    row = draft_row(site_id)
    out = io.StringIO()
    yaz = csv.writer(out, delimiter=";", lineterminator="\r\n")
    yaz.writerow([row["durum"], row["baslik"], row["saha"], f"Yıl: {row['yil'] or 'belirtilmemiş'}"])
    yaz.writerow(KOLONLAR)
    for satir in row["satirlar"]:
        yaz.writerow([_hucre(satir[k]) for k in KOLONLAR])
    toplam = {"Sınıf": "TOPLAM", "Toplam (ton CO2e)": row["toplam"]["co2e_t_yil"]}
    yaz.writerow([_hucre(toplam.get(k)) for k in KOLONLAR])
    for uyari in row["uyarilar"]:
        yaz.writerow(["Uyarı", uyari])
    return "﻿" + out.getvalue()
