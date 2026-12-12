// Tek veri kapısı. Uçlar docs/SOZLESME.md'de; ?fixture=1 verilirse örnek veriyle çalışır.
import type { AgentEvent, AgentRunCreated, LossResult, Num, SiteDetail, SiteSummary, VerifyResult, WorkOrder } from "./contracts";
import { olaylariDinle } from "./olaylar";

export type FiyatTabani = "ptf" | "yekdem";
export interface Saglik {
  ok: boolean;
  model: string;
  llm: boolean;
  canli_yerel?: boolean;
  yazilmis?: number;
}
export interface Fiyat {
  frozen: Num | null;
  live: Num | null;
  live_hour?: number | string | null;
  stale?: boolean;
}

export interface Kaynak {
  saglik(): Promise<Saglik>;
  sahalar(): Promise<SiteSummary[]>;
  saha(id: string): Promise<SiteDetail>;
  kayip(siteId: string, taban: FiyatTabani): Promise<LossResult>;
  fiyat(): Promise<Fiyat>;
  tuyolcer(): Promise<unknown>;
  envanter(siteId: string): Promise<unknown>;
  kosuBaslat(prompt: string, siteId: string, anahtar: string): Promise<AgentRunCreated>;
  kosuIzle(runId: string, olay: (e: AgentEvent) => void, koptu: () => void): () => void;
  dogrula(runId: string, wo: WorkOrder): Promise<VerifyResult>;
  pdfYolu(runId: string): string | null;
}

async function iste<T>(yol: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(yol, { ...init, signal: AbortSignal.timeout(20_000) });
  } catch {
    throw new Error("Sunucuya ulaşılamadı.");
  }
  if (!r.ok) {
    const govde = await r.json().catch(() => null);
    const detay = typeof govde?.detail === "string" ? govde.detail : "";
    throw new Error(detay || `Sunucu ${r.status} döndürdü.`);
  }
  return r.json() as Promise<T>;
}

const post = (govde: unknown, ek: Record<string, string> = {}): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json", ...ek },
  body: JSON.stringify(govde),
});

const gercek: Kaynak = {
  saglik: () => iste("/api/health"),
  sahalar: () => iste("/api/sites"),
  saha: (id) => iste(`/api/sites/${encodeURIComponent(id)}`),
  kayip: (site_id, price_basis) => iste("/api/loss", post({ site_id, scenario: "geri_donus_2023", price_basis })),
  fiyat: () => iste("/api/price"),
  tuyolcer: () => iste("/api/tuyolcer"),
  envanter: (id) => iste(`/api/eyidep/${encodeURIComponent(id)}`),
  kosuBaslat: (prompt, site_id, anahtar) =>
    iste("/api/agent/runs", post({ prompt, site_id }, anahtar ? { "X-Demo-Key": anahtar } : {})),
  kosuIzle: (runId, olay, koptu) => olaylariDinle(`/api/agent/runs/${encodeURIComponent(runId)}/events`, olay, koptu),
  dogrula: (runId, wo) => iste(`/api/agent/runs/${encodeURIComponent(runId)}/verify`, post(wo)),
  pdfYolu: (runId) => `/api/agent/runs/${encodeURIComponent(runId)}/is-emri.pdf`,
};

export const ORNEK_VERI = new URLSearchParams(window.location.search).get("fixture") === "1";

export const kaynak: Promise<Kaynak> = ORNEK_VERI
  ? import("./fixtures/ornek").then((m) => m.ornekKaynak)
  : Promise.resolve(gercek);
