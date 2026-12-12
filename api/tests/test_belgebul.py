"""Arama kalitesi: soruları geliştirici, belge sayfalarını okuyarak yazdı. Ayar soru kümesine bakılarak değiştirilmedi."""
import json
import re

from app.belgebul import _dizin, kelimeler, search
from app.config import DATA

CDR, PLAN, YON, KLV = "karabuk-cdr-2023", "karabuk-sifir-atik-2025", "yidep-yonetmeligi", "yerel-envanter-kilavuzu"

# (soru, belge, PDF sayfası ya da yönetmelikte madde başlığı)
SORULAR = [
    ("Karabük'te bir ayda kaç ton atık oluşuyor?", PLAN, 7),
    ("Biyobozunur atıkların yaz ve kış oranı nedir?", PLAN, 7),
    ("Karabük ilinin güncel nüfusu kaç?", PLAN, 6),
    ("Safranbolu'da kaç geri dönüşüm konteyneri var?", PLAN, 8),
    ("Atık yönetiminde karşılaşılan en büyük sorun nedir?", PLAN, 8),
    ("İlde kaç düzenli depolama tesisi var?", PLAN, 20),
    ("Yerel iklim değişikliği eylem planı olan belediye var mı?", CDR, 33),
    ("Karabük'te toplam araç sayısı kaç?", CDR, 33),
    ("Katı atık düzenli depolama sahası hangi mevkide kurulacak?", CDR, 46),
    ("Depolama sahasında sızıntı suyu nasıl engellendi?", CDR, 46),
    ("Karabük Belediyesi atık karakterizasyon çalışmasının sonuçları", CDR, 50),
    ("Hafriyat ve inşaat atığı geri dönüşüm tesisi var mı?", CDR, 53),
    ("Tehlikeli atıkların ne kadarı geri kazanıldı?", CDR, 57),
    ("Safranbolu'da ne kadar tıbbi atık toplanıyor?", CDR, 62),
    ("İl iklim kurulu hangi tarihe kadar kurulmalı?", YON, "GEÇİCİ MADDE 1"),
    ("İlk eylem planı hangi yılları kapsayacak?", YON, "GEÇİCİ MADDE 1"),
    ("Sera gazı envanteri her yıl hangi tarihe kadar sisteme girilir?", YON, "MADDE 8"),
    ("Büyükşehir olmayan illerde planı kim hazırlar?", YON, "MADDE 7"),
    ("Kurul hangi çoğunlukla karar alır?", YON, "MADDE 10"),
    ("Veri kalitesi yüksek, orta, düşük nasıl belirlenir?", KLV, 22),
    ("Baz yıl olarak hangi yıl seçilmeli?", KLV, 36),
]


def dogru_mu(hit, belge, yer) -> bool:
    if hit.doc != belge:
        return False
    return hit.page == yer if isinstance(yer, int) else bool(re.match(rf"{yer}\b", hit.passage))


def recall(k: int) -> tuple[float, list[str]]:
    kacan = [s for s, belge, yer in SORULAR if not any(dogru_mu(h, belge, yer) for h in search(s, k))]
    return 1 - len(kacan) / len(SORULAR), kacan


def test_turkce_sadelestirme():
    assert kelimeler("ATIKLARININ") == kelimeler("atıklarının") == kelimeler("atiklarinin")
    assert kelimeler("İKLİM") == kelimeler("iklim") == ["iklim"]
    assert kelimeler("Karabük'te 4.500 ton") == ["karab", "4.500", "ton"]


def test_altin_ornekler():
    assert (PLAN, 7) in [(h.doc, h.page) for h in search("il geneli atık miktarı ton/ay")]
    hit = next(h for h in search("ilimiz yerel yönetimlerinde yerel iklim değişikliği eylem planları") if h.doc == CDR)
    assert hit.page == 33 and "bulunmamaktadır" in hit.passage and hit.url.startswith("https://")


def test_recall():
    """Ölçülen sonuç: ilk 3'te 18/21, ilk 1'de 17/21. Kırpma olmadan ilk 1'de 15/21."""
    uc, kacan = recall(3)
    assert uc >= 18 / 21, kacan
    assert recall(1)[0] >= 17 / 21


def test_sonuc_bicimi():
    hits = search("atık", k=5)
    assert len(hits) == 5 and [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)
    assert search("qwertyuiop") == [] and search("") == []


def test_indekste_kisisel_veri_yok():
    metin = (DATA / "belgeler.json").read_text(encoding="utf-8")
    assert "Ad/Soyad" not in metin and not re.search(r"[\w.]+@[\w.]+", metin)
    assert {b["doc"] for b in json.loads(metin)["belgeler"]} == {CDR, PLAN, YON, KLV}


def test_dizin_bir_kez_yuklenir():
    search("atık")
    assert _dizin() is _dizin()
