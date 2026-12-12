from fastapi import APIRouter, HTTPException, Response

from ..eyidep import draft_csv, draft_row

router = APIRouter(tags=["eyidep"])


@router.get("/eyidep/{site_id}.csv")
def eyidep_csv(site_id: str) -> Response:
    try:
        body = draft_csv(site_id)
    except KeyError:
        raise HTTPException(404, "Bu saha için taslak satır yok.") from None
    headers = {"Content-Disposition": f'attachment; filename="TASLAK-ysepa-at1-{site_id}.csv"'}
    return Response(body, media_type="text/csv; charset=utf-8", headers=headers)


@router.get("/eyidep/{site_id}")
def eyidep(site_id: str) -> dict:
    try:
        return draft_row(site_id)
    except KeyError:
        raise HTTPException(404, "Bu saha için taslak satır yok.") from None
