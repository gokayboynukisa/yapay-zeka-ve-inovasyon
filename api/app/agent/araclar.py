"""Ajanın altı aracı. Girdi şemaları pydantic'ten üretilir; modele giden şema ile denetim aynıdır."""
from __future__ import annotations

import json
import re
from datetime import date
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..config import DATA
from ..contracts import IsEmriTipi, LossRequest, Num, OptimizeRequest, SiteDetail
from .sayilar import OLCEK, Sayi, sayilari_bul, tr_para

VARSAYILAN_BUTCE_TL = 25_000_000  # varsayım: istemde bütçe yazmıyorsa kullanılır ve iş emrinde belirtilir


class AracHatasi(Exception):
    """Modele ya da arayüze olduğu gibi gösterilebilecek hata."""


class Girdi(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SahaKaniti(Girdi):
    """Seçili sahanın üç tanığını (sayaç, uydu, model), uzlaştırma sonucunu ve iş emri tipini getirir. Her koşuda ilk bu çağrılır."""


class KayipFiyatla(Girdi):
    """Yakalama açığını MWh, TL ve t CO2e olarak fiyatlar. Yalnızca en az iki tanık 'ok' ise çağrılır."""
    scenario: Literal["geri_donus_2023", "artis_1ts", "teorik_tavan"] = Field(
        description="geri_donus_2023: 2023 üretimine dönüş (öntanımlı seçim); artis_1ts: saatte 1 t ek yakalama; teorik_tavan: üst sınır")
    price_basis: Literal["ptf", "yekdem"] = Field(description="ptf: piyasa fiyatı; yekdem: destekli satış fiyatı")


class MudahaleSec(Girdi):
    """Bütçe ve boş motor kapasitesi altında müdahaleleri CP-SAT ile seçer. Yalnızca en az iki tanık 'ok' ise çağrılır."""
    budget_tl: float = Field(description="TL bütçe. İstemde bütçe varsa aynısı; yoksa 25000000")
    idle_case: Literal["kagit", "kullanilabilir"] = Field(
        description="kullanilabilir: bakım payı düşülmüş boş güç (öntanımlı seçim); kagit: kâğıt üstündeki boş güç")


class OlcumPlanla(Girdi):
    """Eksik ya da düşük güvenli tanıklar için ölçüm adımlarını, eldeki model değerlerini ve kurul tarihini getirir."""


class BelgeAra(Girdi):
    """Resmî Türkçe belgelerde arama yapar: Karabük Çevre Durum Raporu 2023, Karabük İl Sıfır Atık Planı, YİDEP Yönetmeliği ve envanter kılavuzu. Sayfa numaralı pasaj döner."""
    sorgu: str = Field(description="Kısa Türkçe arama ifadesi")


class RefGirdisi(Girdi):
    tool_call_id: str = Field(description="Araç çıktısındaki kaynak_id, ör. t2")
    json_path: str = Field(description="Çıktıdaki değerin yolu, ör. results.net_tl ya da hits[0].passage")


class IddiaGirdisi(Girdi):
    text: str = Field(description="Türkçe cümle; rakamlar 1.234,5 biçiminde")
    refs: list[RefGirdisi] = Field(description="Cümledeki her rakamın kaynağı; rakam yoksa boş liste")


class IsEmriGonder(Girdi):
    """İş emri taslağını doğrulayıcıya gönderir. Müdahale kalemleri, toplamlar, ölçüm adımları ve uyarılar sunucuda araç çıktılarından doldurulur; metne yazılması gerekmez."""
    tip: IsEmriTipi = Field(description="saha_kaniti çıktısındaki work_order_type ile aynı olmalı")
    baslik: str
    ozet: IddiaGirdisi = Field(description="Bir ya da iki cümle")
    gerekce: list[IddiaGirdisi] = Field(description="Üç ile altı arası kısa iddia")


ARACLAR: dict[str, type[Girdi]] = {
    "saha_kaniti": SahaKaniti, "kayip_fiyatla": KayipFiyatla, "mudahale_sec": MudahaleSec,
    "olcum_planla": OlcumPlanla, "belge_ara": BelgeAra, "is_emri_gonder": IsEmriGonder,
}


def _sade_sema(dugum: Any, tanimlar: dict) -> Any:
    """Pydantic şemasındaki $ref'leri açar ve başlıkları atar."""
    if isinstance(dugum, list):
        return [_sade_sema(d, tanimlar) for d in dugum]
    if not isinstance(dugum, dict):
        return dugum
    if ref := dugum.get("$ref"):
        dugum = tanimlar[ref.rsplit("/", 1)[-1]] | {k: v for k, v in dugum.items() if k != "$ref"}
    return {k: _sade_sema(v, tanimlar) for k, v in dugum.items() if k not in ("title", "$defs")}


@lru_cache(maxsize=1)
def arac_semalari() -> list[dict]:
    """Claude API araç tanımları. Sıra ve içerik sabittir; istem önbelleği buna dayanır."""
    semalar = []
    for ad, sinif in ARACLAR.items():
        ham = sinif.model_json_schema()
        sema = _sade_sema(ham, ham.get("$defs", {}))
        semalar.append({"name": ad, "description": sema.pop("description"), "strict": True,
                        "eager_input_streaming": True, "input_schema": sema})
    return semalar


@lru_cache(maxsize=1)
def _kart() -> dict:
    return json.loads((DATA / "rakam_karti.json").read_text(encoding="utf-8"))


def butce_sayisi(istem: str) -> Sayi | None:
    """İstemdeki bütçe: 'bütçe' sözcüğüne en yakın tutar; sözcük yoksa kayıp ya da gelir diye anılmayan ilk TL tutarı."""
    tutarlar = [s for s in sayilari_bul(istem)
                if (s.boyut == "para" or (s.boyut is None and s.gorunum.split()[-1] in OLCEK))
                and not re.match(r"[\w\s]{0,12}?(?:dolar|avro|euro|usd|eur|[$€])", istem[s.konum:], re.IGNORECASE)]
    if yerler := [m.start() for m in re.finditer("bütçe", istem, re.IGNORECASE)]:
        return min(tutarlar, key=lambda s: min(abs(y - s.konum) for y in yerler), default=None)
    # Yalnız aynı cümleye bakılır: "100 milyon TL ayırdık. Metan kaybını azalt." isteğinde tutar kayıp değil bütçedir.
    return next((s for s in tutarlar if s.boyut == "para"
                 and not re.match(r"[^.?!;\n]{0,25}(?:kayıp|kayb|kaça|açık|zarar|gelir|kazanç|değer)", istem[s.konum:], re.IGNORECASE)), None)


def istem_butcesi(istem: str) -> float | None:
    sayi = butce_sayisi(istem)
    return sayi.deger if sayi else None


def _saha(saha_id: str) -> SiteDetail:
    from .. import evidence
    try:
        return evidence.get_site(saha_id)
    except KeyError:
        raise AracHatasi(f"'{saha_id}' için ayrıntılı kanıt yok.") from None


def saha_kaniti(saha_id: str) -> dict:
    d = _saha(saha_id)
    return {
        "saha": d.summary.name, "il": d.summary.province,
        "tanik_ozeti": {"ok": sum(w.status == "ok" for w in d.witnesses), "toplam": len(d.witnesses)},
        "witnesses": [w.model_dump(exclude={"source_url"}) for w in d.witnesses],
        "reconciliation": {k: n.model_dump() for k, n in d.reconciliation.items()},
        "verdict": d.verdict, "work_order_type": d.work_order_type,
        "production": [y.model_dump() for y in d.production],
        "plumes": [p.model_dump(include={"date", "platform", "emission_kg_h", "uncertainty_kg_h"}) for p in d.plumes],
    }


def kayip_fiyatla(saha_id: str, girdi: KayipFiyatla) -> dict:
    from .. import loss
    return loss.price_loss(LossRequest(site_id=saha_id, **girdi.model_dump())).model_dump()


def mudahale_sec(saha_id: str, girdi: MudahaleSec, istem: str) -> dict:
    from .. import optimize
    istenen = istem_butcesi(istem)
    gereken = VARSAYILAN_BUTCE_TL if istenen is None else istenen
    if abs(gereken - girdi.budget_tl) > 1:
        raise AracHatasi(f"{'İstemdeki bütçe' if istenen is not None else 'İstemde bütçe yok; varsayım'} {tr_para(gereken)}. "
                         f"Araç {tr_para(girdi.budget_tl)} ile çağrıldı; budget_tl={gereken:.0f} kullan.")
    talep = OptimizeRequest(site_id=saha_id, **girdi.model_dump())
    plan = optimize.optimize(talep)
    butce = Num(id="girdi.butce", value=girdi.budget_tl, unit="TL", confidence="yuksek",
                source="İstemdeki bütçe" if istenen is not None else "Varsayım: istemde bütçe yok")
    return {**plan.model_dump(), "notlar": optimize.plan_notlari(talep) if plan.items else [],
            "butce": butce.model_dump(), "butce_varsayim": istenen is None}


_KOORDINAT_ADIMI = "Saha koordinatını işletmeciyle doğrulayın; ölçüm doğru alanda yapılsın."
_ADIMLAR = {
    "sayac": "Tesis işletmecisinden gaz toplama, yakma bacası ve varsa motor sayaç kayıtlarını isteyin: "
             "debi, metan oranı ve çalışma saati. Kayıt yoksa debi ölçer takılmasını planlayın.",
    "uydu": "Gaz görüntüleme kamerası ya da insansız hava aracıyla yüzey metan taraması yapın; "
            "tarih, hava durumu ve tarama hattını kayda geçirin.",
    "model": "Kantar tonaj kayıtlarını, atık kompozisyonunu ve sahanın açılış yılını toplayın; "
             "emisyon modelini saha verisiyle yeniden çalıştırın.",
}


def olcum_planla(saha_id: str, bugun: date | None = None) -> dict:
    from .. import evidence
    d = _saha(saha_id)
    konum_belirsiz = "location_note" in evidence.site_record(saha_id)
    eksikler = [w for w in d.witnesses if w.status != "ok"]
    kart = _kart().get(saha_id, {})
    degerler = []
    if isinstance(v := kart.get("climate_trace_t_yil"), (int, float)):
        degerler.append(Num(id="model.climate_trace", value=v, unit="t CH4/yıl", confidence="dusuk", source="Climate TRACE modeli"))
    if isinstance(v := kart.get("ysepa_at1_t_yil"), (int, float)):
        degerler.append(Num(id="model.ysepa_at1", value=v, unit="t CH4/yıl", confidence="dusuk",
                            source="YSEPA emisyon faktörü × il atık miktarı; varsayım: il atığının tamamı sahaya gidiyor"))
    if bant := kart.get("ipcc_tier1_t_yil"):
        degerler += [Num(id=f"model.ipcc_{uc}", value=bant[uc], unit="t CH4/yıl", confidence="dusuk",
                         source=f"IPCC Tier 1 denge yaklaşımı, {ad} uç") for uc, ad in (("alt", "alt"), ("ust", "üst"))]
    cikti: dict[str, Any] = {
        "eksik_taniklar": [{"tanik": w.title, "durum": w.status} for w in eksikler],
        "adimlar": [*([_KOORDINAT_ADIMI] if konum_belirsiz else []), *(_ADIMLAR[w.key] for w in eksikler)],
        "model_degerleri": {n.id.removeprefix("model."): n.model_dump() for n in degerler},
        "not": "Modeller birbirinden uzak sonuç veriyor; hiçbiri ölçüm değildir.",
    }
    if son := kart.get("kurul_son_tarih"):
        kalan = (date.fromisoformat(son) - (bugun or date.today())).days
        cikti["kurul"] = {
            "ad": "İl İklim Değişikliği Koordinasyon Kurulu", "son_tarih": date.fromisoformat(son).strftime("%d.%m.%Y"),
            "kalan_gun": Num(id="kurul.kalan_gun", value=max(kalan, 0), unit="gün", confidence="yuksek",
                             source="YİDEP Yönetmeliği, Geçici Madde 1").model_dump(),
        }
    return cikti


def belge_ara(girdi: BelgeAra) -> dict:
    from .. import belgebul
    return {"sorgu": girdi.sorgu, "hits": [h.model_dump() for h in belgebul.search(girdi.sorgu)]}


def calistir(ad: str, girdi: Girdi, saha_id: str, istem: str) -> dict:
    """is_emri_gonder dışındaki araçları çalıştırır."""
    match girdi:
        case SahaKaniti():
            return saha_kaniti(saha_id)
        case KayipFiyatla():
            return kayip_fiyatla(saha_id, girdi)
        case MudahaleSec():
            return mudahale_sec(saha_id, girdi, istem)
        case OlcumPlanla():
            return olcum_planla(saha_id)
        case BelgeAra():
            return belge_ara(girdi)
    raise AracHatasi(f"Bilinmeyen araç: {ad}")
