"""Windows dizüstü için eğitim paketi: yalnızca egitim/dil altında çalışan dosyalar, model ve gizli bilgi içermez.

    .venv/bin/python egitim/dil/paketle.py egitim_paketi.zip

degerlendir.py ürünün doğrulayıcısını kullanır. Paketle birlikte gitsin diye gereken dört dosya egitim/dil/urun/ altına
kopyalanır; depoda bu klasör yoktur, asılları api/app içindedir.
"""
from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

DIL = Path(__file__).resolve().parent
API = DIL.parents[1] / "api"
KOK = "sifir-kacak/egitim/dil/"
DOSYALAR = ["BASLAT.ps1", "WINDOWS_REHBERI.md", "README.md", "SOZLESME.md", "gereksinim_gpu.txt", "kurulum_windows.ps1", "indir.py", "egit.py",
            "birlestir.py", "degerlendir.py", "kor_degerlendirme.py", "kaliplar/*.py", "veri/*.jsonl", "sonuclar/*.json"]
URUN = ["app/__init__.py", "app/contracts.py", "app/agent/__init__.py", "app/agent/sayilar.py", "app/agent/verifier.py", "app/agent/cumle_denetimi.py"]


def paketle(hedef: Path) -> list[str]:
    icerik = {KOK + y.relative_to(DIL).as_posix(): y for d in DOSYALAR for y in sorted(DIL.glob(d))}
    icerik |= {f"{KOK}urun/{u}": API / u for u in URUN}
    with zipfile.ZipFile(hedef, "w", zipfile.ZIP_DEFLATED) as z:
        for ad, yol in icerik.items():
            z.write(yol, ad)
    return list(icerik)


if __name__ == "__main__":
    yol = Path(sys.argv[1])
    adlar = paketle(yol)
    print("\n".join(adlar))
    print(f"\n{yol}: {len(adlar)} dosya, {yol.stat().st_size / 1e6:.1f} MB, sha256 {hashlib.sha256(yol.read_bytes()).hexdigest()}")
