"""Kanıt kataloğu: KANITLAR satırlarında geçen etiketler.

Her kaydın ilk etiketi asıl yazımdır; sunan kod bunu kullanmalıdır. 'yer' araç çıktısındaki yoldur.
'yakin' deseni, değerin cümlede doğru anlamda kullanılıp kullanılmadığını yaklaşık olarak sınar. Ürünün gönderdiği
etiketlerin deseni burada yazmaz: api/app/agent/cumle_denetimi.py içindeki YAKIN tablosundan gelir.
"""
from app.agent.cumle_denetimi import YAKIN

KANITLAR: dict[str, dict] = {
    # tanıklar ve uzlaştırma (saha_kaniti)
    "yakalanan": {"etiket": ["motora giren metan", "sayaçtan hesaplanan, motorda yanan metan", "yakalanan metan"],
                  "yer": "reconciliation.captured_t_h"},
    "uydu": {"etiket": ["uydu ölçümlerinin medyanı", "uydunun ölçtüğü medyan kaçak"],
             "yer": "reconciliation.uncaptured_t_h"},
    "uretilen": {"etiket": ["sahada üretilen toplam metan (hesap)", "üretilen metan"],
                 "yer": "reconciliation.generated_t_h", "yakin": r"üret|oluş|çıkan|toplam"},
    "pay": {"etiket": ["yakalanan gazın payı", "üretilen gazın yakalanan bölümü"],
            "yer": "reconciliation.captured_share"},
    "kf": {"etiket": ["motorların kapasite faktörü", "kapasite faktörü"],
           "yer": "reconciliation.capacity_factor"},
    "bos": {"etiket": ["boştaki motor gücü", "boş motor kapasitesi"],
            "yer": "reconciliation.idle_mw"},
    "bos_bakim": {"etiket": ["bakım payı düşülünce boştaki motor gücü"],
                  "yer": "reconciliation.idle_mw_90", "yakin": r"boş|atıl|bakım|servis"},
    "guc": {"etiket": ["işletmedeki motor gücü", "kurulu ve çalışan motor gücü"],
            "yer": "witnesses[0].details[2]", "yakin": r"motor|makine|işletme"},
    "brut_son": {"etiket": ["son yılın brüt elektrik üretimi", "2025 brüt elektrik üretimi"],
                 "yer": "witnesses[0].details[0]", "yakin": r"üret|elektrik|santral"},
    "brut_zirve": {"etiket": ["en yüksek yıllık brüt üretim", "2023 brüt elektrik üretimi"],
                   "yer": "witnesses[0].details[1]", "yakin": r"üret|elektrik|santral|geçmiş"},
    "model": {"etiket": ["emisyon modelinin tahmini", "Climate TRACE modelinin saatlik karşılığı"],
              "yer": "witnesses[2].value", "yakin": r"model|yazılım|tahmin"},
    "kat": {"etiket": ["uydu medyanının model tahminine oranı"],
            "yer": "witnesses[2].details[1]", "yakin": r"fark|kat|model"},
    "gozlem": {"etiket": ["uydu gözlem süresi"], "yer": "", "yakin": r"uydu|gözlem|geçiş"},
    "tespit": {"etiket": ["uydunun tüy gördüğü süre"], "yer": "", "yakin": r"tüy|gör|bulut|pozitif"},
    # fiyatlama (kayip_fiyatla)
    "geri_mwh": {"etiket": ["geçmiş üretime dönüşte ek net elektrik", "2023 üretimine dönüşte ek net elektrik"],
                 "yer": "results.energy_net_mwh"},
    "geri_ptf": {"etiket": ["geçmiş üretime dönüşün net değeri, piyasa fiyatıyla", "2023 üretimine dönüşün net değeri (PTF)"],
                 "yer": "results.net_tl (ptf)"},
    "geri_yekdem": {"etiket": ["geçmiş üretime dönüşün net değeri, YEKDEM fiyatıyla", "2023 üretimine dönüşün net değeri (YEKDEM)"],
                    "yer": "results.net_tl (yekdem)"},
    "geri_co2e": {"etiket": ["geçmiş üretime dönüşte önlenebilecek emisyon (varsayım)", "önlenebilecek sera gazı (varsayım)"],
                  "yer": "results.co2e_t"},
    # plan (mudahale_sec)
    "butce": {"etiket": ["bütçe", "kullanıcının bütçesi"], "yer": "butce"},
    "plan_maliyet": {"etiket": ["seçilen planın yatırımı (varsayım)", "plan maliyeti (varsayım)"],
                     "yer": "totals.cost_tl"},
    "plan_metan": {"etiket": ["planın ek yakalayacağı metan (varsayım)", "ek yakalama (varsayım)"],
                   "yer": "totals.captured_t_h"},
    "plan_nakit_ptf": {"etiket": ["planın nakit katkısı, piyasa fiyatıyla (varsayım)"],
                       "yer": "totals.cash_ptf_tl", "yakin": r"piyasa"},
    "plan_nakit_yekdem": {"etiket": ["planın nakit katkısı, YEKDEM fiyatıyla (varsayım)"],
                          "yer": "totals.cash_yekdem_tl", "yakin": r"yekdem"},
    "plan_geri_ptf": {"etiket": ["planın geri ödeme süresi, piyasa fiyatıyla (varsayım)"],
                      "yer": "totals.payback_ptf_years"},
    "plan_geri_yekdem": {"etiket": ["planın geri ödeme süresi, YEKDEM fiyatıyla (varsayım)"],
                         "yer": "totals.payback_yekdem_years"},
    "plan_mw": {"etiket": ["planın dolduracağı motor gücü (varsayım)"], "yer": "totals.used_mw", "yakin": r"güc|kapasite|motor"},
    "kisit": {"etiket": ["planı sınırlayan etken"], "yer": "binding_constraint", "yakin": r"sınır|kısıt|engel"},
    # ölçüm (olcum_planla, belge_ara)
    "model_iklim": {"etiket": ["Climate TRACE modelinin yıllık tahmini"],
                    "yer": "model_degerleri.climate_trace"},
    "model_ysepa": {"etiket": ["YSEPA yönteminin yıllık tahmini", "YSEPA AT1 yönteminin yıllık tahmini"],
                    "yer": "model_degerleri.ysepa_at1"},
    "model_ipcc": {"etiket": ["IPCC yönteminin yıllık tahmin bandı", "IPCC Tier 1 yönteminin yıllık bandı"],
                   "yer": "model_degerleri.ipcc_alt, ipcc_ust"},
    "model_fark": {"etiket": ["en düşük ve en yüksek model tahmini arasındaki fark"], "yer": "",
                   "yakin": r"fark|ayrış"},
    "goruntuleme": {"etiket": ["uydu görüntüleme sayısı"], "yer": "witnesses[1].details[1]"},
    "atik_ay": {"etiket": ["il geneli atık miktarı (resmî belge)"], "yer": "hits[].passage"},
    "atik_yil": {"etiket": ["sahada depolanan atık (varsayım)"], "yer": "", "yakin": r"atık|çöp"},
    "kalan_gun": {"etiket": ["il kurulunun kurulması için kalan süre"], "yer": "kurul.kalan_gun"},
    # tanık durumu: değer "var", "yok" ya da "düşük güvenli"
    "tanik_sayac": {"etiket": ["sayaç tanığı"], "yer": "witnesses[0].status", "yakin": ""},
    "tanik_uydu": {"etiket": ["uydu tanığı"], "yer": "witnesses[1].status", "yakin": ""},
    "tanik_model": {"etiket": ["model tanığı"], "yer": "witnesses[2].status", "yakin": ""},
}
for _k in KANITLAR.values():
    _k.setdefault("yakin", YAKIN.get(_k["etiket"][0]))  # ürünün gönderdiği etiketlerin sözleri tek yerde durur

# Metne girmemesi gereken çeldiriciler: (etiket, değer üreten seçenekler)
CELDIRICI_EGITIM = [
    ("santralin lisans tavanı", ["52,0 MW", "30,0 MW", "12,5 MW"]),
    ("tesiste çalışan personel sayısı", ["118 kişi", "46 kişi", "73 kişi"]),
    ("sahaya giren günlük araç sayısı", ["240 araç", "96 araç", "310 araç"]),
    ("elektrik birim fiyatı", ["3.142 TL/MWh", "2.980 TL/MWh"]),
    ("motor üreticisinin etiket verimi", ["%41", "%42"]),
    ("ortalama rüzgâr hızı", ["4,2 m/s", "2,8 m/s", "5,1 m/s"]),
    ("sahanın deniz seviyesinden yüksekliği", ["340 m", "125 m", "890 m"]),
    ("yağışlı gün sayısı", ["112 gün", "87 gün"]),
    ("döviz kuru", ["51,02 TL/USD"]),
    ("sahanın ilçe merkezine uzaklığı", ["14 km", "22 km", "9 km"]),
]
CELDIRICI_TEST = [
    ("idari binanın kapalı alanı", ["650 m²", "1.200 m²"]),
    ("sızıntı suyu havuzunun hacmi", ["5.000 m³", "3.200 m³"]),
    ("çevre çitinin uzunluğu", ["4,6 km", "2,9 km"]),
    ("geçen yılki ziyaretçi sayısı", ["430 kişi", "1.150 kişi"]),
    ("sahadaki iş makinesi sayısı", ["7 makine", "12 makine"]),
]

# Ölçüm işlerinde aranacak belge sorguları (data/belgeler.json üzerinde denenmiştir)
BELGE_SORGUSU = {
    "genel": "il geneli atık miktarı ton/ay",
    "enerji": "depo gazı toplama ve enerji üretimi",
    "kurul": "il iklim değişikliği koordinasyon kurulu kuruluş süresi",
    "eylem_plani": "yerel iklim değişikliği eylem planı",
    "envanter": "sera gazı envanteri atık emisyon hesaplama yöntemi",
    "bilesim": "atık karakterizasyonu organik atık oranı",
    "tesis": "düzenli depolama sahası kapasitesi ve lot alanı",
}
