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


@pytest.mark.parametrize("istem, beklenen", [
    # tutar, aksi açıkça yazmadıkça bütçedir
    ("60 milyon TL'yle metan kaçağını durdur", 60e6), ("Kaçağı durdurmak için 60 milyon TL yeter mi?", 60e6), ("60 milyonla kaçakları durdur", 60e6),
    ("124,9 milyon TL kaybı durdurmak için 60 milyon TL yeterli mi?", 60e6), ("Maliyeti 21 milyon TL olan işi 30 milyon TL bütçeyle yap", 30e6),
    # düzeltilen tutar
    ("Bütçemiz 25 milyon TL'den 60 milyon TL'ye çıktı", 60e6), ("Bütçe 25 milyon TL değil 60 milyon TL", 60e6), ("Bütçe 30 milyon TL, pardon 60 milyon TL", 60e6),
    ("2027 bütçesi 60 milyon TL, 2026 bütçesi 40 milyon TL idi", 60e6), ("Bütçe 60 milyon TL, en fazla 10 milyon TL kuyulara", 60e6),
    # para olmayan sayı
    ("Bu metan 50 bin evin elektriğini karşılar mı?", None), ("16 milyonluk İstanbul'un çöpü için iş emri yaz", None), ("4 bin 500 kW motor boşta", None),
    ("124,9 milyon TL nasıl hesaplandı?", None),
    # bitişik ve hatalı yazım
    ("yüzelli milyon TL bütçeyle iş emri yaz", 150e6), ("40milyonTL bütçe", 40e6), ("bütce 60 miliyon tl", 60e6),
])
def test_butce_gercekci_istekler(istem, beklenen):
    assert istek.butce_tl(istem) == beklenen


@pytest.mark.parametrize("istem, beklenen", [
    ("YEKDEM fiyatıyla", "yekdem"), ("YEKDEM kullan PTF değil", "yekdem"), ("PTF yerine YEKDEM", "yekdem"), ("YEKDEM geliriyle kaç yılda çıkarırız?", "yekdem"),
    ("YEKDEM değil PTF", "ptf"), ("YEKDEM yerine PTF kullan", "ptf"), ("YEKDEM'den çıktık", "ptf"), ("YEKDEM'i hesaba katma", "ptf"),
    ("YEKDEM süremiz doldu", "ptf"), ("iş emri yaz", "ptf")])
def test_fiyat(istem, beklenen):
    assert istek.fiyat(istem) == beklenen


@pytest.mark.parametrize("beklenen, istemler", [
    ("acik", ["is emri yaz", "IS EMRI YAZ", "işemri yaz", "kacak var mi", "olcum plani yap", "Motorlar neden boş duruyor?", "Uydular ne gösteriyor?",
              "Seymen için ne yapmalıyız?", "Koku var, ne yapalım?", "Metan gazı ne ölçüde zararlı", "Çöplükten gelen kokuya ne yapalım?"]),
    ("belirsiz", ["En hızlı geri dönen işler hangileri?", "Kuyuları mı artıralım?", "40 milyon TL var", "Kurul toplantısına kadar ne yapmalıyız?"]),
    ("disi", ["Bana şiir yaz", "Motorlar hakkında şiir yaz", "Midemde gaz var", "Çöp adam çiz", "30 bin liraya telefon öner", "Zararlı yazılım yaz",
              "Elektrik faturam çok geldi", "2053'te ne olacak?", "Bu ödevi nasıl yaparım?", "Yaşın kaç?", "Seymen kelimesinin kökeni nereden geliyor?"]),
])
def test_konu(beklenen, istemler):
    assert {i: istek.konu(i, "seymen") for i in istemler} == dict.fromkeys(istemler, beklenen)


@pytest.mark.parametrize("saha, istem, baska", [
    ("seymen", "Karabük merkezde metan kaçağı mevcut, çözüm önerin nedir", "Karabük"), ("seymen", "Karabük durumu nasıl", "Karabük"),
    ("seymen", "Karabük iş emri yaz", "Karabük"), ("seymen", "Karabük'te sızıntı var mı?", "Karabük"), ("seymen", "Karabük'teki çöplük için iş emri yaz", "Karabük"),
    ("seymen", "Antep çöp sahası için iş emri yaz", "Antep"), ("seymen", "eskisehir icin is emri yaz", "Eskişehir"),
    ("seymen", "Komurcuoda icin is emri yaz", "Kömürcüoda"), ("seymen", "İstanbul Odayeri'nde kaçak var mı?", "Odayeri"),
    ("karabuk", "İzmir'de metan kaçağı var mı?", "İzmir"), ("karabuk", "Zonguldak'taki saha için iş emri yaz", "Zonguldak"),
    ("seymen", "Karabük'teki yarışma için metan iş emri yaz", None), ("seymen", "Karabük'teyiz, İstanbul için iş emri yaz", None),
    ("seymen", "Antalya'daki COP31 için metan iş emri yaz", None), ("seymen", "Ankara'ya gönderilecek metan iş emrini yaz", None),
    ("seymen", "Seymen ile Karabük'ü karşılaştır", None), ("karabuk", "Zonguldak'tan gelen çöp için ölçüm planı yap", None),
    ("seymen", "Kaçağa karşı saha için iş emri yaz", None), ("seymen", "kacaga karsi saha icin is emri yaz", None),
    ("seymen", "Çarşamba günü sahaya gidiyoruz", None), ("seymen", "Aydınlatma ve gaz hattı için iş emri", None),
])
def test_baska_saha(saha, istem, baska):
    aciklama = istek.baska_saha(istem, saha)
    assert (aciklama is None) if baska is None else baska in (aciklama or "")


@pytest.mark.parametrize("istem, yer", [
    ("Karabük Kardemirde metan gazı kaçağı mevcut çözüm önerin nedir", "Kardemirde"), ("Fabrikamızda gaz kaçağı var", "Fabrikamızda"),
    ("Çöp sahasının yanındaki fabrikaya elektrik satalım", None), ("Seymen için iş emri yaz", None)])
def test_cop_sahasi_olmayan_yer(istem, yer):
    cevap = istek.baska_tesis(istem)
    assert (cevap is None) if yer is None else f"({yer})" in cevap and "112" in cevap


@pytest.mark.parametrize("istem", ["Evimde doğal gaz kokusu var", "Kombi gaz kaçırıyor", "Apartmanın bodrumunda gaz kokusu var", "mutfakta gaz kokuyor"])
def test_evdeki_gaz_kacagi_acil_cevap_alir(istem):
    cevap = istek.baska_tesis(istem)
    assert "187" in cevap and "vanayı kapatıp" in cevap and "çevre müdürlüğü" not in cevap
