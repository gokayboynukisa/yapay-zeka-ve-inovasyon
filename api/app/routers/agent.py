"""Ajan koşuları: başlat, olayları izle, iş emrini doğrula, PDF al."""
import asyncio
import hmac
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request, Response
from sse_starlette import EventSourceResponse

from ..agent import onbellek
from ..agent.kosu import Depo, Kosu
from ..agent.yurut import mod_sec, yurut
from ..config import DEMO_KEY, HAS_LLM, HAS_YEREL
from ..contracts import AgentRunCreated, AgentRunRequest, VerifyResult, WorkOrder

router = APIRouter(prefix="/agent/runs")
depo = Depo()
_gorevler: set[asyncio.Task] = set()

DAKIKADA_KOSU = 12  # salondaki herkes aynı ağ adresinden gelebilir; sınır bu yüzden gevşek
EN_COK_IDDIA = 30
EN_COK_KARAKTER = 20_000
EN_COK_REF = 200
EN_COK_KALEM = 100
SAATTE_MODEL = 60  # anahtar sızsa bile fatura ve sunucu yükü sınırlı kalır; dolunca koşu kayıt ya da kural moduyla sürer
DAKIKADA_CANLI = 10  # anahtarsız ziyaretçilerin toplam canlı yazımı; dolunca daha önce yazılmış metinler kullanılır
_model_zamanlar: deque[float] = deque()
_ziyaretci_zamanlar: deque[float] = deque()
_istekler: dict[str, deque[float]] = defaultdict(deque)


def _hiz_siniri(adres: str) -> None:
    simdi = time.monotonic()
    for eski in [a for a, z in _istekler.items() if not z or simdi - z[-1] > 60]:
        del _istekler[eski]
    zamanlar = _istekler[adres]
    while zamanlar and simdi - zamanlar[0] > 60:
        zamanlar.popleft()
    if len(zamanlar) >= DAKIKADA_KOSU:
        raise HTTPException(429, "Çok sık koşu başlatıldı. Bir dakika sonra yeniden deneyin.", {"Retry-After": "60"})
    zamanlar.append(simdi)


def _anahtar_dogru(anahtar: str | None) -> bool:
    return bool(DEMO_KEY) and hmac.compare_digest((anahtar or "").encode(), DEMO_KEY.encode())


def _kotada(zamanlar: deque[float], sure_s: float, en_cok: int) -> bool:
    """Son sure_s saniyedeki koşu sayısı sınırın altındaysa yeni koşuyu sayar ve izin verir."""
    simdi = time.monotonic()
    while zamanlar and simdi - zamanlar[0] > sure_s:
        zamanlar.popleft()
    if len(zamanlar) >= en_cok:
        return False
    zamanlar.append(simdi)
    return True


def _model_izinli(anahtar: str | None) -> bool:
    """Sunum anahtarı: Claude yedeğini açar ve kendi modelimizde öncelik verir."""
    return (HAS_YEREL or HAS_LLM) and _anahtar_dogru(anahtar) and _kotada(_model_zamanlar, 3600, SAATTE_MODEL)


def _kosu(kosu_id: str) -> Kosu:
    if kosu := depo.getir(kosu_id):
        return kosu
    raise HTTPException(404, "Koşu bulunamadı. Sunucu yeniden başlamış olabilir; yeni koşu başlatın.")


def _ayrintili_saha_mi(saha_id: str) -> bool:
    from .. import evidence
    try:
        evidence.get_site(saha_id)
    except KeyError:
        return False
    return True


@router.post("", status_code=201)
async def baslat(istek: AgentRunRequest, request: Request,
                 x_demo_key: Annotated[str | None, Header()] = None) -> AgentRunCreated:
    # Salon tek ağ adresinden çıkar: sunum anahtarı olan, seyirci yüzünden sınıra takılmaz.
    if not _anahtar_dogru(x_demo_key):
        _hiz_siniri(request.client.host if request.client else "?")
    if not _ayrintili_saha_mi(istek.site_id):
        raise HTTPException(404, "Bu saha için ayrıntılı kanıt yok.")
    izin = _model_izinli(x_demo_key)
    # Kendi modelimiz herkese açıktır: bağlıysa canlı yazar, değilse daha önce yazdığı metin kullanılır.
    mod = mod_sec(istek.prompt, istek.site_id, yerel=HAS_YEREL or bool(onbellek.metinler), canli=izin and HAS_LLM)
    kosu = Kosu(istek.prompt.strip(), istek.site_id, mod)
    kosu.oncelikli = izin
    kosu.model_izinli = HAS_YEREL and (izin or _kotada(_ziyaretci_zamanlar, 60, DAKIKADA_CANLI))
    depo.ekle(kosu)
    gorev = asyncio.create_task(yurut(kosu, canli_yedek=izin and HAS_LLM))
    _gorevler.add(gorev)  # referans tutulmazsa görev yarıda toplanabilir
    gorev.add_done_callback(_gorevler.discard)
    return AgentRunCreated(run_id=kosu.id, mode=kosu.mod)


@router.get("/{kosu_id}/events")
async def olaylar(kosu_id: str, last_event_id: Annotated[str | None, Header()] = None) -> Response:
    kosu = _kosu(kosu_id)
    son = int(last_event_id) if last_event_id and last_event_id.isdecimal() and len(last_event_id) < 7 else 0
    if kosu.bitti and son >= len(kosu.olaylar):
        return Response(status_code=204)  # EventSource'un yeniden bağlanmasını durdurur

    async def akis():
        async for olay in kosu.akis(son):
            yield {"id": str(olay.id), "data": olay.model_dump_json()}

    # no-transform: ters vekil akışı sıkıştırmak için bekletmesin
    return EventSourceResponse(akis(), ping=15, headers={"Cache-Control": "no-cache, no-transform"})


@router.post("/{kosu_id}/verify")
def dogrula(kosu_id: str, is_emri: WorkOrder) -> VerifyResult:
    """Gönderilen iş emrini bu koşunun saklanan araç çıktılarıyla karşılaştırır."""
    kosu = _kosu(kosu_id)
    iddialar = [is_emri.ozet, *is_emri.gerekce]
    karakter = sum(len(c.text) for c in iddialar) + sum(map(len, [is_emri.baslik, *is_emri.olcum_adimlari, *is_emri.uyarilar]))
    ref = sum(len(c.refs) for c in iddialar)
    kalem = len(is_emri.kalemler) + len(is_emri.toplamlar)
    if len(iddialar) > EN_COK_IDDIA or karakter > EN_COK_KARAKTER or ref > EN_COK_REF or kalem > EN_COK_KALEM:
        raise HTTPException(413, "İş emri çok uzun.")
    return kosu.dogrula(is_emri)


@router.get("/{kosu_id}/is-emri.pdf")
def is_emri_pdf(kosu_id: str) -> Response:
    kosu = _kosu(kosu_id)
    if kosu.is_emri is None:
        raise HTTPException(409, "Bu koşuda doğrulanmış iş emri yok.")
    from ..pdf import work_order_pdf
    return Response(work_order_pdf(kosu.is_emri), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="is-emri-{kosu.saha_id}.pdf"'})
