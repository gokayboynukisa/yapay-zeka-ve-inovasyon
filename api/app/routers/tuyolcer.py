import json

from fastapi import APIRouter, HTTPException

from ..config import DATA

router = APIRouter(tags=["tuyolcer"])


@router.get("/tuyolcer")
def tuyolcer() -> dict:
    """TüyÖlçer'in önceden hesaplanmış sonuçları. Yeniden üretmek için: python -m tuyolcer.egit"""
    dosya = DATA / "tuyolcer.json"
    if not dosya.exists():
        raise HTTPException(503, "TüyÖlçer sonuçları henüz üretilmedi")
    return json.loads(dosya.read_text(encoding="utf-8"))
