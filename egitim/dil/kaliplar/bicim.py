"""SOZLESME.md'deki mesaj biçimleri. Veri üretimi, değerlendirme ve sunan kod aynı yazımı kullanır."""
from __future__ import annotations

import json

SISTEM = ("Sen SIFIR KAÇAK iş emri asistanısın. Yalnızca verilen kanıtları kullanır, rakam yazmaz, "
          "istenen biçimde yanıt verirsin.")
TANIKLAR = ("sayac", "uydu", "model")
TANIK_ADI = {"sayac": "sayaç", "uydu": "uydu", "model": "model"}
ANAHTARLAR = ["is", "butce_tl", "fiyat", "belge_sorgusu"]


def yonlendir_mesaji(saha: str, durumlar: dict[str, str], istek: str) -> str:
    """durumlar: {'sayac': 'var' | 'yok' | 'düşük güvenli', ...}. İstek tek satıra indirilir."""
    tanik = " | ".join(f"{TANIK_ADI[t]}: {durumlar[t]}" for t in TANIKLAR)
    return f"GÖREV: yönlendir\nSAHA: {saha} | {tanik}\nİSTEK: {' '.join(istek.split())}"


def yonlendir_yaniti(is_: str, butce_tl: int | None, fiyat: str, belge_sorgusu: str | None) -> str:
    return json.dumps(dict(zip(ANAHTARLAR, (is_, butce_tl, fiyat, belge_sorgusu))), ensure_ascii=False, separators=(",", ":"))


def yaz_mesaji(tur: str, saha: str, kanitlar: list[tuple[str, str, str]]) -> str:
    """kanitlar: [('K1', 'uydu ölçümlerinin medyanı', '5,1 t CH₄/saat'), ...]"""
    satirlar = "\n".join(f"{k} | {etiket} | {deger}" for k, etiket, deger in kanitlar)
    return f"GÖREV: iş emri yaz\nTÜR: {tur}\nSAHA: {saha}\nKANITLAR:\n{satirlar}"


def cevap_mesaji(saha: str, durumlar: dict[str, str], kanitlar: list[tuple[str, str, str]], soru: str) -> str:
    """Görev 3. Kanıt satırları iş emri yazma görevindekilerle aynıdır; soru tek satıra indirilir."""
    tanik = " | ".join(f"{TANIK_ADI[t]}: {durumlar[t]}" for t in TANIKLAR)
    satirlar = "\n".join(f"{k} | {etiket} | {deger}" for k, etiket, deger in kanitlar)
    return f"GÖREV: soruyu cevapla\nSAHA: {saha} | {tanik}\nKANITLAR:\n{satirlar}\nSORU: {' '.join(soru.split())}"


def yaz_yaniti(baslik: str, ozet: str, gerekceler: list[str]) -> str:
    return "\n".join([f"BAŞLIK: {baslik}", f"ÖZET: {ozet}", *(f"GEREKÇE: {g}" for g in gerekceler)])


def sohbet(kullanici: str, yanit: str) -> list[dict]:
    return [{"role": "system", "content": SISTEM}, {"role": "user", "content": kullanici},
            {"role": "assistant", "content": yanit}]
