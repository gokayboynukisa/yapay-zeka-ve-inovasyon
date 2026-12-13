"""Dil modeli olmadan çalışan plan: aynı araçlar sabit sırayla, metin şablondan, doğrulayıcı aynı.

Cümleyi yorumlamaz, yalnızca istek.py'nin okuduklarını kullanır. Bu yüzden konu dışı ya da başka sahaya ait isteği iş emri yazmadan geri çevirir.
"""
from __future__ import annotations

import re
from typing import Literal

from . import istek, soru
from .araclar import VARSAYILAN_BUTCE_TL
from .kosu import KapsamDisi, Kosu, KosuHatasi, ornek_butce_notu
from .sayilar import hane_sec, sayilari_bul, tr_para, tr_sayi
from .verifier import yol_coz

DURUM_ADI = {"eksik": "eksik", "dusuk_guven": "düşük güvenli"}


def num_yaz(num: dict, bicim: Literal["merkez", "bant", "ikisi"] = "merkez") -> str:
    """{'value': 5.113, 'unit': 't CH4/saat'} -> '5,11 t CH₄/saat'"""
    birim = num["unit"].replace("CH4", "CH₄").replace("CO2e", "CO₂e")
    if birim.startswith("TL") and "/MWh" not in birim:
        return tr_para(num["value"]) + birim.removeprefix("TL")
    carpan, onek = (100, "%") if birim == "oran" else (1, "")
    if birim.startswith("t CO₂e") and abs(num["value"]) >= 10_000:
        carpan, birim = 1e-3, f"bin {birim}"  # altı hane, varsayımlı bir rakama sahte kesinlik verir
    birim = "" if birim == "oran" else f" {birim}"
    deger, alt, ust = (None if num.get(k) is None else num[k] * carpan for k in ("value", "low", "high"))
    hane = 0 if onek or carpan < 1 else hane_sec(deger)
    metin = f"{onek}{tr_sayi(deger, hane)}"
    if bicim != "merkez" and alt is not None and ust is not None and alt != ust:
        bant = f"{tr_sayi(alt, hane)}–{tr_sayi(ust, hane)}"
        # Merkez değer bandın bir ucuysa yalnızca bant yazılır.
        metin = f"{onek}{bant}" if bicim == "bant" or deger in (alt, ust) else f"{metin} ({onek}{bant})"
    return metin + birim


class Iddia:
    """Rakamı yazarken kaynağını da kaydeden cümle kurucu."""

    def __init__(self, ciktilar: dict[str, dict]):
        self._ciktilar, self._refs = ciktilar, []

    def __call__(self, kimlik: str, yol: str, bicim: Literal["merkez", "bant", "ikisi"] = "merkez") -> str:
        dugum, _ = yol_coz(self._ciktilar[kimlik], yol)
        self._refs.append({"tool_call_id": kimlik, "json_path": yol})
        if isinstance(dugum, dict):
            return num_yaz(dugum, bicim)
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
    butce = istek.butce_tl(kosu.istem)
    if butce is None:
        butce = VARSAYILAN_BUTCE_TL
        kosu.yay("progress", text=ornek_butce_notu(butce))
    ptf, kayip = await _zorunlu(kosu, "kayip_fiyatla", scenario="geri_donus_2023", price_basis="ptf")
    yekdem, _ = await _zorunlu(kosu, "kayip_fiyatla", scenario="geri_donus_2023", price_basis="yekdem")
    plan_id, plan = await _zorunlu(kosu, "mudahale_sec", budget_tl=butce, idle_case="kullanilabilir")
    i = Iddia(kosu.ciktilar)
    gerekce = [i.bitir(i(kanit_id, f"witnesses[{n}].statement")) for n in range(len(kanit["witnesses"]))]
    gerekce.append(i.bitir(
        f"Motorların kapasite faktörü {i(kanit_id, 'reconciliation.capacity_factor')}; bakım payı düşülünce bile "
        f"{i(kanit_id, 'reconciliation.idle_mw_90')} motor gücü boşta."))
    if kayip["results"]:
        # Her fiyat tabanı ayrı iddiadır; aynı cümlede olsalar ikisinin yer değiştirmesi fark edilmezdi.
        gerekce += [
            i.bitir(f"2023 üretimine dönüş {i(ptf, 'results.energy_net_mwh')} ek satılabilir elektrik demektir; işletme "
                    f"gideri düşülünce piyasa fiyatıyla {i(ptf, 'results.net_tl')} kalır."),
            i.bitir(f"Aynı elektriğin YEKDEM fiyatıyla net değeri {i(yekdem, 'results.net_tl')}."),
        ]
    ozet = (f"{kanit['saha']} sayacına göre {i(kanit_id, 'reconciliation.captured_t_h', 'bant')} metan motora giriyor; "
            f"uydu ölçümlerinin medyanı {i(kanit_id, 'witnesses[1].value')} metanın havaya çıktığını gösteriyor.")
    if plan["items"]:
        ozet += f" Bu plan {i(plan_id, 'totals.co2e_t')} salımı önleyebilir (varsayım)."
    ozet = i.bitir(ozet)
    if plan["items"]:
        if kayip["results"]:
            gerekce.append(i.bitir(
                f"2023 üretimine dönüş hedefi {i(ptf, 'results.ch4_t_h')} ek metan ister; bu bütçeyle plan "
                f"{i(plan_id, 'totals.captured_t_h')} yakalar (varsayım)."))
        gerekce.append(i.bitir(
            f"{i(plan_id, 'butce')} bütçeyle seçilen plan {i(plan_id, 'totals.cost_tl')} tutar (varsayım). "
            f"Bağlayıcı kısıt: {plan['binding_constraint'].lower()}."))
        if "payback_ptf_years" in plan["totals"]:
            gerekce.append(i.bitir(
                f"Plan piyasa fiyatıyla {i(plan_id, 'totals.cash_ptf_tl')} nakit bırakır; yatırım merkez varsayımla "
                f"{i(plan_id, 'totals.payback_ptf_years', 'ikisi')} içinde geri döner."))
    else:
        gerekce.append(i.bitir(i(plan_id, "reason")))
    return {"tip": "yakalama", "baslik": f"{kanit['saha']}: gaz toplama genişletme iş emri",
            "ozet": ozet, "gerekce": gerekce}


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
    kosu.yay("progress", text="Kural modu: istemden yalnızca bütçe okunur, cümle yorumlanmaz.")
    if aciklama := istek.baska_tesis(kosu.istem) or istek.baska_saha(kosu.istem, kosu.saha_id):
        raise KapsamDisi(aciklama)
    butce = istek.butce(kosu.istem)
    # Yedek olarak çalışıyorsa isteğin konuyla ilgili olduğuna dil modeli karar vermiştir.
    if not (kosu.konu_ici or soru.konu_ici(kosu)) and istek.konu(kosu.istem, kosu.saha_id) == "disi":
        raise KapsamDisi("Bu istek çöp sahası metanıyla ilgili görünmüyor; iş emri yazılmadı. Seçili saha hakkında soru sorabilir "
                         "(örneğin “Ne kadar metan kaçıyor?”) ya da bütçenizle iş emri isteyebilirsiniz.")
    yok_sayilan = [s.gorunum for s in sayilari_bul(kosu.istem) if not s.yil and not (butce and butce.bas < s.konum <= butce.son)]
    if yok_sayilan:
        kosu.yay("progress", text=f"İstemdeki {', '.join(yok_sayilan)} kaynak sayılmaz; rakamlar yalnızca araçlardan alınır.")
    kanit_id, kanit = await _zorunlu(kosu, "saha_kaniti")
    dal = _yakalama if kanit["work_order_type"] == "yakalama" else _olcum
    taslak = await dal(kosu, kanit_id, kanit)
    soru.ek_cevap(kosu)  # istekte tanınan bir soru varsa cevabı da yayılır
    await _zorunlu(kosu, "is_emri_gonder", **taslak)
