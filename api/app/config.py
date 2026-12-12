import os
from pathlib import Path

ROOT = Path(os.getenv("SK_ROOT", Path(__file__).resolve().parents[2]))
DATA = ROOT / "data"
REPLAYS = ROOT / "replays"

AGENT_MODEL = os.getenv("AGENT_MODEL", "claude-opus-5-5")
AGENT_EFFORT = os.getenv("AGENT_EFFORT", "low")
AGENT_TIMEOUT_S = float(os.getenv("AGENT_TIMEOUT_S", "75"))
DEMO_KEY = os.getenv("DEMO_KEY", "")
HAS_LLM = bool(os.getenv("ANTHROPIC_API_KEY"))
