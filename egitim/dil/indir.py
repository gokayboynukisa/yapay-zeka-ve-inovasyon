"""Taban modeli ve llama.cpp araçlarını indirir, sha256 ile denetler.

    python indir.py                  hepsi (model 8,0 GB + araçlar yaklaşık 70 MB)
    python indir.py --denetle        indirmeden, diskteki modeli denetler (USB ile kopyalandıysa)
Bağlantı koparsa aynı komut kaldığı yerden sürer. Sonraki adımlar internet istemez.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import platform
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

for akis in (sys.stdout, sys.stderr):
    akis.reconfigure(encoding="utf-8", errors="replace")

KOK = Path(__file__).resolve().parent
TABAN = "Qwen/Qwen3-4B"
SURUM = "1cfa9a7208912126459214e8b04321603b3df60c"
AGIRLIK_SHA256 = {
    "model-00001-of-00003.safetensors": "328a91d3122359d5547f9d79521205bc0a46e1f79a792dfe650e99fc2d651223",
    "model-00002-of-00003.safetensors": "6cd087b316306a68c562436b5492edbcf6e16c6dba3a1308279caa5a58e21ca5",
    "model-00003-of-00003.safetensors": "e4bf436957184f4eeb86a80e9db394503f1f56446b2e6b7edeac5b81470f4ca1",
}

# llama.cpp v1.1.1 (derleme b12977). Dönüştürme betiği ile programlar aynı sürümden olmalı.
LLAMA = "https://github.com/ggml-org/llama.cpp"
LLAMA_KAYNAK = f"{LLAMA}/archive/1579b02545274244eb159d204218d8dfab37baf0.zip"
LLAMA_PROGRAM = {
    ("Windows", "AMD64"): ("llama-b12977-bin-win-vulkan-x64.zip", "7eb25d19b6279242eadcd6bca45a1ffb2660b7de7fe074014ae6e2dc739c511f"),
    ("Darwin", "arm64"): ("llama-b12977-bin-macos-arm64.tar.gz", "3eca6041c3a4e1a42c56136c34b88c55f5dc52028b8947f3e688548de1d7b1c9"),
    ("Linux", "x86_64"): ("llama-b12977-bin-ubuntu-x64.tar.gz", "59087e9af2e630a53bc41949c297b69a34d8c2b5aa6b60e1aa1fe11804d0a76b"),
}


def dur(mesaj: str) -> None:
    sys.exit(f"\nDURDU: {mesaj}\n")


def ozet(yol: Path) -> str:
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        while parca := f.read(8 << 20):
            h.update(parca)
    return h.hexdigest()


def klasor_ac(yol: Path) -> Path:
    yol.mkdir(parents=True, exist_ok=True)
    (yol / ".gitignore").write_text("*\n")
    return yol


def modeli_denetle(klasor: Path, beklenen: dict[str, str]) -> None:
    for ad, sha in beklenen.items():
        if not (klasor / ad).exists():
            dur(f"{klasor / ad} eksik. Komutu yeniden çalıştır.")
        print(f"  denetleniyor: {ad}", flush=True)
        if ozet(klasor / ad) != sha:
            (klasor / ad).unlink()
            dur(f"{ad} bozuk inmiş, silindi. Komutu yeniden çalıştır; yalnızca o dosya iner.")
    print(f"Model sağlam: {klasor}")


def modeli_indir(ad: str, yalniz_denetle: bool) -> None:
    klasor = klasor_ac(KOK / "model") / ad.split("/")[-1]
    beklenen = AGIRLIK_SHA256 if ad == TABAN else {}
    if not yalniz_denetle:
        from huggingface_hub import HfApi, snapshot_download
        from huggingface_hub.errors import GatedRepoError, HfHubHTTPError
        surum = SURUM if ad == TABAN else None
        try:
            bilgi = HfApi().model_info(ad, revision=surum, files_metadata=True)
            eksik = sum(d.size or 0 for d in bilgi.siblings if not (klasor / d.rfilename).exists()) / 1e9
            bos = shutil.disk_usage(KOK).free / 1e9
            if bos < eksik + 5:
                dur(f"Diskte {bos:.0f} GB boş yer var; model için {eksik + 5:.0f} GB gerekli.")
            beklenen = beklenen or {d.rfilename: d.lfs.sha256 for d in bilgi.siblings if d.lfs and d.rfilename.endswith(".safetensors")}
            print(f"{ad} indiriliyor, kalan yaklaşık {eksik:.1f} GB -> {klasor}", flush=True)
            for deneme in range(1, 6):
                try:
                    snapshot_download(ad, revision=bilgi.sha, local_dir=klasor, allow_patterns=["*.json", "*.txt", "*.jinja", "*.safetensors", "LICENSE*", "NOTICE*"])
                    break
                except (GatedRepoError, KeyboardInterrupt):
                    raise
                except Exception as e:  # ağ kopması: kaldığı yerden yeniden dener
                    if deneme == 5:
                        raise
                    print(f"Bağlantı koptu ({type(e).__name__}), 10 sn sonra {deneme + 1}. deneme.", flush=True)
                    time.sleep(10)
        except GatedRepoError:
            dur(f"{ad} kapılı. huggingface.co/{ad} sayfasında koşulları kendi hesabınla oku ve kabul et, sonra 'hf auth login' ile giriş yap.")
        except (HfHubHTTPError, OSError) as e:
            dur(f"İndirilemedi. İnternet bağlantısını denetleyip aynı komutu yeniden çalıştır.\nAyrıntı: {e}")
    elif not beklenen:
        dur("--denetle yalnızca varsayılan model için çalışır.")
    modeli_denetle(klasor, beklenen)


def getir(adres: str, sha: str | None = None) -> bytes:
    for deneme in range(1, 4):
        try:
            print(f"indiriliyor: {adres}", flush=True)
            with urllib.request.urlopen(adres, timeout=60) as y:
                veri = y.read()
            if sha and hashlib.sha256(veri).hexdigest() != sha:
                raise OSError("sha256 tutmuyor")
            return veri
        except (urllib.error.URLError, OSError) as e:
            print(f"  olmadı ({e})", flush=True)
            time.sleep(5)
    dur("llama.cpp indirilemedi. İnternet bağlantısını denetleyip aynı komutu yeniden çalıştır.")


def araclari_indir() -> None:
    hedef = klasor_ac(KOK / "araclar")
    if (hedef / "tamam.txt").exists():
        print(f"llama.cpp araçları zaten hazır: {hedef}")
        return
    anahtar = (platform.system(), platform.machine())
    if anahtar not in LLAMA_PROGRAM:
        dur(f"{anahtar} için hazır llama.cpp derlemesi tanımlı değil.")
    for ad in ("bin", "kaynak"):
        shutil.rmtree(hedef / ad, ignore_errors=True)
    ad, sha = LLAMA_PROGRAM[anahtar]
    paket = io.BytesIO(getir(f"{LLAMA}/releases/download/b12977/{ad}", sha))
    if ad.endswith(".zip"):
        zipfile.ZipFile(paket).extractall(hedef / "bin")
    else:
        tarfile.open(fileobj=paket).extractall(hedef / "bin", filter="data")
    # Kaynaktan yalnızca dönüştürme betiği alınır; tamamı Windows'ta uzun yol sınırına takılabilir.
    with zipfile.ZipFile(io.BytesIO(getir(LLAMA_KAYNAK))) as z:
        for uye in z.namelist():
            yol = uye.split("/", 1)[1]
            if not uye.endswith("/") and (yol == "convert_hf_to_gguf.py" or yol.startswith(("conversion/", "gguf-py/gguf/"))):
                (hedef / "kaynak" / yol).parent.mkdir(parents=True, exist_ok=True)
                (hedef / "kaynak" / yol).write_bytes(z.read(uye))
    if not (hedef / "kaynak" / "convert_hf_to_gguf.py").exists() or not list((hedef / "bin").rglob("llama-quantize*")):
        dur("llama.cpp paketinin içeriği beklenenden farklı.")
    (hedef / "tamam.txt").write_text(ad + "\n")
    print(f"llama.cpp araçları hazır: {hedef}")


def main() -> None:
    p = argparse.ArgumentParser(description="Taban modeli ve llama.cpp araçlarını indirir.")
    p.add_argument("--taban", default=TABAN, help="Hugging Face model adı")
    p.add_argument("--denetle", action="store_true", help="indirme, yalnızca diskteki modeli denetle")
    a = p.parse_args()
    if not a.denetle:
        araclari_indir()
    modeli_indir(a.taban, a.denetle)
    print("\nSıradaki komut: python egit.py --duman")


if __name__ == "__main__":
    main()
