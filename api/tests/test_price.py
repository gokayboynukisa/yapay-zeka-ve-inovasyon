from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import price
from app.card import CARD
from app.routers.fiyat import router

GUN = datetime(2026, 12, 12, tzinfo=price.TZ)


def epias_body(gun: datetime = GUN) -> dict:
    return {"items": [{"date": (gun + timedelta(hours=h)).isoformat(), "mcpTr": 1000 + h} for h in range(24)]}


@pytest.fixture(autouse=True)
def temiz_onbellek(monkeypatch, tmp_path):
    monkeypatch.setattr(price, "CACHE", tmp_path / "ptf.json")
    monkeypatch.setattr(price, "_items", [])
    monkeypatch.setattr(price, "_last_try", float("-inf"))


@pytest.fixture
def epias(monkeypatch):
    """httpx.get yerine sahte sunucu; gelen istekleri saklar. state['reply'] değiştirilebilir."""
    state = {"requests": [], "reply": lambda: httpx.Response(200, json=epias_body())}

    def handler(request: httpx.Request) -> httpx.Response:
        state["requests"].append(request)
        return state["reply"]()

    client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(price.httpx, "get", client.get)
    return state


def offline():
    raise httpx.ConnectError("ağ yok")


def test_selects_istanbul_hour_even_when_clock_is_utc(epias):
    num, hour, stale = price.live_price(datetime(2026, 12, 12, 11, 40, tzinfo=timezone.utc))
    assert (num.value, hour, stale) == (1014, "14:00", False)
    assert (num.low, num.high) == (1000, 1023)


def test_request_carries_no_origin_or_referer(epias):
    price.live_price(GUN)
    headers = epias["requests"][0].headers
    assert "origin" not in headers and "referer" not in headers


def test_one_request_serves_the_whole_day(epias):
    for h in range(24):
        assert price.live_price(GUN + timedelta(hours=h))[0].value == 1000 + h
    assert len(epias["requests"]) == 1


def test_offline_without_cache_still_returns_frozen_price(epias):
    epias["reply"] = offline
    out = price.price_snapshot(GUN)
    assert out["live"] is None and out["live_hour"] is None and out["stale"] is True
    assert out["frozen"].value == CARD["sabitler"]["P01"]["deger"]


def test_offline_next_day_serves_last_good_from_disk_as_stale(epias, monkeypatch):
    price.live_price(GUN)
    monkeypatch.setattr(price, "_items", [])
    monkeypatch.setattr(price, "_last_try", float("-inf"))
    epias["reply"] = offline
    ertesi_gun_utc = (GUN + timedelta(days=1, hours=9)).astimezone(timezone.utc)
    num, hour, stale = price.live_price(ertesi_gun_utc)
    assert (num.value, hour, stale) == (1009, "12.12.2026 09:00", True)


def test_failed_source_is_not_hammered(epias):
    epias["reply"] = offline
    for _ in range(5):
        price.live_price(GUN)
    assert len(epias["requests"]) == 1


@pytest.mark.parametrize("reply", [
    lambda: httpx.Response(403, text="Forbidden"),
    lambda: httpx.Response(200, text="<html>bakım</html>"),
    lambda: httpx.Response(200, json={"items": []}),
    lambda: httpx.Response(200, json={"items": None}),
    lambda: httpx.Response(200, json=[1, 2]),
    lambda: httpx.Response(200, json={"items": [{"date": "bozuk", "mcpTr": 1}]}),
])
def test_bad_answers_never_raise(epias, reply):
    epias["reply"] = reply
    assert price.live_price(GUN) == (None, None, True)


def test_corrupt_cache_and_unwritable_disk_never_raise(epias, monkeypatch, tmp_path):
    price.CACHE.write_text("{bozuk", encoding="utf-8")
    assert price.live_price(GUN)[2] is False
    engel = tmp_path / "dosya"
    engel.write_text("")
    monkeypatch.setattr(price, "CACHE", engel / "ptf.json")
    monkeypatch.setattr(price, "_items", [])
    monkeypatch.setattr(price, "_last_try", float("-inf"))
    assert price.live_price(GUN)[2] is False


def test_endpoint_shape(epias):
    epias["reply"] = offline
    app = FastAPI()
    app.include_router(router, prefix="/api")
    body = TestClient(app).get("/api/price").json()
    assert set(body) == {"frozen", "live", "live_hour", "stale"} and body["frozen"]["id"] == "P01"
