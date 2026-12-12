// Rakam ve birimlerin Türkçe yazımı. Boş değer her yerde "veri yok" olur, sıfır olmaz.
import type { Guven, Num } from "./contracts";

export const VERI_YOK = "veri yok";

export function sayi(v: number, basamak = 0): string {
  return new Intl.NumberFormat("tr-TR", { minimumFractionDigits: basamak, maximumFractionDigits: basamak }).format(v);
}

function dogalBasamak(v: number): number {
  const m = Math.abs(v);
  if (m >= 100) return 0;
  if (m >= 10) return 1;
  return 2;
}

interface Olcek {
  bol: number;
  birim: string;
  basamak: (v: number) => number;
}

/** Aynı ölçek değere ve bandına birlikte uygulanır; ölçeği değer belirler. */
function olcek(v: number, unit: string): Olcek {
  const m = Math.abs(v);
  if (unit.startsWith("TL") && m >= 1e6) return { bol: 1e6, birim: `milyon ${unit}`, basamak: () => 1 };
  if (unit.startsWith("MWh") && !unit.startsWith("MWh/t") && m >= 10_000)
    return { bol: 1000, birim: unit.replace("MWh", "GWh"), basamak: () => 1 };
  if (/^t CO[2₂]e/.test(unit) && m >= 10_000) return { bol: 1000, birim: `bin ${unit}`, basamak: () => 0 };
  return { bol: 1, birim: unit, basamak: dogalBasamak };
}

export interface Yazi {
  sayi: string;
  birim: string;
  bant: string | null;
  /** Yazılan sayıyı asıl birimine çeviren çarpan ("milyon TL" için 1.000.000). */
  carpan: number;
}

export function yaz(n: Pick<Num, "value" | "unit" | "low" | "high"> | null | undefined): Yazi {
  if (!n || n.value == null || Number.isNaN(n.value)) return { sayi: VERI_YOK, birim: "", bant: null, carpan: 1 };
  const bantVar = n.low != null && n.high != null && n.low !== n.high;
  if (n.unit === "oran" || n.unit === "%") {
    const k = n.unit === "oran" ? 100 : 1;
    const f = (v: number) => sayi(v * k, v * k >= 10 ? 0 : 1);
    return { sayi: `%${f(n.value)}`, birim: "", bant: bantVar ? `%${f(n.low!)}–${f(n.high!)}` : null, carpan: 1 / k };
  }
  const o = olcek(n.value, n.unit);
  // Adet gibi tam sayılar "2,00" değil "2" yazılır.
  const basamak = o.bol === 1 && !bantVar && Number.isInteger(n.value) ? 0 : o.basamak(n.value / o.bol);
  const f = (v: number) => sayi(v / o.bol, basamak);
  return { sayi: f(n.value), birim: o.birim, bant: bantVar ? `${f(n.low!)}–${f(n.high!)}` : null, carpan: o.bol };
}

export function duz(n: Pick<Num, "value" | "unit" | "low" | "high"> | null | undefined): string {
  const y = yaz(n);
  return y.birim ? `${y.sayi} ${y.birim}` : y.sayi;
}

/** Merkezi olmayan sonuçlar için yalnızca bant: "2.700–3.380 t CH4/yıl". Bandı yoksa değerin kendisi. */
export function aralik(n: Num): string {
  const { bant, birim } = yaz(n);
  return bant ? `${bant} ${birim}` : duz(n);
}

export function tarih(iso: string, kisa = false): string {
  // Yalnızca ISO çözülür; "12.12.2026" gibi hazır yazılmış tarih olduğu gibi kalır.
  const d = new Date(/^\d{4}-\d{2}-\d{2}/.test(iso) ? iso : NaN);
  if (Number.isNaN(d.getTime())) return iso || VERI_YOK;
  return new Intl.DateTimeFormat("tr-TR", {
    day: "numeric",
    month: kisa ? "short" : "long",
    year: "numeric",
    timeZone: "Europe/Istanbul",
  }).format(d);
}

export const GUVEN: Record<Guven, string> = { yuksek: "yüksek", orta: "orta", dusuk: "düşük" };
