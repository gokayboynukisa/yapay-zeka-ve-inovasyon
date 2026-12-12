"""Ajan koşuları: başlat, olayları izle, iş emrini doğrula, PDF al."""
import asyncio
import hmac
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request, Response
from sse_starlette import EventSourceResponse

from ..agent.kosu import Depo, Kosu
from ..agent.yurut import mod_sec, yurut
from ..config import DEMO_KEY, HAS_LLM
from ..contracts import AgentRunCreated, AgentRunRequest, VerifyResult, WorkOrder

router = APIRouter(prefix="/agent/runs")
depo = Depo()
_gorevler: set[asyncio.Task] = set()

DAKIKADA_KOSU = 12  # salondaki herkes aynı ağ adresinden gelebilir; sınır bu yüzden gevşek
EN_COK_IDDIA = 30
EN_COK_KARAKTER = 20_000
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


def _canli_izinli(anahtar: str | None) -> bool:
    return HAS_LLM and bool(DEMO_KEY) and hmac.compare_digest((anahtar or "").encode(), DEMO_KEY.encode())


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
    canli = _canli_izinli(x_demo_key)
    if not canli:  # salon tek ağ adresinden çıkar; sunucunun kendi koşusu seyirci yüzünden sınıra takılmasın
        _hiz_siniri(request.client.host if request.client else "?")
    if not _ayrintili_saha_mi(istek.site_id):
        raise HTTPException(404, "Bu saha için ayrıntılı kanıt yok.")
    kosu = Kosu(istek.prompt.strip(), istek.site_id, mod_sec(canli, istek.prompt, istek.site_id))
    depo.ekle(kosu)
    gorev = asyncio.create_task(yurut(kosu))
    _gorevler.add(gorev)  # referans tutulmazsa görev yarıda toplanabilir
    gorev.add_done_callback(_gorevler.discard)
    return AgentRunCreated(run_id=kosu.id, mode=kosu.mod)


@router.get("/{kosu_id}/events")
async def olaylar(kosu_id: str, last_event_id: Annotated[str | None, Header()] = None) -> Response:
    kosu = _kosu(kosu_id)
    son = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0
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
    if len(iddialar) > EN_COK_IDDIA or karakter > EN_COK_KARAKTER:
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
