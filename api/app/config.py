import os
from pathlib import Path

ROOT = Path(os.getenv("SK_ROOT", Path(__file__).resolve().parents[2]))
DATA = ROOT / "data"
REPLAYS = ROOT / "replays"

# Yerel, ince ayarlı model: llama.cpp sunucusu (deploy/llm). LLM_URL boşsa kullanılmaz.
LLM_URL = os.getenv("LLM_URL", "")
LLM_MODEL = os.getenv("LLM_MODEL", "SifirKacak-4B")
YEREL_TIMEOUT_S = float(os.getenv("YEREL_TIMEOUT_S", "75"))
HAS_YEREL = bool(LLM_URL)

# Yedek dil modeli: Claude API.
AGENT_MODEL = os.getenv("AGENT_MODEL", "claude-opus-5-5")
AGENT_EFFORT = os.getenv("AGENT_EFFORT", "low")
AGENT_TIMEOUT_S = float(os.getenv("AGENT_TIMEOUT_S", "75"))
HAS_LLM = bool(os.getenv("ANTHROPIC_API_KEY"))

MODEL_ADI = {"yerel": LLM_MODEL, "canli": AGENT_MODEL}  # dil modeli çalıştıran modlar
DEMO_KEY = os.getenv("DEMO_KEY", "")
