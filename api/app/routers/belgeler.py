from fastapi import APIRouter, Query

from ..belgebul import search
from ..contracts import DocHit

router = APIRouter()


@router.get("/belgeler")
def belgeler(q: str = Query(min_length=2, max_length=200), k: int = Query(3, ge=1, le=10)) -> list[DocHit]:
    return search(q, k)
