from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .agent import onbellek, yerel
from .config import DATA, LLM_MODEL, ROOT
from .routers import agent, belgeler, eyidep, fiyat, optimize, sahalar, tuyolcer

app = FastAPI(title="SIFIR KAÇAK API", docs_url="/api/docs", openapi_url="/api/openapi.json")
for module in (sahalar, optimize, fiyat, tuyolcer, belgeler, eyidep, agent):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health")
async def health() -> dict:
    """model: kendi dil modelimiz; llm ve canli_yerel: model şu an bağlı mı; yazilmis: hazır metni olan kanıt sayısı."""
    canli_yerel, yazilmis = await yerel.model_acik(), len(onbellek.metinler)
    return {"ok": True, "model": LLM_MODEL, "llm": canli_yerel, "canli_yerel": canli_yerel, "yazilmis": yazilmis}


app.mount("/plumes", StaticFiles(directory=DATA / "plumes", check_dir=False), name="plumes")
if (ROOT / "web" / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True), name="web")
