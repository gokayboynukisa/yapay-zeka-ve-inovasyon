import { describe, expect, it } from "vitest";
import type { AgentEvent } from "./contracts";
import { BOS_KOSU, kosuyaEkle, yalnizCevap, type Kosu } from "./kosu";

const olay = (id: number, type: AgentEvent["type"], data: object): AgentEvent => ({ id, type, t: id / 10, data });
const oynat = (...e: AgentEvent[]): Kosu => e.reduce(kosuyaEkle, { ...BOS_KOSU, durum: "calisiyor" });
const IS_EMRI = { tip: "olcum", ozet: { text: "", refs: [] } };

describe("kosuyaEkle", () => {
  it("iş emri istenmeyen soruyu hata değil, sonuç olarak gösterir", () => {
    const k = oynat(
      olay(1, "run_started", { mode: "yerel" }),
      olay(2, "answer", { answer: { text: "Kaçak 4–6 t CH₄/saat.", refs: [], kaynak: "kanit" } }),
      olay(3, "done", { mode: "yerel", ok: true }),
    );
    expect(k).toMatchObject({ durum: "bitti", hata: "", soruCevabi: "Kaçak 4–6 t CH₄/saat.", cevapKaynagi: "kanit", isEmri: null, mod: "yerel" });
    expect(yalnizCevap(k)).toBe(true);
  });
  it("modelin cevabını ve kodun notlarını ayrı tutar", () => {
    const k = oynat(
      olay(1, "answer", { answer: { text: "Bütçe 25 milyon TL.", refs: [], kaynak: "model", ornek_butce: "Plan rakamları örnek bütçeyle hesaplandı.", yonlendirme: "İş emri için bütçeyi yazın." } }),
      olay(2, "done", { mode: "yerel", ok: true }),
    );
    expect(k).toMatchObject({ durum: "bitti", cevapKaynagi: "model", soruCevabi: "Bütçe 25 milyon TL." });
    expect(k.cevapNotlari).toEqual({ model: "", ornekButce: "Plan rakamları örnek bütçeyle hesaplandı.", yonlendirme: "İş emri için bütçeyi yazın." });
  });
  it("modelin cevabı gösterilmediyse nedenini taşır", () => {
    const not = "Modelin cevabı denetimden geçmedi (yarım cümle var); kanıttan derlenen cevap gösteriliyor.";
    const k = oynat(olay(1, "answer", { answer: { text: "Cevap.", refs: [], kaynak: "kanit", model_notu: not } }), olay(2, "done", { mode: "yerel", ok: true }));
    expect(k).toMatchObject({ cevapKaynagi: "kanit", cevapNotlari: { model: not, ornekButce: "", yonlendirme: "" } });
    expect(yalnizCevap(k)).toBe(true);
  });
  it("cevap gelse de iş emri yazılamayan karışık koşu hata olarak kalır", () => {
    const k = oynat(
      olay(1, "answer", { answer: { text: "Cevap.", refs: [], kaynak: "kanit" } }),
      olay(2, "error", { message: "Koşu tamamlanamadı." }),
      olay(3, "done", { mode: "kural", ok: false }),
    );
    expect(k).toMatchObject({ durum: "hata", hata: "Koşu tamamlanamadı.", soruCevabi: "Cevap." });
    expect(yalnizCevap(k)).toBe(false);
  });
  it("karışık istekte cevap iş emrinin üstünde kalır, ana sonuç iş emridir", () => {
    const k = oynat(
      olay(1, "answer", { answer: { text: "Cevap.", refs: [] } }),
      olay(2, "work_order", { work_order: IS_EMRI }),
      olay(3, "done", { mode: "yerel", ok: true }),
    );
    expect(k).toMatchObject({ durum: "bitti", cevapKaynagi: "model", isEmri: IS_EMRI });
    expect(yalnizCevap(k)).toBe(false);
  });
  it("konu dışı açıklama hata gibi değil, cevap olarak işaretlenir; iş emri olmadan bitti sayılmaz", () => {
    const k = oynat(olay(1, "error", { message: "Orası çöp sahası değil.", kapsam_disi: true }), olay(2, "done", { mode: "kural", ok: false }));
    expect(k).toMatchObject({ durum: "hata", cevap: true, hata: "Orası çöp sahası değil." });
  });
  it("cevapsız ve iş emirsiz biten koşuya açıklama yazar", () => {
    expect(oynat(olay(1, "done", { mode: "kural", ok: false }))).toMatchObject({ durum: "hata", hata: "Koşu iş emri üretmeden bitti." });
  });
});
