"""Saha adları. Gerçek adlar data/sites.json'dan; uydurma adlar gerçek bir tesise ait değildir."""

# Ürünün ayrıntılı kanıt taşıyan iki sahası. Eğitimde, doğrulamada ve üretilmiş testte adları hiç geçmez;
# gerçek istemleri yalnızca test_urun.jsonl içindedir.
URUN_SAHALARI = {"seymen": "Seymen", "karabuk": "Karabük"}

# Kimlik -> kısa ad. Test sahaları eğitimde hiç geçmez.
GERCEK_EGITIM = {
    "komurcuoda": "Kömürcüoda", "yenikent": "Yenikent", "harmandali": "Harmandalı",
    "izaydas": "İZAYDAŞ", "odayeri": "Odayeri", "sofulu": "Sofulu", "kizilli": "Kızıllı", "konya-karatay": "Karatay",
    "kayseri-bogazkopru": "Boğazköprü", "kayseri-molu": "Molu", "manisa-yunusemre": "Uzunburun",
    "nigde-merkez": "Niğde Merkez", "denizli": "Denizli", "aydin-kusadasi": "Kuşadası", "samsun-ilkadim": "İlkadım",
    "batman-merkez": "Batman Merkez",
}
GERCEK_TEST = {
    "ankara-bati": "Gökler", "mamak": "Mamak", "eskisehir-odunpazari": "Odunpazarı", "gaziantep-oguzeli": "Oğuzeli",
    "mardin-yesilli": "Yeşilli", "elazig-merkez": "Çöteli", "samsun-carsamba": "Çarşamba",
    "kahramanmaras-onikisubat": "Onikişubat",
}

UYDURMA_EGITIM = [
    "Ardıçbaşı", "Yelkovantepe", "Gülpınar Yolu", "Çakmaklıdüz", "Sarıkayalık", "Dereüstü", "Kavaklıbağ", "Üçoluk",
    "İncirardı", "Şahinkonak", "Tuzlubel", "Ortaçayır", "Göğemlik", "Çatalbayır", "Ilgınaltı", "Balpınarı",
]
UYDURMA_TEST = [
    "Menekşeli Sırt", "Bozkuyu", "Zeytinaltı", "Pelitdüzü", "Öküzgözü Mevkii", "Yağmurkaya", "Cevizdibi", "Hüyükardı",
]
TUR_EGITIM = ["Katı Atık Sahası", "Düzenli Depolama Tesisi", "Çöp Sahası", "Atık Bertaraf Tesisi", "Depolama Sahası"]
TUR_TEST = ["Entegre Atık Yönetim Merkezi", "Çöp Döküm Alanı", "Katı Atık Birliği Sahası"]
