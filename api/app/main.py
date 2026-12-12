from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .config import AGENT_MODEL, DATA, HAS_LLM, ROOT
from .routers import agent, belgeler, eyidep, fiyat, optimize, sahalar, tuyolcer

app = FastAPI(title="SIFIR KAÇAK API", docs_url="/api/docs", openapi_url="/api/openapi.json")
for module in (sahalar, optimize, fiyat, tuyolcer, belgeler, eyidep, agent):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "model": AGENT_MODEL, "llm": HAS_LLM}


app.mount("/plumes", StaticFiles(directory=DATA / "plumes", check_dir=False), name="plumes")
if (ROOT / "web" / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True), name="web")
