import { describe, expect, it } from "vitest";
import type { VerifyIssue, WorkOrder } from "./contracts";
import { coz, itirazBul, parcala, rakamDegistir, rakamYaz } from "./rakam";

const rakamlar = (m: string) => parcala(m).filter((p) => p.tur === "rakam").map((p) => p.deger);

const emir: WorkOrder = {
  tip: "yakalama",
  saha_id: "seymen",
  saha: "Seymen",
  baslik: "Gaz toplama iş emri",
  ozet: { text: "Yılda 37.189 MWh ve 44,7 milyon TL net.", refs: [] },
  gerekce: [{ text: "Uydu 8 günün 8 tanesinde tüy gördü.", refs: [] }],
  kalemler: [{ code: "M1", name: "Kuyu", cost_tl: 21098605, captured_t_h: 0.28, quantity: "1 iş paketi", assumption: true }],
  olcum_adimlari: [],
  uyarilar: ["Bant 4,0–6,0 t/saat."],
  guven: "orta",
  durum: "TASLAK – onay yetkilide",
  tarih: "12.12.2026",
  toplamlar: { cost_tl: { id: "t", value: 21098605, unit: "TL", confidence: "orta", source: "" } },
};

describe("parcala", () => {
  it("Türkçe sayıları bütün olarak ayırır", () => {
    expect(rakamlar("199.186–221.318 t CO2e/yıl, %57 ve 5,11 (4,33–5,97)")).toEqual(["199.186", "221.318", "57", "5,11", "4,33", "5,97"]);
  });
  it("tarih, formül, kod ve adresteki rakamlara dokunmaz", () => {
    expect(rakamlar("12.12.2026 günü CH4 ve CO2e, M1 işi, https://ornek.org/2024/5")).toEqual([]);
  });
  it("parçalar birleşince metin aynen geri gelir", () => {
    const m = "2025'te 217.732 MWh; 8 günün 8'inde, RG 04.08.2026.";
    expect(parcala(m).map((p) => p.deger).join("")).toBe(m);
  });
});

describe("coz", () => {
  it("binlik noktayı ve ondalık virgülü ayırt eder", () => {
    expect(coz("37.189")).toBe(37189);
    expect(coz("1.234,5")).toBe(1234.5);
    expect(coz("21098605.0")).toBe(21098605);
    expect(coz("rakam yok")).toBeNull();
  });
});

describe("rakam bozma", () => {
  it("aynı rakamın yalnızca seçilen geçişini değiştirir", () => {
    expect(rakamDegistir("8 günün 8 tanesinde", 1, "3")).toBe("8 günün 3 tanesinde");
  });
  it("metinde, tabloda, toplamda ve uyarıda çalışır; aslı değişmez", () => {
    expect(rakamYaz(emir, "ozet", 1, "99,9")?.ozet.text).toBe("Yılda 37.189 MWh ve 99,9 milyon TL net.");
    expect(rakamYaz(emir, "gerekce[0]", 0, "9")?.gerekce[0].text).toBe("Uydu 9 günün 8 tanesinde tüy gördü.");
    expect(rakamYaz(emir, "kalemler[0].cost_tl", 0, "5.000.000")?.kalemler[0].cost_tl).toBe(5_000_000);
    expect(rakamYaz(emir, "toplamlar.cost_tl", 0, "3")?.toplamlar.cost_tl.value).toBe(3);
    expect(rakamYaz(emir, "uyarilar[0]", 1, "9,9")?.uyarilar[0]).toBe("Bant 4,0–9,9 t/saat.");
    expect(emir.ozet.text).toContain("44,7");
  });
  it("sayı olmayan girişi kabul etmez", () => {
    expect(rakamYaz(emir, "ozet", 0, "çok")).toBeNull();
  });
});

describe("itirazBul", () => {
  const itirazlar: VerifyIssue[] = [
    { where: "ozet", number: "7,4", problem: "Kaynaksız rakam" },
    { where: "kalemler[0].cost_tl", number: "5000000.0", problem: "Optimizasyon çıktısı farklı" },
  ];
  it("itirazı yalnızca doğru yerdeki doğru rakama bağlar", () => {
    expect(itirazBul(itirazlar, "ozet", "7,4")?.problem).toBe("Kaynaksız rakam");
    expect(itirazBul(itirazlar, "ozet", "5,11")).toBeUndefined();
    expect(itirazBul(itirazlar, "gerekce[0]", "7,4")).toBeUndefined();
  });
  it("tablo hücresini yerinden tanır", () => {
    expect(itirazBul(itirazlar, "kalemler[0].cost_tl", "5.000.000")).toBeDefined();
    expect(itirazBul(itirazlar, "kalemler[0].captured_t_h", "0,28")).toBeUndefined();
  });
});
