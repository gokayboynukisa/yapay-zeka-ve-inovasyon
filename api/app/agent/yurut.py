"""Mod seçimi ve yedek zinciri: canlı -> kayıt -> kural. Arayüze her zaman gerçek mod bildirilir."""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from ..config import AGENT_MODEL, AGENT_TIMEOUT_S
from .canli import canli_kosu, istemci_olustur
from .kayit import kaydet, kayit_bul, kayittan_oynat
from .kosu import KapsamDisi, Kosu, KosuHatasi
from .kural import kural_kosusu

log = logging.getLogger(__name__)


def mod_sec(canli_izinli: bool, istem: str, saha_id: str) -> str:
    if canli_izinli:
        return "canli"
    return "kayit" if kayit_bul(istem, saha_id) else "kural"


async def _canli(kosu: Kosu, istemci: Any) -> None:
    try:
        async with asyncio.timeout(AGENT_TIMEOUT_S):
            await canli_kosu(kosu, istemci or istemci_olustur())
    except TimeoutError:
        raise KosuHatasi("Dil modeli süre sınırında bitiremedi.") from None
    if os.getenv("AGENT_KAYDET") == "1":
        await asyncio.to_thread(kaydet, kosu)


async def yurut(kosu: Kosu, istemci: Any = None) -> None:
    """Koşuyu baştan sona yürütür. Hata fırlatmaz; her durumda 'done' olayıyla biter."""
    kosu.yay("run_started", mode=kosu.mod, site_id=kosu.saha_id, prompt=kosu.istem,
             model=AGENT_MODEL if kosu.mod == "canli" else None)
    try:
        if kosu.mod == "canli":
            try:
                await _canli(kosu, istemci)
            except KapsamDisi:
                raise
            except Exception as e:
                if not isinstance(e, KosuHatasi):
                    log.exception("Canlı koşu beklenmedik biçimde durdu")
                neden = str(e) if isinstance(e, KosuHatasi) else "Canlı koşu beklenmedik biçimde durdu."
                if kosu.is_emri is None:
                    _yedege_gec(kosu, mod_sec(False, kosu.istem, kosu.saha_id), neden)
        if kosu.mod == "kayit" and kosu.is_emri is None:
            if kayit := kayit_bul(kosu.istem, kosu.saha_id):
                kosu.yay("progress", text=f"Kayıttan oynatılıyor ({kayit['kayit_zamani'][:10]}, {kayit['model']}).")
                await kayittan_oynat(kosu, kayit)
            else:
                _yedege_gec(kosu, "kural", "Kayıt okunamadı.")
        if kosu.mod == "kural" and kosu.is_emri is None:
            await kural_kosusu(kosu)
    except KosuHatasi as e:
        kosu.yay("error", message=str(e))
    except Exception:
        log.exception("Koşu tamamlanamadı")
        kosu.yay("error", message="Koşu tamamlanamadı.")
    kosu.yay("done", mode=kosu.mod, ok=kosu.is_emri is not None)


def _yedege_gec(kosu: Kosu, yeni_mod: str, neden: str) -> None:
    eski, kosu.mod, kosu.ret_sayisi = kosu.mod, yeni_mod, 0
    kosu.yay("fallback", **{"from": eski, "to": yeni_mod, "mode": yeni_mod, "reason": neden})
