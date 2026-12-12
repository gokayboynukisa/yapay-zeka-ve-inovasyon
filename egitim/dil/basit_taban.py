"""Dil modeli gerekli mi? Yönlendirme görevinin dil modelsiz karşılığı: kural + TF-IDF + lojistik regresyon.

    .venv/bin/python egitim/dil/basit_taban.py --cikti egitim/dil/cikti/basit.json
    .venv/bin/python egitim/dil/degerlendir.py --karsilastir egitim/dil/cikti/basit.json ...

Aynı eğitim dosyasından öğrenir, eşiğini aynı doğrulama dosyasında seçer, aynı testte aynı ölçütlerle puanlanır.
Tutarları ürünün kendi okuyucuları bulur. Ürünün ortamında çalışır (scikit-learn).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import degerlendir as d
from app.agent.araclar import istem_butcesi
from app.agent.yerel import tutar_adaylari
from kaliplar.bicim import yonlendir_yaniti
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline, make_union


def ayir(istem: str) -> tuple[int, str]:
    """(güvenilir tanık sayısı, istek metni)"""
    _, saha, istek = istem.split("\n", 2)
    return saha.count(": var"), istek.removeprefix("İSTEK: ")


def siniflayici(metinler: list[str], etiketler: list[str]):
    ozellik = make_union(TfidfVectorizer(preprocessor=d.kucuk, ngram_range=(1, 2), sublinear_tf=True),
                         TfidfVectorizer(preprocessor=d.kucuk, analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True))
    return make_pipeline(ozellik, LogisticRegression(alpha=0.1, max_iter=2000, class_weight="balanced")).fit(metinler, etiketler)


def en_iyi_esik(siniflar, istekler: list[str], dogru: list[bool]) -> float:
    """Doğrulama kümesinde en çok örneği doğru ayıran olasılık eşiği."""
    p = siniflar.predict_proba(istekler)[:, list(siniflar.classes_).index("evet")]
    return max((e / 100 for e in range(5, 96)), key=lambda e: (sum((x >= e) == y for x, y in zip(p, dogru)), -abs(e - 0.5)))


def model_kur(egitim: list[dict], dogrulama: list[dict]):
    def oku(ornekler: list[dict]) -> tuple[list[str], list[dict]]:
        return ([ayir(o["messages"][1]["content"])[1] for o in ornekler], [json.loads(o["messages"][2]["content"]) for o in ornekler])
    (istekler, yanitlar), (d_istek, d_yanit) = oku(egitim), oku(dogrulama)

    def evet_mi(soru):
        sinif = siniflayici(istekler, ["evet" if soru(y) else "hayır" for y in yanitlar])
        esik = en_iyi_esik(sinif, d_istek, [soru(y) for y in d_yanit])
        return lambda istek: sinif.predict_proba([istek])[0, list(sinif.classes_).index("evet")] >= esik
    disi, yekdem, butceli = evet_mi(lambda y: y["is"] == "kapsam_disi"), evet_mi(lambda y: y["fiyat"] == "yekdem"), evet_mi(lambda y: y["butce_tl"])
    sorgu = siniflayici(*map(list, zip(*((i, y["belge_sorgusu"]) for i, y in zip(istekler, yanitlar) if y["belge_sorgusu"]))))

    def tek(istem: str) -> str:
        tanik, istek = ayir(istem)
        is_ = "kapsam_disi" if disi(istek) else "yakalama" if tanik >= 2 else "olcum"
        adaylar = tutar_adaylari(istek)
        okunan = istem_butcesi(istek)
        butce = (okunan if okunan in adaylar else max(adaylar)) if adaylar and butceli(istek) else None
        return yonlendir_yaniti(is_, None if butce is None else round(butce), "yekdem" if yekdem(istek) else "ptf",
                                str(sorgu.predict([istek])[0]) if is_ == "olcum" else None)
    return lambda grup: [tek(m[1]["content"]) for m in grup]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Yönlendirme için dil modelsiz karşılaştırma.")
    p.add_argument("--veri", type=Path, default=d.DIL / "veri/test_uretilen.jsonl")
    p.add_argument("--cikti", type=Path)
    a = p.parse_args()
    egitim, dogrulama, ornekler = ([o for o in d.oku(y) if o["gorev"] == "yonlendir"]
                                   for y in (d.DIL / "veri/egitim.jsonl", d.DIL / "veri/dogrulama.jsonl", a.veri))
    rapor = {"ad": "kural + TF-IDF", "model": "basit_taban.py", "veri": a.veri.name, **d.degerlendir(ornekler, model_kur(egitim, dogrulama))}
    rapor["kabul"].pop("sure_s", None)
    d.yazdir(rapor)
    if a.cikti:
        a.cikti.parent.mkdir(parents=True, exist_ok=True)
        a.cikti.write_text(json.dumps(rapor, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
