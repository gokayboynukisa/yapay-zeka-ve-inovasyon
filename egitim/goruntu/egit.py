"""Tüy bölütleme ağının ince ayarı: U-Net, ImageNet ön eğitimli ResNet-18 kodlayıcı → cikti/tuy_unet.onnx

    python egitim/goruntu/egit.py                # tam veri, en çok 40 dakika (Apple M4)
    python egitim/goruntu/egit.py --rastgele     # aynı veri, ön eğitimsiz: ImageNet'in katkısını ölçer
    python egitim/goruntu/egit.py --duman        # 1 dakika, rastgele ağırlık, eldeki Suriye/Irak rasterleri

Türkiye'deki hiçbir tüy eğitime ya da doğrulamaya girmez; sınama degerlendir.py'dedir.
"""
import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")  # ağırlık yalnızca indir.py --agirlik ile indirilir

import numpy as np
import onnx
import segmentation_models_pytorch as smp
import torch
from huggingface_hub.errors import LocalEntryNotFoundError

from indir import HEDEF
from veri import HAM, Uretici, ayir, sinama_bolgesi_mi, yukle
from tuyolcer.ag import CIKARIM_KARE

CIKTI = Path(__file__).resolve().parent / "cikti"
KARARLAR = np.arange(0.2, 0.81, 0.05)


class TuyAgi(torch.nn.Module):
    """smp U-Net + tam çözünürlükte son katman.

    Hazır U-Net'in kod çözücüsü girdiyi yarım çözünürlükten sonra görmez; tüylerin çoğu 100 pikselden küçük
    olduğu için kenar kayar. Son katman ham girdiyi de alır ve kenarı piksel düzeyinde düzeltir.
    """

    def __init__(self, on_egitimli: bool):
        super().__init__()
        # Tek kanallı girdi: smp, ilk katmanın RGB ağırlıklarını toplayarak tek kanala indirir.
        self.unet = smp.Unet("resnet18", encoder_weights="imagenet" if on_egitimli else None,
                             in_channels=1, classes=8, decoder_channels=(128, 64, 32, 16, 16))
        self.son = torch.nn.Sequential(torch.nn.Conv2d(9, 16, 3, padding=1), torch.nn.ReLU(), torch.nn.Conv2d(16, 1, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.son(torch.cat([self.unet(x), x], 1))


def ag_kur(on_egitimli: bool) -> TuyAgi:
    try:
        return TuyAgi(on_egitimli)
    except LocalEntryNotFoundError:
        raise SystemExit("ImageNet ağırlığı önbellekte yok. Önce: python egitim/goruntu/indir.py --agirlik") from None


def kayip(logit: torch.Tensor, y: torch.Tensor, gecerli: torch.Tensor) -> torch.Tensor:
    """Dice + BCE, yalnızca dairenin içinde. Dice örnek başınadır: küçük tüy büyük tüyün gölgesinde kalmaz."""
    bce = torch.nn.functional.binary_cross_entropy_with_logits(logit, y, reduction="none")
    bce = (bce * gecerli).sum((1, 2, 3)) / gecerli.sum((1, 2, 3)).clamp(min=1)
    p = torch.sigmoid(logit) * gecerli
    dice = 1 - (2 * (p * y).sum((1, 2, 3)) + 1) / (p.sum((1, 2, 3)) + y.sum((1, 2, 3)) + 1)
    return (bce + dice).mean()


@torch.no_grad()
def dogrula(ag: torch.nn.Module, veri: tuple, cihaz: str) -> tuple[float, float]:
    """(en iyi ortalama IoU, onu veren karar eşiği); daire dışı sayılmaz."""
    ag.eval()
    x, y, g = veri
    p = np.concatenate([torch.sigmoid(ag(torch.from_numpy(x[i:i + 64]).to(cihaz))).cpu().numpy()
                        for i in range(0, len(x), 64)])
    ag.train()
    gercek, icinde = y > 0.5, g > 0.5
    iou = []
    for karar in KARARLAR:
        m = (p > karar) & icinde
        iou.append(((m & gercek).sum((1, 2, 3)) / (m | gercek).sum((1, 2, 3))).mean())
    en_iyi = int(np.argmax(iou))
    return float(iou[en_iyi]), float(KARARLAR[en_iyi])


def disa_aktar(ag: torch.nn.Module, yol: Path, bilgi: dict) -> None:
    ag = ag.cpu().eval()
    ornek = torch.zeros(1, 1, CIKARIM_KARE, CIKARIM_KARE)
    torch.onnx.export(ag, (ornek,), str(yol), input_names=["girdi"], output_names=["logit"],
                      opset_version=18, dynamo=True, external_data=False, verbose=False)
    model = onnx.load(str(yol))
    onnx.helper.set_model_props(model, {k: str(v) for k, v in bilgi.items()})
    onnx.checker.check_model(model)
    onnx.save(model, str(yol))


def egit(ag: TuyAgi, uretici: Uretici, dogrulama: tuple, cihaz: str, dakika: float, yigin: int) -> dict:
    """Süreye bağlı eğitim: öğrenme oranı geçen sürenin payına göre kosinüsle iner, en iyi doğrulama saklanır."""
    ag.to(cihaz).train()
    kodlayici = list(ag.unet.encoder.parameters())
    kalan = [p for ad, p in ag.named_parameters() if not ad.startswith("unet.encoder.")]
    opt = torch.optim.AdamW([{"params": kodlayici, "lr": 3e-4}, {"params": kalan, "lr": 1e-3}], weight_decay=1e-4)
    tavan = [g["lr"] for g in opt.param_groups]
    rng = np.random.default_rng(2053)
    en_iyi, karar, saklanan, gecmis = -1.0, 0.5, None, []
    bas, adim, toplam = time.time(), 0, 0.0
    with ThreadPoolExecutor(1) as havuz:
        sonraki = havuz.submit(uretici.yigin, rng, yigin)
        while (pay := (time.time() - bas) / (60 * dakika)) < 1:
            for g, lr in zip(opt.param_groups, tavan):
                g["lr"] = lr * min(1, (adim + 1) / 100) * (0.5 + 0.5 * np.cos(np.pi * pay))
            x, y, gecerli = (torch.from_numpy(d).to(cihaz) for d in sonraki.result())
            sonraki = havuz.submit(uretici.yigin, rng, yigin)
            opt.zero_grad()
            k = kayip(ag(x), y, gecerli)
            k.backward()
            torch.nn.utils.clip_grad_norm_(ag.parameters(), 1.0)
            opt.step()
            adim += 1
            toplam += float(k.detach())
            if adim % 100 == 0:
                iou, esik = dogrula(ag, dogrulama, cihaz)
                gecmis.append({"adim": adim, "kayip": round(toplam / 100, 4), "dogrulama_iou": round(iou, 4)})
                print(f"{adim:6d}  {(time.time() - bas) / 60:5.1f} dk  kayıp {toplam / 100:.3f}  IoU {iou:.3f}", flush=True)
                toplam = 0.0
                if iou > en_iyi:
                    en_iyi, karar = iou, esik
                    saklanan = {a: t.detach().cpu().clone() for a, t in ag.state_dict().items()}
    if saklanan is None:  # 100 adımdan kısa koşu
        en_iyi, karar = dogrula(ag, dogrulama, cihaz)
    else:
        ag.load_state_dict(saklanan)
    return {"adim": adim, "dakika": round((time.time() - bas) / 60, 1), "dogrulama_iou": round(en_iyi, 4),
            "esik": round(karar, 2), "gecmis": gecmis}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--duman", action="store_true", help="rastgele ağırlık ve eldeki küçük veriyle hattın denemesi")
    p.add_argument("--rastgele", action="store_true", help="tam veri, ImageNet ağırlığı olmadan")
    p.add_argument("--veri", type=Path, default=HEDEF)
    p.add_argument("--dakika", type=float)
    p.add_argument("--yigin", type=int, default=32)
    p.add_argument("--cikti", type=Path)
    a = p.parse_args()
    dakika = min(a.dakika or (1 if a.duman else 40), 45)
    tur = "duman" if a.duman else "rastgele" if a.rastgele else "tam"
    cikti = a.cikti or (CIKTI if tur == "tam" else CIKTI / tur)
    torch.manual_seed(2053)
    ag = ag_kur(on_egitimli=tur == "tam")

    if a.duman:
        tuyler = [t for t in yukle(HAM) if not t.kayit["turkiye"]]
    else:
        if not (a.veri / "katalog.jsonl").exists():
            raise SystemExit("Eğitim verisi yok. Önce: python egitim/goruntu/indir.py")
        tuyler = [t for t in yukle(a.veri) if not sinama_bolgesi_mi(t.konum)]
    # Dumanda 9 saha var; bu tohum iki tarafa da gerçek arka plan düşürür.
    egitim, dogrulama = ayir(tuyler, 0.3, derece=0.5, tohum=2057) if a.duman else ayir(tuyler)
    uretici, d_uretici = Uretici(egitim), Uretici(dogrulama)
    d_veri = d_uretici.yigin(np.random.default_rng(7), 64 if a.duman else 512, sade=True)
    print(f"eğitim {len(uretici.tuyler)} tüy + {len(uretici.zeminler)} arka plan · "
          f"doğrulama {len(d_uretici.tuyler)} tüy + {len(d_uretici.zeminler)} arka plan")

    cihaz = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
    sonuc = egit(ag, uretici, d_veri, cihaz, dakika, a.yigin)
    bilgi = {"tur": tur, "kodlayici": "resnet18", "on_egitim": "ImageNet" if tur == "tam" else "yok", "esik": sonuc["esik"],
             "dogrulama_iou": sonuc["dogrulama_iou"], "n_tuy": len(uretici.tuyler), "n_zemin": len(uretici.zeminler),
             "lisans": "Data by Carbon Mapper®, ticari olmayan kullanım"}
    cikti.mkdir(parents=True, exist_ok=True)
    disa_aktar(ag, cikti / "tuy_unet.onnx", bilgi)
    kayit = {**bilgi, **sonuc, "cihaz": cihaz, "yigin": a.yigin}
    (cikti / "egitim.json").write_text(json.dumps(kayit, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"IoU {sonuc['dogrulama_iou']}, karar eşiği {sonuc['esik']} → {cikti / 'tuy_unet.onnx'}")


if __name__ == "__main__":
    main()
