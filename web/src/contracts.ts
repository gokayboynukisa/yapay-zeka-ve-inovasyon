// api/app/contracts.py ile birebir aynı tutulur.
export type Guven = "yuksek" | "orta" | "dusuk";
export type TanikDurum = "ok" | "eksik" | "dusuk_guven";
export type IsEmriTipi = "yakalama" | "olcum";
export interface Num { id: string; value: number; unit: string; low?: number | null; high?: number | null; confidence: Guven; source: string }
export interface Witness { key: "sayac" | "uydu" | "model"; title: string; status: TanikDurum; statement: string; value: Num | null; details: Num[]; source_url: string; as_of: string }
export interface Plume { id: string; date: string; platform: string; emission_kg_h: number | null; uncertainty_kg_h: number | null; wind_ms: number | null; origin: [number, number]; bounds: [number, number, number, number]; image: string | null; scene_image: string | null; own_estimate_kg_h: number | null; own_low: number | null; own_high: number | null }
export interface SiteSummary { id: string; name: string; province: string; lon: number; lat: number; emission_t_h: number | null; detections: number | null; observations: number | null; witness_count: number; has_detail: boolean }
export interface YearPoint { year: number; gross_mwh: number; net_mwh: number | null; capacity_mw: number | null }
export interface SiteDetail { summary: SiteSummary; witnesses: Witness[]; reconciliation: Record<string, Num>; verdict: string; work_order_type: IsEmriTipi; plumes: Plume[]; production: YearPoint[]; polygon: GeoJSON.Feature | null }
export interface LossResult { site_id: string; scenario: string; price_basis: string; results: Record<string, Num>; notes: string[] }
export interface PlanItem { code: string; name: string; cost_tl: number; captured_t_h: number; quantity: string; assumption: boolean }
export interface OptimizeResult { status: "OPTIMAL" | "BOS_PLAN" | "VERI_YETERSIZ"; reason: string; items: PlanItem[]; totals: Record<string, Num>; binding_constraint: string }
export interface DocHit { doc: string; title: string; page: number; passage: string; score: number; url: string }
export interface NumRef { tool_call_id: string; json_path: string }
export interface Claim { text: string; refs: NumRef[] }
export interface WorkOrder { tip: IsEmriTipi; saha_id: string; saha: string; baslik: string; ozet: Claim; gerekce: Claim[]; kalemler: PlanItem[]; olcum_adimlari: string[]; uyarilar: string[]; guven: Guven; durum: string; tarih: string; toplamlar: Record<string, Num> }
export interface VerifyIssue { where: string; number: string; problem: string }
export interface VerifyResult { ok: boolean; checked: number; issues: VerifyIssue[] }
export interface AgentRunCreated { run_id: string; mode: "yerel" | "canli" | "kayit" | "kural" }
export type AgentEventType = "run_started" | "progress" | "tool_call" | "tool_result" | "validator" | "answer" | "work_order" | "fallback" | "done" | "error";
export interface AgentEvent { id: number; type: AgentEventType; t: number; data: any }
