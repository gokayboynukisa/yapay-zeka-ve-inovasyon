from fastapi import APIRouter, HTTPException

from ..contracts import LossRequest, LossResult, SiteDetail, SiteSummary
from ..evidence import get_site, list_sites
from ..loss import price_loss

router = APIRouter(tags=["sahalar"])


@router.get("/sites")
def sites() -> list[SiteSummary]:
    return list_sites()


@router.get("/sites/{site_id}")
def site_detail(site_id: str) -> SiteDetail:
    try:
        return get_site(site_id)
    except KeyError:
        raise HTTPException(404, "Bu saha için ayrıntılı kanıt yok.") from None


@router.post("/loss")
def loss(req: LossRequest) -> LossResult:
    if req.site_id not in {site.id for site in list_sites()}:
        raise HTTPException(404, "Bilinmeyen saha.")
    return price_loss(req)
