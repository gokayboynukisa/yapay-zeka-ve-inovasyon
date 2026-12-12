"""BelgeBul: resmî Türkçe belgelerde sayfa atıflı arama (BM25, ek kütüphanesiz)."""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from functools import lru_cache

from .config import DATA
from .contracts import DocHit

K1, B = 1.5, 0.75  # BM25'in yaygın varsayılanları; soru kümesine göre ayarlanmadı
KOK_UZUNLUGU = 5
_SADE = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_DURAK = set("ve veya ile icin bir bu su o da de mi ne hangi kac nedir olan olarak gibi en cok daha her ise".split())


def kelimeler(metin: str) -> list[str]:
    """Türkçe küçük harf, aksansız yazım ve ilk beş harfe kırpma.

    Kırpma, çekim eklerini atmanın sade yoludur: 'atıklarının' ve 'atık' aynı köke yaklaşır.
    Sayılar kırpılmaz.
    """
    metin = metin.replace("İ", "i").replace("I", "ı").lower().translate(_SADE)
    ham = re.findall(r"\d+(?:[.,]\d+)*|[a-z]+", re.sub(r"['’]\w+", "", metin))
    return [k if k[0].isdigit() else k[:KOK_UZUNLUGU] for k in ham if k not in _DURAK]


class Dizin:
    def __init__(self, veri: dict):
        self.belgeler = {b["doc"]: b for b in veri["belgeler"]}
        self.parcalar = veri["parcalar"]
        self.sayac = [Counter(kelimeler(p["text"])) for p in self.parcalar]
        self.uzunluk = [sum(s.values()) for s in self.sayac]
        self.ortalama = sum(self.uzunluk) / max(len(self.uzunluk), 1)
        gecen = Counter(k for s in self.sayac for k in s)
        n = len(self.parcalar)
        self.idf = {k: math.log(1 + (n - d + 0.5) / (d + 0.5)) for k, d in gecen.items()}

    def puan(self, sorgu: list[str], i: int) -> float:
        norm = K1 * (1 - B + B * self.uzunluk[i] / self.ortalama)
        return sum(self.idf[k] * tf * (K1 + 1) / (tf + norm) for k in sorgu if (tf := self.sayac[i][k]))

    def ara(self, q: str, k: int) -> list[DocHit]:
        sorgu = list(dict.fromkeys(kelimeler(q)))
        sirali = sorted(((self.puan(sorgu, i), i) for i in range(len(self.parcalar))), key=lambda x: (-x[0], x[1]))
        sonuc, gorulen = [], set()
        for puan, i in sirali:
            p = self.parcalar[i]
            # PDF'te sayfa başına bir pasaj yeter. Web metni tek sayfadır; orada her madde ayrı pasajdır.
            yer = (p["doc"], p["page"], i if self.belgeler[p["doc"]]["url"].endswith(".htm") else 0)
            if puan <= 0 or len(sonuc) == k:
                break
            if yer not in gorulen:
                gorulen.add(yer)
                b = self.belgeler[p["doc"]]
                sonuc.append(DocHit(doc=p["doc"], title=b["title"], page=p["page"], passage=p["text"],
                                    score=round(puan, 3), url=b["url"]))
        return sonuc


@lru_cache(maxsize=1)
def _dizin() -> Dizin:
    return Dizin(json.loads((DATA / "belgeler.json").read_text(encoding="utf-8")))


def search(q: str, k: int = 3) -> list[DocHit]:
    return _dizin().ara(q, k)
