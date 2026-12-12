"""İş emri cümle kalıpları: TEST. Eğitimde kullanılmaz. Yazım kuralları yaz_egitim.py başındadır."""

BASLIK = {
    "yakalama": [
        "{saha}: kayıp metanın geri kazanımı için saha çalışması",
        "Çöp gazını elektriğe dönüştürme önceliği: {saha}",
        "{saha} – yeni kuyu açma ve kollektör döşeme taslağı",
        "{saha}: atıl kalan türbin ve motorlar için yakıt temini",
        "Toplanamayan gaz için eylem taslağı: {saha}",
        "{saha} sahası adına metan giderme önerisi",
        "{saha}: sızan gazın şebekeye kazandırılması",
        "Enerji kaybını durdurma iş emri: {saha}",
    ],
    "olcum": [
        "{saha}: karar vermeden önce veri toplama görevi",
        "Saha incelemesi gerekiyor: {saha}",
        "{saha} – tanıklar tamamlanana kadar ölçüm görevi",
        "Emisyon verisini güçlendirme taslağı: {saha}",
        "{saha}: gaz ölçüm ekibi görevlendirme",
        "Bilgi boşluklarını kapatma görevi – {saha}",
        "{saha}: yerinde tarama ve sayaç kaydı isteme",
    ],
}

OZET_YAKALAMA = {
    "iki_akis": [
        "Çöp gazının {yakalanan} kadarını motorlar tüketiyor, uyduya yansıyan sızıntının medyanı ise {uydu}",
        "Sayaçtan okunan akış {yakalanan}, gökyüzünden okunan sızıntı {uydu}",
        "{saha} santralinin yaktığı gaz {yakalanan}; uzaydan seçilen sızıntının ortancası {uydu}",
        "Bir tarafta santralin yaktığı {yakalanan}, öbür tarafta uydunun yakaladığı {uydu} sızıntı duruyor",
    ],
    "uydu": [
        "Uydudan bakıldığında {saha} çevresinde {uydu} büyüklüğünde sızıntı (görünüyor|beliriyor)",
        "Uzaydan yapılan taramalarda {saha} sızıntısının ortancası {uydu} çıktı",
    ],
    "sayac": [
        "{saha} santralinin yaktığı gaz {yakalanan}, bu bilgi sayaç okumasına dayanıyor",
        "Sayaç okumasından santralde tüketilen gaz {yakalanan} bulundu",
    ],
}
OZET_YAKALAMA_2 = {
    "plan": [
        "Taslaktaki yatırım {plan_maliyet} olup karşılığında {plan_metan} metanın daha tutulması umuluyor (varsayım)",
        "Listeye alınan işler {plan_maliyet} bedelle {plan_metan} fazladan gaz kazandırabilir (varsayım)",
        "Yeni kuyu ve kollektörlerin bedeli {plan_maliyet}, umulan katkısı {plan_metan} (varsayım)",
    ],
    "plan_tek": [
        "Listedeki işlerden umulan katkı {plan_metan} (varsayım)",
        "Listedeki işlerin bedeli {plan_maliyet} (varsayım)",
        "Harcama üst sınırı olarak {butce} kaynak ayrıldı",
        "Harcanan paranın [fiyat] {plan_geri} sonunda çıkması öngörülüyor (varsayım)",
        "Kasaya [fiyat] {plan_nakit} girmesi umuluyor (varsayım)",
        "Yeni gaz {plan_mw} makine gücünü döndürebilir (varsayım)",
    ],
    "genel": [
        "Kaybedilen üretim geri gelirse [fiyat] {geri_tl} net kazanç doğar",
        "Yeni kuyu ve kollektör döşenerek sızıntının küçültülmesi amaçlanıyor",
        "Santralin eski temposuna kavuşması {geri_mwh} fazladan elektrik sağlar",
        "Bunun iklime yararı {geri_co2e} dolayında tahmin ediliyor (varsayım)",
    ],
}
OZET_OLCUM = [
    "[eksik], dolayısıyla {saha} hakkında kayıp gaz miktarı söylenemez",
    "{saha} incelemesinde [eksik]; ekiplerin önce sahaya çıkması gerekiyor",
    "Kayıp gaz hesabı için erken; {saha} cephesinde [eksik]",
    "Sağlıklı bir sonuca varılamadı, zira [eksik]",
]
OZET_OLCUM_2 = {
    "adim": [
        "Aşağıdaki saha işleri bitince dosya yeniden ele alınacak",
        "Varsayımla ilerlemek yerine yerinde veri alınması daha doğru olur",
        "Ekipler sahadan dönmeden rakam verilmeyecek",
    ],
    "rakamli": [
        "Kâğıt üzerindeki yöntemlerin {model_fark} ayrışması da bu ihtiyacı doğruluyor",
        "Hesap yöntemleri {model_iklim} ile {model_ysepa} gibi uzak sonuçlar üretiyor",
    ],
}
EKSIK_CUMLE = {
    "yok": [
        "[yok] bilgisi elimizde yok",
        "[yok] ayağı eksik kalmış durumda",
        "[yok] tarafında kullanılabilir kayıt yok",
    ],
    "zayif": [
        "[zayif] bilgisi düşük güven veriyor",
        "[zayif] sonucu zayıf bir kanıt",
    ],
    "ikisi": [
        "[yok] bilgisi elimizde yok, [zayif] sonucuna güven de düşük",
        "[yok] tarafında kullanılabilir kayıt yok, [zayif] sonucu da zayıf bir kanıt",
        "[yok] ayağı eksik kalmış, [zayif] bilgisine güven düşük",
    ],
}

GEREKCE_YAKALAMA = {
    "sayac": [
        "Santralin elektrik sayacı, {yakalanan} çöp gazının işe yaradığını ortaya koyuyor",
        "Boru hattıyla motora varan miktar sayaç hesabında {yakalanan} çıkıyor",
        "Enerjiye dönüşen gazın büyüklüğü {yakalanan}; dayanağı sayaç okumasıdır",
    ],
    "uydu": [
        "Uydunun yakaladığı bulutların ortanca büyüklüğü {uydu}; her biri kısa bir ana ait görüntüdür",
        "Örtü ve şevlerden sızdığı düşünülen gaz uyduda {uydu} olarak ölçüldü",
        "Uzaydan yapılan ölçüm {uydu} sızıntı bildiriyor, bu sonuç bütün yıla genellenemez",
        "Uydu bulgusuna göre {uydu} gaz borulara hiç girmiyor",
    ],
    "sayac_uydu": [
        "Motorların yaktığı {yakalanan} ile uydunun sızıntı olarak bildirdiği {uydu} aynı sahanın iki ayrı gaz yoludur",
        "Sayaç tarafında {yakalanan}, uydu tarafında {uydu} okunuyor; biri kazanılan, öbürü kaybedilen gaz",
    ],
    "pay": [
        "Çöpten çıkan {uretilen} gazın motorlara varan bölümü {pay}",
        "Toplama başarısı {pay} ile sınırlı; kuyu ağı büyüdükçe bu oran yükselebilir",
        "Gazın {pay} kadarı tutulabiliyor, bu da yeni kollektörler için alan bırakıyor",
        "{saha} gazının {pay} kadarını elektriğe çevirebiliyor, geri kalanı sistemden kaçıyor",
    ],
    "gozlem_tekrar": [
        "Sızıntı bir kerelik değil: uydunun izlediği {gozlem} içinden {tespit} pozitif çıktı",
    ],
    "gozlem": [
        "Uydu geçişlerinde {gozlem} incelendi, gaz bulutu seçilen geçişler {tespit} tutuyor",
    ],
    "model": [
        "Kâğıt üzerindeki model {model} derken uydu gözü {uydu} okudu; öncelik gözleme verildi",
        "Uydu okumasını model sonucuna bölünce {kat} çıkıyor, model bu saha için iyimser kalmış olabilir",
        "Yazılımın tahmin ettiği {model} değeri yalnızca karşılaştırma için alındı",
    ],
    "uretim": [
        "Santral en parlak yılında {brut_zirve} elektrik vermişti, son kayıt {brut_son}",
        "Üretim grafiği aşağı yönlü; tepe noktası {brut_zirve}, bugünkü değer {brut_son}",
        "Brüt elektrik {brut_son} seviyesine düştü, oysa aynı tesis {brut_zirve} görmüştü",
    ],
    "kf": [
        "Motor parkı {kf} dolulukta çalışabiliyor; sıkıntı makinede değil yakıtta görünüyor",
        "Santraldeki {guc} makine parkından {kf} oranında yararlanılıyor",
    ],
    "bos": [
        "Atıl duran {bos} makine gücü, bulunacak her ek gazı elektriğe çevirmeye hazır",
        "Makine yatırımına gerek görünmüyor; {bos} güç zaten atıl",
        "Servis payı çıkarılınca geriye {bos_bakim} atıl motor gücü kalıyor",
    ],
    "kf_bos": [
        "Doluluk {kf}, atıl güç {bos}: santral daha fazla yakıtı kaldırabilir",
        "Makinelerin {kf} dolulukta kalması, {bos} gücün atıl durması demek",
        "Santral {kf} doluluğa ulaşabiliyor ve {bos} gücündeki motorlar yakıt bekliyor",
    ],
    "geri_mwh": [
        "Santral eski temposunu yakalarsa şebekeye {geri_mwh} fazladan enerji verilebilir",
        "Kaybolan üretimin büyüklüğü {geri_mwh} net enerji",
    ],
    "geri_tl": [
        "Kaybolan üretimin parasal karşılığı [fiyat] {geri_tl}",
        "Giderler çıkınca bu elektriğin [fiyat] getirisi {geri_tl} ediyor",
        "Satış yolu önemli: piyasa fiyatıyla {geri_ptf}, YEKDEM fiyatıyla ise {geri_yekdem} getiri çıkıyor",
    ],
    "geri_mwh_tl": [
        "Kayıp üretim {geri_mwh} enerjiye, [fiyat] {geri_tl} getiriye karşılık geliyor",
        "Santralin eski temposu şebekeye {geri_mwh} fazladan enerji, kasaya [fiyat] {geri_tl} bırakır",
    ],
    "geri_co2e": [
        "Havaya gitmesi önlenecek gazın iklim yükü {geri_co2e} (varsayım)",
        "Sera gazı yönünden beklenen yarar {geri_co2e}; gazın başka türlü tutulamayacağı varsayım olarak alındı",
    ],
    "plan": [
        "Listeye giren işlerin bedeli {plan_maliyet}, umulan katkı {plan_metan} (varsayım)",
        "Ayrılan {butce} kaynakla {plan_metan} gazın daha borulara alınması öngörülüyor (varsayım)",
        "Harcama {plan_maliyet} düzeyinde kalıyor ve ayrılan {butce} sınırını aşmıyor; tutarlar varsayımdır",
    ],
    "butce_plan": [
        "Harcama {plan_maliyet}, kaynak {butce}; para [fiyat] {plan_geri} sonunda çıkıyor (varsayım)",
        "Eldeki {butce} kaynağın {plan_maliyet} dilimi harcanıyor ve bu para [fiyat] {plan_geri} sonra kasaya dönmüş oluyor (varsayım)",
    ],
    "butce_tut": [
        "Eldeki {butce} kaynağa karşılık listenin bedeli {plan_maliyet} (varsayım)",
    ],
    "plan_para": [
        "Bu harcama [fiyat] {plan_geri} sonunda kendini çıkarıyor (varsayım)",
        "İşler bitince kasaya [fiyat] {plan_nakit} girmesi umuluyor (varsayım)",
    ],
    "plan_guc": [
        "Yeni gaz {plan_mw} makine gücünü döndürmeye yetiyor, atıl kapasite buna elverişli (varsayım)",
    ],
    "kisit": [
        "Listenin daha da uzamasını engelleyen şey {kisit}",
        "Seçimi belirleyen sınır {kisit} oldu",
    ],
    "uyari": [
        "Uydu fotoğraf gibidir, bir anı gösterir; yıl toplamı diye okunmamalı",
        "Belge taslak niteliğindedir, imza yetkili amirindir",
    ],
    "uyari_plan": [
        "İhaleye çıkmadan fiyat araştırması ve deneme alanı önerilir",
        "Bedeller piyasadan fiyat alınana kadar kaba bir öngörüdür",
    ],
    "sayac_yok": [
        "Santralden sayaç dökümü gelmedi ve veri eksik; kazanılan gaz bu yüzden yazılamadı",
        "Sayaç bilgisi yok, işletmeciden aylık üretim dökümü istenecek",
    ],
    "uydu_yok": [
        "Uydu bilgisi yok; sızıntı noktaları yürüyerek ya da insansız araçla aranmalı",
    ],
    "model_yok": [
        "Model bilgisi yok fakat gözleme dayanan diğer kanıtlar yeterli görülüyor",
    ],
    "model_zayif": [
        "Model sonucuna güven düşük, gözleme dayanan diğer kanıtlar öne alındı",
    ],
}

GEREKCE_OLCUM = {
    "sayac_yok": [
        "Santral ya da baca tarafından gelmiş bir sayaç dökümü yok, kazanılan gaz karanlıkta kalıyor",
        "İşletmeciden sayaç dökümü alınmalı; bu bilgi eksik olduğu sürece tablo yarım kalır",
        "Sayaç ayağı eksik, ilk yazışma tesis işletmecisiyle yapılmalı",
    ],
    "sayac_zayif": [
        "Sayaç dökümüne güven düşük; cihaz ayarı yerinde kontrol edilmeli",
    ],
    "uydu_yok": [
        "Uydu arşivi bu saha için boş ve gözlem eksik; sessizlik temiz olduğunu kanıtlamaz",
        "Gökyüzünden alınmış kayıt yok, uydu yerine drone uçuşu düşünülebilir",
        "Uydu ayağı eksik olduğu için sızıntının nereden çıktığı söylenemiyor",
    ],
    "uydu_zayif": [
        "Uydu görüntüsüne güven düşük, açık havada çekilmiş yeni kare gerekli",
    ],
    "model_yok": [
        "Model kurulamıyor, zira tonaj ve yaş bilgisi eksik",
    ],
    "model_zayif": [
        "Model sonucu zayıf bir kanıt; yerel tartım verisi girilmeden kullanılmamalı",
        "Yazılım tahminine güven düşük, model saha koşullarını tanımıyor",
    ],
    "model_zayif_rakam": [
        "Yazılım sonuçlarına güven düşük; model hesapları Climate TRACE için {model_iklim}, YSEPA için {model_ysepa}",
        "Model sonucu zayıf bir kanıt, zira IPCC yaklaşımı {model_ipcc} kadar açık bir aralık bırakıyor",
        "Model bilgisi düşük güven veriyor, Climate TRACE hesabı {model_iklim} yerinde sınanmış değil",
        "Model bilgisine güven düşük; Bakanlığın YSEPA aracı {model_ysepa} bulmuş",
    ],
    "modeller": [
        "Aynı saha için Climate TRACE {model_iklim}, Bakanlığın YSEPA aracı {model_ysepa} sonucuna varıyor",
        "IPCC yaklaşımı {model_ipcc} gibi geniş bir aralık bırakıyor",
        "Yazılımların en düşük sonucu {model_iklim} ve sahada sınanmış değil",
    ],
    "model_fark": [
        "Hesap yöntemleri {model_fark} ayrışıyor; hangisinin doğru olduğunu saha verisi gösterecek",
        "Sonuçların {model_fark} ayrışması, masa başı tahminin sınırını ortaya koyuyor",
    ],
    "goruntuleme": [
        "Uydu buraya şimdiye dek {goruntuleme} yapmış, bu kadar az kayıtla sonuca varılamaz",
    ],
    "atik_ay": [
        "İlde toplanan çöp resmî kayıtta {atik_ay} görünüyor ve modele girdi olabilir",
        "Bakanlık belgesi ildeki çöp için {atik_ay} diyor, bu sahanın payı tartım fişlerinden çıkarılmalı",
    ],
    "atik_yil": [
        "Sahaya gömülen çöp için {atik_yil} varsayımı var, tartım fişleriyle karşılaştırılmalı",
    ],
    "kurul": [
        "İl kurulunun kuruluş takviminde {kalan_gun} kaldığından saha ekibi bir an önce görevlendirilmeli",
        "Takvim sıkışık: kurul için {kalan_gun} var ve dosyanın ölçümle gitmesi yerinde olur",
    ],
    "uydu_tek": [
        "Tek somut bulgu uydunun okuduğu {uydu}; kısa bir ana ait olduğu unutulmamalı",
        "Uydu {uydu} sızıntı bildirdi, bunun yerden de doğrulanması gerekiyor",
    ],
    "sayac_tek": [
        "Motorların {yakalanan} gaz yaktığı sayaçtan biliniyor fakat sızıntı tarafı boş",
        "Santral {brut_son} elektrik vermiş, bu sayaç bilgisi sızıntıyı açıklamaya yetmez",
    ],
    "neden": [
        "Bir tek kanıtla harcama kararı almak sağlıklı olmaz",
        "Kanıtlar tamamlanmadan kayıp miktarı söylemek okuru yanıltır",
    ],
    "adim": [
        "Ekip, rüzgârın sakin olduğu bir günde kamera ile şevleri ve kuyu başlarını taramalı",
        "Baca ve boru hattına debi ölçen cihaz konması değerlendirilmeli",
        "Tartım fişleri ile dolgu planları belediye arşivinden çıkarılmalı",
    ],
}
