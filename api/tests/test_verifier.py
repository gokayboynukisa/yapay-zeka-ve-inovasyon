"""Doğrulayıcı, jürinin sahnede deneyeceği bozmalara karşı burada sınanır."""
import copy
import time

import pytest

from app.agent.sayilar import sayilari_bul, tr_para, tr_sayi, yaziyla_yazilmis
from app.agent.verifier import TASLAK, verify
from app.contracts import Claim, NumRef, PlanItem, WorkOrder


def num(value, unit, low=None, high=None):
    return {"id": "x", "value": value, "unit": unit, "low": low, "high": high, "confidence": "orta", "source": ""}


CIKTILAR = {
    "t1": {
        "work_order_type": "yakalama",
        "witnesses": [{"statement": "Medyan saatte 5,1 ton; 6 ölçüm."}],
        "reconciliation": {"captured_t_h": num(5.113, "t CH4/saat", 4.333, 5.965), "capacity_factor": num(0.567, "oran")},
        "production": [{"year": 2023, "gross_mwh": 256939.5}],
    },
    "t2": {"scenario": "geri_donus_2023", "results": {"net_tl": num(44_655_063.6, "TL/yıl"), "co2e_t": num(199_186, "t CO2e/yıl", 199_186, 221_318),
                       "households": num(20_366.4, "mesken")}},
    "t3": {"items": [{"code": "M2", "name": "Yatay kollektör", "cost_tl": 21_098_605.0, "captured_t_h": 0.2824,
                      "quantity": "1 iş paketi, 6,8 ha", "assumption": True}],
           "totals": {"cost_tl": num(21_098_605.0, "TL")}},
    "t5": {"kurul": {"son_tarih": "31.12.2026"}},
    "t4": {"hits": [{"page": 7, "passage": "Atık Miktarı (ton/ay) ~4500 ton/ay"}]},
}
TUM_REFLER = ["t1:reconciliation.captured_t_h", "t1:reconciliation.capacity_factor.value", "t2:results.net_tl",
              "t2:results.co2e_t", "t2:results.households", "t4:hits[0].passage"]


def refler(*yollar):
    return [NumRef(tool_call_id=y.split(":")[0], json_path=y.split(":")[1]) for y in yollar]


def is_emri(metin="Motora 5,11 t CH₄/saat metan giriyor.", yollar=TUM_REFLER, **ek):
    alanlar = dict(tip="yakalama", saha_id="seymen", saha="Seymen", baslik="Toplama iş emri",
                   ozet=Claim(text=metin, refs=refler(*yollar)), gerekce=[], guven="orta", durum=TASLAK,
                   kalemler=[PlanItem(**CIKTILAR["t3"]["items"][0])], toplamlar=copy.deepcopy(CIKTILAR["t3"]["totals"]))
    return WorkOrder(**(alanlar | ek))


@pytest.mark.parametrize("metin", [
    "Motora 5,11 (4,33–5,97) t CH₄/saat metan giriyor.",
    "Saatte 5,1 ton metan motora giriyor; kapasite faktörü %57.",
    "Kapasite faktörü yüzde 56,7.",
    "Net gelir 44,7 milyon TL/yıl, yaklaşık 45 milyon TL.",
    "Net gelir 44.655.064 TL.",
    "199–221 bin t CO₂e önlenir.",
    "Yaklaşık 20.400 meskenin tüketimi.",
    "Düz yazım da okunur: 5.11 t/saat ve 0.567.",
    "31.12.2026 tarihine, yani 31 Aralık 2026 gününe kadar; 2023 düzeyine dönüş.",
    "1. Adım: sayaç okunur.\n2. Adım: CH4 ve CO2e yazılır, J420 motoru anılır.",
    "Plan (s. 7) ayda 4.500 ton/ay atık veriyor.",
    "Rakamsız cümle.",
    "Tier 1 ve Tanager-1 birer addır; üç yöntem yılda bir kez, bir binada denendi.",
])
def test_kaynakli_rakam_gecer(metin):
    sonuc = verify(is_emri(metin), CIKTILAR)
    assert sonuc.ok, sonuc.issues


@pytest.mark.parametrize("metin, rakam", [
    ("Motora 7,4 t CH₄/saat metan giriyor.", "7,4"),
    ("Motora 5,21 t CH₄/saat metan giriyor.", "5,21"),
    ("Motora 5,11 t CH₄/yıl metan giriyor.", "5,11"),       # birim bozuldu
    ("Motora 5,11 MW metan giriyor.", "5,11"),
    ("Net gelir 144,7 milyon TL.", "144,7"),
    ("Net gelir 44,7 milyar TL.", "44,7"),                  # ölçek bozuldu
    ("Net gelir 44,7 TL.", "44,7"),
    ("Kapasite faktörü %75.", "75"),
    ("199–321 bin t CO₂e önlenir.", "321"),
    ("Motora 5.113 t/saat metan giriyor.", "5.113"),        # Türkçe yazımda beş bin yüz on üç
    ("Kapasite değişimi -%57.", "57"),                      # işaret bozuldu
    ("1987 üretimine dönüş.", "1987"),
    ("Motora 5,97 t CH₄/saat metan giriyor.", "5,97"),      # bandın ucu merkez değer gibi yazıldı
    ("Kurul 31.12.2025 tarihine kadar kurulur.", "31.12.2025"),
    ("Plan (s. 9) ayda 4.500 ton/ay atık veriyor.", "9"),
    ("Motora 7 t CH₄/saat metan giriyor.", "7"),            # sayfa numarası debiye kaynak olamaz
    ("Net gelir 44,7 milyon TL/ay.", "44,7"),               # dönem bozuldu
    ("Net gelir 44,7 milyon dolar.", "44,7"),
    ("Net gelir TL90 milyon.", "90"),                       # harfe bitişik tutar
    ("Madde 1 milyon TL öngörüyor.", "1"),
    ("Son tarih 2030-01-01.", "2030-01-01"),
])
def test_bozulan_rakam_reddedilir(metin, rakam):
    sonuc = verify(is_emri(metin), CIKTILAR)
    assert not sonuc.ok
    assert [(s.where, s.number) for s in sonuc.issues] == [("ozet", rakam)]


@pytest.mark.parametrize("birim", ["t CH₄/yıl", "MW", "milyon TL", "dolar"])
def test_bant_ayracindan_sonraki_birim_de_denetlenir(birim):
    metin = f"Motora 5,11 (4,33–5,97) {birim} giriyor."
    assert [s.number for s in verify(is_emri(metin), CIKTILAR).issues] == ["5,11", "4,33", "5,97"]


def test_oneri_bandin_ucu_degil_merkez_degerdir():
    sorun = verify(is_emri("Motora 7,4 t/saat metan giriyor.", ["t1:reconciliation.captured_t_h"]), CIKTILAR).issues[0]
    num = CIKTILAR["t1"]["reconciliation"]["captured_t_h"]
    assert num["high"] > num["value"] and f"en yakın değer: {tr_sayi(num['value'])} " in sorun.problem


def test_sorun_metni_en_yakin_kaynagi_soyler():
    sorun = verify(is_emri("Net gelir 54,7 milyon TL.", ["t2:results.net_tl"]), CIKTILAR).issues[0]
    assert "44,7 milyon TL/yıl" in sorun.problem and "t2:results.net_tl" in sorun.problem


@pytest.mark.parametrize("yollar, parca", [
    ([], "Kaynaksız rakam"),
    (["t9:results.net_tl"], "bu koşuda yok"),
    (["t1:results.yok"], "yolu araç çıktısında yok"),
    (["t1:reconciliation"], "tek bir değere işaret etmiyor"),
])
def test_bozuk_referans_reddedilir(yollar, parca):
    sonuc = verify(is_emri("Motora 5,11 t/saat giriyor.", yollar), CIKTILAR)
    assert not sonuc.ok and any(parca in s.problem for s in sonuc.issues)


def test_bant_ucu_acikca_gosterilirse_tek_basina_yazilabilir():
    metin = "En iyi durumda saatte 5,97 ton."
    assert verify(is_emri(metin, ["t1:reconciliation.captured_t_h.high"]), CIKTILAR).ok
    assert not verify(is_emri(metin, ["t1:witnesses[0].statement"]), CIKTILAR).ok
    assert not verify(is_emri("Medyan saatte 6 ton.", ["t1:witnesses[0].statement"]), CIKTILAR).ok


def test_rakam_kendi_iddiasinin_kaynagina_baglanmali():
    """Değer başka bir araç çıktısında bulunsa da iddianın referansında yoksa geçmez."""
    assert not verify(is_emri("Net gelir 44,7 milyon TL.", ["t1:reconciliation.captured_t_h"]), CIKTILAR).ok


def test_yaziyla_yazilan_miktar_yakalanir():
    assert yaziyla_yazilmis("Net gelir beş milyon TL ve üç tanık var.") == ["beş milyon TL"]
    assert not verify(is_emri("Net gelir beş milyon TL."), CIKTILAR).ok
    for kacak in ("Doksan Milyon TL", "DOKSAN MİLYON TL", "İki milyon TL", "Yarım milyar TL", "yüzde doksan"):
        assert yaziyla_yazilmis(f"{kacak} kayıp var."), kacak


@pytest.mark.parametrize("alan, deger, yer", [
    ("cost_tl", 11_098_605.0, "kalemler[0].cost_tl"),
    ("captured_t_h", 2.824, "kalemler[0].captured_t_h"),
    ("quantity", "9 iş paketi", "kalemler[0].quantity"),
])
def test_kalem_tablosu_bozulursa_reddedilir(alan, deger, yer):
    wo = is_emri()
    setattr(wo.kalemler[0], alan, deger)
    assert yer in [s.where for s in verify(wo, CIKTILAR).issues]


def test_toplam_ve_uydurma_kalem_reddedilir():
    wo = is_emri()
    wo.toplamlar["cost_tl"].value = 1.0
    wo.kalemler.append(PlanItem(code="M9", name="Uydurma", cost_tl=1, captured_t_h=1, quantity="1"))
    assert {s.where for s in verify(wo, CIKTILAR).issues} == {"toplamlar.cost_tl", "kalemler[1]"}


def test_baslik_ve_uyarilar_da_denetlenir():
    wo = is_emri(baslik="99 MW için iş emri", uyarilar=["Bütçe 21,1 milyon TL tutar."])
    assert [(s.where, s.number) for s in verify(wo, CIKTILAR).issues] == [("baslik", "99")]


def test_damga_ve_tip_degistirilemez():
    assert [s.where for s in verify(is_emri(durum="ONAYLANDI"), CIKTILAR).issues] == ["durum"]
    assert "tip" in [s.where for s in verify(is_emri(tip="olcum", guven="dusuk"), CIKTILAR).issues]


def test_olcum_is_emrinde_tl_ve_kalem_olamaz():
    ciktilar = CIKTILAR | {"t1": CIKTILAR["t1"] | {"work_order_type": "olcum"}}
    wo = is_emri("Kayıp 44,7 milyon TL.", tip="olcum", guven="yuksek")
    assert {"ozet", "kalemler", "guven"} <= {s.where for s in verify(wo, ciktilar).issues}
    for alan in ({"baslik": "Yılda 44,7 milyon TL kayıp"}, {"uyarilar": ["Bedeli 44,7 milyon TL."]}):
        wo = is_emri("Önce ölçüm.", tip="olcum", guven="dusuk", kalemler=[], toplamlar={}, **alan)
        assert "İkiden az tanıkla" in verify(wo, ciktilar).issues[0].problem


@pytest.mark.parametrize("metin", ["1" + "0" * 400 + " TL", "9" * 9000, "5,11 " * 4000, "0," + "1" * 500, "- % –" * 2000])
def test_asiri_girdi_coker_ya_da_yavaslatmaz(metin):
    basla = time.perf_counter()
    verify(is_emri(metin, ["t1:hits[²].x"]), CIKTILAR)
    assert time.perf_counter() - basla < 2


def test_yazim_yardimcilari():
    assert [tr_sayi(x) for x in (37189.4, 5.113, 18.97, 6)] == ["37.189", "5,11", "19,0", "6"]
    assert tr_para(25e6) == "25 milyon TL" and tr_para(44_655_063) == "44,7 milyon TL" and tr_para(950) == "950 TL"
    assert [s.deger for s in sayilari_bul("1.234.567,8 TL; 3.141,76 TL/MWh; 1,234.5")] == [1234567.8, 3141.76, 1234.5]
