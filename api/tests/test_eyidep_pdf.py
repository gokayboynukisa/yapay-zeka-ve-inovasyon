import csv
import io

import pypdf
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.card import CARD
from app.contracts import Claim, NumRef, OptimizeRequest, WorkOrder
from app.eyidep import KOLONLAR, draft_csv, draft_row
from app.optimize import optimize
from app.pdf import work_order_pdf
from app.routers.eyidep import router

TURKCE = "Ağaçlı şantiye, ılık öğle; İĞDIR ŞÖFÖR ÇÜNKÜ ĞÜŞİÖÇ ğüşıöç"


def test_karabuk_gross_matches_number_card_and_recovery_stays_unknown():
    row = draft_row("karabuk")
    assert row["toplam"]["ch4_t_yil"] == pytest.approx(CARD["karabuk"]["ysepa_at1_t_yil"], rel=0.001)
    geri = row["satirlar"][1]
    assert geri["Miktar"] is None and geri["Toplam (ton CO2e)"] is None and geri["Notasyon"].startswith("TE")
    assert "ch4_t_yil_alt" not in row["toplam"]
    assert any("Ölçüm gerekli" in u for u in row["uyarilar"])
    assert row["yil"] is None and row["satirlar"][0]["Veri Kalitesi"] == "D"


def test_seymen_total_is_waste_minus_metered_recovery():
    row = draft_row("seymen")
    atik, geri = row["satirlar"]
    toplam = row["toplam"]
    assert geri["Toplam (ton CO2e)"] < 0 < atik["Toplam (ton CO2e)"]
    assert toplam["co2e_t_yil"] == pytest.approx(atik["Toplam (ton CO2e)"] + geri["Toplam (ton CO2e)"], rel=0.001)
    assert toplam["ch4_t_yil_alt"] < toplam["ch4_t_yil"] < toplam["ch4_t_yil_ust"]
    assert toplam["co2e_t_yil_alt"] < toplam["co2e_t_yil"] < toplam["co2e_t_yil_ust"]
    assert "envantere girmez" in row["uydu_tutarlilik"]
    assert any("saatte yaklaşık 2,3 t metana" in u and "(5,1 t)" in u for u in row["uyarilar"])


@pytest.mark.parametrize("site_id", ["seymen", "karabuk"])
def test_rows_are_stamped_draft_and_follow_columns(site_id):
    row = draft_row(site_id)
    assert row["durum"].startswith("TASLAK")
    for satir in row["satirlar"]:
        assert list(satir) == KOLONLAR
        assert satir["Kod"] == "AT1" and satir["K"] == "I"


@pytest.mark.parametrize("site_id", ["seymen", "karabuk"])
def test_csv_opens_with_same_columns_everywhere(site_id):
    text = draft_csv(site_id)
    assert text.startswith("﻿TASLAK")
    lines = list(csv.reader(io.StringIO(text.lstrip("﻿")), delimiter=";"))
    assert lines[1] == KOLONLAR
    assert {len(line) for line in lines[1:5]} == {len(KOLONLAR)}


def test_endpoints():
    app = FastAPI()
    app.include_router(router, prefix="/api")
    client = TestClient(app)
    assert client.get("/api/eyidep/karabuk").json()["site_id"] == "karabuk"
    r = client.get("/api/eyidep/seymen.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert client.get("/api/eyidep/yok").status_code == client.get("/api/eyidep/yok.csv").status_code == 404


def pdf_text(wo: WorkOrder) -> tuple[str, pypdf.PdfReader]:
    data = work_order_pdf(wo)
    assert data.startswith(b"%PDF")
    reader = pypdf.PdfReader(io.BytesIO(data))
    return " ".join(" ".join(p.extract_text() for p in reader.pages).split()), reader


def is_emri(**kw) -> WorkOrder:
    base = dict(
        tip="yakalama", saha_id="seymen", saha="Seymen Atık Bertaraf Tesisi, İstanbul", baslik="Yakalama iş emri",
        ozet=Claim(text=TURKCE, refs=[NumRef(tool_call_id="t1", json_path="totals.cost_tl.value")]),
        gerekce=[Claim(text="Darboğaz gaz toplama tarafındadır.", refs=[])],
        uyarilar=["Fiyatlar varsayımdır."], guven="dusuk", tarih="12.12.2026",
    )
    return WorkOrder(**base | kw)


def test_pdf_keeps_turkish_text_stamp_and_signatures():
    plan = optimize(OptimizeRequest(budget_tl=100e6))
    text, reader = pdf_text(is_emri(kalemler=plan.items, toplamlar=plan.totals))
    assert TURKCE in text
    for beklenen in ("TASLAK", "Hazırlayan", "Kontrol eden", "Onaylayan yetkili", "Kaynaklar", "EPA LMOP",
                     "100,0 milyon TL", plan.items[0].name.split()[0]):
        assert beklenen in text
    for page in reader.pages:
        assert "TASLAK" in page.extract_text()
        assert round(float(page.mediabox.width)) == 595 and round(float(page.mediabox.height)) == 842
        fonts = [f.get_object() for f in page["/Resources"]["/Font"].values()]
        assert fonts and all("NotoSans" in f["/BaseFont"] for f in fonts)


def test_measurement_order_has_steps_and_no_money_section():
    text, _ = pdf_text(is_emri(
        tip="olcum", saha_id="karabuk", saha="Karabük", baslik="Ölçüm iş emri",
        olcum_adimlari=["Yüzey emisyon taraması", "Yakma bacası kayıtları"],
    ))
    assert "Ölçüm adımları" in text and "2. Yakma bacası kayıtları" in text
    assert "Toplamlar" not in text and "milyon TL" not in text


def test_pdf_survives_unsupported_glyphs_and_long_text():
    text, reader = pdf_text(is_emri(
        durum="onay bekliyor", gerekce=[Claim(text=f"Uzun gerekçe {i} 😀 " + "ölçüm " * 120, refs=[]) for i in range(12)],
    ))
    assert len(reader.pages) > 1 and "TASLAK – onay bekliyor" in text and "Uzun gerekçe 11" in text
