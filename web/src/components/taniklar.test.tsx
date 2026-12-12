import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import type { SiteDetail, Witness } from "../contracts";
import { Taniklar } from "./Taniklar";

const tanik = (key: Witness["key"], ek: Partial<Witness>): Witness => ({
  key, title: key, status: "eksik", statement: "", value: null, details: [], source_url: "", as_of: "", ...ek,
});

const saha = (witnesses: Witness[]): SiteDetail => ({
  summary: { id: "x", name: "X", province: "", lon: 0, lat: 0, emission_t_h: null, detections: null, observations: null, witness_count: 0, has_detail: true },
  witnesses, reconciliation: {}, verdict: "", work_order_type: "olcum", plumes: [], production: [], polygon: null,
});

it("eksik tanık gizlenmez, boş koltuk olarak çizilir ve sıfır yazılmaz", () => {
  const html = renderToStaticMarkup(
    <Taniklar
      detay={saha([
        tanik("sayac", {}),
        tanik("uydu", {}),
        tanik("model", {
          status: "dusuk_guven",
          details: [
            { id: "a", value: 556, unit: "t CH4/yıl", confidence: "dusuk", source: "Climate TRACE" },
            { id: "b", value: 3040, low: 2700, high: 3380, unit: "t CH4/yıl", confidence: "dusuk", source: "IPCC" },
          ],
        }),
      ])}
    />,
  );
  expect(html.match(/Boş koltuk/g)).toHaveLength(2);
  expect(html).toContain("Üç tanıktan yalnızca biri konuştu");
  expect(html).toContain("556–3.380");
  expect(html).not.toMatch(/>0</);
  // Bandın ortası hiçbir yöntemin sonucu değildir; ekrana yazılmaz.
  expect(html).not.toContain("3.040");
  expect(html).toContain("2.700–3.380");
});

it("sayaç ile uydu aynı rakama yuvarlanıyorsa bunun teyit olmadığı yazılır", () => {
  const ciz = (uydu: number) =>
    renderToStaticMarkup(
      <Taniklar
        detay={saha([
          tanik("sayac", { status: "ok", value: { id: "s", value: 5.113, unit: "t CH4/saat", confidence: "orta", source: "" } }),
          tanik("uydu", { status: "ok", value: { id: "u", value: uydu, unit: "t CH4/saat", confidence: "yuksek", source: "" } }),
        ])}
      />,
    );
  expect(ciz(5.109)).toContain("Sayaçtaki 5,11 ile aynı çıkması tesadüftür");
  expect(ciz(4.8)).not.toContain("tesadüftür");
});
