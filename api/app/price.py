"""Elektrik fiyatı: sunumda kullanılan donmuş PTF (P01) ve EPİAŞ'tan bugünün saatlik PTF'si."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from .card import constant_num
from .config import DATA
from .contracts import Num

URL = "https://seffaflik.epias.com.tr/electricity-service/v1/dashboard/day-ahead-market"
TZ = ZoneInfo("Europe/Istanbul")
CACHE = DATA / "raw" / "ptf_son_iyi.json"
RETRY_AFTER_S = 60

_lock = threading.Lock()
_items: list[dict] = []
_last_try = float("-inf")


def _parse(raw: list[dict]) -> list[dict]:
    items = [{"date": datetime.fromisoformat(i["date"]), "mcpTr": float(i["mcpTr"])} for i in raw]
    if not items:
        raise ValueError("fiyat listesi boş")
    return items


def _fetch() -> list[dict]:
    # EPİAŞ yabancı Origin başlığına 403 döner; httpx bu başlığı kendiliğinden eklemez.
    response = httpx.get(URL, timeout=4.0)
    response.raise_for_status()
    return _parse(response.json()["items"])


def _read_cache() -> list[dict]:
    try:
        return _parse(json.loads(CACHE.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _write_cache(items: list[dict]) -> None:
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(items, default=datetime.isoformat), encoding="utf-8")
    except OSError:
        pass  # salt okunur diskte bellekteki kopya yeter


def _at_hour(items: list[dict], now: datetime) -> dict | None:
    hour = now.replace(minute=0, second=0, microsecond=0)
    return next((i for i in items if i["date"] == hour), None)


def _current_items(now: datetime) -> list[dict]:
    """Gün içi PTF yayımlandıktan sonra değişmez; içinde bulunulan saat eldeyse yeniden istek atılmaz."""
    global _items, _last_try
    with _lock:
        _items = _items or _read_cache()
        if _at_hour(_items, now) or time.monotonic() - _last_try < RETRY_AFTER_S:
            return _items
        _last_try = time.monotonic()
        try:
            _items = _fetch()
            _write_cache(_items)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            pass  # son iyi liste kalır, çağıran 'eski' olarak işaretler
        return _items


def live_price(now: datetime | None = None) -> tuple[Num | None, str | None, bool]:
    """(fiyat, saat etiketi, eski mi). Ağ yoksa son iyi günün aynı saatini 'eski' diye verir, hata atmaz."""
    now = (now or datetime.now(TZ)).astimezone(TZ)
    items = _current_items(now)
    if not items:
        return None, None, True
    item = _at_hour(items, now)
    stale = item is None
    if item is None:
        item = next((i for i in items if i["date"].hour == now.hour), items[-1])
    at = item["date"]
    prices = [i["mcpTr"] for i in items]
    num = Num(
        id="PTF_CANLI", value=round(item["mcpTr"], 2), unit="TL/MWh",
        low=round(min(prices), 2), high=round(max(prices), 2),
        confidence="dusuk" if stale else "yuksek",
        source=f"EPİAŞ Şeffaflık, gün öncesi piyasası PTF, {at:%d.%m.%Y %H:%M}; bant günün en düşük ve en yüksek saati",
    )
    return num, f"{at:%d.%m.%Y %H:%M}" if stale else f"{at:%H:%M}", stale


def price_snapshot(now: datetime | None = None) -> dict:
    live, live_hour, stale = live_price(now)
    return {"frozen": constant_num("P01"), "live": live, "live_hour": live_hour, "stale": stale}
