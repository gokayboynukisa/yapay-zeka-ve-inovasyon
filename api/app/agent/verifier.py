"""Deterministik doğrulayıcı: iş emrindeki her rakam bir araç çıktısına dayanmak zorundadır.

Dil modeli kullanılmaz. Bir rakam ancak bağlandığı kaynağın değeriyle, yazıldığı
hassasiyetin yuvarlama payı içinde ve uyumlu bir birimle örtüşürse kabul edilir.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from ..contracts import Claim, VerifyIssue, VerifyResult, WorkOrder
from .sayilar import SAYI, UYUMLU, Sayi, birim_coz, sayilari_bul, tarihleri_bul, tr_para, tr_sayi, yaziyla_yazilmis

TASLAK = "TASLAK – onay yetkilide"
ALAN_BIRIMI = {"cost_tl": "TL", "captured_t_h": "t/saat", "gross_mwh": "MWh", "net_mwh": "MWh",
               "capacity_mw": "MW", "emission_kg_h": "kg/saat", "uncertainty_kg_h": "kg/saat"}
EN_FAZLA_SAPMA = 0.05  # yuvarlama payı ne olursa olsun bağıl sapma yüzde 5'i geçemez
_YOK = object()


@dataclass(frozen=True)
class Kaynak:
    deger: float      # temel birimde
    boyut: str | None
    yer: str
    yazim: float      # kaynağın kendi biriminde
    birim: str = ""
    bant_ucu: bool = False  # yalnızca "4,33–5,97" gibi bant yazımında geçerli
    sayim: bool = False     # "6 ölçüm": birimli bir rakama kaynak olamaz
    sayfa: bool = False     # yalnızca "s. 7" yazımına kaynak olur


def yol_coz(kok: Any, yol: str) -> tuple[Any, Any]:
    """'results.net_tl.value' ya da 'hits[0].passage' yolunu izler; (değer, üst düğüm) döner."""
    ust, dugum = None, kok
    for parca in re.sub(r"\[(\d+)\]", r".\1", yol).strip(".").split("."):
        ust = dugum
        if isinstance(dugum, dict) and parca in dugum:
            dugum = dugum[parca]
        elif isinstance(dugum, list) and parca.isdecimal() and len(parca) < 7 and int(parca) < len(dugum):
            dugum = dugum[int(parca)]
        else:
            return _YOK, None
    return dugum, ust


def _num_mu(d: Any) -> bool:
    return isinstance(d, dict) and isinstance(d.get("value"), (int, float)) and "unit" in d


def _sayi_mi(d: Any) -> bool:
    return isinstance(d, (int, float)) and not isinstance(d, bool)


def _num_kaynaklari(num: dict, yer: str, secilen: str = "value") -> list[Kaynak]:
    """Bir Num'un değeri ile bandının iki ucu. Uçlar tek başına merkez değer gibi yazılamaz."""
    boyut, carpan = birim_coz(num["unit"]) or (None, 1.0)
    return [Kaynak(num[k] * carpan, boyut, f"{yer}.{k}", num[k], num["unit"], bant_ucu=k != secilen)
            for k in ("value", "low", "high") if _sayi_mi(num.get(k))]


def _metin_kaynaklari(metin: str, yer: str) -> list[Kaynak]:
    return [Kaynak(s.deger, s.boyut, yer, s.deger, sayim=s.boyut is None and s.deger < 100 and s.deger.is_integer())
            for s in sayilari_bul(metin)]


def _ref_kaynaklari(ref, ciktilar: dict[str, dict]) -> list[Kaynak] | str:
    """Referansın gösterdiği değerler; referans bozuksa sorunun açıklaması."""
    if ref.tool_call_id not in ciktilar:
        return f"'{ref.tool_call_id}' kimlikli araç çağrısı bu koşuda yok"
    yer = f"{ref.tool_call_id}:{ref.json_path}"
    dugum, ust = yol_coz(ciktilar[ref.tool_call_id], ref.json_path)
    if dugum is _YOK:
        return f"'{yer}' yolu araç çıktısında yok"
    if _num_mu(dugum):
        return _num_kaynaklari(dugum, yer)
    if _num_mu(ust):
        return _num_kaynaklari(ust, *yer.rsplit(".", 1))
    if _sayi_mi(dugum):
        birim = ALAN_BIRIMI.get(ref.json_path.rsplit(".", 1)[-1], "")
        boyut, carpan = birim_coz(birim) or (None, 1.0)
        return [Kaynak(dugum * carpan, boyut, yer, dugum, birim)]
    if isinstance(dugum, str):
        kaynaklar = _metin_kaynaklari(dugum, yer)
        if isinstance(ust, dict) and _sayi_mi(ust.get("page")):
            kaynaklar.append(Kaynak(ust["page"], None, f"{yer} (sayfa)", ust["page"], sayfa=True))
        return kaynaklar
    return f"'{yer}' tek bir değere işaret etmiyor"


def _uyar(s: Sayi, k: Kaynak) -> bool:
    if (s.eksi and k.deger > 0) or (k.bant_ucu and not s.aralik) or (k.sayim and s.boyut) \
            or k.sayfa != s.sayfa:
        return False
    if s.boyut and k.boyut and s.boyut not in UYUMLU.get(k.boyut, {k.boyut}):
        return False
    adaylar = [k.deger] if s.boyut else [k.deger, k.yazim]
    if s.boyut == "oran" and k.boyut is None:
        adaylar.append(k.deger / 100)  # kaynak "57" yazıp birimini vermemiş olabilir
    return any(abs(s.deger - abs(a)) <= min(s.tolerans, EN_FAZLA_SAPMA * abs(a)) + 1e-9 * max(1, abs(a))
               for a in adaylar)


def _en_yakin(s: Sayi, kaynaklar: list[Kaynak]) -> str:
    ayni = [k for k in kaynaklar if k.boyut == s.boyut] or kaynaklar
    if not s.aralik:  # bandın ucu tek başına yazılamaz, öneri olarak da gösterilmez
        ayni = [k for k in ayni if not k.bant_ucu] or ayni
    if not ayni:
        return ""
    k = min(ayni, key=lambda k: abs(abs(k.deger) - s.deger))
    deger = tr_para(k.yazim) + k.birim.removeprefix("TL") if k.boyut == "para" else f"{tr_sayi(k.yazim)} {k.birim}".rstrip()
    return f" Kaynaktaki en yakın değer: {deger} ({k.yer})."


def _metin_denetle(yer: str, metin: str, kaynaklar: list[Kaynak], kaynaksiz: str,
                   gecmis: str, yil_metni: str) -> tuple[int, list[VerifyIssue]]:
    sorunlar = [VerifyIssue(where=yer, number=y, problem="Yazıyla yazılmış miktar denetlenemez; rakamla yazın.")
                for y in yaziyla_yazilmis(metin)]
    tarihler = tarihleri_bul(metin)
    for ham, gun in tarihler:
        if gun != date.today() and not (gun and (gun.isoformat() in gecmis or gun.strftime("%d.%m.%Y") in gecmis)):
            sorunlar.append(VerifyIssue(where=yer, number=ham, problem="Bu tarih araç çıktılarının hiçbirinde geçmiyor."))
    sayilar = sayilari_bul(metin)
    for s in sayilar:
        if any(_uyar(s, k) for k in kaynaklar):
            continue
        if s.yil and (s.ham in yil_metni or int(s.ham) == date.today().year):
            continue
        if s.yil:
            sorun = "Bu yıl bağlandığı kaynakta geçmiyor."
        elif not kaynaklar:
            sorun = kaynaksiz
        else:
            sorun = f"'{s.gorunum}' bağlandığı kaynaklarla uyuşmuyor.{_en_yakin(s, kaynaklar)}"
            if s.belirsiz_nokta:
                sorun += f" Türkçe yazımda {s.ham} binlik okunur; ondalıksa {s.ham.replace('.', ',')} yazın."
        sorunlar.append(VerifyIssue(where=yer, number=s.ham, problem=sorun))
    return len(sayilar) + len(tarihler), sorunlar


def _havuz(dugum: Any, yer: str) -> list[Kaynak]:
    """Referans alanı olmayan başlık, uyarı ve adımlar için: çıktılardaki bütün Num'lar ve metinler."""
    if _num_mu(dugum):
        return _num_kaynaklari(dugum, yer)
    if isinstance(dugum, str):
        return _metin_kaynaklari(dugum, yer)
    if isinstance(dugum, dict):
        return [k for a, d in dugum.items() for k in _havuz(d, f"{yer}.{a}")]
    if isinstance(dugum, list):
        return [k for i, d in enumerate(dugum) for k in _havuz(d, f"{yer}[{i}]")]
    return []


def _ham_yazim(x: Any) -> str:
    """Tablodaki değerin yuvarlanmamış Türkçe yazımı: 2.824 -> '2,824'"""
    return f"{x:.12g}".replace(".", ",") if _sayi_mi(x) else str(x)


def _tablo_denetle(wo: WorkOrder, ciktilar: dict[str, dict]) -> tuple[int, list[VerifyIssue]]:
    """Kalemler ve toplamlar optimizasyon çıktısıyla birebir aynı olmalıdır."""
    planlar = [c for c in ciktilar.values() if isinstance(c.get("items"), list)]
    kaynak_kalem = {k["code"]: k for p in planlar for k in p["items"]}
    denetlenen, sorunlar = 0, []
    for i, kalem in enumerate(wo.kalemler):
        yer, asil = f"kalemler[{i}]", kaynak_kalem.get(kalem.code)
        if asil is None:
            sorunlar.append(VerifyIssue(where=yer, number=kalem.code, problem="Bu kalem optimizasyon çıktısında yok."))
            continue
        for alan in ("cost_tl", "captured_t_h", "quantity", "name", "assumption"):
            denetlenen += alan in ("cost_tl", "captured_t_h")
            yazilan, beklenen = getattr(kalem, alan), asil.get(alan)
            ayni = abs(yazilan - beklenen) <= 1e-6 * max(1, abs(beklenen)) if _sayi_mi(beklenen) else yazilan == beklenen
            if not ayni:
                gosterim = tr_sayi(beklenen) if _sayi_mi(beklenen) else beklenen
                sorunlar.append(VerifyIssue(where=f"{yer}.{alan}", number=_ham_yazim(yazilan),
                                            problem=f"Optimizasyon çıktısında {gosterim} yazıyor."))
    for ad, num in wo.toplamlar.items():
        denetlenen += 1
        asil = next((p["totals"][ad] for p in reversed(planlar) if ad in p.get("totals", {})), None)
        if asil is None or any(getattr(num, a) != asil.get(a) for a in ("value", "unit", "low", "high")):
            beklenen = f"Optimizasyon çıktısında {tr_sayi(asil['value'])} {asil['unit']} yazıyor." if asil \
                else "Bu toplam optimizasyon çıktısında yok."
            sorunlar.append(VerifyIssue(where=f"toplamlar.{ad}", number=_ham_yazim(num.value), problem=beklenen))
    return denetlenen, sorunlar


def _serbest_metinler(wo: WorkOrder) -> list[tuple[str, str]]:
    """Referans taşımayan metinler: başlık, ölçüm adımları ve uyarılar."""
    return [("baslik", wo.baslik), *((f"olcum_adimlari[{i}]", a) for i, a in enumerate(wo.olcum_adimlari)),
            *((f"uyarilar[{i}]", u) for i, u in enumerate(wo.uyarilar))]


def _kural_denetle(wo: WorkOrder, ciktilar: dict[str, dict]) -> list[VerifyIssue]:
    """Rakam dışındaki değişmez kurallar: doğru dal, taslak damgası, dürüst güven."""
    sorunlar = []
    beklenen = next((c["work_order_type"] for c in ciktilar.values() if "work_order_type" in c), None)
    if beklenen and wo.tip != beklenen:
        sorunlar.append(VerifyIssue(where="tip", number=wo.tip,
                                    problem=f"Tanık durumuna göre bu saha için iş emri tipi '{beklenen}' olmalı."))
    if wo.durum != TASLAK:
        sorunlar.append(VerifyIssue(where="durum", number=wo.durum, problem="İş emri yalnızca taslak olabilir."))
    if "olcum" in (wo.tip, beklenen):
        if wo.kalemler or wo.toplamlar:
            sorunlar.append(VerifyIssue(where="kalemler", number=str(len(wo.kalemler)),
                                        problem="Ölçüm iş emrinde müdahale kalemi ve toplam olamaz."))
        if wo.guven != "dusuk":
            sorunlar.append(VerifyIssue(where="guven", number=wo.guven, problem="Tanık eksikken güven 'dusuk' olmalı."))
        for yer, metin in [("ozet", wo.ozet.text), *((f"gerekce[{i}]", c.text) for i, c in enumerate(wo.gerekce)),
                           *_serbest_metinler(wo)]:
            for s in sayilari_bul(metin):
                if s.boyut and s.boyut.startswith(("para", "döviz")):
                    sorunlar.append(VerifyIssue(where=yer, number=s.ham,
                                                problem="İkiden az tanıkla TL açığı yazılamaz; önce ölçüm gerekir."))
    return sorunlar


def _dok(dugum: Any) -> str:
    return json.dumps(dugum, ensure_ascii=False, default=str)


def _yil_dayanagi(cikti: dict, yol: str) -> str:
    """İddiada geçen yılın aranacağı metin: gösterilen cümle, belge pasajı (başlığıyla) ya da rakamın yakın çevresi."""
    dugum, ust = yol_coz(cikti, yol)
    if not isinstance(dugum, str):
        return _dok([ust, dugum, cikti.get("scenario")])
    return _dok(ust) if isinstance(ust, dict) and "page" in ust else dugum


def _alinti_denetle(yer: str, metin: str, alinti: str) -> list[VerifyIssue]:
    """Kaynak cümle aynen aktarıldıysa rakamlar da sırasıyla aynı olmalıdır ("6 ölçüm" yerine "8 ölçüm" yazılamaz)."""
    if SAYI.sub("#", metin) != SAYI.sub("#", alinti):
        return []
    return [VerifyIssue(where=yer, number=y, problem=f"Kaynak cümlede bu yerde {k} yazıyor.")
            for y, k in zip(SAYI.findall(metin), SAYI.findall(alinti)) if y != k]


def verify(wo: WorkOrder, tool_outputs: dict[str, dict]) -> VerifyResult:
    sorunlar = _kural_denetle(wo, tool_outputs)
    gecmis = _dok(tool_outputs)
    denetlenen = 0

    iddialar: list[tuple[str, Claim]] = [("ozet", wo.ozet), *((f"gerekce[{i}]", c) for i, c in enumerate(wo.gerekce))]
    for yer, iddia in iddialar:
        kaynaklar: list[Kaynak] = []
        yil_metni = ""
        alintilar: list[VerifyIssue] = []
        for ref in iddia.refs:
            sonuc = _ref_kaynaklari(ref, tool_outputs)
            if isinstance(sonuc, str):
                sorunlar.append(VerifyIssue(where=yer, number="", problem=f"Geçersiz referans: {sonuc}."))
            else:
                kaynaklar += sonuc
                yil_metni += _yil_dayanagi(tool_outputs[ref.tool_call_id], ref.json_path)
                if isinstance(dugum := yol_coz(tool_outputs[ref.tool_call_id], ref.json_path)[0], str):
                    alintilar += _alinti_denetle(yer, iddia.text, dugum)
        n, yeni = _metin_denetle(yer, iddia.text, kaynaklar, "Kaynaksız rakam: bu iddia hiçbir araç çıktısına "
                                 "bağlanmamış.", gecmis, yil_metni or gecmis)
        bildirilen = {s.number for s in yeni}
        yeni += [a for a in alintilar if a.number not in bildirilen]
        denetlenen, sorunlar = denetlenen + n, sorunlar + yeni

    havuz = _havuz(tool_outputs, "çıktılar")
    for yer, metin in _serbest_metinler(wo):
        n, yeni = _metin_denetle(yer, metin, havuz, "Bu rakam hiçbir araç çıktısında yok.", gecmis, gecmis)
        denetlenen, sorunlar = denetlenen + n, sorunlar + yeni

    n, yeni = _tablo_denetle(wo, tool_outputs)
    return VerifyResult(ok=not (sorunlar + yeni), checked=denetlenen + n, issues=sorunlar + yeni)
