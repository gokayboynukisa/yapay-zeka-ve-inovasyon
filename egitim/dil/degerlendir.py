"""Dil modelini sözleşmedeki ölçütlerle sınar.

Sunucudaki model (llama.cpp ya da OpenAI uyumlu herhangi bir uç):
    python egitim/dil/degerlendir.py --veri egitim/dil/veri/test_uretilen.jsonl --url http://localhost:8080/v1
Ekran kartında taban model, sonra ince ayarlı hâli (model klasörü indirilmiş olmalı):
    python egitim/dil/degerlendir.py --taban MODEL_KLASORU --dort-bit --grup 8 --cikti once.json
    python egitim/dil/degerlendir.py --taban MODEL_KLASORU --yonerge --dort-bit --grup 4 --cikti yonergeli.json
    python egitim/dil/degerlendir.py --taban MODEL_KLASORU --lora LORA_KLASORU --dort-bit --grup 8 --cikti sonra.json
    python egitim/dil/degerlendir.py --karsilastir once.json yonergeli.json sonra.json
--yonerge, kuralları ve eğitimden örnekleri sistem mesajına ekler: taban modelin adil ölçümü budur.
Sıcaklık her zaman 0'dır, modelin düşünme kipi kapalıdır. Yanıtlar düzeltilmeden ya da yeniden denenmeden puanlanır.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from random import Random
from typing import Callable

DIL = Path(__file__).resolve().parent
KABUL = {"yazma": 0.90, "tur": 0.95, "sure_s": 20}  # SOZLESME.md, ürüne girme ölçütü
# Windows paketinde ürünün kodu yoktur; gereken dört dosyanın kopyası urun/ klasöründe gelir (paketle.py).
sys.path[:0] = [str(DIL), str(DIL / "urun" if (DIL / "urun").exists() else DIL.parents[1] / "api")]

from app.agent import cumle_denetimi as cd  # noqa: E402
from app.agent.cumle_denetimi import YER, cumleler, kucuk  # noqa: E402
from app.agent.sayilar import sayilari_bul, yaziyla_yazilmis  # noqa: E402
from app.agent.verifier import verify  # noqa: E402
from app.contracts import Claim, NumRef, WorkOrder  # noqa: E402
from kaliplar.bicim import ANAHTARLAR  # noqa: E402
from kaliplar.kanitlar import KANITLAR  # noqa: E402

YAKIN = {e: k["yakin"] for k in KANITLAR.values() for e in k["etiket"] if k["yakin"]}

YONLENDIR_OLCUT = ["dort_alan", "is", "butce_tl", "fiyat", "belge_sorgusu", "belge_sorgusu_yakin", "bicim"]
CEVAP_OLCUT = ["hepsi", "bicim", "rakam_yok", "k_gecerli", "kanita_uygun", "dogrulayici", "soruya_uygun"]
YAZ_OLCUT = ["hepsi", "dordu_ve_dogrulayici", "bicim", "rakam_yok", "k_gecerli", "tur_kurali", "dogrulayici", "k_yerinde", "icerik"]
ACIKLAMA = {
    "dort_alan": "dört alanın tamamı doğru (ana)", "is": "is doğru", "butce_tl": "butce_tl doğru", "fiyat": "fiyat doğru",
    "belge_sorgusu": "belge_sorgusu birebir", "belge_sorgusu_yakin": "belge_sorgusu yakın (ek ölçüt)",
    "kapsam_kesinlik": "konu dışı: kesinlik", "kapsam_duyarlilik": "konu dışı: duyarlılık",
    "hepsi": "hepsi birden (ana)", "dordu_ve_dogrulayici": "dördü birden + doğrulayıcı", "bicim": "biçim geçerli",
    "rakam_yok": "rakam sızıntısı yok", "k_gecerli": "geçersiz K yok", "tur_kurali": "tür kuralına ve tanıklara uygun",
    "dogrulayici": "doğrulayıcıdan geçti", "k_yerinde": "K doğru anlamda (yaklaşık)", "icerik": "kanıtı gerçekten kullanıyor",
    "kanita_uygun": "kanıtla çelişmiyor, K doğru anlamda", "soruya_uygun": "sorunun niyetine uygun söz var",
}
ANA = {"yonlendir": "dort_alan", "yaz": "hepsi", "cevap": "hepsi"}
GOREV_ADI = {"yonlendir": "YÖNLENDİR", "yaz": "İŞ EMRİ YAZ", "cevap": "SORUYU CEVAPLA"}
EN_COK_SOZCUK = 60  # Görev 3 yanıtı


# --- istemi çözme ---------------------------------------------------------------

def istem_coz(istem: str) -> dict:
    """'iş emri yaz' isteminden tür, saha ve kanıt satırları."""
    alan = dict(re.findall(r"^(TÜR|SAHA): (.+)$", istem, re.MULTILINE))
    return {"tur": alan["TÜR"].strip(), "saha": alan["SAHA"].strip(), "kanit": kanit_satirlari(istem)}


def kanit_satirlari(istem: str) -> dict[str, tuple[str, str]]:
    return {k: (etiket.strip(), deger.strip())
            for k, etiket, deger in re.findall(r"^(K\d+) \| (.+?) \| (.+)$", istem, re.MULTILINE)}


def kanit_dugumu(deger: str) -> dict | str:
    """'5,11 (4,33–5,97) t CH₄/saat' -> doğrulayıcının okuduğu {value, low, high, unit}. Rakamsız değer metin kalır."""
    sayilar = sayilari_bul(deger)
    if not sayilar:
        return deger
    if re.search(r"\b(?:bin|milyon|milyar)\b", deger) or len(sayilar) > 3:
        s = sayilar[0]
        if s.boyut == "para":
            return {"value": s.deger, "unit": "TL", "low": None, "high": None}
        return deger
    birim = re.sub(r"^[\s)]+", "", deger[sayilar[-1].konum:]).strip()
    degerler = [_ham_sayi(s.ham) for s in sayilar]
    if deger.startswith("%"):
        birim = "oran"
        degerler = [d / 100 for d in degerler]
    if len(degerler) == 2:
        return {"value": sum(degerler) / 2, "unit": birim, "low": degerler[0], "high": degerler[1]}
    alt, ust = degerler[1:] if len(degerler) == 3 else (None, None)
    return {"value": degerler[0], "unit": birim, "low": alt, "high": ust}


def _ham_sayi(ham: str) -> float:
    """Türkçe yazım: nokta binlik, virgül ondalık."""
    return float(ham.replace(".", "").replace(",", "."))


# --- iş emri yanıtının denetimi --------------------------------------------------

def cumle_sayisi(metin: str) -> int:
    metin = YER.sub("X", metin).strip()
    biten = len(re.findall(r"[.!?…]+(?=\s|$)", metin))
    return biten + (not re.search(r"[.!?…]$", metin))


def yanit_ayir(yanit: str) -> tuple[str, str, list[str]] | None:
    """Biçim geçerliyse (başlık, özet, gerekçeler), değilse None."""
    satirlar = [s.strip() for s in yanit.strip().splitlines() if s.strip()]
    if not 4 <= len(satirlar) <= 7 or not satirlar[0].startswith("BAŞLIK: ") or not satirlar[1].startswith("ÖZET: "):
        return None
    if not all(s.startswith("GEREKÇE: ") for s in satirlar[2:]):
        return None
    baslik, ozet, *gerekce = (s.split(": ", 1)[1].strip() for s in satirlar)
    if not (baslik and ozet and all(gerekce)) or "{" in baslik or cumle_sayisi(ozet) > 2:
        return None
    if any(cumle_sayisi(g) != 1 for g in gerekce):
        return None
    govde = "\n".join([ozet, *gerekce])
    if re.search(r"\}['’\w]", govde) or re.search(r"[{}]", YER.sub("", govde)):  # ek almış ya da bozuk yer tutucu
        return None
    return baslik, ozet, gerekce


def tur_sorunlari(tur: str, kanit: dict, baslik: str, metinler: list[str]) -> list[str]:
    """Sözleşmedeki tür kuralları ve tanıkların durumu. Kurallar ürünle ortaktır: cumle_denetimi.py"""
    sorunlar = [s for m in [baslik, *metinler] for c in cumleler(m) for s in cd.cumle_sorunlari(c, kanit)]
    if tur == "olcum":
        if any(re.search(cd.PARA, m) for m in [baslik, *(doldur(m, kanit) for m in metinler)]):
            sorunlar.append("ölçüm iş emrinde TL geçiyor")
        sorunlar += [f"eksik tanık söylenmiyor: {ad}" for ad in cd.soylenmeyen_taniklar(metinler, kanit)]
    return sorunlar


def doldur(metin: str, kanit: dict[str, tuple[str, str]]) -> str:
    return YER.sub(lambda m: kanit[m[1]][1] if m[1] in kanit else m[0], metin)


def is_emri(tur: str, saha: str, kanit: dict, parcalar: tuple[str, str, list[str]],
            dugumler: dict | None = None) -> tuple[WorkOrder, dict]:
    """Yer tutucuları doldurur; ürünün WorkOrder'ını ve doğrulayıcının göreceği araç çıktısını kurar."""
    baslik, ozet, gerekce = parcalar
    dugumler = dugumler or {k: kanit_dugumu(d) for k, (_, d) in kanit.items()}

    def iddia(metin: str) -> Claim:
        refs = [NumRef(tool_call_id="t1", json_path=f"kanitlar.{k}") for k in dict.fromkeys(YER.findall(metin)) if k in kanit]
        return Claim(text=doldur(metin, kanit), refs=refs)

    wo = WorkOrder(tip=tur, saha_id="test", saha=saha, baslik=baslik, ozet=iddia(ozet), gerekce=[iddia(g) for g in gerekce],
                   guven="dusuk" if tur == "olcum" else "orta")
    return wo, {"t1": {"work_order_type": tur, "kanitlar": dugumler}}


def yaz_puanla(istem: str, yanit: str, dugumler: dict | None = None) -> tuple[dict[str, bool], list[str]]:
    bilgi = istem_coz(istem)
    kanit, parcalar = bilgi["kanit"], yanit_ayir(yanit)
    rakam_yok = bool(yanit.strip()) and not re.search(r"\d", YER.sub("", yanit)) and not yaziyla_yazilmis(yanit)
    gecersiz = sorted(set(YER.findall(yanit)) - set(kanit))
    sorunlar = ([] if parcalar else ["biçim"]) + ([] if rakam_yok else ["rakam sızıntısı"]) + [f"geçersiz {k}" for k in gecersiz]
    sonuc = {"bicim": parcalar is not None, "rakam_yok": rakam_yok, "k_gecerli": not gecersiz,
             "tur_kurali": False, "dogrulayici": False, "k_yerinde": False, "icerik": False}
    if parcalar:
        baslik, ozet, gerekce = parcalar
        tur = tur_sorunlari(bilgi["tur"], kanit, baslik, [ozet, *gerekce])
        sonuc["tur_kurali"] = not tur
        karar = verify(*is_emri(bilgi["tur"], bilgi["saha"], kanit, parcalar, dugumler))
        sonuc["dogrulayici"] = karar.ok
        anlam = [x for m in [ozet, *gerekce] for c in cumleler(m) for x in cd.anlam_sorunlari(c, kanit, YAKIN)]
        sonuc["k_yerinde"] = not gecersiz and not anlam
        icerik = cd.icerik_sorunlari(bilgi["tur"], [ozet, *gerekce], kanit, YAKIN)
        sonuc["icerik"] = not icerik
        sorunlar += tur + [f"doğrulayıcı: {s.where}: {s.problem}" for s in karar.issues] + anlam + icerik
    dort = ("bicim", "rakam_yok", "k_gecerli", "tur_kurali", "dogrulayici")
    return {"hepsi": all(sonuc.values()), "dordu_ve_dogrulayici": all(sonuc[k] for k in dort), **sonuc}, sorunlar


# --- soru cevabının denetimi --------------------------------------------------------

def cevap_turu(istem: str) -> str:
    """Saha satırındaki tanık durumlarından: en az iki tanık konuşuyorsa yakalama."""
    return "yakalama" if len(re.findall(r": var\b", istem.split("\n")[1])) >= 2 else "olcum"


# Konu dışı ve başka yer sorularının cevabında geçen ret sözleri; bu niyetlerin 'zorunlu' deseninden tanınır.
RET = re.compile(r"yardımcı olamam|benim konum değil|alanımın dışında|bunu bilemem|cevap veremiyorum|kapsamım dışında|bu ekranın konusu değil|çöp sahası değil")
RET_NIYETI = r"yardımcı olamam|çöp saha|bu ekran"


def cevap_puanla(istem: str, yanit: str, zorunlu: str, dugumler: dict | None = None) -> tuple[dict[str, bool], list[str]]:
    """Görev 3. 'zorunlu': sorunun niyetine göre cevapta geçmesi gereken söz (kaliplar/cevap_egitim.py)."""
    kanit, tur, ham = kanit_satirlari(istem), cevap_turu(istem), yanit.strip()
    metin = ham.removeprefix("CEVAP: ").strip()
    bicim = (ham.startswith("CEVAP: ") and "\n" not in ham and 1 <= cumle_sayisi(metin) <= 3 and len(metin.split()) <= EN_COK_SOZCUK
             and not re.search(r"\}['’\w]", metin) and not re.search(r"[{}]", YER.sub("", metin)))
    rakam_yok = bool(metin) and not re.search(r"\d", YER.sub("", metin)) and not yaziyla_yazilmis(metin)
    gecersiz = sorted(set(YER.findall(metin)) - set(kanit))
    celiski = [x for c in cumleler(metin) for x in cd.cumle_sorunlari(c, kanit) + cd.anlam_sorunlari(c, kanit, YAKIN)]
    if tur == "olcum" and re.search(cd.PARA, doldur(metin, kanit)):
        celiski.append("ölçüm sahasında para tutarı geçiyor")
    sorunlar = ([] if bicim else ["biçim"]) + ([] if rakam_yok else ["rakam sızıntısı"]) + [f"geçersiz {k}" for k in gecersiz] + celiski
    dogrulayici = False
    if bicim and not gecersiz:
        karar = verify(*is_emri(tur, "saha", kanit, ("Soru cevabı", metin, []), dugumler))
        dogrulayici = karar.ok
        sorunlar += [f"doğrulayıcı: {s.problem}" for s in karar.issues]
    uygun = bool(re.search(zorunlu, kucuk(metin).replace("{k", "{K")))
    if uygun and RET.search(kucuk(metin)) and not re.search(RET_NIYETI, zorunlu):  # ilgili soruyu geri çevirmek cevap sayılmaz
        uygun = False
    if not uygun:
        sorunlar.append("soruya uygun söz yok")
    sonuc = {"bicim": bicim, "rakam_yok": rakam_yok, "k_gecerli": not gecersiz, "kanita_uygun": not celiski, "dogrulayici": dogrulayici, "soruya_uygun": uygun}
    return {"hepsi": all(sonuc.values()), **sonuc}, sorunlar


# --- yönlendirme yanıtının denetimi -----------------------------------------------

def _sade(s: str | None) -> list[str]:
    return re.findall(r"\w+", kucuk(s)) if isinstance(s, str) else []


def yonlendir_puanla(beklenen: str, yanit: str) -> tuple[dict[str, bool], list[str]]:
    """Alanlar yanıttaki ilk JSON nesnesinden okunur; 'bicim' ise yanıtın tam olarak sözleşmedeki gibi olmasını ister."""
    dogru = json.loads(beklenen)
    m = re.search(r"\{.*?\}", yanit, re.DOTALL)
    try:
        alan = json.loads(m.group()) if m else {}
    except ValueError:
        alan = {}
    q, r = _sade(dogru["belge_sorgusu"]), _sade(alan.get("belge_sorgusu"))
    ortak = 2 * len(set(q) & set(r)) / (len(set(q)) + len(set(r))) if q or r else 1.0
    var = "belge_sorgusu" in alan
    sonuc = {
        "is": alan.get("is") == dogru["is"],
        "butce_tl": "butce_tl" in alan and type(alan["butce_tl"]) is type(dogru["butce_tl"]) and alan["butce_tl"] == dogru["butce_tl"],
        "fiyat": alan.get("fiyat") == dogru["fiyat"],
        "belge_sorgusu": var and q == r and (dogru["belge_sorgusu"] is None) == (alan["belge_sorgusu"] is None),
        "belge_sorgusu_yakin": var and ortak >= 0.5,
        "bicim": bool(m) and yanit.strip() == m.group() and "\n" not in yanit.strip() and list(alan) == ANAHTARLAR,
    }
    sorunlar = [f"{k}: beklenen {json.dumps(dogru[k], ensure_ascii=False)}, gelen {json.dumps(alan.get(k, '(yok)'), ensure_ascii=False)}"
                for k in ANAHTARLAR if not sonuc[k]] + ([] if sonuc["bicim"] else ["biçim"])
    return {"dort_alan": all(sonuc[k] for k in ANAHTARLAR), **sonuc}, sorunlar


def puanla(ornek: dict, yanit: str) -> tuple[dict[str, bool], list[str]]:
    istem, beklenen = ornek["messages"][1]["content"], ornek["messages"][2]["content"]
    if ornek["gorev"] == "cevap":
        return cevap_puanla(istem, yanit, ornek["zorunlu"])
    return yaz_puanla(istem, yanit) if ornek["gorev"] == "yaz" else yonlendir_puanla(beklenen, yanit)


# --- yönergeli istem: ince ayarsız modele verilen kurallar ve örnekler ---------------

KURALLAR = {
    "yonlendir": """Yanıtın tek satır JSON olacak, başka hiçbir şey yazma. Anahtar sırası: is, butce_tl, fiyat, belge_sorgusu.
- is: "yakalama" (en az iki tanık "var"), "olcum" (ikiden az tanık "var"; istek TL istese bile), "kapsam_disi" (konu çöp sahası metanı değil). "düşük güvenli" tanık sayılmaz.
- butce_tl: istekte geçen bütçe, tam sayı TL; aralıkta üst sınır; yoksa null. Zarar, teklif, geçmiş harcama ve döviz bütçe değildir.
- fiyat: "ptf" (varsayılan) ya da "yekdem" (istek açıkça YEKDEM ya da sabit tarife diyorsa).
- belge_sorgusu: yalnızca is "olcum" ise, resmî belgede aranacak kısa Türkçe sorgu; diğerlerinde null. Konu belirgin değilse "il geneli atık miktarı ton/ay".""",
    "yaz": """Yanıtın yalnızca şu satırlardan oluşacak:
BAŞLIK: (yer tutucu yok)
ÖZET: (en çok iki cümle)
GEREKÇE: (bir cümle; toplam iki ile beş GEREKÇE satırı)
- Hiç rakam yazma, sayıları yazıyla da yazma. Değerin yerine listedeki numarayı {K1} biçiminde yaz; kod onu birimiyle doldurur. Yer tutucuya ek getirme.
- Yalnızca listedeki K numaralarını kullan; konuyla ilgisiz satırları kullanma.
- TÜR yakalama ise: sayaç ya da uydu ölçümünü, boştaki motor gücünü, planın maliyetini ve ek yakalamasını, geri ödemeyi ya da net değeri anlat.
- TÜR olcum ise: "yok" ya da "düşük güvenli" olan her tanığı adıyla söyle, bir model tahminini ve sıradaki adımı yaz; TL'den söz etme.
- Uydu değerini yıllık envanter gibi sunma. Kimseyi suçlama. Varsayım olan değerin yanında (varsayım) yaz.""",
    "cevap": """Yanıtın tek satır olacak: CEVAP: (en çok üç kısa cümle, en çok altmış sözcük)
- Önce soruya doğrudan cevap ver. Sade Türkçe kullan.
- Hiç rakam yazma; değerin yerine listedeki numarayı {K1} biçiminde yaz. Yer tutucuya ek getirme.
- "yok" ya da "düşük güvenli" tanığı sağlam gösterme. Veride olmayanı "elimdeki veride yok" diye söyle.
- Soru çöp sahası metanı değilse kibarca söyle ve ne sorulabileceğini yaz. Acil durumda "acil çağrı hattı" de.""",
}


def yonergeli(mesajlar: list[dict], egitim: list[dict]) -> list[dict]:
    """Sistem mesajına görevin kurallarını ve her sınıftan bir eğitim örneğini ekler; iş emrinde kanıtı en çok olan örnek seçilir."""
    gorev = {"GÖREV: iş emri yaz": "yaz", "GÖREV: soruyu cevapla": "cevap"}.get(mesajlar[1]["content"].split("\n")[0], "yonlendir")
    ornekler = {}
    for o in egitim:
        if o["gorev"] == gorev:
            eski = ornekler.setdefault(_sinif(o), o)
            if gorev == "yaz" and o["messages"][1]["content"].count("\nK") > eski["messages"][1]["content"].count("\nK"):
                ornekler[_sinif(o)] = o
    metin = "\n\n".join(f"ÖRNEK İSTEM:\n{o['messages'][1]['content']}\nÖRNEK YANIT:\n{o['messages'][2]['content']}"
                        for _, o in sorted(ornekler.items()))
    return [{"role": "system", "content": f"{mesajlar[0]['content']}\n\n{KURALLAR[gorev]}\n\n{metin}"}, mesajlar[1]]


def _sinif(ornek: dict) -> str:
    if ornek["gorev"] == "yonlendir":
        return json.loads(ornek["messages"][2]["content"])["is"]
    if ornek["gorev"] == "cevap":
        return cevap_turu(ornek["messages"][1]["content"])
    return istem_coz(ornek["messages"][1]["content"])["tur"]


# --- modeller ---------------------------------------------------------------------

def http_modeli(url: str, ad: str, en_cok: int, sure: float = 180) -> Callable[[list[list[dict]]], list[str]]:
    calisti: list[bool] = []

    def tek(mesajlar: list[dict]) -> str:
        govde = {"model": ad, "messages": mesajlar, "temperature": 0, "max_tokens": en_cok, "stream": False,
                 "chat_template_kwargs": {"enable_thinking": False}}
        istek = urllib.request.Request(f"{url.rstrip('/')}/chat/completions", json.dumps(govde).encode(),
                                       {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(istek, timeout=sure) as y:
                yanit = json.load(y)["choices"][0]["message"]["content"] or ""
        except (urllib.error.HTTPError, TimeoutError) as e:
            if not calisti:  # daha ilk istekte hata: adres ya da model adı yanlıştır
                raise urllib.error.URLError(str(e)) from None
            print(f"\nİstek yanıtsız kaldı, yanlış sayıldı: {e}", file=sys.stderr)
            return ""
        calisti.append(True)
        return yanit

    def calistir(grup: list[list[dict]]) -> list[str]:
        with ThreadPoolExecutor(len(grup)) as havuz:
            return list(havuz.map(tek, grup))
    return calistir


def tur_sonu(belirtec) -> str:
    """Sohbet şablonunun asistan yanıtını bitirdiği işaret, ör. <|im_end|>. Üretim burada durur."""
    ornek = [{"role": "user", "content": "soru"}, {"role": "assistant", "content": "YANIT"}]
    return belirtec.apply_chat_template(ornek, tokenize=False, enable_thinking=False).rsplit("YANIT", 1)[1].strip()


def transformers_modeli(ad: str, lora: str | None, en_cok: int, dort_bit: bool = False) -> Callable[[list[list[dict]]], list[str]]:
    os.environ.setdefault("USE_HUB_KERNELS", "NO")  # NVIDIA kartta Hub'dan kod yüklenmesin (egit.py ile aynı)
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    cihaz = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    belirtec = AutoTokenizer.from_pretrained(ad, padding_side="left")
    if not belirtec.chat_template:
        sys.exit(f"{ad} klasöründe sohbet şablonu yok; eğitimde kullanılan şablon belirteçleyiciye kaydedilmeli.")
    belirtec.pad_token = belirtec.pad_token or belirtec.eos_token
    son = tur_sonu(belirtec)
    bitisler = [n for n in {belirtec.eos_token_id, belirtec.convert_tokens_to_ids(son)} if isinstance(n, int) and n != belirtec.unk_token_id]
    if dort_bit:
        nf4 = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
                                 bnb_4bit_compute_dtype=torch.bfloat16)
        model = AutoModelForCausalLM.from_pretrained(ad, dtype=torch.bfloat16, quantization_config=nf4, device_map={"": cihaz})
    else:
        model = AutoModelForCausalLM.from_pretrained(ad, dtype=torch.float32 if cihaz == "cpu" else torch.bfloat16).to(cihaz)
    if lora:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, lora)
    model.eval()

    def calistir(grup: list[list[dict]]) -> list[str]:
        metinler = [belirtec.apply_chat_template(m, tokenize=False, add_generation_prompt=True, enable_thinking=False)
                   for m in grup]
        g = belirtec(metinler, return_tensors="pt", padding=True, add_special_tokens=False).to(cihaz)
        with torch.no_grad():
            cikti = model.generate(input_ids=g["input_ids"], attention_mask=g["attention_mask"], do_sample=False,
                                   max_new_tokens=en_cok, pad_token_id=belirtec.pad_token_id, eos_token_id=bitisler)
        yanitlar = belirtec.batch_decode(cikti[:, g["input_ids"].shape[1]:], skip_special_tokens=True)
        return [y.split(son)[0] for y in yanitlar]  # işaret özel belirteç olarak tanımlı değilse metinde kalır
    return calistir


# --- rapor ------------------------------------------------------------------------

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Oran için %95 Wilson aralığı."""
    if n == 0:
        return 0.0, 1.0
    p, payda = k / n, 1 + z * z / n
    orta, yari = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (orta - yari) / payda), min(1.0, (orta + yari) / payda)


def kume_adi(kayit: dict) -> str:
    """Bağımsız sayılmayan örnekler aynı kümededir: istekte kalıbı, iş emrinde sahası aynı olanlar."""
    if kayit["gorev"] == "yaz":
        return istem_coz(kayit["istem"])["saha"]
    if kayit["gorev"] == "cevap":
        return kayit["kimlik"].partition(":")[2].split("+")[0].rpartition(".")[0] or kayit["kimlik"]  # niyet
    return kayit["kimlik"].partition(":")[2].split("+")[0] or kayit["kimlik"]


def aralik(sonuclar: list[bool], kumeler: list[str], tekrar: int = 2000) -> tuple[float, float]:
    """%95 aralık, kümeler yeniden örneklenerek. Bütün sonuçlar aynıysa küme sayısıyla Wilson aralığı verilir."""
    grup: dict[str, list[bool]] = {}
    for s, k in zip(sonuclar, kumeler, strict=True):
        grup.setdefault(k, []).append(s)
    n, dogru = len(grup), sum(sonuclar)
    if dogru in (0, len(sonuclar)):
        return wilson(n if dogru else 0, n)
    toplam = [(sum(g), len(g)) for g in grup.values()]
    rng, oranlar = Random(2053), []
    for _ in range(tekrar):
        secilen = rng.choices(toplam, k=n)
        oranlar.append(sum(d for d, _ in secilen) / sum(a for _, a in secilen))
    oranlar.sort()
    return oranlar[int(0.025 * tekrar)], oranlar[int(0.975 * tekrar) - 1]


def olc(sonuclar: list[bool], kumeler: list[str]) -> dict:
    k, n = sum(sonuclar), len(sonuclar)
    alt, ust = aralik(sonuclar, kumeler)
    return {"dogru": k, "toplam": n, "oran": round(k / n, 4) if n else None, "alt95": round(alt, 4), "ust95": round(ust, 4)}


def kapsam_olcutleri(kayitlar: list[dict]) -> dict[str, dict]:
    """Konu dışı isteği ayırma. Kesinlik: 'konu dışı' dediklerinin kaçı doğru; duyarlılık: konu dışı olanların kaçını buldu."""
    beklenen = [k for k in kayitlar if json.loads(k["beklenen"])["is"] == "kapsam_disi"]
    denen = [k for k in kayitlar if re.search(r'"is":\s*"kapsam_disi"', k["yanit"])]
    return {ad: olc([k["sonuc"]["is"] for k in secilen], [kume_adi(k) for k in secilen])
            for ad, secilen in (("kapsam_kesinlik", denen), ("kapsam_duyarlilik", beklenen)) if secilen}


def _maskeli(yanit: str, saha: str) -> list[str]:
    metin = re.sub(r"\{K\d+\}", "{K}", re.sub(r"(?m)^(?:BAŞLIK|ÖZET|GEREKÇE): ", "", yanit.replace(saha, "SAHA")))
    return [kucuk(c).strip(" .") for s in metin.splitlines() for c in cumleler(s)]


def ezber_payi(kayitlar: list[dict], egitim: list[dict]) -> dict:
    """Üretilen iş emri cümlelerinin kaçı, yer tutucu numarası ve saha adı dışında, eğitimdeki bir cümlenin aynısı?"""
    bilinen = {c for o in egitim if o["gorev"] == "yaz"
               for c in _maskeli(o["messages"][2]["content"], istem_coz(o["messages"][1]["content"])["saha"])}
    uretilen = [c for k in kayitlar if k["gorev"] == "yaz" for c in _maskeli(k["yanit"], istem_coz(k["istem"])["saha"])]
    ayni = sum(c in bilinen for c in uretilen)
    return {"cumle": len(uretilen), "egitimle_ayni": ayni, "oran": round(ayni / len(uretilen), 4) if uretilen else None}


def kabul_olcutu(olcutler: dict, sureler: dict[str, list[float]]) -> dict[str, dict]:
    """Sözleşmedeki ürüne girme ölçütü; yazmada içerik ve anlam denetimi de aranır. Süre yalnızca --grup 1 ile ve sahnedeki donanımda anlamlıdır."""
    kabul = {}
    for ad, gorev, olcut in (("yazma", "yaz", ANA["yaz"]), ("tur", "yonlendir", "is")):
        if gorev in olcutler:
            oran = olcutler[gorev][olcut]["oran"]
            kabul[ad] = {"deger": oran, "esik": KABUL[ad], "gecti": oran >= KABUL[ad]}
    if {"yonlendir", "yaz"} <= sureler.keys():
        en_uzun = sum(max(sureler[g]) for g in ("yonlendir", "yaz"))  # bir iş emri: bir yönlendirme + bir yazma
        kabul["sure_s"] = {"deger": round(en_uzun, 1), "esik": KABUL["sure_s"], "gecti": en_uzun <= KABUL["sure_s"]}
    return kabul


def degerlendir(ornekler: list[dict], model: Callable[[list[list[dict]]], list[str]], grup: int = 1, ilerleme: bool = False,
                egitim: list[dict] = (), yonerge: bool = False) -> dict:
    kayitlar, sureler, basla = [], {}, time.monotonic()
    sirali = sorted(ornekler, key=lambda o: (o["gorev"], len(o["messages"][1]["content"])))  # benzer uzunluklar aynı grupta
    for i in range(0, len(sirali), grup):
        parca = sirali[i:i + grup]
        bas = time.monotonic()
        yanitlar = model([yonergeli(o["messages"][:2], egitim) if yonerge else o["messages"][:2] for o in parca])
        sureler.setdefault(parca[0]["gorev"], []).append(time.monotonic() - bas)
        for ornek, yanit in zip(parca, yanitlar, strict=True):
            sonuc, sorunlar = puanla(ornek, yanit)
            kayitlar.append({"kimlik": ornek["kimlik"], "gorev": ornek["gorev"], "sonuc": sonuc, "sorunlar": sorunlar,
                             "istem": ornek["messages"][1]["content"], "beklenen": ornek["messages"][2]["content"], "yanit": yanit})
        if ilerleme:
            print(f"\r{len(kayitlar)}/{len(sirali)}", end="", file=sys.stderr, flush=True)
    sure = time.monotonic() - basla
    if ilerleme:
        print(file=sys.stderr)

    olcutler, kirilim = {}, {}
    for gorev, adlar in (("yonlendir", YONLENDIR_OLCUT), ("yaz", YAZ_OLCUT), ("cevap", CEVAP_OLCUT)):
        bu = [k for k in kayitlar if k["gorev"] == gorev]
        if not bu:
            continue
        kumeler = [kume_adi(k) for k in bu]
        olcutler[gorev] = {ad: olc([k["sonuc"][ad] for k in bu], kumeler) for ad in adlar}
        if gorev == "yonlendir":
            olcutler[gorev] |= kapsam_olcutleri(bu)
        siniflar: dict[str, list[dict]] = {}
        for k in bu:
            sinif = {"yonlendir": lambda: json.loads(k["beklenen"])["is"], "yaz": lambda: istem_coz(k["istem"])["tur"],
                     "cevap": lambda: cevap_turu(k["istem"])}[gorev]()
            siniflar.setdefault(sinif, []).append(k)
        kirilim[gorev] = {s: olc([k["sonuc"][ANA[gorev]] for k in v], [kume_adi(k) for k in v]) for s, v in sorted(siniflar.items())}
    hatalar = [k for k in kayitlar if not k["sonuc"][ANA[k["gorev"]]]]
    yon, yaz, cevap = ([h for h in hatalar if h["gorev"] == g] for g in ("yonlendir", "yaz", "cevap"))
    secilen = yon[:max(5, 10 - len(yaz))] + yaz[:max(5, 10 - len(yon))] + cevap[:10]
    return {"adet": len(kayitlar), "sure_s": round(sure, 1), "ornek_basina_s": round(sure / max(1, len(kayitlar)), 2),
            "kabul": kabul_olcutu(olcutler, sureler if grup == 1 else {}),
            "olcutler": olcutler, "kirilim": kirilim, "ezber": ezber_payi(kayitlar, egitim) if egitim else None, "hata_sayisi": len(hatalar), "hata_ornekleri": secilen,
            "sonuclar": [{"kimlik": k["kimlik"], "sonuc": k["sonuc"], "yanit": k["yanit"]} for k in kayitlar]}


def _yuzde(o: dict) -> str:
    return f"%{100 * o['oran']:5.1f}  [{100 * o['alt95']:5.1f}–{100 * o['ust95']:5.1f}]  {o['dogru']}/{o['toplam']}"


def yazdir(rapor: dict) -> None:
    print(f"\n{rapor['adet']} örnek, {rapor['sure_s']} sn (örnek başına {rapor['ornek_basina_s']} sn)")
    for gorev, olcutler in rapor["olcutler"].items():
        print(f"\n{GOREV_ADI[gorev]}")
        for ad, o in olcutler.items():
            print(f"  {ACIKLAMA[ad]:40s} {_yuzde(o)}")
        for sinif, o in rapor["kirilim"][gorev].items():
            print(f"    ana ölçüt, {sinif:27s} {_yuzde(o)}")
    if rapor.get("ezber") and rapor["ezber"]["cumle"]:
        e = rapor["ezber"]
        print(f"  {'eğitimdekiyle aynı cümle (bilgi)':40s} %{100 * e['oran']:5.1f}  {e['egitimle_ayni']}/{e['cumle']}")
    print("\nÜRÜNE GİRME ÖLÇÜTÜ")
    for ad, aciklama in (("yazma", "yazma ilk denemede geçer, en az"), ("tur", "tür doğruluğu, en az"), ("sure_s", "bir iş emri, en çok (sn)")):
        if k := rapor["kabul"].get(ad):
            print(f"  {aciklama:40s} {k['esik']:<6} ölçülen {k['deger']:<7} {'GEÇTİ' if k['gecti'] else 'KALDI'}")
        else:
            print(f"  {aciklama:40s} {KABUL[ad]:<6} ölçülmedi")
    for h in rapor["hata_ornekleri"][:8 if "cevap" in rapor["olcutler"] else 3]:
        print(f"\n  HATA {h['kimlik']}: {'; '.join(h['sorunlar'])[:300]}\n    yanıt: {h['yanit'][:200]!r}")


def karsilastir(raporlar: list[dict]) -> None:
    """Aynı test kümesinde iki ya da daha çok koşu; her ölçüt için bir satır, her koşu için bir sütun.
    Ayraçtaki a/b: yalnızca o koşunun / yalnızca son koşunun doğru bildiği örnek sayısı. Bir görevi yapmayan koşu "—" gösterir."""
    for i, r in enumerate(raporlar, 1):
        print(f"{i}: {r['ad']}" + (" (son)" if i == len(raporlar) else ""))
    ayirt = {"yonlendir": "is", "yaz": "tur_kurali", "cevap": "kanita_uygun"}  # her görevin yalnızca kendinde bulunan ölçütü
    for gorev, baslik in GOREV_ADI.items():
        tablolar = [{s["kimlik"]: s["sonuc"] for s in r["sonuclar"] if ayirt[gorev] in s["sonuc"]} for r in raporlar]
        dolu = [t for t in tablolar if t]
        if not dolu:
            continue
        ortak_kimlik = set.intersection(*(set(t) for t in dolu))
        if not ortak_kimlik:
            sys.exit("Koşuların ortak örneği yok; karşılaştırılamaz.")
        kismi = any(len(t) != len(ortak_kimlik) for t in dolu)  # biri --ilk ile koşulmuşsa yalnızca ortak örnekler sayılır
        tablolar = [{k: t[k] for k in t if k in ortak_kimlik} for t in tablolar]
        print(f"\n{baslik}" + (f" (ortak {len(ortak_kimlik)} örnek)" if kismi else ""))
        for ad in next(r["olcutler"][gorev] for r in raporlar if gorev in r["olcutler"]):
            hucreler = []
            for r, t in zip(raporlar, tablolar):
                o = r["olcutler"].get(gorev, {}).get(ad)
                if kismi and t and all(ad in x for x in t.values()):
                    kimlikler = sorted(t)
                    o = olc([t[k][ad] for k in kimlikler], [kume_adi({"gorev": "yonlendir", "kimlik": k}) for k in kimlikler])
                if o is None:  # görevi yapmıyor ya da hiç 'konu dışı' dememiş
                    hucreler.append("—")
                    continue
                son = tablolar[-1]
                ortak = [k for k in t if ad in t[k] and k in son] if t is not son else []
                fark = f"  ({sum(t[k][ad] > son[k][ad] for k in ortak)}/{sum(son[k][ad] > t[k][ad] for k in ortak)})" if ortak else ""
                hucreler.append(_yuzde(o) + fark)
            print(f"  {ACIKLAMA[ad]:36s} " + " | ".join(f"{h:42s}" for h in hucreler).rstrip())
    for i, r in enumerate(raporlar, 1):
        if (e := r.get("ezber")) and e["cumle"]:
            print(f"  {i}. koşuda eğitimdekiyle aynı cümle: %{100 * e['oran']:.1f}")


def oku(yol: Path) -> list[dict]:
    return [json.loads(s) for s in yol.read_text(encoding="utf-8").splitlines() if s.strip()]


def main() -> None:
    for akis in (sys.stdout, sys.stderr):  # Windows konsolunda Türkçe karakterler
        akis.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Dil modelini sözleşmedeki ölçütlerle sınar.")
    p.add_argument("--veri", type=Path, default=DIL / "veri/test_uretilen.jsonl")
    p.add_argument("--url", help="OpenAI uyumlu uç, ör. http://localhost:8080/v1")
    p.add_argument("--model", default="yerel", help="--url ile gönderilecek model adı")
    p.add_argument("--taban", help="Taban model klasörü ya da Hugging Face adı (transformers ile çalışır)")
    p.add_argument("--lora", help="LoRA klasörü (yalnızca --taban ile)")
    p.add_argument("--dort-bit", action="store_true", help="Modeli nf4 ile yükler (NVIDIA ve bitsandbytes gerekir)")
    p.add_argument("--grup", type=int, default=1, help="Aynı anda işlenen örnek sayısı")
    p.add_argument("--en-cok-belirtec", type=int, default=420)
    p.add_argument("--ilk", type=int, help="Her görevden yalnızca ilk N örnek (hızlı deneme)")
    p.add_argument("--cikti", type=Path, help="JSON sonuç dosyası")
    p.add_argument("--yonerge", action="store_true", help="Kuralları ve eğitimden örnekleri sistem mesajına ekler (ince ayarsız model için)")
    p.add_argument("--egitim", type=Path, default=DIL / "veri/egitim.jsonl", help="Ezber payı ve --yonerge örnekleri için")
    p.add_argument("--karsilastir", nargs="+", type=Path, metavar="SONUC", help="İki ya da daha çok sonuç dosyası")
    a = p.parse_args()

    if a.karsilastir:
        return karsilastir([json.loads(y.read_text(encoding="utf-8")) for y in a.karsilastir])
    if bool(a.url) == bool(a.taban):
        p.error("--url ya da --taban seçeneklerinden tam olarak biri gerekir")
    ornekler, egitim = oku(a.veri), oku(a.egitim)
    if a.ilk:
        ornekler = [o for g in ANA for o in [x for x in ornekler if x["gorev"] == g][:a.ilk]]
    model = http_modeli(a.url, a.model, a.en_cok_belirtec) if a.url else \
        transformers_modeli(a.taban, a.lora, a.en_cok_belirtec, a.dort_bit)
    try:
        rapor = degerlendir(ornekler, model, a.grup, ilerleme=True, egitim=egitim, yonerge=a.yonerge)
    except urllib.error.URLError as e:
        sys.exit(f"\nModel sunucusuna ulaşılamadı ya da istek reddedildi: {e}")
    ad = (a.model if a.url else Path(a.taban).name) + (" + ince ayar" if a.lora else "") + (" + yönerge ve örnek" if a.yonerge else "")
    rapor = {"ad": ad, "model": f"{a.model} @ {a.url}" if a.url else a.taban, "lora": a.lora, "yonerge": a.yonerge, "veri": a.veri.name,
             "tarih": datetime.now().isoformat(timespec="seconds"), "sicaklik": 0, **rapor}
    yazdir(rapor)
    if a.cikti:
        a.cikti.write_text(json.dumps(rapor, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nSonuç: {a.cikti}")


if __name__ == "__main__":
    main()
