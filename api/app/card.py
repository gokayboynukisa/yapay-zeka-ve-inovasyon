"""Rakam kartı: hesaplarda geçen bütün sabitler data/rakam_karti.json'dan okunur."""
from __future__ import annotations

import json

from .config import DATA
from .contracts import Num

CARD: dict = json.loads((DATA / "rakam_karti.json").read_text(encoding="utf-8"))

HOURS_PER_YEAR = 8760
# Varsayım: kartta ayrı sabit olarak yer almaz, "I02_bos_mw_90" bu oranla hesaplandı.
ENGINE_AVAILABILITY = 0.90


def constant(key: str) -> float:
    return CARD["sabitler"][key]["deger"]


def bounds(key: str) -> tuple[float, float]:
    entry = CARD["sabitler"][key]
    return entry["alt"], entry["ust"]


def constant_num(key: str) -> Num:
    entry = CARD["sabitler"][key]
    return Num(id=key, value=entry["deger"], unit=entry["birim"], low=entry.get("alt"), high=entry.get("ust"),
               confidence=entry["guven"], source=entry["kaynak"])


def tr(value: float, digits: int = 1) -> str:
    """1234.5 -> '1.234,5'"""
    return f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))
