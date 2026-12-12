"""Kendi modelimizin yazdığı metinlerin belleği.

Model sıcaklık 0'da aynı kanıta hep aynı metni yazar. Anahtar, modele gidecek mesajın tamamıdır: saha, kanıt ya da bütçe
değişirse metin eşleşmez. Metinde rakam yoktur; yer tutucuları kod o anki araç çıktısıyla doldurur ve doğrulayıcı her
koşuda yeniden denetler. Dosyayı scripts/metin_yazdir.py üretir; çalışan sunucu da yeni yazılan metinleri bellekte tutar.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os

from ..config import DATA

YOL = DATA / "yazilmis_metinler.json"
ACIK = os.getenv("YAZILMIS_METIN", "1") == "1" and os.getenv("AGENT_KAYDET") != "1"  # kayıt yalnızca canlı koşudan alınır
EN_COK = 5000


def anahtar(mesaj: str) -> str:
    return hashlib.sha256(mesaj.encode()).hexdigest()[:20]


def _oku() -> dict[str, str]:
    if not (ACIK and YOL.is_file()):
        return {}
    try:
        dosya = json.loads(YOL.read_text(encoding="utf-8"))
        return {a: dosya["metinler"][i] for a, i in dosya["kanitlar"].items()}
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        logging.getLogger(__name__).exception("%s okunamadı; hazır metin kullanılmayacak", YOL.name)
        return {}


metinler = _oku()


def bul(mesaj: str) -> str | None:
    return metinler.get(anahtar(mesaj)) if ACIK else None


def ekle(mesaj: str, metin: str) -> None:
    if ACIK and len(metinler) < EN_COK:
        metinler[anahtar(mesaj)] = metin
