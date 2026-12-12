from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .agent import onbellek, yerel
from .config import DATA, DEMO_KEY, HAS_LLM, MODEL_ADI, ROOT
from .routers import agent, belgeler, eyidep, fiyat, optimize, sahalar, tuyolcer

app = FastAPI(title="SIFIR KAÇAK API", docs_url="/api/docs", openapi_url="/api/openapi.json")
for module in (sahalar, optimize, fiyat, tuyolcer, belgeler, eyidep, agent):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health")
async def health() -> dict:
    """model: koşunun ilk deneyeceği dil modeli; llm: şu an canlı yazabilen bir dil modeli var mı; yazilmis: hazır metni olan kanıt sayısı."""
    canli_yerel, yazilmis = await yerel.model_acik(), len(onbellek.metinler)
    return {"ok": True, "model": MODEL_ADI["yerel" if canli_yerel or yazilmis else "canli"],
            "llm": canli_yerel or (bool(DEMO_KEY) and HAS_LLM), "canli_yerel": canli_yerel, "yazilmis": yazilmis}


app.mount("/plumes", StaticFiles(directory=DATA / "plumes", check_dir=False), name="plumes")
if (ROOT / "web" / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True), name="web")
