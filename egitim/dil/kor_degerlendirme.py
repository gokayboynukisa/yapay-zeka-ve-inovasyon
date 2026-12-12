"""İş emri metinlerini insanlar, hangi modelin yazdığını bilmeden puanlar.

    python kor_degerlendirme.py --form cikti/yonergeli.json cikti/sonra.json       # kor_form.csv ve kor_anahtar.json yazar
    python kor_degerlendirme.py --topla ayse.csv mehmet.csv                        # doldurulan formları birleştirir

Formdaki üç sütun 1 (kötü) ile 5 (iyi) arasında doldurulur: dogru (kanıtla çelişmiyor), yararli, akici. Anahtar dosyası
puanlama bitene kadar açılmaz.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from random import Random

import degerlendir as d

PUANLAR = ("dogru", "yararli", "akici")


def oku(yol: Path) -> list[dict]:
    with yol.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def csv_yaz(yol: Path, satirlar: list[dict]) -> None:
    with yol.open("w", encoding="utf-8-sig", newline="") as f:  # Excel Türkçe karakterleri BOM ile tanır
        yaz = csv.DictWriter(f, ["kod", "istem", "metin", *PUANLAR], delimiter=";")
        yaz.writeheader()
        yaz.writerows(satirlar)


def form_yaz(raporlar: list[Path], klasor: Path, adet: int) -> int:
    """Aynı istemlere verilen yanıtlar karışık sırayla ve kodla yazılır."""
    rng, yuklenen = Random(2053), [json.loads(y.read_text(encoding="utf-8")) for y in raporlar]
    istemler = {o["kimlik"]: o["messages"][1]["content"] for o in d.oku(d.DIL / "veri" / yuklenen[0]["veri"]) if o["gorev"] == "yaz"}
    yanitlar = {r["ad"]: {s["kimlik"]: s["yanit"] for s in r["sonuclar"]} for r in yuklenen}
    ortak = sorted(k for k in istemler if all(k in y for y in yanitlar.values()))
    ciftler = [(ad, k) for k in rng.sample(ortak, min(adet, len(ortak))) for ad in yanitlar]
    rng.shuffle(ciftler)
    anahtar, satirlar = {}, []
    for i, (ad, kimlik) in enumerate(ciftler, 1):
        kod = f"M{i:02d}"
        anahtar[kod] = ad
        satirlar.append({"kod": kod, "istem": istemler[kimlik], "metin": d.doldur(yanitlar[ad][kimlik], d.istem_coz(istemler[kimlik])["kanit"]),
                         **dict.fromkeys(PUANLAR, "")})
    csv_yaz(klasor / "kor_form.csv", satirlar)
    (klasor / "kor_anahtar.json").write_text(json.dumps(anahtar, ensure_ascii=False, indent=1), encoding="utf-8")
    return len(satirlar)


def topla(formlar: list[Path], anahtar_yolu: Path) -> dict:
    """Model başına ortalama puanlar ve iki değerlendiricinin bir puan içinde anlaştığı oran."""
    anahtar = json.loads(anahtar_yolu.read_text(encoding="utf-8"))
    puan: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    kisiler = [{(s["kod"], p): int(s[p]) for s in oku(f) for p in PUANLAR if s[p].strip()} for f in formlar]
    for kisi in kisiler:
        for (kod, p), deger in kisi.items():
            puan[anahtar[kod]][p].append(deger)
    ozet = {ad: {p: round(sum(x) / len(x), 2) for p, x in v.items()} for ad, v in puan.items()}
    if len(kisiler) == 2 and (ortak := kisiler[0].keys() & kisiler[1].keys()):
        ozet["bir_puan_icinde_uyum"] = round(sum(abs(kisiler[0][k] - kisiler[1][k]) <= 1 for k in ortak) / len(ortak), 2)
    return ozet


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Kör insan değerlendirmesi.")
    p.add_argument("--form", nargs="+", type=Path, metavar="SONUC", help="degerlendir.py sonuç dosyaları")
    p.add_argument("--topla", nargs="+", type=Path, metavar="CSV", help="Doldurulmuş formlar")
    p.add_argument("--adet", type=int, default=10, help="Her modelden kaç metin")
    p.add_argument("--klasor", type=Path, default=Path("cikti"))
    a = p.parse_args()
    if a.form:
        a.klasor.mkdir(parents=True, exist_ok=True)
        print(f"{form_yaz(a.form, a.klasor, a.adet)} metin: {a.klasor / 'kor_form.csv'}. Her değerlendirici kendi kopyasını doldurur.")
    elif a.topla:
        for ad, v in topla(a.topla, a.klasor / "kor_anahtar.json").items():
            print(f"{ad}: {v}")
    else:
        p.error("--form ya da --topla gerekir")


if __name__ == "__main__":
    main()
