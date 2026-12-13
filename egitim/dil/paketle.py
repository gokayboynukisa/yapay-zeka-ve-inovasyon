"""Windows dizüstü için eğitim paketi: yalnızca egitim/dil altında çalışan dosyalar, model ve gizli bilgi içermez.

    .venv/bin/python egitim/dil/paketle.py egitim_paketi.zip
    .venv/bin/python egitim/dil/paketle.py ek_egitim.zip --ek     ilk paketi kurmuş bilgisayara yalnızca ikinci eğitim (BASLAT2.ps1)
    .venv/bin/python egitim/dil/paketle.py qwen_ucuncu_egitim.zip --uc     ikinci eğitimi bitirmiş bilgisayara üçüncü eğitim (BASLAT3.ps1)
    .venv/bin/python egitim/dil/paketle.py qwen_dorduncu_egitim.zip --dort     üçüncü eğitimi bitirmiş bilgisayara dördüncü eğitim (BASLAT4.ps1)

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
EK_DOSYALAR = ["BASLAT2.ps1", "egit.py", "birlestir.py", "degerlendir.py", "SOZLESME.md", "kaliplar/*.py", "veri/egitim_ek.jsonl", "veri/dogrulama_ek.jsonl",
               "veri/test_cevap.jsonl", "veri/test_cevap_urun.jsonl"]
# Üçüncü paket ikinci eğitimi bitirmiş bilgisayara gider: yalnızca yeni ya da değişen dosyalar (veri3: odak_veri.py çıktısı).
UC_DOSYALAR = ["BASLAT3.ps1", "birlestir.py", "veri3/*.jsonl"]
DORT_DOSYALAR = ["BASLAT4.ps1", "veri4/*.jsonl"]  # birlestir.py --surum üçüncü paketle gitti
URUN = ["app/__init__.py", "app/contracts.py", "app/agent/__init__.py", "app/agent/sayilar.py", "app/agent/verifier.py", "app/agent/cumle_denetimi.py"]


def paketle(hedef: Path, ek: bool = False, uc: bool = False, dort: bool = False) -> list[str]:
    liste = DORT_DOSYALAR if dort else UC_DOSYALAR if uc else EK_DOSYALAR if ek else DOSYALAR
    icerik = {KOK + y.relative_to(DIL).as_posix(): y for d in liste for y in sorted(DIL.glob(d))}
    if not (uc or dort):  # üçüncü ve dördüncü pakette ürün dosyaları gitmez; ikinci paketle gelenler aynen kullanılır
        icerik |= {f"{KOK}urun/{u}": API / u for u in URUN}
    with zipfile.ZipFile(hedef, "w", zipfile.ZIP_DEFLATED) as z:
        for ad, yol in icerik.items():
            z.write(yol, ad)
    return list(icerik)


if __name__ == "__main__":
    yol = Path(sys.argv[1])
    adlar = paketle(yol, ek="--ek" in sys.argv[2:], uc="--uc" in sys.argv[2:], dort="--dort" in sys.argv[2:])
    print("\n".join(adlar))
    print(f"\n{yol}: {len(adlar)} dosya, {yol.stat().st_size / 1e6:.1f} MB, sha256 {hashlib.sha256(yol.read_bytes()).hexdigest()}")
