"""Üçüncü eğitimin verisi: ikinci modelin sınavda zayıf kaldığı soru türlerine ağırlık verir.

Yeni cümle üretmez, dil modeli kullanmaz; veri/egitim_ek.jsonl içindeki örneklerden seçer:
- İkinci modelin sınavda (sonuclar/sinav2_cevap.json, sinav2_cevap_urun.json) yanıldığı soru türlerinin bütün örnekleri,
- öteki soru türlerinden bir pay,
- eski iki görevden (yönlendirme, iş emri yazma) bir pay; model bunları unutmasın diye.
Doğrulama verisi aynen kopyalanır. Sınav cümleleri eğitime girmez: seçim yalnızca eğitim verisinden yapılır.
Üründe kodun karşıladığı türler (iş emri isteği, konu dışı, başka tesis) modele gelmediği için ağırlık almaz.

    python egitim/dil/odak_veri.py          -> egitim/dil/veri3/ (üçüncü eğitim; ikinci modelin sınavına bakar)
    python egitim/dil/odak_veri.py --sinav sinav3 --hedef veri4 --oteki-pay 0.25 --eski 500
                                            -> egitim/dil/veri4/ (dördüncü eğitim; üçüncü modelin sınavına bakar)
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import re
import shutil
from pathlib import Path

DIL = Path(__file__).resolve().parent
KOD_KARSILAR = {"is_emri_istegi", "is_emri", "konu_disi", "baska_tesis"}
# Yaklaşık 2.700 örnek: 10:00'a kadar ~165 adımlık eğitimin bir turu (etkin yığın 16). İkinci eğitim verinin ancak
# %75'ini görebilmişti (210 adım); bu tur zayıf türleri bir kez daha gösterir.
TEKRAR, OTEKI_PAY, ESKI_ADET, TOHUM = 1, 0.3, 550, 2053


def _niyet(kimlik: str) -> str:
    """'egitim-cevap-1:E.soru.fark.4+...', 'test_cevap-144:T.soru.ortu_kuyu.3+...', 'cevap-urun-69:yidep.0' -> niyet."""
    m = re.search(r"[A-Z]\.soru\.([a-z_]+)\.", kimlik) or re.search(r":([a-z_]+)\.\d", kimlik)
    return m.group(1) if m else "?"


def zayif_niyetler(sinav: str = "sinav2") -> dict[str, str]:
    """Üretilmiş sınavda en az yarısı ya da ürün sınavında herhangi biri yanlış olan soru türleri."""
    zayif: dict[str, str] = {}
    for ad, esik in ((f"{sinav}_cevap.json", 0.5), (f"{sinav}_cevap_urun.json", 0.0)):
        sonuclar = json.loads((DIL / "sonuclar" / ad).read_text(encoding="utf-8"))["sonuclar"]
        toplam, hata = collections.Counter(), collections.Counter()
        for s in sonuclar:
            n = _niyet(s["kimlik"])
            toplam[n] += 1
            hata[n] += not s["sonuc"]["hepsi"]
        for n in toplam:
            if hata[n] and hata[n] / toplam[n] >= esik and n not in KOD_KARSILAR:
                zayif.setdefault(n, f"{ad}: {hata[n]}/{toplam[n]} yanlış")
    return zayif


def main() -> None:
    p = argparse.ArgumentParser(description="Zayıf soru türlerine ağırlık veren eğitim verisi")
    p.add_argument("--sinav", default="sinav2", help="sonuclar/ içindeki sınav öneki: hangi modelin hatalarına bakılır")
    p.add_argument("--hedef", default="veri3", help="çıktı klasörü (egitim/dil altında)")
    p.add_argument("--oteki-pay", type=float, default=OTEKI_PAY)
    p.add_argument("--eski", type=int, default=ESKI_ADET, help="eski iki görevden örnek sayısı")
    a = p.parse_args()
    rnd = random.Random(TOHUM)
    satirlar = [json.loads(s) for s in (DIL / "veri/egitim_ek.jsonl").read_text(encoding="utf-8").splitlines() if s.strip()]
    zayif = zayif_niyetler(a.sinav)
    cevap = [s for s in satirlar if s["gorev"] == "cevap"]
    eski = [s for s in satirlar if s["gorev"] != "cevap"]
    bilinen = {_niyet(s["kimlik"]) for s in cevap}
    if eksik := sorted(set(zayif) - bilinen):
        print("Uyarı: eğitim verisinde örneği olmayan zayıf türler:", ", ".join(eksik))

    secilen = [s for s in cevap if _niyet(s["kimlik"]) in zayif] * TEKRAR
    oteki = [s for s in cevap if _niyet(s["kimlik"]) not in zayif]
    secilen += rnd.sample(oteki, round(len(oteki) * a.oteki_pay))
    gorevler = collections.defaultdict(list)
    for s in eski:
        gorevler[s["gorev"]].append(s)
    for gorev, liste in sorted(gorevler.items()):  # eski görevler kendi oranlarıyla
        secilen += rnd.sample(liste, round(a.eski * len(liste) / len(eski)))
    rnd.shuffle(secilen)

    hedef = DIL / a.hedef
    hedef.mkdir(exist_ok=True)
    with (hedef / "egitim_ek.jsonl").open("w", encoding="utf-8") as f:
        for s in secilen:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    shutil.copyfile(DIL / "veri/dogrulama_ek.jsonl", hedef / "dogrulama_ek.jsonl")

    sayim = collections.Counter(s["gorev"] for s in secilen)
    print(f"Zayıf soru türü: {len(zayif)}")
    for n, neden in sorted(zayif.items()):
        print(f"  {n:16} {neden}")
    print(f"Örnek: {len(secilen)} (cevap {sayim['cevap']}, iş emri yazma {sayim['yaz']}, yönlendirme {sayim['yonlendir']})")
    print(f"Yazıldı: {hedef / 'egitim_ek.jsonl'}")


if __name__ == "__main__":
    main()
