import { afterEach, describe, expect, it, vi } from "vitest";
import type { AgentEvent } from "./contracts";
import { isEmriCikar, izeEkle, olaylariDinle, type IzSatiri } from "./olaylar";

const olay = (id: number, type: AgentEvent["type"], data: object): AgentEvent => ({ id, type, t: id / 10, data });
const iz = (...e: AgentEvent[]) => e.reduce<IzSatiri[]>(izeEkle, []);

describe("izeEkle", () => {
  it("aracın sonucunu kendi çağrısının satırına yazar", () => {
    const s = iz(
      olay(1, "tool_call", { tool_call_id: "t1", name: "belge_ara", input: { sorgu: "metan" } }),
      olay(2, "tool_call", { tool_call_id: "t2", name: "belge_ara", input: { sorgu: "tonaj" } }),
      olay(3, "tool_result", { tool_call_id: "t1", name: "belge_ara", ok: true, output: { hits: [{ title: "Çevre Durum Raporu", page: 33 }] } }),
    );
    expect(s).toHaveLength(2);
    expect(s[0]).toMatchObject({ bitti: true, ayrinti: "sorgu: metan", sonuc: "Çevre Durum Raporu, s. 33" });
    expect(s[1].bitti).toBe(false);
  });
  it("modelin soruya cevabını ve konu dışı açıklamayı hata gibi göstermez", () => {
    const s = iz(
      olay(1, "answer", { answer: { text: "Önce gaz toplama hattı genişletilir.", refs: [] } }),
      olay(2, "error", { message: "Orası çöp sahası değil.", kapsam_disi: true }),
    );
    expect(s[0]).toMatchObject({ tur: "not", baslik: "Modelimiz soruyu cevapladı", ayrinti: "Önce gaz toplama hattı genişletilir." });
    expect(s[1]).toMatchObject({ tur: "not", baslik: "Cevap verildi" });
  });
  it("kanıttan derlenen cevabı modelin yazmış gibi göstermez", () => {
    const [s] = iz(olay(1, "answer", { answer: { text: "Kaçak 4–6 t CH₄/saat.", refs: [], kaynak: "kanit" } }));
    expect(s).toMatchObject({ tur: "not", baslik: "Cevap kanıttan derlendi", ayrinti: "Kaçak 4–6 t CH₄/saat." });
  });
  it("modelin gösterilmeyen cevabını izde uyarı olarak gösterir", () => {
    const [s] = iz(olay(1, "progress", { text: "Modelin cevabı denetimden geçmedi (yarım cümle var); kanıttan derlenen cevap gösteriliyor.", model_yaniti: "CEVAP: Gaz toplama hattı ve" }));
    expect(s).toMatchObject({ tur: "uyari", ayrinti: "Modelin yazdığı: CEVAP: Gaz toplama hattı ve" });
  });
  it("modelin cevabı denetimden geçmediyse nedenini cevabın yanında gösterir", () => {
    const not = "Modelin cevabı denetimden geçmedi (cevap soruyla ilgili görünmüyor); kanıttan derlenen cevap gösteriliyor.";
    const [s] = iz(olay(1, "answer", { answer: { text: "Kaçak 4–6 t CH₄/saat.", refs: [], kaynak: "kanit", model_reddi: "cevap soruyla ilgili görünmüyor", model_notu: not } }));
    expect(s).toMatchObject({ baslik: "Cevap kanıttan derlendi", ayrinti: `Kaçak 4–6 t CH₄/saat. · ${not}` });
  });
  it("başarısız aracı ve doğrulayıcı reddini gerekçesiyle gösterir", () => {
    const s = iz(
      olay(1, "tool_call", { tool_call_id: "t1", name: "mudahale_sec", input: {} }),
      olay(2, "tool_result", { tool_call_id: "t1", name: "mudahale_sec", ok: false, output: { hata: "Bütçe uyuşmuyor" } }),
      olay(3, "validator", { ok: false, checked: 5, issues: [{ where: "ozet", number: "7,4", problem: "Kaynaksız rakam" }] }),
    );
    expect(s[0]).toMatchObject({ tur: "uyari", sonuc: "Bütçe uyuşmuyor" });
    expect(s[1]).toMatchObject({ tur: "ret", ayrinti: "7,4: Kaynaksız rakam" });
  });
  it("araç girdisini ve sonucunu Türkçe yazar", () => {
    const [s] = iz(
      olay(1, "tool_call", { tool_call_id: "t1", name: "mudahale_sec", input: { budget_tl: 25000000, idle_case: "kullanilabilir" } }),
      olay(2, "tool_result", { tool_call_id: "t1", name: "mudahale_sec", ok: true, output: { status: "OPTIMAL", items: [{}], binding_constraint: "Bütçe" } }),
    );
    expect(s).toMatchObject({
      ayrinti: "bütçe (TL): 25.000.000 · boş güç: bakım payı düşülmüş",
      sonuc: "En iyi plan bulundu · 1 iş · bağlayıcı kısıt: Bütçe",
    });
  });
  it("yedek moda geçişi gizlemez", () => {
    expect(iz(olay(1, "fallback", { mode: "kayit", reason: "Süre doldu" }))[0]).toMatchObject({ tur: "uyari", ayrinti: "Süre doldu" });
  });
});

describe("isEmriCikar", () => {
  it("yalnızca work_order olayından iş emri alır", () => {
    expect(isEmriCikar(olay(1, "work_order", { work_order: { ozet: {}, tip: "olcum" } }))).toMatchObject({ tip: "olcum" });
    expect(isEmriCikar(olay(1, "done", { ok: true }))).toBeNull();
  });
});

describe("olaylariDinle", () => {
  class SahteKaynak extends EventTarget {
    static son: SahteKaynak;
    static CLOSED = 2;
    readyState = 1;
    onmessage: ((e: Event) => void) | null = null;
    onerror: ((e: Event) => void) | null = null;
    constructor(public url: string) {
      super();
      SahteKaynak.son = this;
    }
    close() {
      this.readyState = 2;
    }
    adli(e: AgentEvent) {
      this.dispatchEvent(new MessageEvent(e.type, { data: JSON.stringify(e) }));
    }
  }
  afterEach(() => vi.unstubAllGlobals());

  it("adlı ve adsız olayları alır, yinelenen kimliği atlar, done gelince kapanır", () => {
    vi.stubGlobal("EventSource", SahteKaynak);
    const gelen: number[] = [];
    const koptu = vi.fn();
    olaylariDinle("/x", (e) => gelen.push(e.id), koptu);
    const es = SahteKaynak.son;
    es.adli(olay(1, "tool_call", {}));
    es.onmessage?.(new MessageEvent("message", { data: JSON.stringify(olay(2, "progress", {})) }));
    es.adli(olay(1, "tool_call", {}));
    es.adli(olay(3, "done", {}));
    expect(gelen).toEqual([1, 2, 3]);
    expect(es.readyState).toBe(2);
    expect(koptu).not.toHaveBeenCalled();
  });
  it("bağlantı kalıcı kapanırsa haber verir", () => {
    vi.stubGlobal("EventSource", SahteKaynak);
    const koptu = vi.fn();
    olaylariDinle("/x", () => {}, koptu);
    SahteKaynak.son.onerror?.(new Event("error"));
    expect(koptu).not.toHaveBeenCalled();
    SahteKaynak.son.close();
    SahteKaynak.son.onerror?.(new Event("error"));
    expect(koptu).toHaveBeenCalledOnce();
  });
});
