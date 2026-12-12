from fastapi import APIRouter

from ..contracts import OptimizeRequest, OptimizeResult
from ..optimize import optimize as solve

router = APIRouter(tags=["optimize"])


@router.post("/optimize")
def optimize(req: OptimizeRequest) -> OptimizeResult:
    return solve(req)
