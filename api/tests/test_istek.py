"""İsteği dil modeli olmadan okumak: bütçe, konu, başka saha."""
import pytest

from app.agent import istek


@pytest.mark.parametrize("istem, beklenen", [
    # yazım biçimleri
    ("2027 bütçesi 25 milyon TL", 25e6), ("1.500.000 TL ile plan yap", 1.5e6), ("60 milyon bütçeyle", 60e6), ("Bütçemiz 40 Milyon TL", 40e6),
    ("BÜTÇEMİZ 60 MİLYON TL, İŞ EMRİ YAZ", 60e6), ("Bütçe 40.000.000", 40e6), ("40 milyonluk bütçe", 40e6), ("40 mn TL", 40e6),
    ("40M TL", 40e6), ("₺40.000.000", 40e6), ("kırk milyon TL bütçe", 40e6), ("butcemiz 30 milyon lira", 30e6),
    ("15 milyon 500 bin TL bütçeyle", 15.5e6), ("Bütçe 40 000 000 TL", 40e6), ("Bütçe 1 TL", 1), ("Bütçemiz 20-25 milyon TL", 25e6),
    ("Bütçemiz 20 milyon TL ile 30 milyon TL arasında", 30e6), ("En az 10 milyon, en çok 35 milyon TL harcarız", 35e6),
    # kayıp, gelir ve geçen yılın tutarı bütçe değildir
    ("Yılda 500 milyon TL kaçan değeri çıkar, bütçe 40 milyon TL", 40e6), ("Yıllık kayıp 125 milyon TL, bütçe olarak 40 milyon TL ayırdık", 40e6),
    ("Yıllık kayıp 125 milyon TL bütçe ise 40 milyon TL", 40e6), ("40 milyon TL bütçeyle yıllık 125 milyon TL kaybı azalt", 40e6),
    ("Geçen yılın bütçesi 20 milyon TL'ydi, bu yılın bütçesi 40 milyon TL", 40e6), ("Yıllık kaybımız 124,9 milyon TL, iş emri yaz", None),
    ("Yılda 124,9 milyon TL kaçıyor, iş emri yaz", None), ("Yılda 500 milyon TL! Bu kaybı nasıl durdururuz?", None),
    ("Yılda 500 milyon TL kayıp yaz", None), ("20 milyon TL'lik kazanç tablosu çıkar", None), ("Komşu belediye 60 milyon TL harcamış", None),
    # aynı sözler bütçenin yanında da geçebilir
    ("2027 için 100 milyon TL ayırdık. Metan kaybını azaltacak işi yaz", 100e6), ("15 milyon TL ile en kazançlı iş hangisi?", 15e6),
    ("50 milyon TL ile en çok gelir getiren işi seç", 50e6), ("Seymen'de kaçan metanın bedelini çıkar ve 60 milyon TL bütçeyle iş emri yaz", 60e6),
    # tutar olmayan sayılar
    ("Bütçe 1 milyon dolar", None), ("2027 planı", None), ("12.12.2026 tarihli iş emri yaz", None), ("217.732 MWh üretimi kontrol et", None),
    ("200 bin ton atık var, bütçe 45 milyon TL", 45e6),
])
def test_butce(istem, beklenen):
    assert istek.butce_tl(istem) == beklenen


@pytest.mark.parametrize("istem", [
    "is emri yaz", "IS EMRI YAZ", "kacak var mi", "olcum plani yap", "Motorlar neden boş duruyor?", "Dolgu sahasının gazı nereye gidiyor?",
    "Çöplükten gelen kokuya ne yapalım?"])
def test_konu_icinde(istem):
    assert not istek.konu_gecmiyor(istem)


@pytest.mark.parametrize("istem", [
    "Bana şiir yaz", "Telefonumu kaybettim, nasıl bulurum?", "Kayısı reçeli tarifi verir misin?", "Elektrik faturam çok geldi",
    "Uydu kanallarını ayarla", "Gazeteye köşe yazısı yaz", "Bütçem kısıtlı, tatil önerir misin?", "Pratik yemek tarifleri"])
def test_konu_disinda(istem):
    assert istek.konu_gecmiyor(istem)


@pytest.mark.parametrize("istem, beklenen", [
    ("2053'te ne olacak?", True), ("Bu ödevi nasıl yaparım?", True), ("Yaşın kaç?", True), ("Kuyuları mı artıralım?", False),
    ("Kurul toplantısına kadar ne yapmalıyız?", False), ("En hızlı geri dönen işler hangileri?", False), ("40 milyon TL var", False)])
def test_tumuyle_ilgisiz(istem, beklenen):
    assert istek.tumuyle_ilgisiz(istem) == beklenen


@pytest.mark.parametrize("saha, istem, baska", [
    ("seymen", "Antep çöp sahası için iş emri yaz", "Antep"), ("seymen", "eskisehir icin is emri yaz", "Eskişehir"),
    ("seymen", "Komurcuoda icin is emri yaz", "Kömürcüoda"), ("seymen", "İstanbul Odayeri'nde kaçak var mı?", "Odayeri"),
    ("karabuk", "İzmir'de metan kaçağı var mı?", "İzmir"), ("karabuk", "Zonguldak'taki saha için iş emri yaz", "Zonguldak"),
    ("seymen", "Karabük'teki jüri için iş emri yaz", None), ("seymen", "Karabük'teyiz, İstanbul için iş emri yaz", None),
    ("seymen", "Ankara'daki Bakanlığa gönderilecek iş emrini hazırla", None), ("seymen", "Seymen ile Karabük'ü karşılaştır", None),
    ("karabuk", "Zonguldak'tan gelen atık için ölçüm planı yap", None), ("seymen", "Kaçağa karşı saha için iş emri yaz", None),
    ("seymen", "kacaga karsi saha icin is emri yaz", None), ("seymen", "Çarşamba günü sahaya gidiyoruz", None),
    ("seymen", "Aydınlatma ve gaz hattı için iş emri", None),
])
def test_baska_saha(saha, istem, baska):
    aciklama = istek.baska_saha(istem, saha)
    assert (aciklama is None) if baska is None else baska in (aciklama or "")
