"""Resmî belgeleri sayfa sayfa metne çevirip data/belgeler.json dosyasını üretir.

Kullanım: belgeleri BELGELER listesindeki adreslerden indirip listedeki adlarla bir klasöre koyun, sonra:
    python scripts/belge_indeksle.py KLASÖR

Uygulama çalışırken PDF okunmaz; yalnızca bu dosya kullanılır. Kişi adları ve iletişim bilgileri indekse girmez.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
from pathlib import Path

from pypdf import PdfReader

CIKTI = Path(__file__).resolve().parents[1] / "data" / "belgeler.json"
PARCA_KARAKTER = 1200

BELGELER = [
    {"doc": "karabuk-cdr-2023", "dosya": "karabuk-cdr-2023.pdf", "title": "Karabük İli 2023 Yılı Çevre Durum Raporu",
     "url": "https://webdosya.csb.gov.tr/db/ced/icerikler/karabuk-icdr_2023-20240718152156.pdf",
     "cikar": [r"Valimiz\s+Sayın\s+\w+\s+\w+(?=\W)"]},
    {"doc": "karabuk-sifir-atik-2025", "dosya": "karabuk-sifir-atik-2025.pdf",
     "title": "Karabük İl Sıfır Atık Yönetim Sistemi Planı (Ocak 2025)",
     "url": "https://webdosya.csb.gov.tr/db/karabuk/menu/il_sifir_atik_yonetim_sistemi_plani_20250210093515.pdf",
     # Sayfa 2 ve 4 imzalı sunuş yazıları, sayfa 6'daki çizelge çalışma ekibinin ad listesidir.
     "atla": [2, 4], "cikar": [r"(?s)Ad/Soyad\s+Unvan.*$"]},
    {"doc": "yidep-yonetmeligi", "dosya": "yidep-yonetmeligi.htm", "title": "YİDEP Yönetmeliği (RG 04.08.2026/33330)",
     "url": "https://www.resmigazete.gov.tr/eskiler/2026/08/20260804-1.htm"},
    {"doc": "yerel-envanter-kilavuzu", "dosya": "yerel-envanter-kilavuzu.pdf",
     "title": "Yerel Sera Gazı Envanteri Hazırlama Kılavuzu v1.0",
     "url": "https://iklim.gov.tr/db/turkce/icerikler/files/Tamamlay%C4%B1c%C4%B1%20Dok%C3%BCman%202_Yerel%20Sera%20Gaz%C4%B1%20Envanteri.pdf"},
]
ILETISIM = re.compile(r"[\w.\-]+@[\w\-]+\.[\w.\-]+|\(?\b0?\s?\d{3}\)?\s\d{3}\s\d{2}\s\d{2}\b")


def temizle(metin: str, cikar: list[str]) -> str:
    for desen in cikar:
        metin = re.sub(desen, "", metin)
    metin = ILETISIM.sub("", metin)
    satirlar = [re.sub(r"\s+", " ", s).strip() for s in metin.splitlines()]
    # Noktalı içindekiler satırları aramayı yanıltır: her konu başlığını içerir, hiçbir bilgi vermez.
    return "\n".join(s for s in satirlar if s and not re.search(r"\.{5,}", s))


def parcala(metin: str) -> list[str]:
    """Sayfayı satır sınırlarında ~1200 karakterlik parçalara böler."""
    parcalar, parca = [], ""
    for satir in metin.splitlines():
        if parca and len(parca) + len(satir) > PARCA_KARAKTER:
            parcalar.append(parca)
            parca = ""
        parca = f"{parca}\n{satir}" if parca else satir
    return [p for p in [*parcalar, parca] if len(p) >= 40]


def pdf_parcalari(yol: Path, belge: dict) -> list[dict]:
    return [{"doc": belge["doc"], "page": no, "text": p}
            for no, sayfa in enumerate(PdfReader(yol).pages, 1) if no not in belge.get("atla", [])
            for p in parcala(temizle(sayfa.extract_text() or "", belge.get("cikar", [])))]


def madde_parcalari(yol: Path, belge: dict) -> list[dict]:
    """Resmî Gazete web metninde sayfa yoktur: hepsi 1. sayfa sayılır, her parça madde numarasıyla başlar."""
    ham = re.sub(r"\s+", " ", yol.read_bytes().decode("windows-1254"))
    ham = re.sub(r"(?is)<(style|script|head).*?</\1>", "", ham)
    metin = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)</p>|<br[^>]*>", "\n", ham)))
    parcalar = []
    for madde in re.split(r"\n\s*(?=(?:GEÇİCİ )?MADDE \d+)", metin):
        ad = re.match(r"(?:GEÇİCİ )?MADDE \d+", madde)
        for i, p in enumerate(parcala(temizle(madde, []))):
            parcalar.append({"doc": belge["doc"], "page": 1, "text": f"{ad.group()} (devam)\n{p}" if ad and i else p})
    return parcalar


def main(klasor: Path) -> None:
    belgeler, parcalar = [], []
    for belge in BELGELER:
        yol = klasor / belge["dosya"]
        yeni = (pdf_parcalari if yol.suffix == ".pdf" else madde_parcalari)(yol, belge)
        parcalar += yeni
        belgeler.append({k: belge[k] for k in ("doc", "title", "url")}
                        | {"sha256": hashlib.sha256(yol.read_bytes()).hexdigest(), "parca": len(yeni)})
        print(f"{belge['doc']}: {len(yeni)} parça")
    CIKTI.write_text(json.dumps({"belgeler": belgeler, "parcalar": parcalar}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
