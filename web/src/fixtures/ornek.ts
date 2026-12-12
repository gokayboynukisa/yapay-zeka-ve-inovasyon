// Yalnızca ?fixture=1 ile yüklenir: arayüzü sunucusuz geliştirmek ve denemek için örnek veri.
import type { AgentEvent, LossResult, Num, Plume, SiteDetail, SiteSummary, VerifyIssue, VerifyResult, WorkOrder } from "../contracts";
import type { Kaynak } from "../api";
import { coz, parcala } from "../rakam";
import poligon from "./seymen_poligon.json";
import sahneUrl from "./sahne_20261108.png";
import tuyUrl from "./tuy_20261108.png";

const num = (id: string, value: number, unit: string, source: string, low?: number, high?: number): Num => ({
  id, value, unit, low: low ?? null, high: high ?? null, confidence: "orta", source,
});

const SAHALAR: SiteSummary[] = [
  { id: "seymen", name: "Seymen", province: "İstanbul", lon: 28.1472, lat: 41.2152, emission_t_h: 5.11, detections: 8, observations: 8, witness_count: 3, has_detail: true },
  { id: "kaynak-2", name: "Kaynak 41,15K 29,37D", province: "", lon: 29.3662, lat: 41.1466, emission_t_h: 3.59, detections: 7, observations: 8, witness_count: 1, has_detail: false },
  { id: "kaynak-3", name: "Kaynak 38,53K 27,07D", province: "", lon: 27.0661, lat: 38.5311, emission_t_h: 1.78, detections: 10, observations: 16, witness_count: 1, has_detail: false },
  { id: "kaynak-4", name: "Kaynak 40,79K 30,02D", province: "", lon: 30.0195, lat: 40.7855, emission_t_h: 1.78, detections: 9, observations: 9, witness_count: 1, has_detail: false },
  { id: "kaynak-5", name: "Kaynak 39,95K 32,46D", province: "", lon: 32.4599, lat: 39.9517, emission_t_h: 1.38, detections: 6, observations: 7, witness_count: 1, has_detail: false },
  { id: "kaynak-6", name: "Kaynak 37,05K 35,40D", province: "", lon: 35.3992, lat: 37.055, emission_t_h: 0.54, detections: 15, observations: 19, witness_count: 1, has_detail: false },
  { id: "karabuk", name: "Karabük", province: "Karabük", lon: 32.6423, lat: 41.1227, emission_t_h: null, detections: 0, observations: 2, witness_count: 1, has_detail: true },
];

const tuy = (id: string, date: string, platform: string, kg: number, bant: number, bounds: Plume["bounds"], origin: Plume["origin"], ek: Partial<Plume> = {}): Plume => ({
  id, date, platform, emission_kg_h: kg, uncertainty_kg_h: bant, wind_ms: null, origin, bounds, image: null, scene_image: null,
  own_estimate_kg_h: null, own_low: null, own_high: null, ...ek,
});

const TUYLER: Plume[] = [
  tuy("emi20240611t064013p05016-A", "2024-06-11", "EMIT", 5299, 664, [28.1081, 41.197, 28.1782, 41.2497], [28.1495, 41.2157], { own_estimate_kg_h: 5309 }),
  tuy("emi20240816t104126p07026-A", "2024-08-16", "EMIT", 4024, 1264, [28.1012, 41.1852, 28.1729, 41.239], [28.1459, 41.2149], { own_estimate_kg_h: 4130 }),
  tuy("tan20251125t095222c15s4001-E", "2025-11-25", "Tanager-1", 11969, 1624, [28.1122, 41.2023, 28.2019, 41.2694], [28.15, 41.2155], { own_estimate_kg_h: 12416 }),
  tuy("tan20260215t100049c41s4001-A", "2026-02-15", "Tanager-1", 4919, 765, [28.0955, 41.2049, 28.1894, 41.2755], [28.1474, 41.2163]),
  tuy("tan20260426t101019c46s4001-A", "2026-04-26", "Tanager-1", 5451, 535, [28.1345, 41.2053, 28.1947, 41.2509], [28.1488, 41.2135], { own_estimate_kg_h: 3996 }),
  tuy("tan20261108t102056c74s4001-A", "2026-11-08", "Tanager-1", 4802, 502, [28.120646, 41.193504, 28.161514, 41.22425], [28.144553, 41.211483], { own_estimate_kg_h: 5431, image: tuyUrl, scene_image: sahneUrl }),
];

const SEYMEN: SiteDetail = {
  summary: SAHALAR[0],
  witnesses: [
    { key: "sayac", title: "Santral sayacı", status: "ok", statement: "Motorlara saatte 4,3–6,0 ton metan girdi.", value: num("M01", 5.11, "t CH4/saat", "İBB Açık Veri, 2025 brüt üretim", 4.33, 5.97), details: [num("S02", 217732, "MWh/yıl", "İBB Açık Veri")], source_url: "https://data.ibb.gov.tr", as_of: "2025" },
    { key: "uydu", title: "Uydu tüyleri", status: "ok", statement: "8 gözlem gününün 8'inde sahadan metan tüyü çıktı.", value: num("U02", 5.11, "t CH4/saat", "Carbon Mapper, 6 nicel ölçümün medyanı", 4.02, 11.97), details: [], source_url: "https://data.carbonmapper.org", as_of: "2026-11-08" },
    { key: "model", title: "Emisyon modeli", status: "ok", statement: "Küresel model ölçümün çok altında kalıyor.", value: num("C01", 1.06, "t CH4/saat", "Climate TRACE, 2024"), details: [num("C01y", 9301, "t CH4/yıl", "Climate TRACE")], source_url: "https://climatetrace.org", as_of: "2024" },
  ],
  reconciliation: {
    captured_t_h: num("M01", 5.11, "t CH4/saat", "Sayaç", 4.33, 5.97),
    uncaptured_t_h: num("M02", 5.11, "t CH4/saat", "Uydu ve beyan", 4, 6),
    generated_t_h: num("M04", 10.8, "t CH4/saat", "IPCC 2006 Denk. 3.1", 8.3, 12.6),
    captured_share: num("M03", 0.47, "oran", "R/G", 0.39, 0.6),
    capacity_factor: num("S05", 0.567, "oran", "2025"),
    idle_mw: num("S07", 18.98, "MW", "EPDK"),
    idle_mw_90: num("I02", 14.59, "MW", "EPDK, %90 kullanılabilirlik"),
  },
  verdict: "Toplama sınırlı: motor gücü var, gaz motora ulaşmıyor.",
  work_order_type: "yakalama",
  plumes: TUYLER,
  production: [
    { year: 2021, gross_mwh: 207281.71, net_mwh: null, capacity_mw: null },
    { year: 2022, gross_mwh: 241614.607, net_mwh: null, capacity_mw: null },
    { year: 2023, gross_mwh: 256939.5, net_mwh: 240471, capacity_mw: 36.764 },
    { year: 2024, gross_mwh: 238949.004, net_mwh: 222410, capacity_mw: 42.08 },
    { year: 2025, gross_mwh: 217732, net_mwh: 203282, capacity_mw: 43.834 },
  ],
  polygon: poligon as GeoJSON.Feature,
};

const KARABUK: SiteDetail = {
  summary: SAHALAR[6],
  witnesses: [
    { key: "sayac", title: "Santral sayacı", status: "eksik", statement: "Bu sahada kamuya açık bir gaz ya da üretim sayacı bulunamadı.", value: null, details: [], source_url: "", as_of: "" },
    { key: "uydu", title: "Uydu tüyleri", status: "eksik", statement: "2 görüntülemede tüy yok. Bu, kaçak olmadığı anlamına gelmez.", value: null, details: [], source_url: "https://data.carbonmapper.org", as_of: "2026-12-12" },
    { key: "model", title: "Emisyon modeli", status: "ok", statement: "Üç hesap yöntemi üç farklı değer veriyor.", value: num("KB03", 556, "t CH4/yıl", "Climate TRACE, 2024"), details: [num("KB03", 556, "t CH4/yıl", "Climate TRACE"), num("KB11", 1140, "t CH4/yıl", "YSEPA AT1"), num("KB02", 3040, "t CH4/yıl", "IPCC Tier 1 denge", 2700, 3380)], source_url: "https://climatetrace.org", as_of: "2024" },
  ],
  reconciliation: {},
  verdict: "Yakalama açığı hesaplanamaz: önce ölçüm gerekir.",
  work_order_type: "olcum",
  plumes: [],
  production: [],
  polygon: null,
};

function kayip(taban: "ptf" | "yekdem"): LossResult {
  const ptf = taban === "ptf";
  return {
    site_id: "seymen", scenario: "geri_donus_2023", price_basis: taban,
    results: {
      energy_gross_mwh: num("A01", 39207.5, "MWh/yıl", "İBB, 2023 eksi 2025"),
      energy_net_mwh: num("A01n", 37189, "MWh/yıl", "İSTAÇ, 2023 eksi 2025"),
      gross_tl: num("A02", ptf ? 116.8e6 : 252.3e6, "TL/yıl", ptf ? "EPİAŞ PTF 12.12.2026" : "YEKDEM 13,3 ¢/kWh"),
      net_tl: num("A02n", ptf ? 44.7e6 : 180.2e6, "TL/yıl", "İşletme gideri düşülmüş"),
      co2e_t: num("A04", 210250, "t CO2e/yıl", "IPCC", 199200, 221300),
      ch4_t_h: num("A01r", 0.92, "t CH4/saat", "Sayaç", 0.78, 1.07),
      households: num("A05", 20400, "mesken", "EPDK"),
    },
    notes: ["Varsayım: ek gaz yakalanmazsa atmosfere gider."],
  };
}

function isEmri(site: string): WorkOrder {
  if (site === "karabuk")
    return {
      tip: "olcum", saha_id: "karabuk", saha: "Karabük", baslik: "Ölçüm ve doğrulama iş emri",
      ozet: { text: "Üç tanıktan yalnızca 1 tanesi ifade verdi. TL açığı yazılmadı; önce ölçüm yapılmalı.", refs: [] },
      gerekce: [{ text: "Uydu 2 görüntülemede tüy kaydetmedi.", refs: [] }, { text: "Model tahminleri 556 ile 3.380 t CH4/yıl arasında dağılıyor.", refs: [] }],
      kalemler: [], olcum_adimlari: ["Gaz debimetresi ve metan analizörü tak.", "Yüzey metan taraması yap.", "Aylık tonaj ve kompozisyon kaydı tut."],
      uyarilar: ["Uyduda tüy görülmemesi kaçak olmadığını göstermez."], guven: "dusuk", durum: "TASLAK – onay yetkilide", tarih: "2026-12-12", toplamlar: {},
    };
  return {
    tip: "yakalama", saha_id: "seymen", saha: "Seymen", baslik: "Gaz toplama iyileştirme iş emri",
    ozet: { text: "2023 üretimine dönüş yılda 37.189 MWh net elektrik ve 44,7 milyon TL net gelir demektir.", refs: [{ tool_call_id: "t2", json_path: "results.net_tl.value" }] },
    gerekce: [
      { text: "Motor gücü 43,8 MW'a çıktı, 2025 doluluğu %56,7'de kaldı.", refs: [] },
      { text: "Uydu 8 gözlem gününün 8'inde metan tüyü gördü; medyan 5,11 t/saat.", refs: [] },
    ],
    kalemler: [{ code: "M1", name: "Dikey kuyu ve toplama hattı", cost_tl: 20_700_000, captured_t_h: 0.4, quantity: "5 ha", assumption: true }],
    olcum_adimlari: ["Her kuyu başında debi ve metan oranını kaydet."],
    uyarilar: ["Maliyetler varsayımdır; teklif alınmadan kesinleşmez."], guven: "orta", durum: "TASLAK – onay yetkilide", tarih: "2026-12-12",
    toplamlar: { cost_tl: num("T1", 20_700_000, "TL", "CP-SAT") },
  };
}

const bekle = <T,>(v: T, ms = 250) => new Promise<T>((r) => setTimeout(() => r(v), ms));

function senaryo(site: string): Omit<AgentEvent, "id">[] {
  const c = (t: number, tool_call_id: string, name: string, input: object) => ({ type: "tool_call" as const, t, data: { tool_call_id, name, input } });
  const s = (t: number, tool_call_id: string, name: string, summary: string) => ({ type: "tool_result" as const, t, data: { tool_call_id, name, summary } });
  const bas = { type: "run_started" as const, t: 0, data: { mode: "kural" } };
  const son = [
    { type: "validator" as const, t: 3.4, data: { ok: true, checked: site === "karabuk" ? 4 : 8, issues: [] } },
    { type: "work_order" as const, t: 3.5, data: { work_order: isEmri(site) } },
    { type: "done" as const, t: 3.6, data: {} },
  ];
  if (site === "karabuk")
    return [bas, c(0.2, "t1", "saha_kaniti", { site_id: site }), s(0.6, "t1", "saha_kaniti", "3 tanıktan 1'i konuştu"), c(0.9, "t2", "belge_ara", { q: "Karabük düzenli depolama" }), s(1.7, "t2", "belge_ara", "3 belge parçası"), c(2, "t3", "olcum_planla", { site_id: site }), s(2.6, "t3", "olcum_planla", "3 adımlı ölçüm planı"), ...son];
  return [bas, c(0.2, "t1", "saha_kaniti", { site_id: site }), s(0.6, "t1", "saha_kaniti", "3 tanıktan 3'ü konuştu"), c(0.9, "t2", "kayip_fiyatla", { scenario: "geri_donus_2023", price_basis: "ptf" }), s(1.5, "t2", "kayip_fiyatla", "Net 44,7 milyon TL/yıl"), c(1.8, "t3", "mudahale_sec", { budget_tl: 25000000 }), s(2.6, "t3", "mudahale_sec", "OPTIMAL · bağlayıcı kısıt: bütçe"), ...son];
}

/** Örnek doğrulayıcı: ilk iş emrinde bulunmayan her rakamı reddeder. */
function ornekDogrula(wo: WorkOrder): VerifyResult {
  const asil = isEmri(wo.saha_id);
  const rakamlar = (w: WorkOrder) =>
    [["ozet", w.ozet.text], ...w.gerekce.map((g, i) => [`gerekce[${i}]`, g.text])].flatMap(([where, text]) =>
      parcala(text).filter((p) => p.tur === "rakam").map((p) => ({ where, number: p.deger })),
    ).concat(w.kalemler.flatMap((k, i) => [{ where: `kalemler[${i}].cost_tl`, number: String(k.cost_tl) }, { where: `kalemler[${i}].captured_t_h`, number: String(k.captured_t_h) }]));
  const izinli = new Set(rakamlar(asil).map((r) => `${r.where}|${coz(r.number)}`));
  const hepsi = rakamlar(wo);
  const issues: VerifyIssue[] = hepsi
    .filter((r) => !izinli.has(`${r.where}|${coz(r.number)}`))
    .map((r) => ({ ...r, problem: "Hiçbir araç çıktısında bu rakam yok." }));
  return { ok: issues.length === 0, checked: hepsi.length, issues };
}

export const ornekKaynak: Kaynak = {
  saglik: () => bekle({ ok: true, model: "örnek", llm: false }),
  sahalar: () => bekle(SAHALAR),
  saha: (id) => bekle(id === "karabuk" ? KARABUK : SEYMEN),
  kayip: (_id, taban) => bekle(kayip(taban)),
  fiyat: () => bekle({ frozen: num("P01", 3141.76, "TL/MWh", "EPİAŞ PTF günlük ortalama 12.12.2026 (donmuş)"), live: null, live_hour: null, stale: true }),
  tuyolcer: () => bekle({ models: [{ name: "Model 0", mdape: 5.9, within30: 90.3, spearman: 0.987, n: 113 }, { name: "Model A", mdape: 5.7, within30: 92.9, spearman: 0.986, n: 113 }, { name: "Model B", mdape: 7.4, within30: 93.8, spearman: 0.987, n: 113 }] }),
  envanter: () => bekle({}),
  kosuBaslat: (_p, site) => bekle({ run_id: `ornek-${site}`, mode: "kural" as const }),
  kosuIzle: (runId, olay) => {
    const z = senaryo(runId.replace("ornek-", "")).map((e, i) => setTimeout(() => olay({ ...e, id: i + 1 }), e.t * 1000));
    return () => z.forEach(clearTimeout);
  },
  dogrula: (_r, wo) => bekle(ornekDogrula(wo)),
  pdfYolu: () => null,
};
