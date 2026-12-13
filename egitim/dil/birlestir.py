"""LoRA adaptörünü taban modele işler, GGUF'a çevirir, küçültür ve llama.cpp ile dener.

    python birlestir.py                    ince ayarlı model -> teslim klasörü
    python birlestir.py --ek               Görev 3'ü de bilen ikinci sürüm -> teslim2 klasörü, SifirKacak-4B-v2
    python birlestir.py --ek --cikti cikti3 --surum 3     üçüncü sürüm (BASLAT3.ps1) -> cikti3/teslim3, SifirKacak-4B-v3
    python birlestir.py --yalniz-taban     ince ayarsız modelin GGUF'u (önce/sonra karşılaştırması için)
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from egit import GB, KOK, TABAN, belirtecleyici_yukle, bilgi, dur, istem_metni, taban_klasoru

AD = "SifirKacak-4B"
ARAC = KOK / "araclar"


def program(ad: str) -> Path:
    bulunan = [p for p in (ARAC / "bin").rglob(ad + (".exe" if sys.platform == "win32" else "")) if p.is_file()]
    if not bulunan:
        dur(f"{ad} bulunamadı. Önce: python indir.py")
    return bulunan[0]


def calistir(komut: list, aciklama: str, gunluk: Path) -> None:
    bilgi(aciklama)
    with open(gunluk, "a", encoding="utf-8") as f:
        if subprocess.run([str(k) for k in komut], stdout=f, stderr=subprocess.STDOUT).returncode:
            f.flush()
            son = gunluk.read_text(encoding="utf-8", errors="replace").splitlines()[-12:]
            dur(f"Bu adım başarısız: {aciklama}\n" + "\n".join(son) + f"\nTam günlük: {gunluk}")


def ozet(yol: Path) -> str:
    with open(yol, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


# ---------- 1. birleştirme ----------

def lora_oku(klasor: Path) -> tuple[dict, float]:
    from safetensors.torch import load_file
    if not (klasor / "adapter_model.safetensors").exists():
        dur(f"{klasor} içinde adaptör yok. Önce eğitimi bitir: python egit.py")
    ayar = json.loads((klasor / "adapter_config.json").read_text(encoding="utf-8"))
    if ayar.get("use_dora") or ayar.get("use_rslora") or ayar.get("modules_to_save"):
        dur("Adaptör ayarı beklenenden farklı (DoRA, rsLoRA ya da ek katman). Bu betik yalnızca düz LoRA birleştirir.")
    ciftler: dict[str, dict] = {}
    for ad, t in load_file(klasor / "adapter_model.safetensors").items():
        modul, tur = ad.removeprefix("base_model.model.").removesuffix(".weight").rsplit(".", 1)
        ciftler.setdefault(modul + ".weight", {})[tur] = t.float()
    if not any(c["lora_B"].any() for c in ciftler.values()):
        dur("Adaptör boş: eğitim hiçbir şey değiştirmemiş.")
    return ciftler, ayar["lora_alpha"] / ayar["r"]


def birlestir(taban: Path, adaptor: Path, hedef: Path) -> None:
    """Parça parça çalışır: bellekte aynı anda tek safetensors dosyası tutulur."""
    import torch
    from safetensors import safe_open
    from safetensors.torch import save_file
    ciftler, olcek = lora_oku(adaptor)
    cihaz = "cuda" if torch.cuda.is_available() else "cpu"
    shutil.rmtree(hedef, ignore_errors=True)
    hedef.mkdir(parents=True, exist_ok=True)
    kalan = set(ciftler)
    for parca in sorted(taban.glob("*.safetensors")):
        bilgi(f"Birleştiriliyor: {parca.name}")
        yeni = {}
        with safe_open(parca, "pt") as f:
            for ad in f.keys():
                w = f.get_tensor(ad)
                if ad in kalan:
                    c = ciftler[ad]
                    fark = olcek * (c["lora_B"].to(cihaz) @ c["lora_A"].to(cihaz))
                    w = (w.to(cihaz).float() + fark).to(w.dtype).cpu()
                    kalan.discard(ad)
                yeni[ad] = w.contiguous()
        save_file(yeni, hedef / parca.name, metadata={"format": "pt"})
    if kalan:
        dur(f"Adaptördeki {len(kalan)} katman taban modelde yok. Eğitimde kullanılan modelle aynı klasörü ver (--taban).")
    for dosya in taban.iterdir():  # ayar ve belirteçleyici dosyaları aynen kopyalanır
        if dosya.is_file() and dosya.suffix != ".safetensors" and not dosya.name.startswith("."):
            shutil.copy2(dosya, hedef / dosya.name)
    bilgi(f"{len(ciftler)} katman birleştirildi -> {hedef}")


# ---------- 2. GGUF ----------

def gguf_yap(kaynak: Path, ad: str, klasor: Path) -> dict[str, Path]:
    cevirici = ARAC / "kaynak" / "convert_hf_to_gguf.py"
    if not cevirici.exists():
        dur("llama.cpp dönüştürme betiği yok. Önce: python indir.py")
    gunluk, ham = klasor / "gguf.log", klasor / f"{ad}-BF16.gguf"
    gunluk.unlink(missing_ok=True)
    calistir([sys.executable, cevirici, kaynak, "--outfile", ham, "--outtype", "bf16", "--model-name", ad],
             "GGUF'a çevriliyor (birkaç dakika)", gunluk)
    ust_veriyi_denetle(ham, kaynak)
    cikti = {}
    for tur in ("Q8_0", "Q4_K_M"):
        cikti[tur] = klasor / f"{ad}-{tur}.gguf"
        calistir([program("llama-quantize"), ham, cikti[tur], tur], f"Küçültülüyor: {tur}", gunluk)
    gc.collect()  # Windows, okuyucu kapanmadan dosyayı sildirmez
    try:
        ham.unlink()
    except PermissionError:
        bilgi(f"Ara dosya silinemedi, elle silebilirsin: {ham}")
    return cikti


def ust_veriyi_denetle(yol: Path, kaynak: Path) -> None:
    """Sessizce bozulabilen alanları modelin kendi ayarıyla karşılaştırır."""
    sys.path.insert(0, str(ARAC / "kaynak" / "gguf-py"))
    from gguf import GGUFReader
    alan = GGUFReader(yol).fields
    ayar = json.loads((kaynak / "config.json").read_text(encoding="utf-8"))
    mimari = alan["general.architecture"].contents()
    rope = ayar.get("rope_theta") or (ayar.get("rope_parameters") or {}).get("rope_theta")
    beklenen = {f"{mimari}.rope.freq_base": rope, f"{mimari}.block_count": ayar["num_hidden_layers"],
                f"{mimari}.attention.head_count_kv": ayar["num_key_value_heads"]}
    for ad, deger in beklenen.items():
        if alan[ad].contents() != deger:
            dur(f"GGUF hatalı: {ad} = {alan[ad].contents()}, beklenen {deger}.")
    if "tokenizer.chat_template" not in alan:
        dur("GGUF içinde sohbet şablonu yok.")


# ---------- 3. deneme ----------

def istek(adres: str, govde: dict | None = None, sure: float = 300) -> dict:
    veri = None if govde is None else json.dumps(govde).encode()
    with urllib.request.urlopen(urllib.request.Request(adres, veri, {"Content-Type": "application/json"}), timeout=sure) as y:
        return json.load(y)


def dene(gguf: Path, belirtecleyici, ornekler: list[dict], gunluk: Path) -> None:
    """Sunucuyu bu bilgisayarda açar, istemin eğitimdekiyle aynı belirteçlere ayrıldığını ve modelin yanıt verdiğini gösterir."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        kapi = s.getsockname()[1]
    kok = f"http://127.0.0.1:{kapi}"
    bilgi(f"Deneniyor: {gguf.name}")
    with open(gunluk, "w", encoding="utf-8") as f:
        sunucu = subprocess.Popen([str(program("llama-server")), "-m", str(gguf), "--port", str(kapi), "-c", "4096", "-np", "1",
                                   "--reasoning", "off"], stdout=f, stderr=subprocess.STDOUT)
    try:
        for _ in range(180):
            if sunucu.poll() is not None:
                dur(f"llama-server açılmadı. Günlük: {gunluk}")
            try:
                istek(kok + "/health", sure=2)
                break
            except (urllib.error.URLError, OSError):
                time.sleep(1)
        else:
            dur(f"llama-server 3 dakikada hazır olmadı. Günlük: {gunluk}")
        for s in ornekler:
            istem, mesajlar = istem_metni(s["messages"][:-1], belirtecleyici), s["messages"][:-1]
            sunucu_istem = istek(kok + "/apply-template", {"messages": mesajlar})["prompt"]
            sunucu_no = istek(kok + "/tokenize", {"content": sunucu_istem, "add_special": True, "parse_special": True})["tokens"]
            if sunucu_no != belirtecleyici(istem, add_special_tokens=False)["input_ids"]:
                dur("Sunucunun istemi eğitimdekiyle aynı değil; model eğitildiği biçimi görmüyor.\n"
                    f"Eğitim : {istem[-120:]!r}\nSunucu : {sunucu_istem[-120:]!r}")
            t = time.perf_counter()
            y = istek(kok + "/v1/chat/completions", {"messages": mesajlar, "temperature": 0, "max_tokens": 420})
            hiz = y.get("timings", {}).get("predicted_per_second", 0)
            print(f"\n--- {mesajlar[1]['content'].splitlines()[0]} · {time.perf_counter() - t:.1f} sn, saniyede {hiz:.0f} belirteç ---"
                  f"\nBEKLENEN:\n{s['messages'][2]['content']}\nÜRETİLEN:\n{y['choices'][0]['message']['content']}", flush=True)
        print()
        bilgi("Sunucudaki istem, eğitimdeki istemle belirteç belirteç aynı.")
    finally:
        sunucu.terminate()
        sunucu.wait(20)


def main() -> None:
    p = argparse.ArgumentParser(description="Adaptörü birleştirir, GGUF üretir.")
    p.add_argument("--taban", default=TABAN, help="model klasörü ya da Hugging Face adı")
    p.add_argument("--adaptor", type=Path, help="varsayılan: cikti/egitim/adaptor")
    p.add_argument("--ek", action="store_true", help="cikti/egitim_ek adaptörü (ikinci sürüm)")
    p.add_argument("--surum", type=int, help="sürüm numarası; dosya adını ve teslim klasörünü belirler (3 -> SifirKacak-4B-v3, teslim3)")
    p.add_argument("--yalniz-taban", action="store_true", help="ince ayarsız modeli GGUF'a çevir")
    p.add_argument("--birlesik", type=Path, help="zaten birleştirilmiş model klasörü (mlx_lm.fuse çıktısı)")
    p.add_argument("--veri", type=Path, default=KOK / "veri")
    p.add_argument("--cikti", type=Path, default=KOK / "cikti")
    p.add_argument("--denemesiz", action="store_true", help="llama-server denemesini atla")
    a = p.parse_args()

    taban = taban_klasoru(a.taban)
    boyut = sum(f.stat().st_size for f in taban.glob("*.safetensors")) / GB
    gerekli, bos = boyut * (1.9 if a.yalniz_taban or a.birlesik else 2.9) + 2, shutil.disk_usage(KOK).free / GB
    if bos < gerekli:
        dur(f"Diskte {bos:.0f} GB boş yer var, {gerekli:.0f} GB gerekli.")
    a.cikti.mkdir(parents=True, exist_ok=True)
    (a.cikti / ".gitignore").write_text("*\n")
    ad = "Taban-" + taban.name if a.yalniz_taban else AD + (f"-v{a.surum}" if a.surum else "-v2" if a.ek else "")
    teslim = a.cikti / ("taban" if a.yalniz_taban else f"teslim{a.surum}" if a.surum else "teslim2" if a.ek else "teslim")
    teslim.mkdir(exist_ok=True)

    belirtecleyici = belirtecleyici_yukle(taban)
    kaynak = taban if a.yalniz_taban else a.birlesik or a.cikti / ad
    if not a.yalniz_taban and not a.birlesik:
        birlestir(taban, a.adaptor or a.cikti / ("egitim_ek" if a.ek else "egitim") / "adaptor", kaynak)
    if not a.yalniz_taban and not (kaynak / "chat_template.jinja").exists():
        (kaynak / "chat_template.jinja").write_text(belirtecleyici.chat_template, encoding="utf-8")
    dosyalar = gguf_yap(kaynak, ad, teslim)
    if not a.denemesiz:
        satirlar = [json.loads(s) for s in (a.veri / ("dogrulama_ek.jsonl" if a.ek else "dogrulama.jsonl")).read_text(encoding="utf-8").splitlines() if s.strip()]
        ilkler = {s["messages"][1]["content"].split("\n")[0]: s for s in reversed(satirlar)}
        dene(dosyalar["Q4_K_M"], belirtecleyici, list(ilkler.values()), teslim / "sunucu.log")

    ozetler = {f.name: ozet(f) for f in dosyalar.values()}
    (teslim / "SHA256.txt").write_text("".join(f"{h}  {n}\n" for n, h in ozetler.items()), encoding="utf-8")
    ana = dosyalar["Q4_K_M"]
    print(f"\n{'KARŞILAŞTIRMA' if a.yalniz_taban else 'TESLİM'} DOSYASI: {ana}\nBoyut : {ana.stat().st_size / 1e9:.2f} GB\nsha256: {ozetler[ana.name]}")
    print(f"Yedek (daha büyük, kaybı daha az): {dosyalar['Q8_0'].name}")


if __name__ == "__main__":
    main()
