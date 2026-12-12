"""İkinci eğitim: gerçek ham daireler + zayıf etiket → cikti/zayif/tuy_unet.onnx

    python egitim/goruntu/egit_zayif.py --etiket     # yayımlanmış debileri indirir, etiketleri kurar
    python egitim/goruntu/egit_zayif.py              # 35 dakika eğitim (Apple M4)

egit.py'deki ağ yalnızca birleştirilmiş çiftler gördü ve gerçek ham dairelerin bir kısmında boş maske verdi.
Ham dairelerin maskesi yayımlanmıyor ama debisi yayımlanıyor. Etiket, eşik yönteminin k değerini sahne sahne
değiştirip debiyi yayımlanan değere getiren maskedir. Ağın işi, o k'yı bilmeden aynı maskeyi bulmaktır.
Türkiye kutusundaki tüyler bu dosyada hiç geçmez.
"""
import argparse
import json
import time
from pathlib import Path

import httpx
import numpy as np
import torch

from egit import CIKTI, KARARLAR, ag_kur, disa_aktar, kayip
from indir import API, HEDEF, getir
from veri import Tuy, Uretici, _cevir, _tuvale, ayir, sinama_bolgesi_mi, yukle
from tuyolcer.ag import koken_kumesi, normalle
from tuyolcer.bolutle import bolutle
from tuyolcer.fizik import debi_kg_saat, feret_m, ime_kg
from tuyolcer.raster import Raster

DEBILER = HEDEF / "debi.json"
K_IZGARA = np.arange(0.0, 4.01, 0.1)
EN_COK_SAPMA = 0.05  # etiket maskesinin debisi yayımlanandan en çok %5 sapabilir
GERCEK_PAY = 20  # 32'lik yığında gerçek daire sayısı; kalanı birleştirilmiş çift


def debi(r: Raster, maske: np.ndarray, ruzgar: float) -> float:
    if not maske.any() or (ime := ime_kg(r.ppm_m, maske, r.piksel_m)) <= 0:
        return np.nan
    return debi_kg_saat(ime, feret_m(maske, r.piksel_m), ruzgar)


def debi_indir(tuyler: list[Tuy]) -> dict:
    sonuc = json.loads(DEBILER.read_text()) if DEBILER.exists() else {}
    eksik = [t.kayit["id"] for t in tuyler if t.kayit["id"] not in sonuc]
    with httpx.Client(timeout=90, follow_redirects=True) as istemci:
        for i in range(0, len(eksik), 50):
            sorgu = [("plume_names", k) for k in eksik[i:i + 50]] + [("limit", 1000)]
            for k in getir(istemci, API, params=sorgu).json()["items"]:
                if k["emission_auto"] and k["wind_speed_avg_auto"]:
                    sonuc[k["plume_id"]] = [k["emission_auto"], k["wind_speed_avg_auto"]]
            print(f"\r{len(sonuc)} debi", end="", flush=True)
    DEBILER.write_text(json.dumps(sonuc))
    print()
    return sonuc


def etiketle(t: Tuy, q: float, ruzgar: float) -> tuple[np.ndarray, float] | None:
    adaylar = [(abs(np.log(d / q)), k, m) for k in K_IZGARA
               if np.isfinite(d := debi(t.raster, m := bolutle(t.raster, k), ruzgar)) and d > 0]
    if not adaylar:
        return None
    sapma, k, maske = min(adaylar, key=lambda a: a[0])
    return (maske, k) if sapma <= np.log1p(EN_COK_SAPMA) and maske.sum() >= 8 else None


class Gercek:
    """Ham daireler ve zayıf etiketleri, köken ortada 128×128."""

    def __init__(self, tuyler: list[Tuy], debiler: dict):
        self.tuyler, self.q, self.ruzgar, self.k, self.x, self.y, self.g = [], [], [], [], [], [], []
        for t in tuyler:
            if t.kayit["id"] not in debiler or (e := etiketle(t, *debiler[t.kayit["id"]])) is None:
                continue
            ppm, gecerli = _tuvale(t.raster)
            etiket = _tuvale(Raster(e[0].astype(float), t.raster.gecerli, t.raster.piksel_m, t.raster.koken_px, False))[0] > 0
            self.tuyler.append(t); self.k.append(e[1]); self.g.append(gecerli); self.y.append(etiket)
            self.x.append(normalle(ppm, gecerli)); self.q.append(debiler[t.kayit["id"]][0]); self.ruzgar.append(debiler[t.kayit["id"]][1])

    def yigin(self, rng: np.random.Generator, adet: int) -> tuple[np.ndarray, ...]:
        ornekler = []
        for i in rng.integers(len(self.x), size=adet):
            x, y, g = _cevir(rng, self.x[i], self.y[i], self.g[i])
            ornekler.append((x * rng.uniform(0.85, 1.15) + np.where(g, rng.normal(0, rng.uniform(0, 0.06), x.shape), 0), y, g))
        return tuple(np.stack(d)[:, None].astype(np.float32) for d in zip(*ornekler))


@torch.no_grad()
def olasiliklar(ag: torch.nn.Module, gercek: Gercek, cihaz: str) -> np.ndarray:
    ag.eval()
    x = np.stack(gercek.x)[:, None].astype(np.float32)
    p = np.concatenate([torch.sigmoid(ag(torch.from_numpy(x[i:i + 64]).to(cihaz))).cpu().numpy()[:, 0] for i in range(0, len(x), 64)])
    ag.train()
    return p


def ortalama_iou(p: np.ndarray, gercek: Gercek, karar: float) -> float:
    y, g = np.stack(gercek.y), np.stack(gercek.g)
    m = (p > karar) & g
    return float(((m & y).sum((1, 2)) / np.maximum((m | y).sum((1, 2)), 1)).mean())


def sapmalar(maskeler: list[np.ndarray], gercek: Gercek, katsayi: float | None = None) -> tuple[float, float, int]:
    """(medyan mutlak sapma %, kullanılan tek katsayı, boş maske sayısı); boş maske %100 sayılır."""
    d = np.array([debi(Raster(_tuvale(t.raster)[0], g, t.raster.piksel_m, (64.5, 64.5), False), m, u)
                  for t, g, m, u in zip(gercek.tuyler, gercek.g, maskeler, gercek.ruzgar)])
    q = np.array(gercek.q)
    a = katsayi or float(np.exp(np.nanmedian(np.log(q / d))))
    return float(100 * np.median(np.nan_to_num(np.abs(a * d / q - 1), nan=1.0))), a, int(np.isnan(d).sum())


def kare_raster(t: Tuy, g: np.ndarray) -> Raster:
    return Raster(_tuvale(t.raster)[0], g, t.raster.piksel_m, (64.5, 64.5), False)


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--etiket", action="store_true")
    a.add_argument("--dakika", type=float, default=35)
    a.add_argument("--cikti", type=Path, default=CIKTI / "zayif")
    a = a.parse_args()
    torch.manual_seed(2053)
    tuyler = [t for t in yukle(HEDEF) if not sinama_bolgesi_mi(t.konum)]
    debiler = debi_indir([t for t in tuyler if not t.raster.hazir_maskeli])
    egitim, dogrulama = ayir(tuyler)
    ham = lambda l: [t for t in l if not t.raster.hazir_maskeli]
    g_egitim, g_dogrulama = Gercek(ham(egitim), debiler), Gercek(ham(dogrulama), debiler)
    print(f"zayıf etiketli gerçek daire: eğitim {len(g_egitim.x)}/{len(ham(egitim))}, doğrulama {len(g_dogrulama.x)}/{len(ham(dogrulama))}")
    print("etikette seçilen k, %10-50-90:", np.round(np.percentile(g_egitim.k, [10, 50, 90]), 2))
    kareler = [kare_raster(t, g) for t, g in zip(g_dogrulama.tuyler, g_dogrulama.g)]
    k_egitim = float(np.median(g_egitim.k))
    for k in sorted({1.0, round(k_egitim, 1)}):
        print(f"doğrulamada sabit eşik k={k}: sapma %{sapmalar([bolutle(r, k) for r in kareler], g_dogrulama)[0]:.1f}")
    if a.etiket:
        return

    cihaz = "mps" if torch.backends.mps.is_available() else "cpu"
    ag = ag_kur(True).to(cihaz).train()
    uretici, rng = Uretici(egitim), np.random.default_rng(2053)
    kodlayici = list(ag.unet.encoder.parameters())
    kalan = [p for ad, p in ag.named_parameters() if not ad.startswith("unet.encoder.")]
    opt = torch.optim.AdamW([{"params": kodlayici, "lr": 3e-4}, {"params": kalan, "lr": 1e-3}], weight_decay=1e-3)
    tavan, en_iyi, saklanan, gecmis, bas, adim = [g["lr"] for g in opt.param_groups], -1.0, None, [], time.time(), 0
    while (pay := (time.time() - bas) / (60 * a.dakika)) < 1:
        for g, lr in zip(opt.param_groups, tavan):
            g["lr"] = lr * min(1, (adim + 1) / 100) * (0.5 + 0.5 * np.cos(np.pi * pay))
        x, y, gecerli = (torch.from_numpy(np.concatenate(c)).to(cihaz)
                         for c in zip(g_egitim.yigin(rng, GERCEK_PAY), uretici.yigin(rng, 32 - GERCEK_PAY)))
        opt.zero_grad()
        k = kayip(ag(x), y, gecerli)
        k.backward()
        torch.nn.utils.clip_grad_norm_(ag.parameters(), 1.0)
        opt.step()
        adim += 1
        if adim % 100 == 0:
            iou = ortalama_iou(olasiliklar(ag, g_dogrulama, cihaz), g_dogrulama, 0.5)
            gecmis.append({"adim": adim, "kayip": round(float(k.detach()), 4), "gercek_iou": round(iou, 4)})
            print(f"{adim:6d}  {(time.time() - bas) / 60:5.1f} dk  kayıp {float(k.detach()):.3f}  gerçek daire IoU {iou:.3f}", flush=True)
            if iou > en_iyi:
                en_iyi, saklanan = iou, {ad: t.detach().cpu().clone() for ad, t in ag.state_dict().items()}
    ag.load_state_dict(saklanan)
    p = olasiliklar(ag, g_dogrulama, cihaz)
    sonuc = {float(c): sapmalar([koken_kumesi((q > c) & g, r) for q, g, r in zip(p, g_dogrulama.g, kareler)], g_dogrulama) for c in KARARLAR}
    karar = min(sonuc, key=lambda c: sonuc[c][0])
    print(f"doğrulamada ağ: karar {karar:.2f}, sapma %{sonuc[karar][0]:.1f}, boş maske {sonuc[karar][2]}/{len(kareler)}")
    bilgi = {"tur": "tam", "kodlayici": "resnet18", "on_egitim": "ImageNet", "esik": round(karar, 2), "dogrulama_iou": round(en_iyi, 4),
             "n_tuy": len(uretici.tuyler), "n_zemin": len(uretici.zeminler), "n_zayif_etiket": len(g_egitim.x),
             "lisans": "Data by Carbon Mapper®, ticari olmayan kullanım"}
    a.cikti.mkdir(parents=True, exist_ok=True)
    disa_aktar(ag, a.cikti / "tuy_unet.onnx", bilgi)
    (a.cikti / "egitim.json").write_text(json.dumps({**bilgi, "adim": adim, "dogrulama_sapma": round(sonuc[karar][0], 2), "gecmis": gecmis},
                                                            ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
