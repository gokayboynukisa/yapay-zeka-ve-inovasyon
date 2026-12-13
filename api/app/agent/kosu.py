"""Tek bir ajan koşusu: olay günlüğü, araç çıktıları, iş emri ve bellek içi koşu deposu."""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
import time
from collections import OrderedDict
from collections.abc import AsyncIterator
from datetime import date
from typing import Any

from pydantic import ValidationError

from ..contracts import AgentEvent, Claim, Num, PlanItem, VerifyIssue, VerifyResult, WorkOrder
from .araclar import ARACLAR, KOD_ARACLARI, AracHatasi, IsEmriGonder, calistir
from .sayilar import tr_para
from .verifier import TASLAK, verify, yol_coz

log = logging.getLogger(__name__)
GUVEN_SIRASI = ("dusuk", "orta", "yuksek")


class KosuHatasi(Exception):
    """Koşunun yedek moda geçmesini gerektiren durum. Metni kullanıcıya gösterilir."""


class BosPlan(KosuHatasi):
    """Bütçe hiçbir iş paketine yetmiyor. Yazacak bir plan olmadığı için başka dil modeli denenmez, kural planı durumu açıklar."""


class KapsamDisi(KosuHatasi):
    """İstek konu dışı ya da başka sahayla ilgili. Yedek moda geçilmez; açıklama kullanıcıya gösterilir."""

    def __init__(self, metin: str, modelden: bool = False):
        super().__init__(metin)
        self.modelden = modelden  # açıklamayı kendi modelimiz mi yazdı


class Kosu:
    def __init__(self, istem: str, saha_id: str, mod: str):
        self.id = secrets.token_urlsafe(18)
        self.istem, self.saha_id, self.mod = istem, saha_id, mod
        self.olaylar: list[AgentEvent] = []
        self.ciktilar: dict[str, dict] = {}
        self.is_emri: WorkOrder | None = None
        self.ret_sayisi = 0
        self.konu_ici = False  # isteğin konuyla ilgili olduğu kesinleşti mi
        self.model_izinli = True  # bu koşu yerel modele canlı yazdırabilir mi
        self.oncelikli = False  # sunum anahtarıyla başlatıldı: model meşgulse sıraya girer, ziyaretçi gibi hazır metne düşmez
        self.once_hazir = False  # kanıtın hazır metni varsa modele yeniden yazdırma (scripts/metin_yazdir.py)
        self.hazir_nedeni = ""  # canlı yazım neden kullanılamadı
        self.niyet: Any = None  # soru.Niyet: istek soru mu, eylem mi (soru.py)
        self.cevap: dict | None = None  # yayılan soru cevabı
        self.bitti = False
        self._cagri = 0
        self._basla = time.monotonic()
        self._yeni = asyncio.Event()

    def yay(self, tip: str, **veri: Any) -> None:
        self.ekle(AgentEvent(id=len(self.olaylar) + 1, type=tip, t=round(time.monotonic() - self._basla, 2), data=veri))

    def ekle(self, olay: AgentEvent) -> None:
        self.olaylar.append(olay)
        self.bitti = self.bitti or olay.type == "done"
        self._yeni.set()
        self._yeni = asyncio.Event()

    async def akis(self, son_id: int = 0) -> AsyncIterator[AgentEvent]:
        """son_id'den sonraki olayları verir, koşu bitene kadar yenilerini bekler."""
        i = max(son_id, 0)
        while True:
            bekle = self._yeni
            while i < len(self.olaylar):
                yield self.olaylar[i]
                i += 1
            if self.bitti:
                return
            await bekle.wait()

    async def arac(self, ad: str, ham_girdi: Any) -> tuple[str, dict, bool]:
        """Aracı çalıştırır. (kaynak_id, çıktı, başarılı mı) döner; hatalar da çıktıdır."""
        self._cagri += 1
        while f"t{self._cagri}" in self.ciktilar:  # kayıttan oynatılan koşunun kimlikleri ezilmesin
            self._cagri += 1
        kimlik = f"t{self._cagri}"
        self.yay("tool_call", tool_call_id=kimlik, name=ad, input=ham_girdi)
        basla = time.monotonic()
        try:
            sinif = ARACLAR.get(ad) or KOD_ARACLARI.get(ad)
            if sinif is None:
                raise AracHatasi(f"Bilinmeyen araç: {ad}")
            girdi = sinif.model_validate(ham_girdi)
            if isinstance(girdi, IsEmriGonder):
                cikti, tamam = self._is_emri_gonder(girdi)
            else:
                cikti = await asyncio.to_thread(calistir, ad, girdi, self.saha_id, self.istem)
                self.ciktilar[kimlik] = cikti
                tamam = True
        except ValidationError as e:
            alanlar = ", ".join(".".join(map(str, h["loc"])) or "girdi" for h in e.errors())
            cikti, tamam = {"hata": f"Araç girdisi şemaya uymuyor: {alanlar}"}, False
        except AracHatasi as e:
            cikti, tamam = {"hata": str(e)}, False
        except Exception:
            log.exception("%s aracı çalışmadı", ad)
            cikti, tamam = {"hata": f"{ad} şu anda çalışmıyor."}, False
        cikti = {"kaynak_id": kimlik, **cikti}
        self.yay("tool_result", tool_call_id=kimlik, name=ad, ok=tamam, output=cikti,
                 ms=round((time.monotonic() - basla) * 1000))
        return kimlik, cikti, tamam

    def _is_emri_gonder(self, girdi: IsEmriGonder) -> tuple[dict, bool]:
        is_emri = is_emri_kur(self.saha_id, girdi, self.ciktilar)
        sonuc = verify(is_emri, self.ciktilar)
        self.yay("validator", attempt=self.ret_sayisi + 1, **sonuc.model_dump())
        if not sonuc.ok:
            self.ret_sayisi += 1
            return {"hata": "Doğrulayıcı reddetti. Yalnızca sorunlu iddiaları düzeltip yeniden gönder.",
                    "sorunlar": [s.model_dump() for s in sonuc.issues]}, False
        self.is_emri = is_emri
        self.yay("work_order", work_order=is_emri.model_dump())
        return {"kabul": True, "denetlenen_rakam": sonuc.checked}, True

    def dogrula(self, is_emri: WorkOrder) -> VerifyResult:
        """Değiştirilmiş iş emrini denetler. Sunucunun doldurduğu alanlar kabul edilen iş emriyle aynı kalmalıdır."""
        sonuc = verify(is_emri, self.ciktilar)
        sorunlar = sonuc.issues + (_sunucu_alanlari(is_emri, self.is_emri) if self.is_emri else [])
        return VerifyResult(ok=not sorunlar, checked=sonuc.checked, issues=sorunlar)


def _sunucu_alanlari(yeni: WorkOrder, asil: WorkOrder) -> list[VerifyIssue]:
    sorunlar = [VerifyIssue(where=alan, number=getattr(yeni, alan),
                            problem=f"Kabul edilen iş emrinde '{getattr(asil, alan)}' yazıyor.")
                for alan in ("saha_id", "saha", "guven", "tarih") if getattr(yeni, alan) != getattr(asil, alan)]
    if [k.code for k in yeni.kalemler] != [k.code for k in asil.kalemler] or yeni.toplamlar.keys() != asil.toplamlar.keys():
        sorunlar.append(VerifyIssue(where="kalemler", number=str(len(yeni.kalemler)),
                                    problem="Kalem ya da toplam listesi kabul edilen iş emrinden farklı."))
    return sorunlar


def _son(ciktilar: dict[str, dict], alan: str) -> dict | None:
    return next((c for c in reversed(ciktilar.values()) if alan in c), None)


ORNEK_BUTCE_UYARISI = ("Örnek bütçe: istemde bütçe yazmıyordu; plan örnek olarak seçilen bütçeyle kuruldu. Kendi bütçenizi yazarsanız "
                       "plan ona göre kurulur.")


def ornek_butce_notu(butce: float) -> str:
    """İstekte bütçe yokken koşu satırında gösterilen açıklama: bütçe uydurulmuş gibi görünmesin."""
    return (f"İstekte bütçe yok; plan örnek olarak {tr_para(butce)} bütçeyle kuruluyor ve iş emrinde “örnek bütçe” diye yazılıyor. "
            "Kendi bütçenizi yazarsanız plan ona göre kurulur.")


def _ornek_butce(iddia: Claim, plan_id: str | None) -> Claim:
    """Varsayılan bütçeye dayanan cümlede bütçe "örnek bütçe" diye yazılır ("25 milyon TL örnek bütçeyle seçilen plan ...")."""
    if plan_id is None or "örnek" in iddia.text.lower() or not any(
            r.tool_call_id == plan_id and r.json_path.startswith("butce") for r in iddia.refs):
        return iddia
    metin = re.sub(r"\b([Bb])ütçe", lambda m: f"{'Ö' if m[1] == 'B' else 'ö'}rnek bütçe", iddia.text, count=1)
    return iddia.model_copy(update={"text": metin})


def _guven(tip: str, ozet: Claim, plan: dict | None, ciktilar: dict[str, dict]) -> str:
    """Özetin ve planın dayandığı en zayıf rakam kadar güven; ölçüm iş emrinde her zaman düşük."""
    if tip == "olcum":
        return "dusuk"
    toplamlar = (plan or {}).get("totals", {})
    guvenler = [toplamlar[ad]["confidence"] for ad in ("cost_tl", "captured_t_h") if ad in toplamlar]
    for r in ozet.refs:
        dugum, ust = yol_coz(ciktilar.get(r.tool_call_id, {}), r.json_path)
        guvenler += [d["confidence"] for d in (dugum, ust) if isinstance(d, dict) and "confidence" in d]
    return min(guvenler, key=GUVEN_SIRASI.index, default="dusuk")


def is_emri_kur(saha_id: str, girdi: IsEmriGonder, ciktilar: dict[str, dict]) -> WorkOrder:
    """Metin modelden, tablo ve adımlar araç çıktılarından gelir."""
    kanit, plan, olcum = (_son(ciktilar, a) for a in ("witnesses", "items", "adimlar"))
    if kanit is None:
        raise AracHatasi("Önce saha_kaniti çağrılmalı.")
    uyarilar = ["Uydu değerleri anlık tarama sonucudur; yıllık envanter yerine geçmez."]
    kalemler, toplamlar, adimlar = [], {}, []
    if girdi.tip == "yakalama":
        if plan is None:
            raise AracHatasi("Yakalama iş emrinden önce mudahale_sec çağrılmalı.")
        kalemler = [PlanItem(**k) for k in plan["items"]]
        toplamlar = {k: Num(**n) for k, n in plan["totals"].items()}
        uyarilar.append("Müdahale maliyetleri ve etkileri varsayımdır; siparişten önce teklif ve pilot ölçüm gerekir.")
        uyarilar += plan.get("notlar", [])
        if plan.get("butce_varsayim"):
            uyarilar.insert(0, ORNEK_BUTCE_UYARISI)
    else:
        if olcum is None:
            raise AracHatasi("Ölçüm iş emrinden önce olcum_planla çağrılmalı.")
        adimlar = olcum["adimlar"]
        uyarilar += ["Katalogda tüy görünmemesi sahada kaçak olmadığı anlamına gelmez.",
                     "Ölçüm tamamlanmadan yakalama açığı ve TL değeri hesaplanmaz."]
    ozet = Claim.model_validate(girdi.ozet.model_dump())
    gerekce = [Claim.model_validate(g.model_dump()) for g in girdi.gerekce]
    baslik = girdi.baslik
    if girdi.tip == "yakalama" and plan.get("butce_varsayim"):
        plan_id = next((k for k, c in reversed(ciktilar.items()) if "items" in c), None)
        ozet, gerekce = _ornek_butce(ozet, plan_id), [_ornek_butce(g, plan_id) for g in gerekce]
        baslik = baslik if "örnek bütçe" in baslik.lower() else f"{baslik} (örnek bütçe)"
    return WorkOrder(
        tip=girdi.tip, saha_id=saha_id, saha=kanit["saha"], baslik=baslik, ozet=ozet,
        gerekce=gerekce,
        kalemler=kalemler, toplamlar=toplamlar, olcum_adimlari=adimlar, uyarilar=uyarilar,
        guven=_guven(girdi.tip, ozet, plan, ciktilar), durum=TASLAK, tarih=date.today().strftime("%d.%m.%Y"))


class Depo:
    """Bellek içi koşu deposu. Sınır dolunca en eski koşu silinir."""

    def __init__(self, sinir: int = 200):
        self.sinir = sinir
        self._kosular: OrderedDict[str, Kosu] = OrderedDict()

    def ekle(self, kosu: Kosu) -> None:
        self._kosular[kosu.id] = kosu
        while len(self._kosular) > self.sinir:
            self._kosular.popitem(last=False)

    def getir(self, kosu_id: str) -> Kosu | None:
        return self._kosular.get(kosu_id)
