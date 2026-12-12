"""Uçtan uca sınav: ekibin hazırladığı istekleri ürünün kendi araçları ve doğrulayıcısıyla çalıştırır.

    python egitim/dil/sinav.py                                                       kural planı, model gerekmez
    LLM_URL=http://127.0.0.1:8080/v1 python egitim/dil/sinav.py --motor kural yerel  ince ayarlı model, llama.cpp sunucusunda
    python egitim/dil/sinav.py --motor claude                                        ANTHROPIC_API_KEY gerekir, ücretlidir

Uygulamadaki yedek zinciri burada kapalıdır: başaramayan motorun yerine kural planı geçmez, her motor kendi sonucunu alır.
"İlk denemede geçen" oranının paydası konu içi isteklerin tamamıdır; iş emri hiç çıkmayan istek de geçememiş sayılır.
İstekleri Enes hazırladı: yaklaşık yarısını kendisi, yarısını bir yapay zekâ asistanı yazdı. Sınav verisidir,
eğitim verisine girmez (test_sinav.py bunu denetler).
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import os
import statistics
import sys
import time
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path

DIL = Path(__file__).resolve().parent
KOK = DIL.parents[1]
os.environ["YAZILMIS_METIN"] = "0"  # ölçülen, modelin canlı yazmasıdır; hazır metin kullanılmaz
sys.path[:0] = [str(KOK / "api"), str(DIL)]

from app.agent.canli import canli_kosu, istemci_olustur  # noqa: E402
from app.agent.kosu import KapsamDisi, Kosu, KosuHatasi  # noqa: E402
from app.agent.kural import kural_kosusu  # noqa: E402
from app.agent.yerel import yerel_kosu  # noqa: E402
from app.config import HAS_YEREL  # noqa: E402
from veri_uret import insan_oku  # noqa: E402

SAHA_ID = {"Seymen": "seymen", "Karabük": "karabuk"}
MOTORLAR = {"kural": kural_kosusu, "yerel": yerel_kosu, "claude": lambda kosu: canli_kosu(kosu, istemci_olustur())}


@dataclass
class Sonuc:
    motor: str
    no: int
    saha: str
    beklenen: str          # yakalama | olcum | kapsam_disi
    istek: str
    tip: str = ""          # yazılan iş emrinin tipi; boşsa iş emri yok
    ilk_denemede: bool = False
    ret: int = 0
    sure_s: float = 0.0
    hata: str = ""         # motor başaramadı; isteği geri çevirmesi hata değildir
    ozet: str = ""

    @property
    def dogru(self) -> bool:
        return not self.hata and not self.tip if self.beklenen == "kapsam_disi" else self.tip == self.beklenen


async def kos(motor: str, no: int, istek: dict, sure_siniri: float) -> Sonuc:
    s = Sonuc(motor, no, SAHA_ID[istek["saha"]], istek["is"], istek["istek"])
    kosu = Kosu(s.istek, s.saha, motor)
    basla = time.monotonic()
    try:
        await asyncio.wait_for(MOTORLAR[motor](kosu), sure_siniri)
    except asyncio.TimeoutError:
        s.hata = "süre sınırı"
    except KapsamDisi:
        pass
    except KosuHatasi as e:
        s.hata = str(e)
    except Exception as e:  # sınav sürer, hata rapora yazılır
        s.hata = f"{type(e).__name__}: {e}"[:200]
    s.sure_s = round(time.monotonic() - basla, 1)
    denetimler = [o.data["ok"] for o in kosu.olaylar if o.type == "validator"]
    s.ilk_denemede, s.ret = denetimler[:1] == [True], denetimler.count(False)
    if kosu.is_emri:
        s.tip, s.ozet = kosu.is_emri.tip, kosu.is_emri.ozet.text
    return s


def oran(pay: int, payda: int) -> str:
    return f"{pay}/{payda} (%{100 * pay / payda:.0f})" if payda else "-"


def ozetle(sonuclar: list[Sonuc]) -> str:
    satirlar = ["| Motor | Konu içi: ilk denemede geçen | Konu içi: doğru türde iş emri | Konu dışı: iş emri yazmayan | İş emri süresi, medyan / en uzun (sn) |",
                "|---|---|---|---|---|"]
    for motor in dict.fromkeys(s.motor for s in sonuclar):
        hepsi = [s for s in sonuclar if s.motor == motor]
        ici, disi = [s for s in hepsi if s.beklenen != "kapsam_disi"], [s for s in hepsi if s.beklenen == "kapsam_disi"]
        sure = [s.sure_s for s in hepsi if s.tip] or [0]
        satirlar.append(f"| {motor} | {oran(sum(s.ilk_denemede for s in ici), len(ici))} | {oran(sum(s.dogru for s in ici), len(ici))} | "
                        f"{oran(sum(s.dogru for s in disi), len(disi))} | {statistics.median(sure):.1f} / {max(sure):.1f} |")
    if sorunlu := [s for s in sonuclar if not s.dogru]:
        satirlar += ["", "| Motor | No | Beklenen | Çıkan | İstek | Neden |", "|---|---|---|---|---|---|"]
        satirlar += [f"| {s.motor} | {s.no} | {s.beklenen} | {s.tip or 'iş emri yok'} | {s.istek} | {s.hata or '-'} |" for s in sorunlu]
    return "\n".join(satirlar) + "\n"


async def ana(a: argparse.Namespace) -> None:
    if "yerel" in a.motor and not HAS_YEREL:
        sys.exit("LLM_URL tanımlı değil; önce model sunucusunu başlatın (deploy/llm/README.md).")
    istekler, sonuclar = insan_oku(a.istekler), []
    for motor in a.motor:
        for no, istek in enumerate(istekler, 1):
            s = await kos(motor, no, istek, a.sure_siniri)
            sonuclar.append(s)
            print(f"{'+' if s.dogru else '-'} {motor:6} {no:3} {s.sure_s:6.1f} sn  {s.tip or 'iş emri yok':12} {s.istek[:90]}", flush=True)
    rapor = f"{a.istekler.name}, {len(istekler)} istek, {datetime.now():%d.%m.%Y %H:%M}\n\n{ozetle(sonuclar)}"
    print("\n" + rapor)
    if a.cikti:
        with a.cikti.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, [x.name for x in fields(Sonuc)], delimiter=";")
            w.writeheader()
            w.writerows(asdict(s) for s in sonuclar)
        a.cikti.with_suffix(".md").write_text(rapor, encoding="utf-8")


def ayar_oku(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--motor", nargs="+", choices=list(MOTORLAR), default=["kural"])
    p.add_argument("--istekler", type=Path, default=DIL / "veri/sinav_istekleri.csv")
    p.add_argument("--sure-siniri", type=float, default=150, help="koşu başına saniye")
    p.add_argument("--cikti", type=Path, help="CSV sonuç dosyası; yanına aynı adla .md özeti yazılır")
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(ana(ayar_oku()))
