"""Ortak veri sözleşmeleri. web/src/contracts.ts ile birebir aynı tutulur."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Guven = Literal["yuksek", "orta", "dusuk"]
TanikDurum = Literal["ok", "eksik", "dusuk_guven"]
IsEmriTipi = Literal["yakalama", "olcum"]


class Num(BaseModel):
    """Kaynağı ve bandı olan tek bir rakam."""
    id: str
    value: float
    unit: str
    low: float | None = None
    high: float | None = None
    confidence: Guven = "orta"
    source: str = ""


class Witness(BaseModel):
    key: Literal["sayac", "uydu", "model"]
    title: str
    status: TanikDurum
    statement: str = Field(description="Tanığın tek cümlelik ifadesi")
    value: Num | None = None
    details: list[Num] = []
    source_url: str = ""
    as_of: str = ""


class Plume(BaseModel):
    id: str
    date: str
    platform: str
    emission_kg_h: float | None
    uncertainty_kg_h: float | None
    wind_ms: float | None
    origin: tuple[float, float]
    bounds: tuple[float, float, float, float]
    image: str | None = Field(None, description="/plumes/... şeffaf PNG")
    scene_image: str | None = None
    own_estimate_kg_h: float | None = Field(None, description="TüyÖlçer sonucu")
    own_low: float | None = None
    own_high: float | None = None


class SiteSummary(BaseModel):
    id: str
    name: str
    province: str
    lon: float
    lat: float
    emission_t_h: float | None
    detections: int | None = None
    observations: int | None = None
    witness_count: int = Field(0, description="'ok' durumundaki tanık sayısı")
    has_detail: bool = False


class YearPoint(BaseModel):
    year: int
    gross_mwh: float
    net_mwh: float | None = None
    capacity_mw: float | None = None


class SiteDetail(BaseModel):
    summary: SiteSummary
    witnesses: list[Witness]
    reconciliation: dict[str, Num]
    verdict: str
    work_order_type: IsEmriTipi
    plumes: list[Plume] = []
    production: list[YearPoint] = []
    polygon: dict[str, Any] | None = None


class LossRequest(BaseModel):
    site_id: str = "seymen"
    scenario: Literal["geri_donus_2023", "artis_1ts", "teorik_tavan"] = "geri_donus_2023"
    price_basis: Literal["ptf", "yekdem"] = "ptf"


class LossResult(BaseModel):
    site_id: str
    scenario: str
    price_basis: str
    results: dict[str, Num]
    notes: list[str] = []


class OptimizeRequest(BaseModel):
    site_id: str = "seymen"
    budget_tl: float
    idle_case: Literal["kagit", "kullanilabilir"] = "kullanilabilir"


class PlanItem(BaseModel):
    code: str
    name: str
    cost_tl: float
    captured_t_h: float
    quantity: str
    assumption: bool = True


class OptimizeResult(BaseModel):
    status: Literal["OPTIMAL", "BOS_PLAN", "VERI_YETERSIZ"]
    reason: str
    items: list[PlanItem] = []
    totals: dict[str, Num] = {}
    binding_constraint: str = ""


class DocHit(BaseModel):
    doc: str
    title: str
    page: int
    passage: str
    score: float
    url: str = ""


class NumRef(BaseModel):
    tool_call_id: str
    json_path: str = Field(description="ör. results.net_tl.value")


class Claim(BaseModel):
    text: str
    refs: list[NumRef]


class WorkOrder(BaseModel):
    tip: IsEmriTipi
    saha_id: str
    saha: str
    baslik: str
    ozet: Claim
    gerekce: list[Claim]
    kalemler: list[PlanItem] = Field(default_factory=list, description="Sunucu optimize çıktısından doldurur")
    olcum_adimlari: list[str] = []
    uyarilar: list[str] = []
    guven: Guven
    durum: str = "TASLAK – onay yetkilide"
    tarih: str = ""
    toplamlar: dict[str, Num] = {}


class VerifyIssue(BaseModel):
    where: str
    number: str
    problem: str


class VerifyResult(BaseModel):
    ok: bool
    checked: int
    issues: list[VerifyIssue] = []


class AgentRunRequest(BaseModel):
    prompt: str = Field(max_length=600)
    site_id: str = "seymen"


class AgentRunCreated(BaseModel):
    run_id: str
    mode: Literal["yerel", "canli", "kayit", "kural"]


class AgentEvent(BaseModel):
    """SSE 'data' alanı. type: run_started | progress | tool_call | tool_result |
    validator | answer | work_order | fallback | done | error"""
    id: int
    type: str
    t: float = Field(description="Koşu başından saniye")
    data: dict[str, Any]
