// "Rakamı boz" için: metindeki rakamları ayırır, değiştirir ve doğrulayıcının itirazıyla eşler.
import type { VerifyIssue, WorkOrder } from "./contracts";

export interface Parca {
  tur: "metin" | "rakam";
  deger: string;
  /** Metin içindeki kaçıncı rakam olduğu; metin parçasında -1. */
  sira: number;
}

// Sıra önemli: önce tarih ve web adresi (düz metin), sonra Türkçe yazılmış sayı.
const DESEN = /https?:\/\/\S+|\d{1,2}\.\d{1,2}\.\d{4}|(?<![\p{L}\d])\d{1,3}(?:\.\d{3})+(?:,\d+)?(?![\p{L}\d])|(?<![\p{L}\d])\d+(?:,\d+)?(?![\p{L}\d])/gu;
const METIN_KALIR = /^https?:|^\d{1,2}\.\d{1,2}\.\d{4}$/;

export function parcala(metin: string): Parca[] {
  const out: Parca[] = [];
  let son = 0;
  let sira = 0;
  for (const m of metin.matchAll(DESEN)) {
    if (METIN_KALIR.test(m[0])) continue;
    if (m.index > son) out.push({ tur: "metin", deger: metin.slice(son, m.index), sira: -1 });
    out.push({ tur: "rakam", deger: m[0], sira: sira++ });
    son = m.index + m[0].length;
  }
  if (son < metin.length) out.push({ tur: "metin", deger: metin.slice(son), sira: -1 });
  return out;
}

export function rakamDegistir(metin: string, sira: number, yeni: string): string {
  return parcala(metin)
    .map((p) => (p.sira === sira ? yeni : p.deger))
    .join("");
}

/** "1.234,5" ve "1234.5" aynı sayıya iner; sayı yoksa null. */
export function coz(yazi: string | number): number | null {
  const t = String(yazi).replace(/[^\d.,-]/g, "");
  if (!/\d/.test(t)) return null;
  const tr = t.includes(",") || /^-?\d{1,3}(\.\d{3})+$/.test(t);
  const v = Number(tr ? t.replaceAll(".", "").replace(",", ".") : t);
  return Number.isNaN(v) ? null : v;
}

/**
 * İş emrindeki yer, doğrulayıcının "where" alanıyla aynı yazılır:
 * "ozet", "gerekce[0]", "uyarilar[1]", "kalemler[0].cost_tl", "toplamlar.net_tl".
 */
export type Yer = string;

const METIN_LISTESI = /^(olcum_adimlari|uyarilar)\[(\d+)\]$/;
const KALEM = /^kalemler\[(\d+)\]\.(cost_tl|captured_t_h)$/;

/** Bir rakama yöneltilen itirazı bulur. Tablo hücresinde yer, metinde yer ve rakam birlikte aranır. */
export function itirazBul(issues: VerifyIssue[], yer: Yer, yazi: string): VerifyIssue | undefined {
  return issues.find((s) => {
    if (s.where !== yer) return false;
    if (KALEM.test(yer) || yer.startsWith("toplamlar.")) return true;
    const a = coz(s.number);
    const b = coz(yazi);
    return a !== null && b !== null && Math.abs(a - b) < 1e-9;
  });
}

/** İş emrinin kopyasını tek bir rakamı değişmiş olarak verir; yazı sayı değilse null. */
export function rakamYaz(wo: WorkOrder, yer: Yer, sira: number, yeni: string): WorkOrder | null {
  const v = coz(yeni);
  if (v === null) return null;
  const degis = (m: string) => rakamDegistir(m, sira, yeni);
  if (yer === "baslik") return { ...wo, baslik: degis(wo.baslik) };
  if (yer === "ozet") return { ...wo, ozet: { ...wo.ozet, text: degis(wo.ozet.text) } };
  const g = /^gerekce\[(\d+)\]$/.exec(yer);
  if (g) return { ...wo, gerekce: wo.gerekce.map((c, i) => (i === Number(g[1]) ? { ...c, text: degis(c.text) } : c)) };
  const l = METIN_LISTESI.exec(yer);
  if (l) {
    const ad = l[1] as "olcum_adimlari" | "uyarilar";
    return { ...wo, [ad]: wo[ad].map((m, i) => (i === Number(l[2]) ? degis(m) : m)) };
  }
  const k = KALEM.exec(yer);
  if (k) return { ...wo, kalemler: wo.kalemler.map((x, i) => (i === Number(k[1]) ? { ...x, [k[2]]: v } : x)) };
  const ad = yer.replace("toplamlar.", "");
  const t = wo.toplamlar[ad];
  return t ? { ...wo, toplamlar: { ...wo.toplamlar, [ad]: { ...t, value: v } } } : null;
}
