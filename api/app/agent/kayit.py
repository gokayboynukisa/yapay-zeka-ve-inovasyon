"""Gerçek dil modeli koşularının kaydı ve tekrarı. Biçim: replays/README.md"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from ..config import MODEL_ADI, REPLAYS
from ..contracts import AgentEvent, WorkOrder
from .kosu import Kosu
from .sayilar import sade
from .verifier import verify

log = logging.getLogger(__name__)
SURUM = 1


def anahtar(istem: str, saha_id: str) -> str:
    """Büyük/küçük harf, noktalama ve boşluk farklarını yok sayar."""
    kelimeler = " ".join(re.findall(r"\w+", sade(istem)))
    return hashlib.sha256(f"{saha_id}\n{kelimeler}".encode()).hexdigest()[:16]


def kaydet(kosu: Kosu, klasor: Path = REPLAYS) -> Path:
    """Yalnızca baştan sona tek dil modeliyle yürüyen ve doğrulanmış koşu kaydedilir."""
    if kosu.mod not in MODEL_ADI or kosu.is_emri is None or any(o.type in ("fallback", "error") for o in kosu.olaylar):
        raise ValueError("Yalnızca doğrulanmış dil modeli koşusu kaydedilebilir.")
    klasor.mkdir(parents=True, exist_ok=True)
    yol = klasor / f"{anahtar(kosu.istem, kosu.saha_id)}.json"
    yol.write_text(json.dumps({
        "surum": SURUM, "kayit_zamani": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": MODEL_ADI[kosu.mod], "istem": kosu.istem, "site_id": kosu.saha_id,
        "olaylar": [o.model_dump() for o in kosu.olaylar],
        "ciktilar": kosu.ciktilar, "is_emri": kosu.is_emri.model_dump(),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    return yol


def kayit_bul(istem: str, saha_id: str, klasor: Path = REPLAYS) -> dict | None:
    """Aynı istemin kaydı. Bozuk ya da bugünkü doğrulayıcıdan geçmeyen kayıt kullanılmaz."""
    yol = klasor / f"{anahtar(istem, saha_id)}.json"
    try:
        kayit = json.loads(yol.read_text(encoding="utf-8"))
        uygun = kayit["surum"] == SURUM and verify(WorkOrder(**kayit["is_emri"]), kayit["ciktilar"]).ok
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError, ValidationError):
        uygun = False
    if not uygun:
        log.warning("%s kaydı kullanılamıyor", yol.name)
        return None
    return kayit


async def kayittan_oynat(kosu: Kosu, kayit: dict, en_cok_bekleme: float = 2.0) -> None:
    """Olayları özgün aralıklarla yeniden yayar; çok uzun beklemeler kısaltılır."""
    kosu.ciktilar, kosu.is_emri = kayit["ciktilar"], WorkOrder(**kayit["is_emri"])
    onceki, kayma = 0.0, kosu.olaylar[-1].t if kosu.olaylar else 0.0  # yedek olarak oynatılıyorsa zaman geriye gitmesin
    for ham in kayit["olaylar"]:
        olay = AgentEvent(**ham)
        await asyncio.sleep(min(max(olay.t - onceki, 0), en_cok_bekleme))
        onceki = olay.t
        if olay.type not in ("run_started", "done"):
            kosu.ekle(olay.model_copy(update={"id": len(kosu.olaylar) + 1, "t": round(olay.t + kayma, 2)}))
