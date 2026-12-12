"""Qwen3-4B için QLoRA ince ayarı (SifirKacak-4B).

    python egit.py --kontrol    yalnızca ortamı denetler
    python egit.py --duman      3 dakikadan kısa deneme
    python egit.py              asıl eğitim; yarıda kalırsa aynı komut kaldığı yerden sürdürür
    python egit.py --saat 4     en çok 4 saatte bitecek kadar adım
    python egit.py --ek         Görev 3 (soruyu cevapla): bitmiş adaptörden sürdürür, çıktı cikti/egitim_ek
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import random
import re
import shutil
import sys
import time
import warnings
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
# NVIDIA kartta transformers isteğe bağlı bir hızlandırıcıyı Hub'dan yüklemeye çalışır; çevrimdışı çalıştığımız için kapalı.
os.environ.setdefault("USE_HUB_KERNELS", "NO")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
warnings.filterwarnings("ignore", category=FutureWarning)
for akis in (sys.stdout, sys.stderr):
    akis.reconfigure(encoding="utf-8", errors="replace")

KOK = Path(__file__).resolve().parent
GB = 1024**3
TABAN = "Qwen/Qwen3-4B"
# Yalnızca kendi şablonu olmayan temel modeller için; degerlendir.py ile aynı metin.
CHATML = ("{% for m in messages %}<|im_start|>{{ m['role'] }}\n{{ m['content'] }}<|im_end|>\n{% endfor %}"
          "{% if add_generation_prompt %}<|im_start|>assistant\n{% endif %}")
MASKE = -100
EN_UZUN = 1024
EN_AZ_VRAM_GB, EN_AZ_DISK_GB = 5.5, 5
AYAR = {
    "lora_r": 16, "lora_alpha": 32, "lora_dropout": 0.05,
    "ogrenme_hizi": 2e-4, "isinma_orani": 0.05, "agirlik_sonumu": 0.01,
    "etkin_yigin": 16, "en_cok_tur": 3, "turda_olcum": 4, "sabir": 3, "tohum": 2053,
}
EK_AYAR = {"ogrenme_hizi": 1e-4, "en_cok_tur": 2}  # var olan adaptörden sürerken eski görevler unutulmasın diye daha küçük adım
HEDEF_KATMANLAR = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def dur(mesaj: str) -> None:
    print(f"\nDURDU: {mesaj}\n", flush=True)
    sys.exit(1)


def bilgi(mesaj: str) -> None:
    print(f"[{time.strftime('%H:%M')}] {mesaj}", flush=True)


def taban_klasoru(ad: str) -> Path:
    """'Qwen/Qwen3-4B' ya da bir klasör yolu -> diskteki klasör."""
    klasor = Path(ad) if Path(ad).is_dir() else KOK / "model" / ad.rstrip("/").split("/")[-1]
    if not list(klasor.glob("*.safetensors")):
        dur(f"{klasor} klasöründe model yok. Önce: python indir.py --taban {ad}")
    return klasor


def belirtecleyici_yukle(klasor: Path):
    from transformers import AutoTokenizer
    b = AutoTokenizer.from_pretrained(klasor)
    b.chat_template = b.chat_template or CHATML
    b.pad_token = b.pad_token or b.eos_token
    return b


# ---------- ortam ----------

def ortami_denetle(zorla: bool) -> None:
    """Eğitimi yarıda bırakacak sorunları baştan bulur. zorla=True yalnızca pil ve VRAM uyarılarını geçer."""
    try:
        import bitsandbytes  # noqa: F401
        import peft  # noqa: F401
        import psutil
        import torch
        import transformers  # noqa: F401
    except ImportError as e:
        dur(f"'{e.name}' paketi eksik. kurulum_windows.ps1 betiğini yeniden çalıştır.")

    def uyar(mesaj: str) -> None:
        if not zorla:
            dur(mesaj + "\nYine de sürdürmek istersen komutun sonuna --zorla ekle.")
        bilgi("UYARI: " + mesaj)

    if not torch.cuda.is_available():
        if torch.version.cuda is None:
            dur("torch'un ekran kartı desteği olmayan sürümü kurulu. egitim\\dil\\.venv klasörünü silip "
                "kurulum_windows.ps1 betiğini yeniden çalıştır.")
        if shutil.which("nvidia-smi") is None:
            dur("NVIDIA sürücüsü bulunamadı. nvidia.com/drivers adresinden RTX 5060 Laptop sürücüsünü kur, bilgisayarı yeniden başlat.")
        dur("NVIDIA sürücüsü eski ya da ekran kartı kapalı. Sürücü 572.61 veya daha yeni olmalı; "
            "güncelledikten sonra bilgisayarı yeniden başlat.")
    ad = torch.cuda.get_device_name(0)
    try:
        x = torch.ones(256, 256, device="cuda", dtype=torch.bfloat16)
        assert (x @ x).sum().item() > 0
    except (RuntimeError, AssertionError) as e:
        dur(f"{ad} üzerinde basit bir hesap bile çalışmadı. torch bu kartı desteklemiyor olabilir "
            f"(desteklenenler: {' '.join(torch.cuda.get_arch_list())}).\nAyrıntı: {e}")
    bos, toplam = (b / GB for b in torch.cuda.mem_get_info())
    bilgi(f"Ekran kartı: {ad} · boş VRAM {bos:.1f} / {toplam:.1f} GB · torch {torch.__version__}")
    if bos < EN_AZ_VRAM_GB:
        uyar(f"Boş VRAM {bos:.1f} GB, en az {EN_AZ_VRAM_GB} GB gerekli. Oyun, Chrome, Discord, OBS gibi uygulamaları kapat. "
             "Görev Yöneticisi > Ayrıntılar'da 'Ayrılmış GPU belleği' sütunu kimin kullandığını gösterir.")
    disk = shutil.disk_usage(KOK).free / GB
    if disk < EN_AZ_DISK_GB:
        dur(f"Diskte {disk:.1f} GB boş yer var, en az {EN_AZ_DISK_GB} GB gerekli.")
    ram = psutil.virtual_memory().available / GB
    if ram < 6:
        uyar(f"Boş RAM {ram:.1f} GB. En az 6 GB olması için açık uygulamaları kapat.")
    pil = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    if pil is not None and not pil.power_plugged:
        uyar("Bilgisayar pilden çalışıyor; ekran kartı yavaşlar ve eğitim yarıda kalabilir. Şarj adaptörünü tak.")
    bilgi(f"Boş disk {disk:.0f} GB · boş RAM {ram:.0f} GB · güç: {'prizde' if pil is None or pil.power_plugged else 'pilde'}")


def uykuyu_engelle() -> None:
    """Betik çalıştığı sürece Windows'un kendiliğinden uyumasını önler; ayar kalıcı değildir."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
        bilgi("Otomatik uyku eğitim boyunca kapalı. Yine de kapağı kapatma: kapak kapanınca bilgisayar uyur.")


# ---------- veri ----------

def istem_metni(mesajlar: list[dict], belirtecleyici) -> str:
    """Modele verilen istem. Düşünme kapalıdır; sunucu da aynı şablonu kullanmalıdır."""
    return belirtecleyici.apply_chat_template(mesajlar, tokenize=False, add_generation_prompt=True, enable_thinking=False)


def belirtecle(mesajlar: list[dict], belirtecleyici) -> dict:
    """İstem maskelenir; yalnızca asistan yanıtı ve sonundaki tur sonu belirteci öğretilir."""
    tam = belirtecleyici.apply_chat_template(mesajlar, tokenize=False, enable_thinking=False)
    istem = istem_metni(mesajlar[:-1], belirtecleyici)
    if not tam.startswith(istem):
        dur("Sohbet şablonu beklenen biçimde değil: istem, tam metnin başlangıcı olmuyor.")
    # Üretimde model istemden sonrasını yazar; iki bölüm bu yüzden ayrı belirteçlenir.
    istem_no = belirtecleyici(istem, add_special_tokens=False)["input_ids"]
    yanit_no = belirtecleyici(tam[len(istem):].rstrip("\n"), add_special_tokens=False)["input_ids"]
    return {"input_ids": istem_no + yanit_no, "labels": [MASKE] * len(istem_no) + yanit_no}


def veri_oku(yol: Path, belirtecleyici, sinir: int | None = None) -> tuple[list[dict], list[dict]]:
    if not yol.exists():
        dur(f"{yol} yok. Veri dosyaları egitim/dil/veri klasöründe durmalı.")
    satirlar = [json.loads(s) for s in yol.read_text(encoding="utf-8").splitlines() if s.strip()]
    if sinir:
        satirlar = random.Random(AYAR["tohum"]).sample(satirlar, min(sinir, len(satirlar)))
    ham, ornekler = [], []
    for n, s in enumerate(satirlar, 1):
        kimlik, m = s.get("kimlik", f"satır {n}"), s["messages"]
        if [x["role"] for x in m] != ["system", "user", "assistant"]:
            dur(f"{yol.name} / {kimlik}: mesaj sırası system, user, assistant olmalı.")
        if m[1]["content"].startswith(("GÖREV: iş emri yaz", "GÖREV: soruyu cevapla")) and re.search(r"\d", re.sub(r"\{K\d+\}", "", m[2]["content"])):
            dur(f"{yol.name} / {kimlik}: yanıtta rakam var. Sözleşmeye göre model yalnızca {{K1}} gibi yer tutucu yazar.")
        ornek = belirtecle(m, belirtecleyici)
        if len(ornek["input_ids"]) <= EN_UZUN:
            ham.append(s)
            ornekler.append(ornek)
    atilan = len(satirlar) - len(ornekler)
    if atilan > 0.02 * len(satirlar):
        dur(f"{yol.name}: {atilan} örnek {EN_UZUN} belirteci aşıyor. Veriyi kısalt.")
    uzunluk = sorted(len(o["input_ids"]) for o in ornekler)
    bilgi(f"{yol.name}: {len(ornekler)} örnek · ortanca {uzunluk[len(uzunluk) // 2]}, en uzun {uzunluk[-1]} belirteç"
          + (f" · {atilan} uzun örnek atıldı" if atilan else ""))
    return ham, ornekler


def maskeyi_goster(ornek: dict, belirtecleyici) -> None:
    ogretilen = [n for n, e in zip(ornek["input_ids"], ornek["labels"]) if e != MASKE]
    gizli = [n for n, e in zip(ornek["input_ids"], ornek["labels"]) if e == MASKE]
    metin = belirtecleyici.decode(ogretilen)
    son = belirtecleyici.eos_token_id
    if ogretilen[-1:] != [son] or son in ogretilen[:-1] or "<think>" in metin or "assistant" in metin:
        dur("Maske denetimi başarısız: öğretilen bölüm yalnızca asistan yanıtı ve tek bir tur sonu belirteci olmalı.")
    print("\n--- MASKE DENETİMİ (bir örnek) ---")
    print("Maskelenen, öğretilmeyen bölüm:\n" + belirtecleyici.decode(gizli))
    print("\nÖğretilen bölüm:\n" + metin)
    print(f"--- {len(gizli)} belirteç maskeli, {len(ogretilen)} belirteç öğretiliyor ---\n", flush=True)


def yigin_yap(ornekler: list[dict]) -> dict:
    import torch
    boy = max(len(o["input_ids"]) for o in ornekler)
    def doldur(anahtar, deger):
        return torch.tensor([o[anahtar] + [deger] * (boy - len(o[anahtar])) for o in ornekler])
    return {"input_ids": doldur("input_ids", 0), "labels": doldur("labels", MASKE),
            "attention_mask": torch.tensor([[1] * len(o["input_ids"]) + [0] * (boy - len(o["input_ids"])) for o in ornekler])}


# ---------- model ----------

def modeli_yukle(yol: Path, cihaz: str, adaptor: Path | None = None):
    """adaptor verilirse yeni LoRA kurulmaz, daha önce eğitilmiş olan sürdürülür."""
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import AutoModelForCausalLM, BitsAndBytesConfig

    tip = torch.bfloat16 if cihaz == "cuda" else torch.float32
    model = AutoModelForCausalLM.from_pretrained(
        yol, dtype=tip, device_map={"": cihaz}, attn_implementation="sdpa",
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=tip))
    model.config.use_cache = False
    # peft'in hazırlık işlevi gömme katmanını 32 bite çıkarıp yaklaşık 0,8 GB VRAM harcar; burada bf16 kalır.
    model.requires_grad_(False)
    model.activation_checkpointing_enable({"use_reentrant": False})
    if adaptor:
        model = PeftModel.from_pretrained(model, str(adaptor), is_trainable=True)
        bilgi(f"Önceki adaptörden sürüyor: {adaptor}")
    else:
        model = get_peft_model(model, LoraConfig(
            task_type="CAUSAL_LM", r=AYAR["lora_r"], lora_alpha=AYAR["lora_alpha"],
            lora_dropout=AYAR["lora_dropout"], target_modules=HEDEF_KATMANLAR))
    egitilen = sum(p.numel() for p in model.parameters() if p.requires_grad)
    bilgi(f"Model yüklendi (4 bit). Eğitilen LoRA parametresi: {egitilen / 1e6:.1f} milyon")
    return model


def karma_duyarlik(cihaz: str):
    import torch
    return torch.autocast(cihaz, dtype=torch.bfloat16, enabled=cihaz == "cuda")


def kayip_hesapla(model, yigin: dict, payda=None):
    """Kayıp yalnızca yanıt belirteçlerinde. 151.936 sözcüklük olasılık tablosu istem için hiç üretilmez; asıl VRAM kazancı budur."""
    import torch.nn.functional as F
    govde = model.get_base_model()
    with karma_duyarlik(yigin["input_ids"].device.type):
        gizli = govde.model(input_ids=yigin["input_ids"], attention_mask=yigin["attention_mask"]).last_hidden_state
        hedef = yigin["labels"][:, 1:]
        secili = hedef != MASKE
        tahmin = govde.lm_head(gizli[:, :-1][secili]).float()
    return F.cross_entropy(tahmin, hedef[secili], reduction="sum") / (secili.sum() if payda is None else payda)


def yigin_boyunu_sec(model, ornekler: list[dict], cihaz: str) -> tuple[int, float]:
    """En uzun örneklerle gerçek ileri-geri adım dener; sığan en büyük yığını ve örnek başına süreyi döndürür."""
    import torch
    en_uzun = sorted(ornekler, key=lambda o: -len(o["input_ids"]))
    en_cok_yanit = sorted(ornekler, key=lambda o: -sum(e != MASKE for e in o["labels"]))
    tipik = random.Random(AYAR["tohum"]).sample(ornekler, min(24, len(ornekler)))
    cuda = cihaz == "cuda"
    if cuda:
        # Windows VRAM dolunca hata vermek yerine RAM'e taşar ve eğitim çok yavaşlar; sınır koyup hatayı erken alıyoruz.
        bos, toplam = torch.cuda.mem_get_info()
        torch.cuda.set_per_process_memory_fraction(min(0.97, (bos + torch.cuda.memory_reserved() - 0.3 * GB) / toplam))

    def adim(yigin):
        kayip_hesapla(model, {k: v.to(cihaz) for k, v in yigin.items()}).backward()

    model.train()
    for mikro in (8, 4, 2, 1):
        sigdi = True
        try:
            if cuda:
                torch.cuda.reset_peak_memory_stats()
            adim(yigin_yap(en_uzun[:mikro]))
            adim(yigin_yap(en_cok_yanit[:mikro]))
            sureler = []
            for i in range(0, len(tipik), mikro):
                t = time.perf_counter()
                adim(yigin_yap(tipik[i:i + mikro]))
                sureler.append((time.perf_counter() - t) / len(tipik[i:i + mikro]))
        except torch.OutOfMemoryError:
            sigdi = False
        model.zero_grad(set_to_none=True)
        if cuda:
            tepe = torch.cuda.max_memory_allocated() / GB
            torch.cuda.empty_cache()
        if sigdi:
            if cuda:
                bilgi(f"VRAM denemesi: en uzun {mikro} örnekle tepe kullanım {tepe:.1f} GB, sığıyor.")
            return mikro, sorted(sureler)[len(sureler) // 2]
        bilgi(f"{mikro} örneklik yığın VRAM'e sığmadı, yarısı deneniyor.")
    dur("Tek örnek bile VRAM'e sığmadı. Ekran kartını kullanan bütün uygulamaları kapatıp yeniden dene.")


def uretici(model, belirtecleyici, cihaz: str):
    """Mesaj grubu -> yanıtlar (sıcaklık 0). degerlendir.py'nin beklediği imza."""
    import torch
    model.eval()
    model.base_model.model.activation_checkpointing_disable()

    def uret(grup: list[list[dict]]) -> list[str]:
        belirtecleyici.padding_side = "left"
        g = belirtecleyici([istem_metni(m, belirtecleyici) for m in grup], add_special_tokens=False, padding=True, return_tensors="pt").to(cihaz)
        with torch.no_grad(), karma_duyarlik(cihaz):
            cikti = model.generate(input_ids=g["input_ids"], attention_mask=g["attention_mask"], max_new_tokens=350, do_sample=False,
                                   use_cache=True, pad_token_id=belirtecleyici.pad_token_id, eos_token_id=belirtecleyici.eos_token_id)
        return belirtecleyici.batch_decode(cikti[:, g["input_ids"].shape[1]:], skip_special_tokens=True)
    return uret


def ornek_uret(uret, ham: list[dict]) -> None:
    """Her görevden bir doğrulama örneğinde beklenen ve üretilen yanıtı yan yana basar."""
    ilkler = {s["gorev"]: s for s in reversed(ham)}
    for gorev, s in ilkler.items():
        print(f"\n--- {gorev} ---\nBEKLENEN:\n{s['messages'][2]['content']}\nÜRETİLEN:\n{uret([s['messages'][:2]])[0]}", flush=True)


GOREV_ADI = {"yonlendir": "yönlendirme", "yaz": "iş emri", "cevap": "soru cevabı"}


def nokta_sec(model, klasor: Path, kayiplar: dict[int, float], ham: list[dict], egitim: list[dict], uret, adet: int) -> list[dict]:
    """Doğrulama kaybı ezberleyen modelde de düşebilir. Kalan kontrol noktaları bu yüzden metin ürettirilerek, degerlendir.py'nin
    ana ölçütleriyle karşılaştırılır; en iyisinin ağırlıkları modele yüklenir. Eşitlikte kaybı düşük olan seçilir."""
    from peft import load_peft_weights, set_peft_model_state_dict

    import degerlendir
    ornekler = [s for g in degerlendir.ANA for s in [x for x in ham if x["gorev"] == g][:adet]]
    sonuclar = []
    for nokta in sorted(klasor.glob("checkpoint-*"), key=lambda p: int(p.name.split("-")[1])):
        adim = int(nokta.name.split("-")[1])
        if not (nokta / "adapter_model.safetensors").exists() or adim not in kayiplar:
            continue
        set_peft_model_state_dict(model, load_peft_weights(str(nokta)))
        r = degerlendir.degerlendir(ornekler, uret, 8, egitim=egitim)
        oran = {g: r["olcutler"][g][degerlendir.ANA[g]]["oran"] for g in r["olcutler"]}
        sonuclar.append({"nokta": nokta.name, **oran, "dogrulama_kaybi": round(kayiplar[adim], 4), "ezber": r["ezber"]["oran"]})
        bilgi(f"{nokta.name}: " + " · ".join(f"{GOREV_ADI[g]} %{100 * o:.0f}" for g, o in oran.items()) + f" · kayıp {kayiplar[adim]:.4f} "
              f"· eğitimdekiyle aynı cümle %{100 * (r['ezber']['oran'] or 0):.0f}")
    if sonuclar:
        en_iyi = max(sonuclar, key=lambda s: (round(sum(s.get(g, 0) for g in GOREV_ADI), 4), -s["dogrulama_kaybi"]))  # bütün görevlerin toplamı
        en_iyi["secildi"] = True
        set_peft_model_state_dict(model, load_peft_weights(str(klasor / en_iyi["nokta"])))
        bilgi(f"Seçilen: {en_iyi['nokta']} ({len(ornekler)} doğrulama örneği)")
    return sonuclar


# ---------- günlük ----------

def egriyi_yaz(gecmis: list[dict], klasor: Path) -> None:
    satir = {}
    for k in gecmis:
        s = satir.setdefault(k["step"], {"adim": k["step"], "tur": round(k.get("epoch", 0), 3)})
        for kaynak, hedef in (("loss", "egitim_kaybi"), ("eval_loss", "dogrulama_kaybi"), ("learning_rate", "ogrenme_hizi")):
            if kaynak in k:
                s[hedef] = k[kaynak]
    alanlar = ["adim", "tur", "egitim_kaybi", "dogrulama_kaybi", "ogrenme_hizi"]
    with open(klasor / "kayip.csv", "w", newline="", encoding="utf-8-sig") as f:
        yaz = csv.DictWriter(f, alanlar)
        yaz.writeheader()
        yaz.writerows(satir[a] for a in sorted(satir))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter
    fig, eksen = plt.subplots(figsize=(8, 4.5), dpi=150)
    for alan, ad, renk, isaret in (("egitim_kaybi", "Eğitim", "#8a94a6", None), ("dogrulama_kaybi", "Doğrulama", "#0b7a75", "o")):
        nokta = [(a, satir[a][alan]) for a in sorted(satir) if alan in satir[a]]
        if nokta:
            eksen.plot(*zip(*nokta), label=ad, color=renk, marker=isaret, linewidth=2 if isaret else 1.2, markersize=4)
    eksen.set(title="SifirKacak-4B ince ayarı: kayıp eğrisi", xlabel="Güncelleme adımı", ylabel="Kayıp (belirteç başına)")
    eksen.set_yscale("log")
    eksen.yaxis.set_major_locator(LogLocator(subs=(1, 2, 5)))
    eksen.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}".replace(".", ",")))
    eksen.yaxis.set_minor_formatter(NullFormatter())
    eksen.grid(alpha=0.25)
    eksen.spines[["top", "right"]].set_visible(False)
    eksen.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(klasor / "kayip.png")
    plt.close(fig)


def gunluk_yap(klasor: Path):
    from transformers import TrainerCallback

    class Gunluk(TrainerCallback):
        def on_log(self, args, state, control, logs=None, **_):
            if "loss" in (logs or {}) and not math.isfinite(logs["loss"]):
                dur("Kayıp sayı olmaktan çıktı (NaN). Öğrenme hızını yarıya indir: python egit.py --sifirdan --ogrenme-hizi 1e-4")

        def on_evaluate(self, args, state, control, metrics=None, **_):
            egriyi_yaz(state.log_history, klasor)
            bilgi(f"adım {state.global_step}/{state.max_steps} · doğrulama kaybı {metrics['eval_loss']:.4f} · eğri güncellendi")

    return Gunluk()


def egitici_sinifi():
    from transformers import Trainer

    class Egitici(Trainer):
        def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None):
            kayip = kayip_hesapla(model, inputs, num_items_in_batch)
            return (kayip, ()) if return_outputs else kayip

    return Egitici


def son_kontrol_noktasi(klasor: Path) -> Path | None:
    """Yazılırken elektrik kesilmiş, eksik kontrol noktalarını atlar."""
    adaylar = sorted(klasor.glob("checkpoint-*"), key=lambda p: int(p.name.split("-")[1]), reverse=True)
    for p in adaylar:
        try:
            json.loads((p / "trainer_state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if all((p / d).exists() and (p / d).stat().st_size for d in ("adapter_model.safetensors", "optimizer.pt", "scheduler.pt")):
            return p
    return None


# ---------- ana akış ----------

def secenekler() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Qwen3-4B QLoRA ince ayarı")
    p.add_argument("--kontrol", action="store_true", help="yalnızca ortamı denetle")
    p.add_argument("--duman", action="store_true", help="3 dakikadan kısa deneme")
    p.add_argument("--sifirdan", action="store_true", help="önceki çıktıyı yedeğe alıp baştan başla")
    p.add_argument("--zorla", action="store_true", help="pil ve VRAM uyarılarını geç")
    p.add_argument("--ek", action="store_true", help="Görev 3'ü var olan adaptörün üstüne öğret (egitim_ek.jsonl, dogrulama_ek.jsonl)")
    p.add_argument("--adaptor", type=Path, help="--ek ile: sürdürülecek adaptör; varsayılan cikti/egitim/adaptor")
    p.add_argument("--tur", type=float, help=f"en çok tur sayısı; varsayılan {AYAR['en_cok_tur']}, --ek ile {EK_AYAR['en_cok_tur']}")
    p.add_argument("--saat", type=float, help="eğitimi bu süreye sığdır; adım sayısı baştaki ölçüme göre azaltılır")
    p.add_argument("--ogrenme-hizi", type=float)
    p.add_argument("--taban", default=TABAN, help="model klasörü ya da Hugging Face adı")
    p.add_argument("--veri", type=Path, default=KOK / "veri")
    p.add_argument("--cikti", type=Path, default=KOK / "cikti")
    p.add_argument("--cpu-testi", action="store_true", help="geliştirici içindir: minik modelle mantık testi")
    return p.parse_args()


def main() -> None:
    a = secenekler()
    cihaz = "cpu" if a.cpu_testi else "cuda"
    if not a.cpu_testi:
        ortami_denetle(a.zorla)
    if a.kontrol:
        bilgi("Ortam hazır.")
        return
    taban = taban_klasoru(a.taban)
    if a.ek:
        AYAR.update(EK_AYAR)
    AYAR.update({k: v for k, v in (("ogrenme_hizi", a.ogrenme_hizi), ("en_cok_tur", a.tur)) if v is not None})
    sonek = "_ek" if a.ek else ""
    adaptor = (a.adaptor or a.cikti / "egitim" / "adaptor") if a.ek else None
    if adaptor and not (adaptor / "adapter_model.safetensors").exists():
        dur(f"{adaptor} içinde bitmiş bir eğitim yok. Önce ilk eğitim bitmeli (BASLAT.ps1).")

    a.cikti.mkdir(parents=True, exist_ok=True)
    (a.cikti / ".gitignore").write_text("*\n")
    klasor = a.cikti / (("duman" if a.duman else "egitim") + sonek)
    if a.duman and klasor.exists():
        shutil.rmtree(klasor)
    elif a.sifirdan and klasor.exists():
        klasor.rename(klasor.with_name(f"{klasor.name}_eski_{time.strftime('%d%m_%H%M%S')}"))
    klasor.mkdir(exist_ok=True)

    from transformers import EarlyStoppingCallback, TrainingArguments, set_seed
    from transformers.utils import logging as tlog
    tlog.set_verbosity_error()
    set_seed(AYAR["tohum"])
    belirtecleyici = belirtecleyici_yukle(taban)
    ham_egitim, egitim = veri_oku(a.veri / f"egitim{sonek}.jsonl", belirtecleyici, 64 if a.duman else None)
    ham_dogrulama, dogrulama = veri_oku(a.veri / f"dogrulama{sonek}.jsonl", belirtecleyici, 16 if a.duman else 400)
    maskeyi_goster(dogrulama[0], belirtecleyici)

    # Veri ya da ayar değiştiyse eski kontrol noktasından devam etmek sonucu bozar.
    kunye = {**AYAR, "taban": a.taban, "veri_sha256": hashlib.sha256((a.veri / f"egitim{sonek}.jsonl").read_bytes()).hexdigest()}
    if adaptor:
        kunye["baslangic_adaptoru_sha256"] = hashlib.sha256((adaptor / "adapter_model.safetensors").read_bytes()).hexdigest()
    kunye_yolu = klasor / "ayarlar.json"
    devam = son_kontrol_noktasi(klasor)
    eski = json.loads(kunye_yolu.read_text(encoding="utf-8")) if devam and kunye_yolu.exists() else {}
    if eski and any(eski.get(k) != v for k, v in kunye.items()):
        dur(f"Veri ya da ayarlar önceki eğitimden farklı. Baştan başlamak için: python egit.py{' --ek' if a.ek else ''} --sifirdan")
    if (klasor / "ozet.json").exists():
        bilgi("Bu eğitim zaten bitmiş. Sıradaki komut: python birlestir.py" + (" --ek" if a.ek else "") + "   (yeniden eğitmek için --sifirdan)")
        return

    uykuyu_engelle()
    model = modeli_yukle(taban, cihaz, adaptor)
    mikro, ornek_sn = yigin_boyunu_sec(model, egitim, cihaz)
    biriktir = AYAR["etkin_yigin"] // mikro
    tur_adimi = math.ceil(len(egitim) / AYAR["etkin_yigin"])
    toplam = 8 if a.duman else math.ceil(tur_adimi * AYAR["en_cok_tur"])
    olcum = 4 if a.duman else max(10, tur_adimi // AYAR["turda_olcum"])
    # Ölçümde geri yayılım yok; süresi kabaca üçte bir.
    adim_dakika = (AYAR["etkin_yigin"] * ornek_sn + len(dogrulama) * ornek_sn / 3 / olcum) / 60
    if eski:
        toplam, olcum = eski["adim"], eski["olcum"]
    elif a.saat and not a.duman:
        toplam = min(toplam, max(2 * olcum, int(a.saat * 60 / adim_dakika * 0.9)))
    if not eski and not a.duman:
        toplam = max(2 * olcum, toplam // olcum * olcum)  # son adım da ölçülsün; ölçülmeyen kontrol noktası seçilemez
    dakika = toplam * adim_dakika
    kunye_yolu.write_text(json.dumps({**kunye, "adim": toplam, "olcum": olcum}, ensure_ascii=False, indent=2), encoding="utf-8")
    bilgi(f"Yığın {mikro} x {biriktir} = {AYAR['etkin_yigin']} · {toplam} adım · her {olcum} adımda ölçüm ve kayıt")
    bilgi(f"Tahmini süre en çok {dakika:.0f} dakika (bitiş {time.strftime('%H:%M', time.localtime(time.time() + dakika * 60))}); erken durabilir.")

    egitici = egitici_sinifi()(
        model=model,
        args=TrainingArguments(
            output_dir=str(klasor), max_steps=toplam, seed=AYAR["tohum"],
            per_device_train_batch_size=mikro, per_device_eval_batch_size=mikro, gradient_accumulation_steps=biriktir,
            learning_rate=AYAR["ogrenme_hizi"], lr_scheduler_type="cosine", warmup_steps=max(1, int(toplam * AYAR["isinma_orani"])),
            weight_decay=AYAR["agirlik_sonumu"], max_grad_norm=1.0, optim="adamw_torch",
            bf16=not a.cpu_testi, use_cpu=a.cpu_testi,
            activation_checkpointing=True, activation_checkpointing_kwargs={"use_reentrant": False},
            train_sampling_strategy="group_by_length",
            eval_strategy="steps", eval_steps=olcum, save_strategy="steps", save_steps=olcum, save_total_limit=3,
            prediction_loss_only=True, load_best_model_at_end=True, metric_for_best_model="eval_loss", greater_is_better=False,
            logging_steps=2 if a.duman else 10, logging_nan_inf_filter=False, report_to="none", remove_unused_columns=False,
            dataloader_num_workers=0, dataloader_pin_memory=not a.cpu_testi),
        train_dataset=egitim, eval_dataset=dogrulama, data_collator=yigin_yap,
        callbacks=[gunluk_yap(klasor), EarlyStoppingCallback(AYAR["sabir"], early_stopping_threshold=1e-4)],
    )
    if devam:
        bilgi(f"Önceki eğitim bulundu, {devam.name} noktasından sürüyor.")
    basla = time.time()
    try:
        egitici.train(resume_from_checkpoint=str(devam) if devam else None)
    except KeyboardInterrupt:
        dur("Sen durdurdun. Aynı komut son kontrol noktasından sürdürür.")
    except Exception as e:
        if "out of memory" not in str(e).lower():
            raise
        dur("VRAM doldu; büyük olasılıkla başka bir uygulama açıldı. Onu kapatıp aynı komutu çalıştır, kaldığı yerden sürer.")

    egriyi_yaz(egitici.state.log_history, klasor)
    bilgi("Kontrol noktaları doğrulama örneklerinde karşılaştırılıyor (birkaç dakika).")
    uret = uretici(model, belirtecleyici, cihaz)
    kayiplar = {k["step"]: k["eval_loss"] for k in egitici.state.log_history if "eval_loss" in k}
    secim = nokta_sec(model, klasor, kayiplar, ham_dogrulama, ham_egitim, uret, 2 if a.duman else 30)
    model.save_pretrained(klasor / "adaptor")
    ornek_uret(uret, ham_dogrulama)
    import torch
    ozet = {"en_iyi_dogrulama_kaybi": egitici.state.best_metric, "kontrol_noktalari": secim,
            "adim": egitici.state.global_step, "bu_oturum_dakika": round((time.time() - basla) / 60, 1),
            "egitim_ornegi": len(egitim), "dogrulama_ornegi": len(dogrulama), "yigin": f"{mikro}x{biriktir}",
            "cihaz": torch.cuda.get_device_name(0) if cihaz == "cuda" else "CPU testi", **kunye}
    if cihaz == "cuda":
        ozet["tepe_vram_gb"] = round(torch.cuda.max_memory_allocated() / GB, 2)
    (klasor / "ozet.json").write_text(json.dumps(ozet, ensure_ascii=False, indent=2), encoding="utf-8")
    print()
    bilgi(f"Bitti. En iyi doğrulama kaybı {ozet['en_iyi_dogrulama_kaybi']:.4f} · süre {ozet['bu_oturum_dakika']} dakika")
    bilgi(f"Kayıp eğrisi: {klasor / 'kayip.png'}")
    bilgi("Deneme başarılı. Asıl eğitim: python egit.py" if a.duman else "Sıradaki komut: python birlestir.py")


if __name__ == "__main__":
    main()
