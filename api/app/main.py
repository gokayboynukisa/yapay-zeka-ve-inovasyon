import httpx
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .config import DATA, DEMO_KEY, HAS_LLM, HAS_YEREL, LLM_URL, MODEL_ADI, ROOT
from .routers import agent, belgeler, eyidep, fiyat, optimize, sahalar, tuyolcer

app = FastAPI(title="SIFIR KAÇAK API", docs_url="/api/docs", openapi_url="/api/openapi.json")
for module in (sahalar, optimize, fiyat, tuyolcer, belgeler, eyidep, agent):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health")
def health() -> dict:
    """model: anahtarla başlatılan koşunun ilk deneyeceği dil modeli; llm: çalıştırılabilecek bir dil modeli var mı."""
    mod = "yerel" if _yerel_acik() else "canli"
    return {"ok": True, "model": MODEL_ADI[mod], "llm": bool(DEMO_KEY) and (mod == "yerel" or HAS_LLM)}


def _yerel_acik() -> bool:
    if not HAS_YEREL:
        return False
    try:
        return httpx.get(f"{LLM_URL}/models", timeout=1, trust_env=False).status_code == 200
    except httpx.HTTPError:
        return False


app.mount("/plumes", StaticFiles(directory=DATA / "plumes", check_dir=False), name="plumes")
if (ROOT / "web" / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True), name="web")
