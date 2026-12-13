// Ajan olay akışı: SSE dinleyicisi ve iz panelinde gösterilecek satırlar.
import { duz } from "./bicim";
import type { AgentEvent, AgentEventType, Num, WorkOrder } from "./contracts";

const TURLER: AgentEventType[] = ["run_started", "progress", "tool_call", "tool_result", "validator", "answer", "work_order", "fallback", "done", "error"];

/** Sunucu adlandırılmış (event: tool_call) ya da adsız SSE gönderebilir; ikisi de dinlenir. */
export function olaylariDinle(url: string, olay: (e: AgentEvent) => void, koptu: () => void): () => void {
  const es = new EventSource(url);
  const gorulen = new Set<number>();
  const al = (m: Event) => {
    const veri = (m as MessageEvent).data;
    if (typeof veri !== "string") return;
    let e: AgentEvent;
    try {
      e = JSON.parse(veri);
    } catch {
      return;
    }
    if (gorulen.has(e.id)) return; // yeniden bağlanınca sunucu baştan akıtabilir
    gorulen.add(e.id);
    olay(e);
    if (e.type === "done") es.close();
  };
  es.onmessage = al;
  for (const t of TURLER) es.addEventListener(t, al);
  es.onerror = (m) => {
    if (!("data" in m) && es.readyState === EventSource.CLOSED) koptu();
  };
  return () => es.close();
}

export const ARAC: Record<string, string> = {
  saha_kaniti: "Saha kanıtını oku",
  kayip_fiyatla: "Kaybı fiyatla",
  mudahale_sec: "Müdahale seç (CP-SAT)",
  olcum_planla: "Ölçümü planla",
  belge_ara: "Belgede ara",
  is_emri_gonder: "İş emrini teslim et",
};

export interface IzSatiri {
  id: number;
  t: number;
  tur: "arac" | "not" | "denetim" | "ret" | "uyari";
  baslik: string;
  ayrinti: string;
  /** Araç bittiğinde sonucunun özeti. */
  sonuc?: string;
  ham: unknown;
  /** Araç satırında: sonucu geldi mi? */
  bitti: boolean;
}

/** Araç girdilerinin ekrandaki Türkçe karşılığı; ham hali "Girdi ve çıktı" altında durur. */
const GIRDI: Record<string, string> = {
  scenario: "senaryo", price_basis: "fiyat", budget_tl: "bütçe (TL)", idle_case: "boş güç", baslik: "başlık",
};
const DEGER: Record<string, string> = {
  geri_donus_2023: "2023 üretimine dönüş", artis_1ts: "saatte 1 t ek metan", teorik_tavan: "teorik tavan",
  ptf: "PTF", yekdem: "YEKDEM", kullanilabilir: "bakım payı düşülmüş", kagit: "kâğıt üstünde",
  yakalama: "yakalama", olcum: "ölçüm",
  OPTIMAL: "En iyi plan bulundu", BOS_PLAN: "Bütçe hiçbir pakete yetmiyor", VERI_YETERSIZ: "Veri yetersiz",
};

const metin = (v: unknown): string => (typeof v === "string" ? v : "");

function kisalt(v: unknown): string {
  if (v == null) return "";
  if (typeof v === "string") return v;
  if (typeof v !== "object") return String(v);
  return Object.entries(v)
    .filter(([, x]) => x !== "" && x != null && typeof x !== "object")
    .map(([k, x]) => `${GIRDI[k] ?? k}: ${typeof x === "number" ? x.toLocaleString("tr-TR") : (DEGER[String(x)] ?? x)}`)
    .join(" · ");
}

/** Araç çıktısını tek satırda özetler; ham çıktı panelde ayrıca açılabilir. */
function sonucOzeti(ad: string, c: Record<string, any>): string {
  if (typeof c.hata === "string") return c.hata;
  switch (ad) {
    case "saha_kaniti": {
      const konusan = Array.isArray(c.witnesses) ? c.witnesses.filter((w: any) => w.status !== "eksik").length : 0;
      return c.witnesses ? `${c.witnesses.length} tanıktan ${konusan} tanesi konuştu · iş emri tipi: ${DEGER[c.work_order_type] ?? c.work_order_type}` : "";
    }
    case "kayip_fiyatla":
      return c.results?.net_tl ? `Net ${duz(c.results.net_tl as Num)} · ${duz(c.results.co2e_t as Num)}` : (c.notes?.[0] ?? "");
    case "mudahale_sec":
      return [DEGER[c.status] ?? c.status, c.items?.length ? `${c.items.length} iş` : "", c.binding_constraint && `bağlayıcı kısıt: ${c.binding_constraint}`].filter(Boolean).join(" · ");
    case "olcum_planla":
      return Array.isArray(c.adimlar) ? `${c.adimlar.length} ölçüm adımı` : "";
    case "belge_ara":
      return Array.isArray(c.hits) ? (c.hits.length ? c.hits.map((h: any) => `${h.title}, s. ${h.page}`).join(" · ") : "Eşleşen belge yok") : "";
    case "is_emri_gonder":
      return c.kabul ? "Kabul edildi" : "";
    default:
      return "";
  }
}

/** Olayları iz satırlarına indirger; aracın sonucu kendi çağrısının satırına yazılır. */
export function izeEkle(iz: IzSatiri[], e: AgentEvent): IzSatiri[] {
  const d = (e.data ?? {}) as Record<string, any>;
  const satir = (s: Partial<IzSatiri> & { baslik: string }): IzSatiri => ({
    id: e.id, t: e.t, tur: "not", ayrinti: "", ham: d, bitti: true, ...s,
  });
  const ad = metin(d.name ?? d.tool ?? d.arac);
  switch (e.type) {
    case "tool_call":
      return [...iz, satir({ tur: "arac", baslik: ARAC[ad] ?? ad, ayrinti: kisalt(d.input ?? d.args ?? d.girdi), bitti: false })];
    case "tool_result": {
      const cagri = metin(d.tool_call_id ?? d.call_id ?? d.id);
      const i = iz.findLastIndex((s) => {
        if (s.tur !== "arac" || s.bitti) return false;
        const h = s.ham as Record<string, any>;
        const hamId = metin(h.tool_call_id ?? h.call_id ?? h.id);
        return cagri && hamId ? cagri === hamId : s.baslik === (ARAC[ad] ?? ad);
      });
      const cikti = d.output ?? d.result ?? {};
      const ozet = metin(d.summary) || sonucOzeti(ad, cikti) || kisalt(cikti);
      const basarisiz = d.ok === false;
      if (i < 0) return [...iz, satir({ tur: basarisiz ? "uyari" : "arac", baslik: ARAC[ad] ?? ad, ayrinti: ozet })];
      return iz.map((s, j) => (j === i ? { ...s, tur: basarisiz ? "uyari" : s.tur, bitti: true, sonuc: ozet, ham: { girdi: (s.ham as Record<string, any>).input, cikti } } : s));
    }
    case "progress": {
      const m = metin(d.text ?? d.message ?? d.mesaj);
      // Modelin denetimden geçmeyen cevabı: ne yazdığı ve neden gösterilmediği izde görünür.
      if (m && metin(d.model_yaniti)) return [...iz, satir({ tur: "uyari", baslik: m, ayrinti: `Modelin yazdığı: ${metin(d.model_yaniti)}` })];
      return m ? [...iz, satir({ baslik: m })] : iz;
    }
    case "validator": {
      const sorunlar: any[] = Array.isArray(d.issues) ? d.issues : [];
      const n = typeof d.checked === "number" ? d.checked : null;
      if (d.ok) return [...iz, satir({ tur: "denetim", baslik: n === null ? "Doğrulayıcı onayladı" : `Doğrulayıcı onayladı: ${n} rakam denetlendi` })];
      return [...iz, satir({ tur: "ret", baslik: "Doğrulayıcı geri çevirdi", ayrinti: sorunlar.map((s) => `${s.number}: ${s.problem}`).join(" · ") })];
    }
    case "answer": {
      // kaynak "model": cevabı kendi modelimiz yazdı, kod denetledi; "kanit": kod araç çıktılarından derledi.
      // Modelin cevabı gösterilmediyse nedeni (model_notu) cevabın yanında görünür.
      const c = d.answer ?? {};
      const kanittan = c.kaynak === "kanit";
      const ayrinti = [metin(c.text), metin(c.model_notu)].filter(Boolean).join(" · ");
      return [...iz, satir({ baslik: kanittan ? "Cevap kanıttan derlendi" : "Modelimiz soruyu cevapladı", ayrinti })];
    }
    case "fallback":
      return [...iz, satir({ tur: "uyari", baslik: "Yedek moda geçildi", ayrinti: metin(d.reason ?? d.message ?? d.neden) })];
    case "error":
      return [...iz, satir({ tur: d.kapsam_disi ? "not" : "ret", baslik: d.kapsam_disi ? "Cevap verildi" : "Koşu durdu", ayrinti: metin(d.message ?? d.mesaj ?? d.reason) })];
    default:
      return iz;
  }
}

export function isEmriCikar(e: AgentEvent): WorkOrder | null {
  if (e.type !== "work_order") return null;
  const wo = e.data?.work_order ?? e.data?.is_emri ?? e.data;
  return wo && typeof wo === "object" && "ozet" in wo ? (wo as WorkOrder) : null;
}
