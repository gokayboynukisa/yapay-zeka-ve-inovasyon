import { describe, expect, it } from "vitest";
import { duz, tarih, VERI_YOK, yaz } from "./bicim";

describe("yaz", () => {
  it("büyük TL ve MWh değerlerini okunur ölçeğe çevirir, bandı aynı ölçekte verir", () => {
    expect(duz({ value: 44_654_272, unit: "TL/yıl" })).toBe("44,7 milyon TL/yıl");
    expect(duz({ value: 37189, unit: "MWh/yıl" })).toBe("37,2 GWh/yıl");
    expect(yaz({ value: 199186, unit: "t CO2e/yıl", low: 199186, high: 221318 })).toMatchObject({
      sayi: "199",
      birim: "bin t CO2e/yıl",
      bant: "199–221",
    });
  });
  it("küçük değerin ve bandının basamağı aynıdır", () => {
    expect(yaz({ value: 5.11, unit: "t CH4/saat", low: 4.02, high: 11.97 })).toMatchObject({ sayi: "5,11", bant: "4,02–11,97" });
  });
  it("oranı yüzde olarak yazar", () => {
    expect(yaz({ value: 0.567, unit: "oran" }).sayi).toBe("%57");
  });
  it("boş değeri sıfır değil 'veri yok' yazar; gerçek sıfır sıfır kalır", () => {
    expect(duz(null)).toBe(VERI_YOK);
    expect(duz(undefined)).toBe(VERI_YOK);
    expect(duz({ value: 0, unit: "tüy" })).toBe("0 tüy");
  });
  it("çarpan, ekrandaki sayıyı asıl birimine geri götürür", () => {
    expect(yaz({ value: 21_100_000, unit: "TL" }).carpan).toBe(1_000_000);
    expect(yaz({ value: 0.28, unit: "t CH4/saat" }).carpan).toBe(1);
  });
});

describe("tarih", () => {
  it("ISO tarihi Türkçe yazar, hazır yazılmış tarihi bozmaz", () => {
    expect(tarih("2026-11-08")).toBe("8 Kasım 2026");
    expect(tarih("13.12.2026")).toBe("13.12.2026");
    expect(tarih("")).toBe(VERI_YOK);
  });
});
