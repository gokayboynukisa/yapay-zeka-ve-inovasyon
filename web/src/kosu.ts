// Ajan koşusunun ekrandaki durumu: her SSE olayı bu durumu bir adım ilerletir.
import type { AgentEvent, AgentRunCreated, WorkOrder } from "./contracts";
import { isEmriCikar, izeEkle, type IzSatiri } from "./olaylar";

const MODLAR: AgentRunCreated["mode"][] = ["yerel", "canli", "kayit", "kural"];

/** Cevabı kim yazdı: "kanit" kodun araç çıktılarından derlediği, "model" dil modelinin yazdığı cevap. */
export type CevapKaynagi = "kanit" | "model" | "";

export interface Kosu {
  durum: "bos" | "calisiyor" | "bitti" | "hata";
  mod: AgentRunCreated["mode"] | null;
  runId: string | null;
  iz: IzSatiri[];
  isEmri: WorkOrder | null;
  hata: string;
  /** Hata değil: istek bu sahayla ilgili olmadığı için yalnızca açıklama verildi. */
  cevap: boolean;
  /** Sorunun kendisine verilen cevap; iş emri yoksa koşunun ana sonucudur. */
  soruCevabi: string;
  cevapKaynagi: CevapKaynagi;
  /** Cevabın altındaki kısa notlar: modelin cevabı neden gösterilmedi, örnek bütçe, iş emri yönlendirmesi. */
  cevapNotlari: CevapNotlari;
}

export interface CevapNotlari {
  /** "Modelin cevabı denetimden geçmedi (neden); kanıttan derlenen cevap gösteriliyor." */
  model: string;
  /** Model, istekte olmayan örnek bütçeyle kurulan planın rakamını kullandıysa. */
  ornekButce: string;
  /** Soru yolunda modelin cevabının altına kodun eklediği örnek ya da iş emri yönlendirmesi. */
  yonlendirme: string;
}

const BOS_NOTLAR: CevapNotlari = { model: "", ornekButce: "", yonlendirme: "" };
export const BOS_KOSU: Kosu = {
  durum: "bos", mod: null, runId: null, iz: [], isEmri: null, hata: "", cevap: false, soruCevabi: "", cevapKaynagi: "", cevapNotlari: BOS_NOTLAR,
};

export function kosuyaEkle(k: Kosu, e: AgentEvent): Kosu {
  const isEmri = isEmriCikar(e) ?? k.isEmri;
  const mod = MODLAR.includes(e.data?.mode) ? (e.data.mode as Kosu["mod"]) : k.mod;
  const cevap = e.type === "answer" ? e.data?.answer : null;
  const soruCevabi = cevap ? String(cevap.text ?? "") : k.soruCevabi;
  const cevapKaynagi: CevapKaynagi = cevap ? (cevap.kaynak === "kanit" ? "kanit" : "model") : k.cevapKaynagi;
  const metin = (v: unknown) => (typeof v === "string" ? v : "");
  const cevapNotlari: CevapNotlari = cevap
    ? { model: metin(cevap.model_notu), ornekButce: metin(cevap.ornek_butce), yonlendirme: metin(cevap.yonlendirme) }
    : k.cevapNotlari;
  // İş emri istenmeyen soru, cevapla ve ok: true ile biter; bu bir hata değil, koşunun sonucudur.
  const basarili = !!isEmri || (e.data?.ok === true && !!soruCevabi);
  const durum = e.type === "done" ? (basarili ? "bitti" : "hata") : k.durum;
  const hata = e.type === "error" ? String(e.data?.message ?? "") : e.type === "done" && !basarili ? k.hata || "Koşu iş emri üretmeden bitti." : k.hata;
  return { ...k, isEmri, mod, durum, hata, cevap: k.cevap || !!e.data?.kapsam_disi, soruCevabi, cevapKaynagi, cevapNotlari, iz: izeEkle(k.iz, e) };
}

/** İş emri yazılmadan yalnızca soru cevaplanarak biten koşu. */
export const yalnizCevap = (k: Kosu): boolean => !k.isEmri && !!k.soruCevabi && k.durum === "bitti";
