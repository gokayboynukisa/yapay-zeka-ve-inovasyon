"""BelgeBul bağımsız soru seti (Enes, 12.12.2026).

Mevcut test_belgebul.py sorularından ayrı, BelgeBul ayarlanırken görülmemiş 20 soru.
Sorular iki resmî PDF'in (Çevre Durum Raporu 2023, Karabük Sıfır Atık Planı 2025) sayfa metninden hazırlandı:
her sorunun cevabı belirtilen PDF sayfasında geçer (kanit sütunu bunu denetler). Sorular aramayı geçirmek için değiştirilmedi; ıskalar da kayıtta kalır.
Sayfa numarası, PDF görüntüleyicideki sayfadır (basılı sayfa numarası değil).
"""
import json
import re
from collections import defaultdict

import pytest

from app.belgebul import search
from app.config import DATA

CDR, PLAN = "karabuk-cdr-2023", "karabuk-sifir-atik-2025"
# (id, soru, belge, kabul edilen PDF sayfaları, cevap, sayfada geçmesi gereken ifade)
SORULAR_YENI = [
    ("Y01", "Karabük ne zaman ve kaçıncı il olarak kuruldu?", CDR, [10], "1995'te, Türkiye'nin 78. ili", "78. ili"),
    ("Y02", "İlde kaç tesiste sürekli emisyon ölçüm sistemi bulunuyor?", CDR, [17], "2 tesis (atık yakma ve metalurji), toplam 14 baca", "TOPLAM 2 14"),
    ("Y03", "Yeraltı suyu kaç metre derinlikte bulunuyor?", CDR, [37], "1 ile 130 metre arasında", "130 metre"),
    ("Y04", "Karabük içme suyu arıtma tesisi 2023'te ne kadar su üretti?", CDR, [40], "19.246.180 m³/yıl", "19.246.180"),
    ("Y05", "2023'te sulamaya açılan alanın ne kadarı gerçekten sulandı?", CDR, [41], "1.126 ha'nın 148,4 ha'ı", "148,4"),
    ("Y06", "2020 yılında ilde ne kadar tıbbi atık oluştu?", CDR, [63], "555,408 ton", "555,408"),
    ("Y07", "Karabük'te toplam orman alanı ne kadar?", CDR, [71], "287.761 ha", "287,761"),
    ("Y08", "İlde özel çevre koruma bölgesi var mı?", CDR, [76], "Yok", "(ÖÇK) bulunmamaktadır"),
    ("Y21", "Safranbolu'nun atıksuları nerede arıtılıyor?", CDR, [43], "2003'ten beri Karabük Belediyesi atıksu arıtma tesisinde; hat götürülemeyen yerlerde paket arıtma tesislerinde", "paket atıksu arıtma"),
    ("Y22", "Atık getirme merkezinin alanı kaç metrekare?", CDR, [54], "1.000 m² (Karabük Belediyesi)", "1 1000 13 GRUP"),
    ("S01", "İlde kaç bina ve yerleşkenin sıfır atık temel belgesi onaylandı?", PLAN, [16], "683 bina/yerleşke", "683 adet bina"),
    ("S02", "Kaç konaklama işletmesi sıfır atık temel belgesi aldı?", PLAN, [17], "97 işletme", "97 adet Konaklama"),
    ("S03", "Bayır Mahallesinde atıklar günde kaç kez toplanıyor?", PLAN, [8], "Günde 2 sefer", "günde 2 sefer"),
    ("S04", "Sıfır Atık Yönetmeliği hangi Resmî Gazete'de yayımlandı?", PLAN, [5], "12.07.2019 tarihli, 30829 sayılı Resmî Gazete", "30829 sayılı"),
    ("S05", "İl sıfır atık planı en son hangi mahalli çevre kurulu kararıyla revize edildi?", PLAN, [5], "30.01.2025 tarihli, 64 nolu Mahalli Çevre Kurulu", "64 nolu"),
    ("S06", "Sıfır atık projesi kapsamında ilde toplam kaç kişiye eğitim verildi?", PLAN, [29], "42.275 kişi", "42.275"),
    ("S07", "Sıfır atık izleme raporları Bakanlığa hangi sıklıkla gönderiliyor?", PLAN, [30], "3 ayda bir", "3 aylık"),
    ("S08", "İl merkezi dışındaki belediyelerde sıfır atık sistemine geçiş oranı nedir?", PLAN, [16], "6 belediyenin 4'ü (yaklaşık %67; belge %75 yazıyor)", "6 4 %75"),
    ("S09", "İlde kaç tehlikesiz atık geri kazanım tesisi faaliyette?", PLAN, [20], "11 tesis", "Tehlikesiz Atık Geri Kazanım Tesisi 11"),
    ("S10", "Valilik ve belediye binalarında sıfır atık sistemi ne zaman başladı?", PLAN, [27], "2019 yılı sonunda", "2019 yılı sonunda"),
]


def _sayfa_metni() -> dict:
    metin = defaultdict(str)
    for p in json.loads((DATA / "belgeler.json").read_text(encoding="utf-8"))["parcalar"]:
        metin[(p["doc"], p["page"])] += " " + re.sub(r"\s+", " ", p["text"])
    return metin


def _sira(soru: str, belge: str, sayfalar: list[int], k: int = 3) -> int | None:
    return next((i + 1 for i, h in enumerate(search(soru, k)) if h.doc == belge and h.page in sayfalar), None)


def test_soru_seti_bicimi():
    assert len(SORULAR_YENI) == 20
    assert len({s[0] for s in SORULAR_YENI}) == 20
    assert {s[2] for s in SORULAR_YENI} == {CDR, PLAN}


@pytest.mark.parametrize("id_,soru,belge,sayfalar,cevap,kanit", SORULAR_YENI, ids=[s[0] for s in SORULAR_YENI])
def test_cevap_belirtilen_sayfada_geciyor(id_, soru, belge, sayfalar, cevap, kanit):
    metin = _sayfa_metni()
    assert any(kanit in metin[(belge, s)] for s in sayfalar), f"{id_}: '{kanit}' {belge} s.{sayfalar} içinde yok"


def test_bagimsiz_recall():
    """Ölçülen sonuç (12.12.2026): ilk 1'de 15/20, ilk 3'te 19/20.
    Iska: Y01 (il kuruluşu). 2. sırada bulunanlar: Y06, S02, S06, S09.
    Eşik ölçülen değerdir; BelgeBul değişip düşerse test kırılır."""
    siralar = {s[0]: _sira(s[1], s[2], s[3]) for s in SORULAR_YENI}
    ilk3 = [i for i, r in siralar.items() if r is not None]
    ilk1 = [i for i, r in siralar.items() if r == 1]
    assert len(ilk3) >= 19, sorted(set(siralar) - set(ilk3))
    assert len(ilk1) >= 15
