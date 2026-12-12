from fastapi import APIRouter
from pydantic import BaseModel

from ..contracts import Num
from ..price import price_snapshot

router = APIRouter(tags=["fiyat"])


class PriceOut(BaseModel):
    frozen: Num
    live: Num | None
    live_hour: str | None
    stale: bool


@router.get("/price", response_model=PriceOut)
def price() -> dict:
    return price_snapshot()
