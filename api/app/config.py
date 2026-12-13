import os
from pathlib import Path

ROOT = Path(os.getenv("SK_ROOT", Path(__file__).resolve().parents[2]))
DATA = ROOT / "data"
REPLAYS = ROOT / "replays"

# Yerel, ince ayarlı model: llama.cpp sunucusu (deploy/llm). LLM_URL boşsa kullanılmaz.
# LLM_SOKET: adres yerine unix soketi; modelin çalıştığı bilgisayardan açılan SSH tüneli (deploy/llm/README.md).
LLM_SOKET = os.getenv("LLM_SOKET", "")
LLM_URL = os.getenv("LLM_URL", "") or ("http://model/v1" if LLM_SOKET else "")
LLM_MODEL = os.getenv("LLM_MODEL", "SifirKacak-4B")
YEREL_TIMEOUT_S = float(os.getenv("YEREL_TIMEOUT_S", "75"))
HAS_YEREL = bool(LLM_URL)
CEVAP_GOREVI = os.getenv("CEVAP_GOREVI") == "1"  # "soruyu cevapla" görevini bilen model bağlanınca açılır

MODEL_ADI = {"yerel": LLM_MODEL}  # dil modeli çalıştıran modlar
DEMO_KEY = os.getenv("DEMO_KEY", "")
