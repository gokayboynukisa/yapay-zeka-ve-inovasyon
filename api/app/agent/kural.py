"""Dil modeli olmadan çalışan plan: aynı araçlar sabit sırayla, metin şablondan, doğrulayıcı aynı."""
from __future__ import annotations

import re

from .araclar import VARSAYILAN_BUTCE_TL, butce_sayisi, istem_butcesi
from .kosu import Kosu, KosuHatasi
from .sayilar import hane_sec, sayilari_bul, tr_para, tr_sayi
from .verifier import yol_coz

DURUM_ADI = {"eksik": "eksik", "dusuk_guven": "düşük güvenli"}


def num_yaz(num: dict, bantli: bool = False) -> str:
    """{'value': 5.113, 'unit': 't CH4/saat'} -> '5,11 t CH₄/saat'"""
    birim = num["unit"].replace("CH4", "CH₄").replace("CO2e", "CO₂e")
    if birim.startswith("TL") and "/MWh" not in birim:
        return tr_para(num["value"]) + birim.removeprefix("TL")
    carpan, onek = (100, "%") if birim == "oran" else (1, "")
    birim = "" if birim == "oran" else f" {birim}"
    deger, alt, ust = (None if num.get(k) is None else num[k] * carpan for k in ("value", "low", "high"))
    hane = 0 if onek else hane_sec(deger)
    metin = f"{onek}{tr_sayi(deger, hane)}"
    if bantli and alt is not None and ust is not None and alt != ust:
        bant = f"{tr_sayi(alt, hane)}–{tr_sayi(ust, hane)}"
        # Merkez değer bandın bir ucuysa yalnızca bant yazılır.
        metin = f"{onek}{bant}" if deger in (alt, ust) else f"{metin} ({onek}{bant})"
    return metin + birim


class Iddia:
    """Rakamı yazarken kaynağını da kaydeden cümle kurucu."""

    def __init__(self, ciktilar: dict[str, dict]):
        self._ciktilar, self._refs = ciktilar, []

    def __call__(self, kimlik: str, yol: str, bantli: bool = False) -> str:
        dugum, _ = yol_coz(self._ciktilar[kimlik], yol)
        self._refs.append({"tool_call_id": kimlik, "json_path": yol})
        if isinstance(dugum, dict):
            return num_yaz(dugum, bantli)
        return dugum if isinstance(dugum, str) else tr_sayi(dugum)

    def bitir(self, metin: str) -> dict:
        refs, self._refs = self._refs, []
        return {"text": metin, "refs": refs}


async def _zorunlu(kosu: Kosu, ad: str, **girdi) -> tuple[str, dict]:
    kimlik, cikti, tamam = await kosu.arac(ad, girdi)
    if not tamam:
        raise KosuHatasi(cikti["hata"])
    return kimlik, cikti


async def _yakalama(kosu: Kosu, kanit_id: str, kanit: dict) -> dict:
    butce = istem_butcesi(kosu.istem)
    butce = VARSAYILAN_BUTCE_TL if butce is None else butce
    ptf, kayip = await _zorunlu(kosu, "kayip_fiyatla", scenario="geri_donus_2023", price_basis="ptf")
    yekdem, _ = await _zorunlu(kosu, "kayip_fiyatla", scenario="geri_donus_2023", price_basis="yekdem")
    plan_id, plan = await _zorunlu(kosu, "mudahale_sec", budget_tl=butce, idle_case="kullanilabilir")
    i = Iddia(kosu.ciktilar)
    gerekce = [i.bitir(i(kanit_id, f"witnesses[{n}].statement")) for n in range(len(kanit["witnesses"]))]
    gerekce.append(i.bitir(
        f"Motorların kapasite faktörü {i(kanit_id, 'reconciliation.capacity_factor')}; bakım payı düşülünce bile "
        f"{i(kanit_id, 'reconciliation.idle_mw_90')} motor gücü boşta."))
    if kayip["results"]:
        gerekce.append(i.bitir(
            f"2023 üretimine dönüş {i(ptf, 'results.energy_net_mwh')} ek satılabilir elektrik demektir. İşletme gideri "
            f"düşülünce piyasa fiyatıyla {i(ptf, 'results.net_tl')}, YEKDEM fiyatıyla {i(yekdem, 'results.net_tl')} kalır."))
    if plan["items"]:
        gerekce.append(i.bitir(
            f"{i(plan_id, 'butce')} bütçeyle seçilen plan {i(plan_id, 'totals.cost_tl')} tutar ve "
            f"{i(plan_id, 'totals.captured_t_h')} ek metan yakalar (varsayım). Bağlayıcı kısıt: "
            f"{plan['binding_constraint'].lower()}."))
        if "payback_ptf_years" in plan["totals"]:
            gerekce.append(i.bitir(
                f"Plan piyasa fiyatıyla {i(plan_id, 'totals.cash_ptf_tl')} nakit bırakır; yatırımın geri ödeme süresi "
                f"{i(plan_id, 'totals.payback_ptf_years')} (varsayım)."))
    else:
        gerekce.append(i.bitir(i(plan_id, "reason")))
    ozet = (f"{kanit['saha']} sayacına göre {i(kanit_id, 'reconciliation.captured_t_h', True)} metan motora giriyor; "
            f"uydu ölçümlerinin medyanına göre {i(kanit_id, 'reconciliation.uncaptured_t_h', True)} atmosfere çıkıyor.")
    if kayip["results"]:
        ozet += f" Hedef 2023 üretimine dönmek: {i(ptf, 'results.co2e_t', True)} emisyon önlenebilir (varsayım)."
    return {"tip": "yakalama", "baslik": f"{kanit['saha']}: gaz toplama genişletme iş emri",
            "ozet": i.bitir(ozet), "gerekce": gerekce}


async def _belge_iddiasi(kosu: Kosu, sorgu: str, desen: str, kalip: str) -> dict | None:
    """Pasajda deseni bulursa sayfa numarasıyla birlikte aktarır; bulamazsa iddia yazmaz."""
    kimlik, cikti, tamam = await kosu.arac("belge_ara", {"sorgu": sorgu})
    for n, hit in enumerate(cikti.get("hits", []) if tamam else []):
        if m := re.search(desen, hit["passage"]):
            return {"text": kalip.format(baslik=hit["title"], sayfa=hit["page"], bulunan=" ".join(m.group(1).split())),
                    "refs": [{"tool_call_id": kimlik, "json_path": f"hits[{n}].passage"}]}
    return None


async def _olcum(kosu: Kosu, kanit_id: str, kanit: dict) -> dict:
    olcum_id, olcum = await _zorunlu(kosu, "olcum_planla")
    i = Iddia(kosu.ciktilar)
    gerekce = [i.bitir(i(kanit_id, f"witnesses[{n}].statement")) for n in range(len(kanit["witnesses"]))]
    belgeler = [
        await _belge_iddiasi(kosu, f"{kanit['il']} il geneli atık miktarı ton/ay", r"(~?\s*\d[\d.,]*\s*ton/ay)",
                             "{baslik}, PDF s. {sayfa}, il geneli atık miktarını {bulunan} olarak veriyor."),
        await _belge_iddiasi(kosu, "yerel iklim değişikliği eylem planları ilimiz yerel yönetimlerinde bulunmamaktadır",
                             r"(Yerel İklim Değişikliği Eylem Planları\W*\s+bulunmamaktadır)",
                             "{baslik}, PDF s. {sayfa}, yerel yönetimlerde yerel iklim değişikliği eylem planı bulunmadığını yazıyor."),
    ]
    gerekce += [b for b in belgeler if b]
    if kurul := olcum.get("kurul"):
        gerekce.append(i.bitir(f"{kurul['ad']} {kurul['son_tarih']} tarihine kadar kurulmuş olmalı; "
                               f"{i(olcum_id, 'kurul.kalan_gun')} kaldı. Ölçüm planı kurulun gündemine taşınabilir."))
    durumlar = ", ".join(f"{e['tanik'].lower()} {DURUM_ADI[e['durum']]}" for e in olcum["eksik_taniklar"])
    return {"tip": "olcum", "baslik": f"{kanit['saha']}: ölçüm iş emri",
            "ozet": i.bitir(f"{kanit['saha']} için yakalama açığı hesaplanmadı: {durumlar}. Rakam uydurmak yerine önce ölçüm yapılmalı."),
            "gerekce": gerekce}


async def kural_kosusu(kosu: Kosu) -> None:
    """Sabit plan. İstemden yalnızca bütçe okunur."""
    butce = butce_sayisi(kosu.istem)
    yok_sayilan = [s.gorunum for s in sayilari_bul(kosu.istem) if s != butce and not s.yil]
    if yok_sayilan:
        kosu.yay("progress", text=f"İstemdeki {', '.join(yok_sayilan)} kaynak sayılmaz; rakamlar yalnızca araçlardan alınır.")
    kanit_id, kanit = await _zorunlu(kosu, "saha_kaniti")
    dal = _yakalama if kanit["work_order_type"] == "yakalama" else _olcum
    await _zorunlu(kosu, "is_emri_gonder", **await dal(kosu, kanit_id, kanit))
