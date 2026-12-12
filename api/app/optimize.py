"""Müdahale seçimi: TL bütçesi ve boş motor kapasitesi altında CP-SAT ile 0/1 seçim.

Amaç en çok ek metanı yakalamaktır; eşitlikte ucuz plan seçilir. Maliyetler EPA LMOP
birim fiyatlarından, etkiler EPA HH-3 toplama sınıflarından gelir (varsayım).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass

from ortools.sat.python import cp_model

from .card import CARD, ENGINE_AVAILABILITY, HOURS_PER_YEAR, bounds, constant, tr
from .config import DATA
from .contracts import Num, OptimizeRequest, OptimizeResult, PlanItem
from .loss import methane_burned_t

KATALOG = json.loads((DATA / "mudahaleler.json").read_text(encoding="utf-8"))
EN_COK_SURE_S = 2.0

BUTCE = "Bütçe"
MOTOR = "Boş motor kapasitesi"
LISTE = "Yok (fiyatı bilinen müdahalelerin tamamı seçildi)"


@dataclass(frozen=True)
class Band:
    mid: float
    low: float
    high: float

    def __mul__(self, k: float) -> Band:
        return Band(self.mid * k, self.low * k, self.high * k)

    def __add__(self, o: Band) -> Band:
        return Band(self.mid + o.mid, self.low + o.low, self.high + o.high)


@dataclass(frozen=True)
class IsPaketi:
    """Tek blokta tek müdahale; CP-SAT'ın 0/1 karar birimi."""
    kod: str
    ad: str
    blok: int
    ha: float
    maliyet_tl: Band
    ek_t_h: Band
    guc_kw: float


@dataclass(frozen=True)
class Varsayim:
    """Toplamasız alanı, dolayısıyla planı belirleyen iki belirsiz girdi."""
    eta: float     # motor verimi
    kacak: float   # t CH4/saat


def _merkez(saha: dict) -> Varsayim:
    return Varsayim(constant("K_ETA"), saha["savunulabilir_kacak_t_saat"]["deger"])


def _bant_uclari(saha: dict) -> list[Varsayim]:
    e = saha["savunulabilir_kacak_t_saat"]
    return [Varsayim(eta, kacak) for eta in bounds("K_ETA") for kacak in (e["alt"], e["ust"])]


def _mwh_per_t(eta: float | None = None) -> float:
    return constant("K_LHV_MWH_T") * (constant("K_ETA") if eta is None else eta)


def _saha(site_id: str) -> dict | None:
    """Sayacı ve alanı bilinen sahanın kart kaydı; yoksa None."""
    saha = CARD.get(site_id)
    ok = isinstance(saha, dict) and saha.get("brut_uretim_mwh") and site_id in KATALOG["saha_alani"]
    return saha if ok else None


def _son_yil_mwh(saha: dict) -> float:
    return saha["brut_uretim_mwh"][max(saha["brut_uretim_mwh"])]


def idle_mw(saha: dict, idle_case: str) -> float:
    kurulu = saha["S01_isletmedeki_guc_mw"]["deger"]
    if idle_case == "kullanilabilir":
        kurulu *= ENGINE_AVAILABILITY
    return max(0.0, kurulu - _son_yil_mwh(saha) / HOURS_PER_YEAR)


def _metan_dengesi(saha: dict, varsayim: Varsayim) -> tuple[float, Band]:
    """Yakalanan (R) ve üretilen (G) metan, t/saat. IPCC 2006 C5 Denk. 3.1: G = R + E / (1 - OX)."""
    r = methane_burned_t(_son_yil_mwh(saha) / HOURS_PER_YEAR)
    r_merkez = r.mid * constant("K_ETA") / varsayim.eta
    e = saha["savunulabilir_kacak_t_saat"]
    ox_low, ox_high = bounds("K_OX")
    g = Band(
        r_merkez + varsayim.kacak / (1 - constant("K_OX")),
        r.low + e["alt"] / (1 - ox_low),
        r.high + e["ust"] / (1 - ox_high),
    )
    return r_merkez, g


def _tl_per_ha(kalem: str) -> float:
    birim = KATALOG["birim_maliyet"]
    return birim[kalem]["deger"] / birim["acre_ha"]["deger"] * constant("K_USDTRY")


def build_packages(site_id: str, varsayim: Varsayim | None = None) -> list[IsPaketi]:
    saha = _saha(site_id)
    varsayim = varsayim or _merkez(saha)
    alan = KATALOG["saha_alani"][site_id]["deger"]
    verim = KATALOG["toplama_verimi"]
    r, g = _metan_dengesi(saha, varsayim)

    toplamali_pay = min(1.0, (r / g.mid) / verim["gunluk_ortu"])
    toplamali_ha = alan * toplamali_pay
    blok_sayisi = max(1, round(toplamali_ha / KATALOG["varsayimlar"]["is_paketi_ha"]["deger"]))
    bloklar = {
        "toplama_var": [toplamali_ha / blok_sayisi] * blok_sayisi,
        "toplama_yok": [alan - toplamali_ha] if toplamali_pay < 1 else [],
    }

    paketler = []
    for m in KATALOG["mudahaleler"]:
        if m["durum"] != "fiyatli":
            continue
        c = m["yatirim_carpani"]
        ilk_blok = 0 if m["bolge"] == "toplama_yok" else 1
        for i, ha in enumerate(bloklar[m["bolge"]]):
            ek = g * (ha / alan * (verim[m["sonra"]] - verim[m["once"]]))
            paketler.append(IsPaketi(
                kod=m["kod"], ad=m["ad"], blok=ilk_blok + i, ha=ha,
                maliyet_tl=Band(c["deger"], c["alt"], c["ust"]) * (_tl_per_ha("toplama_yatirim") * ha),
                ek_t_h=ek, guc_kw=ek.mid * _mwh_per_t(varsayim.eta) * 1000,
            ))
    return paketler


def solve(paketler: list[IsPaketi], butce_tl: float, bos_kw: float) -> list[IsPaketi]:
    """En çok metanı yakalayan paket kümesi. CP-SAT tamsayı ister: bin TL, kW ve 0,1 kg/saat."""
    maliyet = [math.ceil(p.maliyet_tl.mid / 1000) for p in paketler]
    kazanc = [round(p.ek_t_h.mid * 10_000) for p in paketler]

    model = cp_model.CpModel()
    x = [model.new_bool_var(f"{p.kod}_{p.blok}") for p in paketler]
    model.add(sum(m * v for m, v in zip(maliyet, x)) <= math.floor(butce_tl / 1000))
    model.add(sum(math.ceil(p.guc_kw) * v for p, v in zip(paketler, x)) <= math.floor(bos_kw))
    for blok in {p.blok for p in paketler}:
        model.add_at_most_one(v for p, v in zip(paketler, x) if p.blok == blok)
    agirlik = sum(maliyet) + 1
    model.maximize(sum((k * agirlik - m) * v for k, m, v in zip(kazanc, maliyet, x)))

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 2053
    solver.parameters.max_time_in_seconds = EN_COK_SURE_S
    if solver.solve(model) != cp_model.OPTIMAL:
        raise RuntimeError("CP-SAT süre sınırında en iyi planı kanıtlayamadı")
    return [p for p, v in zip(paketler, x) if solver.value(v)]


def toplamasiz_ha(site_id: str) -> Band:
    """Toplama hattı olmayan alan ölçülmüş değildir; kaçak ve motor verimi varsayımından geri hesaplanır."""
    def ha(varsayim: Varsayim) -> float:
        return sum(p.ha for p in build_packages(site_id, varsayim) if p.blok == 0)

    saha = _saha(site_id)
    uclar = [ha(v) for v in _bant_uclari(saha)]
    return Band(ha(_merkez(saha)), min(uclar), max(uclar))


def plan_degistiren_varsayimlar(site_id: str, butce_tl: float, bos_kw: float) -> list[str]:
    """Her varsayımı tek tek bandının ucuna çeker ve yeniden çözer; farklı iş seçtiren uçları döner."""
    saha = _saha(site_id)
    m, kacak = _merkez(saha), saha["savunulabilir_kacak_t_saat"]

    def isler(varsayim: Varsayim) -> set[str]:
        return {p.kod for p in solve(build_packages(site_id, varsayim), butce_tl, bos_kw)}

    def degisenler(uclar: dict[str, Varsayim]) -> str:
        return " ya da ".join(ad for ad, varsayim in uclar.items() if isler(varsayim) != isler(m))

    verim = degisenler({f"%{tr(eta * 100).removesuffix(',0')}": Varsayim(eta, m.kacak) for eta in bounds("K_ETA")})
    kacan = degisenler({tr(kacak[uc]): Varsayim(m.eta, kacak[uc]) for uc in ("alt", "ust")})
    return [*([f"motor verimi {verim}"] if verim else []), *([f"kaçak saatte {kacan} ton"] if kacan else [])]


def _kazanc(plan: list[IsPaketi]) -> float:
    return sum(p.ek_t_h.mid for p in plan)


def binding_constraint(paketler: list[IsPaketi], plan: list[IsPaketi], butce_tl: float, bos_kw: float) -> str:
    """Kısıtı gevşet, yeniden çöz: kazanç artıyorsa o kısıt bağlayıcıdır."""
    sinirsiz_tl = sum(p.maliyet_tl.mid + 1000 for p in paketler)
    sinirsiz_kw = sum(p.guc_kw + 1 for p in paketler)
    simdi = _kazanc(plan) + 1e-9
    adlar = []
    if _kazanc(solve(paketler, sinirsiz_tl, bos_kw)) > simdi:
        adlar.append(BUTCE)
    if _kazanc(solve(paketler, butce_tl, sinirsiz_kw)) > simdi:
        adlar.append(MOTOR)
    if adlar:
        return " ve ".join(adlar)
    return LISTE if _kazanc(solve(paketler, sinirsiz_tl, sinirsiz_kw)) <= simdi else f"{BUTCE} ve {MOTOR}"


def _num(key: str, band: Band | float, unit: str, source: str, confidence: str = "dusuk") -> Num:
    if isinstance(band, Band):
        low, high = sorted((band.low, band.high))
        return Num(id=f"plan.{key}", value=round(band.mid, 4), low=round(low, 4), high=round(high, 4),
                   unit=unit, confidence=confidence, source=source)
    return Num(id=f"plan.{key}", value=round(band, 4), unit=unit, confidence=confidence, source=source)


def _totals(plan: list[IsPaketi], butce_tl: float, bos_mw: float) -> dict[str, Num]:
    sifir = Band(0, 0, 0)
    ek = sum((p.ek_t_h for p in plan), sifir)
    maliyet = sum((p.maliyet_tl for p in plan), sifir)
    brut_mwh = ek * (HOURS_PER_YEAR * _mwh_per_t())
    net_mwh = brut_mwh * constant("K_NET_BRUT")
    toplama_gideri = sum(p.ha for p in plan) * _tl_per_ha("toplama_isletme")
    co2e = HOURS_PER_YEAR * constant("K_IMHA") * constant("K_GWP100")
    ox = constant("K_OX")

    def yillik_nakit(fiyat: str) -> Band:
        eksi = -toplama_gideri
        return net_mwh * (constant(fiyat) - constant("K_OPEX")) + Band(eksi, eksi, eksi)

    nakit = {"ptf": yillik_nakit("P01"), "yekdem": yillik_nakit("P02")}
    totals = {
        "budget_tl": _num("budget_tl", butce_tl, "TL", "Kullanıcının girdiği bütçe", "yuksek"),
        "cost_tl": _num("cost_tl", maliyet, "TL", "EPA LMOP Bölüm 4 birim yatırımı × alan × TCMB kuru; varsayım"),
        "captured_t_h": _num("captured_t_h", ek, "t CH4/saat", "EPA HH-3 sınıf değişimi × üretilen metan × alan payı; varsayım"),
        "energy_gross_mwh": _num("energy_gross_mwh", brut_mwh, "MWh/yıl", "Ek metan × alt ısıl değer × motor verimi"),
        "energy_net_mwh": _num("energy_net_mwh", net_mwh, "MWh/yıl", "Brüt × net/brüt oranı (2025)"),
        "gross_tl": _num("gross_tl", net_mwh * constant("P01"), "TL/yıl", "Net MWh × donmuş PTF (P01)"),
        "net_tl": _num("net_tl", net_mwh * (constant("P01") - constant("K_OPEX")), "TL/yıl", "Net MWh × (P01 - motor işletme gideri)"),
        "collection_opex_tl": _num("collection_opex_tl", toplama_gideri, "TL/yıl", "EPA LMOP Bölüm 4 toplama işletme gideri × alan; varsayım"),
        "cash_ptf_tl": _num("cash_ptf_tl", nakit["ptf"], "TL/yıl", "PTF ile net gelir - toplama işletme gideri"),
        "cash_yekdem_tl": _num("cash_yekdem_tl", nakit["yekdem"], "TL/yıl", "YEKDEM fiyatıyla net gelir - toplama işletme gideri"),
        "co2e_t": _num("co2e_t", Band(ek.mid * (1 - ox), ek.low * (1 - ox), ek.high) * co2e, "t CO2e/yıl",
                       "Ek metan × imha verimi × (1 - OX) × GWP100 28; gazın aksi halde atmosfere gideceği varsayımıyla"),
        "used_mw": _num("used_mw", sum(p.guc_kw for p in plan) / 1000, "MW", "Planın doldurduğu motor gücü"),
        "idle_mw": _num("idle_mw", bos_mw, "MW", "İşletmedeki güç - 2025 ortalama üretimi", "orta"),
    }
    for ad, yillik in nakit.items():
        if yillik.mid > 0:
            key = f"payback_{ad}_years"
            sure: Band | float = maliyet.mid / yillik.mid
            if yillik.low > 0:
                sure = Band(sure, maliyet.low / yillik.high, maliyet.high / yillik.low)
            totals[key] = _num(key, sure, "yıl", f"Yatırım / {ad.upper()} fiyatıyla yıllık nakit; varsayım")
    return totals


def _miktar(site_id: str, grup: list[IsPaketi]) -> str:
    metin = f"{len(grup)} iş paketi, {tr(sum(p.ha for p in grup))} ha"
    if grup[0].blok == 0:
        ha = toplamasiz_ha(site_id)
        metin += f" (varsayım; bantlara göre {tr(ha.low, 0)}–{tr(ha.high, 0)} ha)"
    return metin


def _items(site_id: str, plan: list[IsPaketi]) -> list[PlanItem]:
    items = []
    for kod in dict.fromkeys(p.kod for p in plan):
        grup = [p for p in plan if p.kod == kod]
        items.append(PlanItem(
            code=kod, name=grup[0].ad,
            cost_tl=round(sum(p.maliyet_tl.mid for p in grup)),
            captured_t_h=round(_kazanc(grup), 4),
            quantity=_miktar(site_id, grup),
        ))
    return items


def _plan_disi() -> str:
    def adlar(durum: str) -> str:
        return ", ".join(f"{m['kod']} {m['ad']}" for m in KATALOG["mudahaleler"] if m["durum"] == durum)
    return (f"Plana alınmayanlar: kaynaklı fiyatı olmayan {adlar('fiyat_yok')}; "
            f"etkisi rakamlaştırılamayan {adlar('etki_belirsiz')}.")


def _milyon(tl: float) -> str:
    return f"{tr(tl / 1e6)} milyon TL"


def _kendini_odemeyenler(plan: list[IsPaketi]) -> list[str]:
    """PTF fiyatıyla getirisi kendi toplama giderinin altında kalan müdahaleler."""
    def nakit(p: IsPaketi) -> float:
        net_mwh = p.ek_t_h.mid * HOURS_PER_YEAR * _mwh_per_t() * constant("K_NET_BRUT")
        return net_mwh * (constant("P01") - constant("K_OPEX")) - p.ha * _tl_per_ha("toplama_isletme")
    return [kod for kod in dict.fromkeys(p.kod for p in plan) if sum(nakit(p) for p in plan if p.kod == kod) < 0]


def plan_notlari(req: OptimizeRequest, plan: list[IsPaketi] | None = None) -> list[str]:
    """Planı okuyanın bilmesi gereken iki şey: neye bağlı olduğu ve neden en kârlı plan olmayabileceği."""
    saha = _saha(req.site_id)
    butce, bos_kw = _butce(req), idle_mw(saha, req.idle_case) * 1000
    plan = solve(build_packages(req.site_id), butce, bos_kw) if plan is None else plan
    if not plan:
        return []
    notlar = []
    if uclar := plan_degistiren_varsayimlar(req.site_id, butce, bos_kw):
        notlar.append(f"Bu plan merkez varsayımlara bağlıdır; {' veya '.join(uclar)} alınırsa seçilen iş değişir. "
                      "Siparişten önce toplama hattı haritası istenmelidir.")
    if kodlar := _kendini_odemeyenler(plan):
        notlar.append(f"{', '.join(kodlar)} paketi piyasa fiyatıyla kendini ödemez; plana ek metan için girer. "
                      "Amaç en çok metandır, en çok kâr değil.")
    return notlar


def _butce(req: OptimizeRequest) -> float:
    return min(max(req.budget_tl, 0.0), 1e12) if math.isfinite(req.budget_tl) else 0.0


def optimize(req: OptimizeRequest) -> OptimizeResult:
    saha = _saha(req.site_id)
    if saha is None:
        return OptimizeResult(
            status="VERI_YETERSIZ",
            reason="Bu saha için sayaç verisi yok. Sayaç olmadan boş motor kapasitesi ve ek yakalama hesaplanmaz; önce ölçüm iş emri gerekir.",
        )

    paketler = build_packages(req.site_id)
    butce = _butce(req)
    bos_mw = idle_mw(saha, req.idle_case)
    plan = solve(paketler, butce, bos_mw * 1000)

    if not plan:
        ucuz = min(paketler, key=lambda p: p.maliyet_tl.mid)
        bos = _totals([], butce, bos_mw)
        return OptimizeResult(
            status="BOS_PLAN", binding_constraint=BUTCE,
            totals={
                "budget_tl": bos["budget_tl"], "idle_mw": bos["idle_mw"],
                "cheapest_tl": _num("cheapest_tl", ucuz.maliyet_tl, "TL", f"En ucuz iş paketi: {ucuz.kod} {ucuz.ad}; varsayım"),
            },
            reason=f"{_milyon(butce)} bütçe hiçbir iş paketine yetmiyor. En ucuzu {ucuz.kod} {ucuz.ad}: "
                   f"{tr(ucuz.ha)} ha için {_milyon(ucuz.maliyet_tl.mid)} (varsayım). {_plan_disi()}",
        )

    totals = _totals(plan, butce, bos_mw)
    baglayan = binding_constraint(paketler, plan, butce, bos_mw * 1000)
    reason = [
        f"{_milyon(butce)} bütçeyle saatte {tr(totals['captured_t_h'].value, 2)} t ek metan yakalayan plan seçildi (varsayım).",
        f"Bağlayıcı kısıt: {baglayan[0].lower()}{baglayan[1:]}.",
        f"Plan {tr(totals['used_mw'].value)} MW doldurur; boş kapasite {tr(bos_mw)} MW.",
    ]
    if totals["cost_tl"].high > butce:
        reason.append(f"Fiyat bandının üst ucu {_milyon(totals['cost_tl'].high)} olup bütçeyi aşar; sipariş öncesi teklif alınmalıdır.")
    if totals["cash_ptf_tl"].value <= 0:
        reason.append("PTF fiyatıyla yıllık gelir, toplama işletme giderini karşılamaz.")
    reason += [*plan_notlari(req, plan), _plan_disi()]
    return OptimizeResult(
        status="OPTIMAL", reason=" ".join(reason), items=_items(req.site_id, plan), totals=totals, binding_constraint=baglayan,
    )
