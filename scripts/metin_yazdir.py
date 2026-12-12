"""Kendi modelimize, olası bütçelerin ve günlerin iş emri metinlerini önceden yazdırır: data/yazilmis_metinler.json

    LLM_URL=http://127.0.0.1:8080/v1 python scripts/metin_yazdir.py

Her kanıt, ürünün gerçek araçlarıyla kurulur; metni model sıcaklık 0'da yazar ve dosyaya yalnızca doğrulayıcının kabul
ettiği metin girer. Var olan kayıtlar yeniden yazdırılmaz. Veri ya da hesap kodu değişirse betik yeniden
çalıştırılır; model değişirse eski metinler kendiliğinden atılır.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK / "api"))

from app.agent import araclar, onbellek  # noqa: E402
from app.agent.kosu import BosPlan, Kosu, KosuHatasi  # noqa: E402
from app.agent.yerel import istemci_olustur, yerel_kosu  # noqa: E402
from app.config import HAS_YEREL, LLM_MODEL  # noqa: E402


def butceler() -> list[float]:
    """Milyon TL. Önce en olası tutarlar; 21 milyonun altı hiçbir işe yetmez."""
    sik = [25, 30, 40, 50, 60, 100, 35, 45, 75, 80, 70, 90, 150, 200]
    tam = [*range(21, 201), *range(205, 505, 5), 750, 1000]
    return list(dict.fromkeys([*map(float, sik), *map(float, tam), *(x + 0.5 for x in range(21, 100))]))


def istemler() -> list[tuple[str, str]]:
    tutar = [(f"{b:g}".replace(".", ","), ek) for ek in ("", ", YEKDEM fiyatıyla") for b in butceler()]
    return [("seymen", f"Seymen için {b} milyon TL bütçeyle iş emri yaz{ek}") for b, ek in tutar]


def yaz(gguf_sha: str) -> None:
    metinler = sorted(set(onbellek.metinler.values()))
    sira = {m: i for i, m in enumerate(metinler)}
    gecici = onbellek.YOL.with_suffix(".tmp")  # yarım dosya hiçbir zaman okunmasın
    gecici.write_text(json.dumps({
        "model": LLM_MODEL, "gguf_sha256": gguf_sha, "uretildi": date.today().isoformat(),
        "metinler": metinler, "kanitlar": {a: sira[m] for a, m in sorted(onbellek.metinler.items())},
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    gecici.replace(onbellek.YOL)


async def kos(saha: str, istem: str, istemci) -> str:
    kosu = Kosu(istem, saha, "yerel")
    kosu.once_hazir = True
    try:
        await yerel_kosu(kosu, istemci)
        return "yazıldı"
    except BosPlan:
        return "bütçe yetmiyor"
    except KosuHatasi as e:
        return f"olmadı: {e}"


async def ana(a: argparse.Namespace) -> None:
    gguf_sha = hashlib.file_digest(a.gguf.open("rb"), "sha256").hexdigest()
    if onbellek.metinler and json.loads(onbellek.YOL.read_text(encoding="utf-8"))["gguf_sha256"] != gguf_sha:
        onbellek.metinler.clear()  # başka bir modelin yazdığı metinler
    sayac, basla = {}, time.monotonic()
    async with istemci_olustur() as istemci:
        # Ölçüm iş emrinde kurula kalan gün her gün değişir; günler sırayla işlenir, çünkü tarih bütün koşuya ortaktır.
        for gun in range(a.gun):
            bugun = date.today() + timedelta(days=gun)
            araclar.date = type("Gun", (date,), {"today": classmethod(lambda _, b=bugun: b)})
            sonuc = await kos("karabuk", "Karabük için iş emri yaz", istemci)
            sayac[sonuc] = sayac.get(sonuc, 0) + 1
        araclar.date = date
        yaz(gguf_sha)
        kuyruk = asyncio.Queue()
        for i in istemler():
            kuyruk.put_nowait(i)

        async def isci() -> None:
            while not kuyruk.empty():
                saha, istem = kuyruk.get_nowait()
                sonuc = await kos(saha, istem, istemci)
                sayac[sonuc] = sayac.get(sonuc, 0) + 1
                if sum(sayac.values()) % 20 == 0:
                    yaz(gguf_sha)
                    print(f"{time.monotonic() - basla:5.0f} sn  {len(onbellek.metinler)} kanıt, {len(set(onbellek.metinler.values()))} farklı metin  {sayac}", flush=True)
        await asyncio.gather(*(isci() for _ in range(a.es_zamanli)))
    yaz(gguf_sha)
    print(f"Bitti: {len(onbellek.metinler)} kanıt, {sayac}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--gguf", type=Path, required=True, help="Çalışan model dosyası; özeti kayda yazılır")
    p.add_argument("--gun", type=int, default=20, help="Ölçüm iş emri için bugünden başlayarak kaç gün")
    p.add_argument("--es-zamanli", type=int, default=4)
    if not HAS_YEREL:
        sys.exit("LLM_URL tanımlı değil.")
    asyncio.run(ana(p.parse_args()))
