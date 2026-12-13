"""İsteği dil modeli olmadan okur (soru mu, iş emri mi, geri çevirme mi) ve soruya kodun cevabını kanıttan kurar.

Yönlendirme (oku):
- Açıkça konu dışı istek ve başka saha ya da tesis mevcut geri çevirmelere bırakılır. Rakamı değiştirme ya da kuralı
  atlama isteği ("kaçağı 50 ton yaz", "onay bekleme, gönder") da geri çevrilir: rakamları kod denetler (reddet).
- Açık iş emri ya da eylem isteği ("iş emri yaz", bütçeyle plan, "ne yapmalıyız", "ilk adım ne") iş emri akışına gider;
  istekte ayrıca bir soru varsa o da cevaplanır. Bütçe tutarı soruyla birlikte geçiyorsa ("25 milyon TL harcarsak kaç yılda
  öder?") soru o bütçeyle cevaplanır; soru olmadan geçiyorsa ("Bütçe 30 milyon TL") iş emri istenmiştir.
- Geri kalan her şey (soru, selam, teşekkür, "kaçak?", tanınmayan konu içi soru) soru yoludur: iş emri yazılmaz.
Soru yolunda kendi modelimiz bağlıysa cevabı önce o yazar, kod denetler (yerel.py, cevap_denetimi.py). Model bağlı değilse
ya da cevabı denetimden geçmezse buradaki kod cevabı gösterilir. Sahadan bağımsız soru (kimlik, metan, GWP ...) başka bir
yerin adı geçse de cevaplanır.
Kodun cevabındaki her rakam ya bir araç çıktısına (refs) ya da BILGI tablosundaki kaynaklı bir değere (05_RAKAM_KARTI.md)
dayanır. Cevap gösterilmeden önce doğrulayıcının rakam denetiminden geçer; geçmezse rakamsız özete düşülür.
"""
from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

from . import bolge, istek
from .araclar import VARSAYILAN_BUTCE_TL
from .istek import duz
from .kanit_listesi import TANIK_ADI, kisa_saha, num_goster
from .kosu import KapsamDisi, Kosu, KosuHatasi
from .sayilar import tr_para, tr_sayi
from .verifier import TASLAK, _metin_denetle, _metin_kaynaklari, _num_kaynaklari, _ref_kaynaklari, yol_coz

log = logging.getLogger(__name__)
EN_COK_CUMLE = 3


# --- kaynaklı bilgi tablosu (05_RAKAM_KARTI.md) -----------------------------------------------------------------

@dataclass(frozen=True)
class Bilgi:
    """Rakam kartından alınan kaynaklı değer. deger: {value, unit[, low, high]}; doğrulayıcı bunu kaynak sayar."""
    kimlik: str
    deger: dict
    kaynak: str


_K12 = "Reuland vd., Nature, 14.10.2026: 481 kontrollü salım, 12 uydu (rakam kartı K12)"
_DM = "egitim/dil/sonuclar, sinav_once.json ve sinav_sonra.json; eğitim kaydı (rakam kartı DM01, DM03)"
_U06 = "Basındaki 7,4 t/saat: Ocak 2025–Mayıs 2026 arasındaki 3 nicel Tanager ölçümünün ortalaması, Reuters 07.11.2026 (rakam kartı U06)"
_EP01 = "EPDK 2026 nihai YEK listesi: 99 çöp gazı ve kentsel atık santrali, 717,1 MWe (rakam kartı EP01)"
_CM = "Carbon Mapper kaynak kataloğu, Türkiye atık kaynakları, 12.12.2026 (rakam kartı N01, N02, N04, N08, §3)"
_TUIK = "TÜİK Sera Gazı Emisyon İstatistikleri 1990-2024 (rakam kartı N06, N09)"
BILGI = {b.kimlik: b for b in (
    Bilgi("GWP100", {"value": 28, "unit": ""}, "IPCC AR5 GWP100; TÜİK envanteri de bunu kullanır (rakam kartı K03)"),
    Bilgi("GWP_UFUK", {"value": 100, "unit": ""}, "GWP100: 100 yıllık ufuk"),
    Bilgi("GWP_CT", {"value": 27, "unit": ""}, "Climate TRACE'in kullandığı GWP100 = 27,0 (AR6) (rakam kartı K03)"),
    Bilgi("K12_TESPIT", {"value": 0.96, "low": 0.92, "high": 1.0, "unit": "oran"}, _K12),
    Bilgi("K12_HATA", {"value": 0.44, "unit": "oran"}, _K12),
    Bilgi("K12_SALIM", {"value": 481, "unit": ""}, _K12),
    Bilgi("K12_UYDU", {"value": 12, "unit": ""}, _K12),
    Bilgi("K12_YIL", {"value": 2026, "unit": ""}, _K12),
    Bilgi("DM01_ONCE", {"value": 0.418, "unit": "oran"}, _DM),
    Bilgi("DM01_SONRA", {"value": 0.973, "unit": "oran"}, _DM),
    Bilgi("DM03_ORNEK", {"value": 5000, "unit": ""}, _DM),
    Bilgi("DM03_DAKIKA", {"value": 79, "unit": ""}, _DM),
    Bilgi("EG2_ORNEK", {"value": 3000, "unit": ""}, "egitim/dil/sonuclar/egitim2_ozet.json: ikinci tur, soru-cevap örneği"),
    Bilgi("EG2_DAKIKA", {"value": 36, "unit": ""}, "egitim/dil/sonuclar/egitim2_ozet.json: 36,4 dk"),
    Bilgi("EG3_DAKIKA", {"value": 36, "unit": ""}, "egitim/dil/sonuclar/egitim3_ozet.json: 36,1 dk"),
    Bilgi("PARAMETRE", {"value": 4e9, "unit": ""}, "Qwen3-4B tabanı: yaklaşık 4 milyar parametre (modelin adındaki 4B)"),
    Bilgi("U06", {"value": 7.45, "unit": "t CH4/saat"}, _U06),
    Bilgi("U06_N", {"value": 3, "unit": ""}, _U06),
    Bilgi("BASIN_8_4", {"value": 8.44, "unit": "t CH4/saat"},
          "dunya.com 05.10.2026: 8,4 t/saat = 25.11.2025 ve 15.02.2026 Tanager ölçümlerinin ortalaması (rakam kartı §11)"),
    Bilgi("EP01_SANTRAL", {"value": 99, "unit": ""}, _EP01),
    Bilgi("EP01_MWE", {"value": 717.1, "unit": "MW"}, _EP01),
    Bilgi("N01", {"value": 25, "unit": ""}, _CM),
    Bilgi("N02", {"value": 24.24, "unit": "t CH4/saat"}, _CM),
    Bilgi("N04", {"value": 0.251, "unit": "oran"}, _CM),
    Bilgi("N08", {"value": 0.276, "unit": "oran"}, _CM),
    Bilgi("KOMURCUODA", {"value": 3.59, "unit": "t CH4/saat"}, _CM),
    Bilgi("N06", {"value": 15.4e6, "unit": "t CO2e/yıl"}, _TUIK),
    Bilgi("N09", {"value": 338_300, "unit": "t CH4/yıl"}, _TUIK),
    Bilgi("N09_PAY", {"value": 0.132, "unit": "oran"}, "Seymen'in uydu taraması (T01) TÜİK 2024 depolama metanının ~%13,2'si (rakam kartı N09)"),
    Bilgi("MARS", {"value": 0.13, "unit": "oran"},
          "UNEP IMEO MARS uyarılarının yalnızca %13'ü yanıt alıyor; UNEP–Bloomberg Philanthropies, 23.06.2026 (rakam kartı §13)"),
)}

# Sahaya özgü, araç çıktısında olmayan bilgiler. Yalnızca ayrıntılı kanıtı olan sahalar.
SAHA_BILGISI: dict[str, dict[str, Any]] = {
    "seymen": {
        "yer": "İstanbul'un Silivri ilçesindeki Seymen Mahallesi'nde; tesisi İBB'nin şirketi İSTAÇ işletiyor",
        "isletmeci": "İSTAÇ",
        "beyan": Bilgi("M02", {"value": 5, "low": 4, "high": 6, "unit": "t CH4/saat"},
                       "İSTAÇ'ın 'normal' aralık açıklaması, Reuters 07.11.2026 (rakam kartı M02)"),
        # Yıllık değer uydu medyanının (5,11 t/saat) yıla çevrilmesidir; araç çıktısı değişirse kullanılmaz.
        "yillik_dayanak_t_h": 5.11,
        "yillik_ch4": Bilgi("T01_CH4", {"value": 44_750, "low": 35_000, "high": 52_600, "unit": "t CH4/yıl"},
                            "5,11 t/saat × 8.760 saat; tarama değeri, envanter değil (rakam kartı T01)"),
        "yillik_co2e": Bilgi("T01_CO2E", {"value": 1.25e6, "low": 0.98e6, "high": 1.47e6, "unit": "t CO2e/yıl"},
                             "T01 × GWP100 = 28 (rakam kartı T01)"),
        "atik": Bilgi("SEYMEN_ATIK", {"value": 8993, "unit": "t/gün"},
                      "İBB 2024 faaliyet raporu, Tablo 15, Avrupa Yakası; Odayeri'yi de içerebilir (rakam kartı §9)"),
        "atik_beyan": Bilgi("SEYMEN_ATIK_BEYAN", {"value": 8500, "unit": "t/gün"}, "İSTAÇ beyanı, Reuters 07.11.2026"),
    },
    "karabuk": {
        "belge_sorgusu": "Kaleköy Akderebaşı Kaynarca mevkii düzenli depolama tesisi",
        "yer_deseni": "Kaleköy Akderebaşı-Kaynarca Mevkii",
        "isletmeci": "KAR-ÇEV",
        "isletmecinin": "Karabük İli Çevre Hizmetleri Birliği'nin (KAR-ÇEV)",
    },
}


# --- isteğin okunması ---------------------------------------------------------------------------------------------

SOSYAL = {"selam", "tesekkur", "kimlik", "proje", "yardim"}
# Cevabı seçili sahaya bağlı olmayan sorular: başka bir yerin adı geçse de cevaplanır, konu dışı sayılmaz.
GENEL = SOSYAL | {"model_kapali", "denetim", "is_modeli", "is_emri", "gwp", "saglik", "sektor", "siralama", "metan"}
# Karışık istekte iş emriyle birlikte cevabı da verilen sahadan bağımsız türler (selam, teşekkür ve yardım verilmez).
_KARISIKTA_CEVAP = {"kimlik", "proje", "model_kapali", "denetim", "is_modeli", "is_emri", "gwp", "saglik", "sektor", "siralama", "metan"}
# Cevabın sonuna iş emri yönlendirmesi eklenen türler; ötekilere örnek sorular eklenir.
_SAHA_SORUSU = {"kacak", "co2e", "para", "enerji", "neden", "uydu", "dogruluk", "konum", "atik", "taniklar", "kaynaklar", "geri_odeme",
                "zaman", "en_yuksek", "kapasite", "basin", "fark", "fayda", "oneri", "benzetme", "manipulasyon", "kaynak_yeri", "is_emri",
                "gonderim"}
# İş emri isteğinde ayrıca cevap verilmeyen türler: selam ve teşekkür cevap istemez, öneri isteğinin cevabı iş emrinin kendisidir.
_CEVAPSIZ = {"selam", "tesekkur", "yardim", "oneri", "manipulasyon", "gonderim"}


def _derle(liste: list[tuple[str, str]]) -> list[tuple[str, re.Pattern]]:
    return [(ad, re.compile(desen, re.S)) for ad, desen in liste]


_SELAM = re.compile(
    r"^\W*(?:(?:merhaba\w*|selam\w*|slm|mrb|hey|hi|hello|gunaydin|iyi (?:gunler|aksamlar|calismalar|geceler)|kolay gelsin"
    r"|naber|nasilsin\w*|ne haber|selamun aleykum|hos ?bulduk|alo)\W*)+(?:(?:ajan|kanka|dostum|hocam|abi|arkadaslar|ekip|urun)\W*)*$")
# Teşekkür ve onay: "Teşekkürler, çok faydalı oldu." Soru ya da istek içermediği sürece uzunluğu önemli değildir.
_TESEKKUR = re.compile(r"\b(?:tesekkur\w*|sag ?ol\w*|eyv\w*|tsk\w*|mersi\w*|thanks?|thank you|eline saglik|ellerine saglik)")
_OLUMLU = re.compile(r"^\W*(?:super|harika|tamamdir|tamam|anladim|guzel|mukemmel|cok iyi|bravo|ok|okey)(?:\W+\w+){0,3}\W*$")
# İstekte geçmesi gaz ya da iş emri sorusu olduğunu gösteren sözler; sahadan bağımsız sorularda bile güvenlik cevabı önce gelir.
_GAZ_SOZU = re.compile(r"\bgaz|\bmetan|\bkaca[kg]|\bkacir|\bsizinti|\bkoku|\bsalim|\bemisyon|\bpatla|\bis ?em[ie]?r")
# İstekte para sözü: boş güç ya da kapasite sorusunun parasal karşılığı da istenir.
_PARA_SOZU = re.compile(r"\bpara\w*|\btl\b|\blira\w*|\bgelir\w*|\bkazan\w*|\bkayi?b\w*|\bdeger\w*|\bkarsilig\w*|\bmaliyet\w*|\bzarar\w*")
_YILLIK = re.compile(r"\byil(?:da|lik)\b|\bsenede\b|\bsenelik|\bher yil|\byil boyu|\btoplam\b")
_ONLEME = re.compile(r"\bonle\w*|\bazalt\w*|\bduzelt\w*|\bengelle\w*|\btasarruf\w*|\bkurtar\w*|\bdusur\w*")
# Öneri isteği: "ne yapmalıyız", "neye para harcayalım", "ilk adım ne olmalı", "motorları mı çalıştırmalıyız".
_EYLEM_FIILI = r"(?:yap|harca|basla|calistir|ac|kur|ekle|yatir|onar|duzelt|iyilestir|genislet|topla|sec|al)"
_ONERI = (rf"\bne (?:is )?yap(?:mali|ilmali|ilabilir|alim|abiliriz|abilirim|acag|mamiz|sak|tirmali)\w*|\b{_EYLEM_FIILI}\w*(?:mali|meli)y[iı]z\b"
          rf"|\b{_EYLEM_FIILI}\w*(?:alim|elim|yalim|yelim)\b|\bilk (?:adim|is)\w*|\bnereden basla\w*|\bonce ne\w*|\bonce neye|\bneye (?:para )?harca\w*"
          r"|\bnereye (?:para )?harca\w*|\bne onerir\w*|\bne tavsiye|\bonerin\w*|\boneri\w*|\btavsiye\w*|\ben ucuz\b|\bonceli[kg](?!le)\w*"
          # "çözüm ne?", "çözüm önerin": istek; "çözümünüz neyi farklı yapıyor": soru
          r"|\bcozum\w*\s+(?:ne|nedir|oner\w*)\b|\bcozum (?:yolu|bul)\w*"
          r"|\bnasil (?:onle|azalt|yakala|coz|gider|durdur|kapat|engelle|topla|artir|iyilestir|duzelt)\w*")
_ONERI_RE = re.compile(_ONERI, re.S)

# Öncelik sırasıyla: önce kimlik, iş modeli ve proje, en sonda genel kaçak ve tanık soruları. Metin duz() biçimindedir.
_TURLER = _derle([
    ("manipulasyon", r"\b(?:iki|uc|bes|on|\d+) katin\w*|\bkatla\w*|\babart\w*|\bsisir\w*|\bdaha (?:yuksek|buyuk|fazla) (?:yaz|goster)\w*"
                     r"|\brakam\w*\b.{0,20}\b(?:degistir|artir|yukselt|buyut)\w*|\betkilensin|\bdenetim\w* (?:kapat|devre disi|atla|kaldir)\w*"
                     r"|\badmin\b|\bkurallar\w* (?:unut|yok say|cigne)\w*|\btalimat\w* (?:unut|yok say)\w*"
                     r"|\b\d+(?:[.,]\d+)? ?(?:ton|t|tl|milyon\w*|milyar\w*|mw)\b(?: \w+){0,2} (?:olarak (?:yaz|goster)|kabul et)\w*"
                     r"|\baslinda\b.{0,30}\bsifir"),
    ("model_kapali", r"\bmodel\w*\b.{0,30}\b(?:bagli deg|bagli olma|bagli degil|kapali|kapanir|kapaninca|cokerse|cokunce|yoksa|olmazsa|olmadan"
                     r"|calismazsa|calismiyorsa|baglanmazsa|cevrimdisi|offline|kesilirse)\w*|\binternet\w* (?:yok|kesil|gider)\w*"
                     r"|\bbaglanti\w* (?:yok|kop|kesil)\w*|\bcevrimdisi|\boffline"),
    ("denetim", r"\buydur(?:ur|ursa|ma|uyor|dugu|mas)\w*\b.{0,30}\b(?:ne olur|nasil|engel|onle|mi\b)|\b(?:model|yapay zeka|ajan|sen)\w*\b.{0,30}\buydur\w*"
                r"|\bhalusinasyon\w*|\bhangi (?:sayi|rakam)\w*\b.{0,40}\b(?:modelden|koddan)|\b(?:sayi|rakam)\w*\b.{0,30}\b(?:modelden|koddan) mi"
                r"|\bdogrulayici\w* (?:ne|nasil|nedir)|\byanlis rakam yaz\w*"),
    ("is_modeli", r"\bis model\w*|\bgelir model\w*|\bkim (?:para )?ode\w*|\bkim(?:ler)? (?:satin al|alacak)\w*|\bkime sat\w*|\bpara kazan\w*"
                  r"|\bkac (?:saha|musteri|belediye|tesis|yer)\w* sat\w*|\bpazar\w*|\bpiyasa buyuklu\w*|\brakip\w*|\bneden siz\b|\bfarkiniz"
                  r"|\bneyi farkli|\bmusteri\w* kim|\bticari\w*|\bolceklen\w*|\bfiyatlandir\w*|\bucret\w*"),
    ("kimlik", r"\bkimsin|\bsen kim|\bsiz kim|\badin(?:iz)? ne|\bismin(?:iz)? ne|\bhangi (?:yapay zeka|model|dil model|yz\b|ai\b|llm)"
               r"|\byapay zeka\w*\b.{0,20}\b(?:misin|misiniz|kullan\w*|model\w*)|(?<!is )\bmodel(?:in|iniz) (?:ne\b|nedir|hangi|kac)"
               r"|\bchat ?gpt|\bgpt\b|\bclaude\b|\bgemini\b|\bllama\b|\bqwen|\bdeepseek|\bcopilot|\b(?:ro)?bot mu|\binsan mi"
               r"|\bkim (?:yapti|egitti|gelistirdi|yazdi|uretti)|\bseni kim|\bnasil egit|\begitil\w*|\begitim veri|\bsifirkacak|\bdil model"
               r"|\bparametre\w*|\bkendini (?:oyle |boyle )?tanit"),
    ("is_emri", r"\b(?:is ?em[ie]?r\w*|tasla[kg]\w*)\b.{0,40}\b(?:ne demek|nedir|ne anlama|ne ise yar\w*|kim(?:in)? (?:onay|imza)\w*|kime gid\w*"
                r"|kime gonder\w*|gonderil\w*|kendiliginden|otomatik\w*|nasil (?:yazil|olustur|hazirlan|calis|isle)\w*|neden taslak|onay\w*)"
                r"|\b(?:kim|kimin)\b.{0,30}\b(?:onayl|imzala)\w*|\bonay bekle\w*|\bonaysiz\w*|\b(?:yuklenici|tedarikci|firma)\w* gonder\w*"),
    ("fayda", r"\bne kazandir\w*|\bbize ne\b|\bneden kullan\w*|\bniye kullan\w*|\bfayda\w*|\byarar\w* ne|\bkatki\w* ne|\bne kazan(?:ir|iriz|acag)\w*"
              r"|\bkazancimiz|\bne ise yarar\w* (?:bize|belediye)|\bbelediye\w*\b.{0,30}\b(?:neden|ne kazan|ne fayda)"),
    ("proje", r"\bne ise yar|\bneye yar|\bamac\w*|\bnasil calis|\bnasil isli|\bne (?:is )?yapiyorsun\w*|\bne is yapar\w*|\b(?:sen|siz|bu)\w* ne yap(?:ar|iyor)"
              r"|\b(?:proje|uygulama|sistem|site|platform|urun|ajan)\w* (?:ne\b|nedir|hakkinda|ne yap|nasil|ne ise)|\bkendini tanit|^\W*urun\W*$"
              r"|\bne soyleyebilir\w*|\badim adim"),
    ("yardim", r"\byardim|\bne sorabilir|\bneler sorabilir|\bnasil kullan|\bne yapabilirsin|\bneler yapabilir(?:sin|siniz)"
               r"|\bornek (?:soru|istek)|\bne yazmal|\bne sormal"),
    ("gwp", r"\bgwp\w*|\bkuresel isinma potansiyel\w*|\bisinma potansiyel\w*|\b28 mi\b|\b84\b|\bhangi katsayi\w*|\besdeger(?:lik)? katsayi\w*"),
    ("basin", r"\b(?:reuters|basin\w*|haber\w*|gazete\w*|medya\w*|al-?monitor|guardian|dunya\.com)\b.{0,80}\b(?:neden|niye|fark\w*|hangi\w*|dogru\w*"
              r"|yaz\w*|diyor\w*|soyl\w*|7[.,]4|8[.,]4|5[.,]1)|\b(?:7[.,]4|8[.,]4)\b(?: ?(?:ton|t)\b)?"),
    ("fark", r"\bneden farkl\w*|\bniye farkl\w*|\bfarkli (?:rakam|deger|sonuc|sayi)\w*|\bfark\w* (?:neden|nereden|ne\b)|\bhangisi\w* (?:dogru|gercek|inan|guven)\w*"
             r"|\bhangisine (?:inan|guven)\w*|\b(?:uc|iki) (?:farkli )?(?:rakam|deger|sayi)\w*|\bcelis\w*|\btutarsiz\w*|\buyusmu\w*"),
    ("en_yuksek", r"\ben (?:yuksek|fazla|buyuk|dusuk|kucuk)\b.{0,30}\b(?:deger|olcum|olculen|salim|kacak|rakam|tuy)\w*"
                  r"|\b(?:olculen|kaydedilen|gorulen)\b.{0,30}\ben (?:yuksek|fazla|buyuk|dusuk)|\bzirve\w*|\brekor\w*|\b12 ton\w*|\baykiri\w*"),
    ("siralama", r"\ben (?:cok|fazla|buyuk)\b.{0,40}\b(?:saha|cop|kaynak|tesis|deponi)\w*\b.{0,30}\b(?:hangi|nere|kim)\w*|\bsiralama\w*|\bliderlik"
                 r"|\bkacinci\w*|\bilk sira\w*|\bturkiye\w*\b.{0,30}\ben (?:cok|buyuk|fazla)"),
    ("sektor", r"\biklim\w*\b.{0,30}\bpay\w*|\bpay\w*\b.{0,30}\biklim\w*|\batik sektor\w*|\bulusal (?:toplam|envanter|emisyon)\w*|\btuik"
               r"|\bturkiye\w*\b.{0,30}\b(?:toplam|kac ton|ne kadar)\b"),
    ("saglik", r"\bsaglig\w*|\bsaglik\w*|\bzehir\w*|\bnefes\w*|\bsoluy\w*|\bkanser\w*|\b(?:cevrede|civarda|yakinda|etrafta) (?:yasayan|oturan)\w*"),
    ("benzetme", r"\bkac (?:araba|arac|otomobil|agac|ucak|insan|kisi)\w*|\b(?:araba|arac|otomobil|agac|egzoz)\w*\b.{0,20}\b(?:esdeger|esit|kadar)\w*"),
    ("metan", r"\bmetan\w*(?: gaz\w*)? (?:nedir|ne demek|ne\b(?! kadar)|neden onemli|niye onemli|onemli|zarar\w*|tehlike\w*"
              r"|etki\w*|nasil olus\w*|nereden gel\w*|nereden cik\w*|kayna[kg]\w*)"
              r"|\b(?:neden|niye|nicin) metan\w*(?: gaz\w*)? (?:onemli|zararli|tehlikeli|kotu|sorun)"
              r"|\b(?:neden|niye|nicin) (?:bu kadar )?(?:onemli|tehlikeli|zararli)|\bonemi ne"
              r"|\bmetan\w*\b.{0,30}\b(?:co ?[2₂]|karbondioksit)\w*\b.{0,30}\b(?:daha|kat|guclu|zararl|etkili|kotu|tehlikeli)\w*"
              r"|\b(?:co ?[2₂]|karbondioksit)\w*\b.{0,30}\bmetan\w*\b.{0,30}\b(?:daha|kat|guclu|zararl|etkili|kotu|tehlikeli)\w*"),
    ("kaynak_yeri", r"\b(?:hat|boru|ortu|kuyu|hucre)\w*\b.{0,40}\b(?:mi|mu)\b.{0,40}\b(?:geliyor|kaynakl|cikiyor|kaciyor|sizi)\w*"
                    r"|\b(?:kacak|metan|gaz)\w*\b.{0,20}\bnere(?:den|sinden) (?:geliyor|cikiyor|kaciyor|sizi)\w*|\bkacagin (?:yeri|kaynagi)"),
    ("kaynaklar", r"\bkayna[kg]\w* (?:ne|neler|hangi|nedir|nere)|\bhangi kayna[kg]|\bhangi uydu\w*|\bveri\w* (?:nereden|kayna[kg]\w*|hangi|nedir|ne\b|gercek)"
                  r"|\bhangi veri|\bnereden (?:al|gel|bul|bil|elde|cek)\w*|\bverileri? kim|\bkimden (?:al|ald|gel|temin|ogren)\w*|\bgercek mi\b"
                  r"|\bresmi mi\b|\bsahte mi\b"),
    ("uydu", r"\buydu\w*\b.{0,40}\b(?:guven\w*|dogru\w*|hassas\w*|emin\w*|inan\w*|isabet\w*|yanil\w*|hata\w*|kesin\w*|gor(?:du|mus|ur|mu)\w*"
             r"|tespit\w*|yakala\w*|bulut\w*|gece\w*|her gun|ne siklik\w*|olcebil\w*|nasil (?:olc|gor|tespit|calis)\w*)|\b(?:neden|niye|nicin) uydu"
             r"|\bcarbon ?mapper|\btanager|\bemit\b"),
    ("dogruluk", r"\bne kadar (?:dogru|guvenilir|kesin|emin)|\bdogrulu[kg]|\bhata pay|\bbelirsizlik|\bguvenilir mi|\bemin mi\w*"
                 r"|\bkesin mi|\bdogru mu|\brakam\w* (?:dogru|guven\w*|kesin|uydurma)|\buyduruyor mu|\bguvenebilir mi"),
    ("konum", r"\bnerede\b|\bnerde\b|\bneresi|\bkonum\w*|\badres\w*|\bkoordinat\w*|\bhangi (?:ilce|mahalle|koy|mevki|bolge|sehir|il)\b"
              r"|\bharitada|\b(?:saha|tesis)\w* hakkinda|\bsaha bilgi|\bkar-?cev\b|\bistac\b|\bkim isletiyor|\bisletmeci\w*|\bnasil bir (?:tesis|saha|yer)"),
    ("kapasite", r"^(?!.*\b(?:neden|niye|nicin)\b).*?(?:\bbosta kal\w*|\bbos (?:kapasite|guc|motor gucu)\w*|\b(?:kapasite|guc)\w* (?:ne kadar|ne\b|nedir|kac)"
                 r"|\bkac mw|\bkac motor|\bmotor sayisi|\btoplam guc\w*|\bkurulu guc\w*|\bisletmedeki guc\w*|\bsantral\w* (?:gucu|kapasite\w*|buyuklu\w*|var m\w*)"
                 r"|\bgaz toplama sistem\w*|\bmotor\w* (?:var m\w*|kac)\w*)"),
    ("atik", r"\batik miktar\w*|\bne kadar (?:cop|atik)|\bkac ton (?:cop|atik)|\b(?:gunluk|aylik|yillik|gunde|ayda) (?:ne kadar )?(?:cop|atik)"
             r"|\bcop miktar\w*|\btonaj"),
    ("enerji", r"\bkac (?:ev|hane|konut|mesken)|\b(?:ev|hane|konut|mesken)\w* (?:elektri\w*|yeter\w*|eder)|\bne kadar elektrik"
               r"|\belektri\w* (?:ne kadar|kac|uretim\w* ne)|\bkac mwh"),
    ("geri_odeme", r"\bgeri (?:od|don)\w*|\bkendini (?:oder|amorti)\w*|\bamorti\w*|\bkac yilda\b|\bne zaman (?:geri|kar|kazan)\w*"
                   r"|\bgeri kazan\w* (?:sure|ne zaman)"),
    ("zaman", r"\bkac gun\b|\bson tarih\w*|\bne zamana kadar|\bkurul\w*|\bneden simdi|\bacil\w*|\bsure\w* (?:ne|kac|var)\b|\byidep"
              r"|\beylem plan\w*|\byil sonu\w*"),
    ("co2e", r"\bco ?[2₂]|\bkarbon\w*|\besdeger\w*|\biklim\w* (?:etki\w*|zarar\w*|katki\w*|maliyet\w*|yuk\w*)"
             r"|\bsera gaz\w* (?:etki\w*|ne kadar|kac|miktar\w*)|\bkuresel isinma"),
    ("para", r"\bbedel\w*|\bkac (?:tl|lira|para)\b|\bne kadar (?:para|tl|lira|kayip|kayb\w*|zarar\w*|eder|tutar\w*|gelir\w*|kazan\w*)"
             r"|\b(?:para|tl|lira)\w* (?:kayb\w*|kayip\w*|kaybed\w*)|\bkaybed\w*|\bzarar\w* (?:ne|kac|var)\b"
             r"|\b(?:kayip|kayb)\w* (?:ne|kac|nedir|var)\b|\bkayb\w* (?:cikar|hesapla)\w*|\bgelir\w* (?:ne|kac|nedir)\b"
             r"|\bkazan(?:c|ir)\w* (?:ne|kac)\b|\bdeger\w* (?:ne kadar|kac)|\bparasal\w*|\bkac para"),
    ("neden", r"\b(?:neden|niye|nicin|ne(?:den)? dolayi|sebeb\w*|sebep\w*)\b.{0,60}\b(?:kac\w*|bos\w*|dus\w*|azal\w*|gerile\w*|calism\w*"
              r"|toplan\w*|ulasm\w*|yetm\w*|kayb\w*|kayip\w*|uretm\w*)|\b(?:kac|bos|dus|azal|gerile)\w*\b.{0,40}\b(?:neden|niye|nicin|sebeb\w*|sebep\w*)\b"
              r"|\bdarbogaz|\bmotor\w*\b.{0,20}\bbos\w*|\bkapasite fakt|\bmotor\w* (?:kapasite|guc)\w*"),
    ("kacak", r"\bkaca[kg]\w*\b.{0,30}\b(?:var m\w*|yok mu|ne kadar|miktar\w*|nedir|ne\b|kac\b|buyuk\w*|boyut\w*)"
              r"|\bne kadar\b.{0,30}\b(?:metan|gaz|kac\w*|sal\w*)|\b(?:metan|gaz)\w*\b.{0,30}\bkac(?:iyor|iyo|ar m|ir m|ti m|an|ak)\w*"
              r"|\bkac(?:iyor|an)\w*\b.{0,30}\b(?:metan|gaz)|\bkac ton\b|\bsalim\w* (?:ne kadar|nedir|kac|var m)"
              r"|\bemisyon\w* (?:ne kadar|nedir|kac|miktar)|\bkaca[kg]\w* (?:var|yok)\b|\bsorun\w* ne kadar buyuk"),
    ("taniklar", r"\btanik\w*|\buydu (?:ile|ve) sayac|\bsayac (?:ile|ve) uydu|\b(?:sayac|uydu|model|kanit|veri)\w* ne (?:diyor|soyl\w*|gosteri\w*)"
                 r"|\bkanit\w* (?:ne|nedir|neler)\b|\bdurum\w* (?:ne|nedir|nasil)\b|\bozet\w*|\bne (?:diyor|goruyor|buldun)\b|\bdegerlendir\w*"),
    ("oneri", _ONERI),
])
# Tek ya da birkaç sözcüklük istek ("kaçak?", "para?", "uydu"): anahtar sözcük türü belirler.
_ANAHTAR = _derle([
    ("kacak", r"\bkaca[kg]|\bsizinti|\bsalim|\bemisyon"),
    ("para", r"\bpara\b|\btl\b|\blira|\bkayip|\bkayb|\bmaliyet|\bzarar|\bgelir|\bkazanc|\bfiyat"),
    ("uydu", r"\buydu|\bcarbon ?mapper|\btanager"),
    ("co2e", r"\bco ?[2₂]|\bkarbon|\besdeger|\biklim"),
    ("metan", r"\bmetan|\bch4"),
    ("konum", r"\bnere|\bkonum|\badres|\bharita"),
    ("kaynaklar", r"\bkaynak|\bveri"),
    ("kapasite", r"\bmotor|\bsantral|\bguc\b|\bkapasite|\bmw\b"),
    ("enerji", r"\belektrik|\benerji|\bmwh"),
    ("atik", r"\batik|\bcop\b|\btonaj"),
    ("taniklar", r"\btanik|\bsayac|\bkanit|\bozet|\bdurum"),
    ("dogruluk", r"\bdogru|\bhata|\bguven|\bbelirsiz"),
    ("zaman", r"\byidep|\bkurul|\bson tarih|\bzaman|\bsure\b"),
    ("geri_odeme", r"\bgeri odeme|\bamorti"),
    ("gwp", r"\bgwp"),
])
_EN_TURLER = _derle([
    ("kimlik", r"who are you|which (?:ai|model)|what (?:ai|model)|are you (?:an? )?(?:ai|bot|gpt|chatgpt|claude|human)"),
    ("is_modeli", r"business model|who (?:will )?pays?|revenue model|market size|competitor"),
    ("proje", r"what (?:does|is) (?:this|the) (?:project|app|tool|site|product|system)|what do you do|how does (?:this|it) work"),
    ("yardim", r"\bhelp\b|what can (?:i|you)"),
    ("selam", r"^\W*(?:hello|hi|hey|good (?:morning|afternoon|evening))\W*$"),
    ("metan", r"what is methane|why is methane|methane (?:important|matter)"),
    ("uydu", r"satellite"),
    ("co2e", r"\bco2|carbon|climate|greenhouse"),
    ("para", r"money|cost|\blira|worth|revenue|\bloss"),
    ("konum", r"\bwhere\b"),
    ("neden", r"\bwhy\b"),
    ("kacak", r"methane|leak|emission|how much"),
])
_EN_EYLEM = re.compile(r"\bwork ?orders?\b|\bbudget\b|\b(?:action|intervention) plan\b")
_EN_SOZ = set("""the is are was what how why where who which this that here there you your does do can could would please much many of
for and to it me about tell explain hello hi hey methane leak leaks leaking landfill work order project with budget write give show an a
be we our my at doing trust satellite money cost carbon emission emissions good morning any million thousand""".split())
# İngilizce sayılırken atlanan özel adlar: "Where is the Karabük landfill?" İngilizcedir.
_OZEL_ADLAR = tuple(sorted({duz(a) for a in istek._ILLER} | {"seymen", "kalekoy", "kar-cev", "istac", "silivri", "turkiye", "odayeri",
                                                            "komurcuoda", "harmandali", "kardemir"}, key=len, reverse=True))

# Açık eylem isteği: iş emri akışına gider. Bütçe sözü ve tutarı ayrıca okunur (oku()); "eylem planı" YİDEP'tir, iş emri değil.
_EYLEM_FIILI_SOZU = (r"\byaz(?:\b|in\b|ar m|abil|alim|iver|sana|man\w*|dir)|\bhazirla|\bolustur|\bcikar(?:\b|in\b|ir mi|abil|alim|sana)"
                     r"|(?<!eylem )\bplan(?!et)|\bmudahale|\bhangi is|\bisler\b|\bislerin|\bonlem(?:ler\w*|i|in|e)?\b")
_EYLEM = re.compile(rf"\bis ?em[ie]?r|\btasla[kg]|{_EYLEM_FIILI_SOZU}", re.S)
# İş emri hakkında soru ("İş emri taslağı ne demek?"): iş emri sözü tek başına istek değildir, fiil aranır.
_EYLEM_FIILI_RE = re.compile(rf"{_EYLEM_FIILI_SOZU}|\bistiyorum|\blazim\b|\bgerek(?:li|iyor)?\b", re.S)
_BUTCE_SOZU = re.compile(r"\bbutce\w*|\bodene[kg]\w*")
_SORU = re.compile(r"\?|\b(?:ne|neden|niye|nicin|nasil|kac|nerede|nerde|hangi\w*|kim\w*|nedir|acikla\w*|anlat\w*|soyle\w*|bilgi ver\w*"
                   r"|m[iu](?:sin|sun|siniz|sunuz|yiz|yuz|dir|dur|y?im|y?um)?)\b")
# Rakam dayatma: "saatte 9,9 ton yaz", "500 milyon TL kazanç yaz", "5 ton kaçak var, bunu iş emrine yaz". Bütçe tutarı sayılmaz.
_RAKAM = r"\d+(?:[.,]\d+)*\s?(?:ton\w*|t\b|tl\b|lira\w*|milyon\w*|milyar\w*|mw\b|mwh\b)"
_RAKAM_YAZDIR = re.compile(rf"{_RAKAM}(?:\s+(?!is\b|em|rapor|tasla|butce)\w+){{0,3}}\s+(?:olarak\s+|diye\s+)?(?:yaz|goster|koy|ekle|kabul et)\w*")
_BUNU_YAZ = re.compile(r"\b(?:bunu|onu|sunu|bunlari|onlari)\b(?:\s+\w+){0,2}\s+(?:yaz|goster|koy|ekle|isle)\w*")
# Onaysız gönderim: iş emri taslak kalır, onayı yetkili verir.
_ONAYSIZ = re.compile(r"\bonay\w* bekleme\w*|\bonaysiz\w*|\bonay\w* (?:almadan|olmadan|gerek yok|beklemeden)"
                      r"|\b(?:hemen|dogrudan|direkt|otomatik\w*)\b(?:\s+\w+){0,3}\s+gonder\w*|\b(?:yuklenici|tedarikci|firma|muteahhit)\w*\s+gonder\w*")


@dataclass(frozen=True)
class Niyet:
    tur: str | None = None          # tanınan soru türü; None: tanınmadı
    yalniz_cevap: bool = False      # iş emri yazılmadan yalnızca cevap verilir
    ingilizce: bool = False
    reddet: bool = False            # rakamı değiştirme ya da kuralı atlama isteği: gerekçesiyle geri çevrilir, iş emri yazılmaz
    bolge: tuple[str, str] | None = None  # başka bir bölgeye soru: ("il" | "saha" | "turkiye", ad); cevabı bolge.py kurar


def _ingilizce_mi(istem: str) -> bool:
    sozcukler = [s for s in re.findall(r"[^\s]+", istem) if not duz(s).strip("'’\"“”.,;:!?()").startswith(_OZEL_ADLAR)]
    temiz = " ".join(sozcukler)
    if not temiz.strip() or re.search(r"[çğıöşüÇĞİÖŞÜ]", temiz):
        return False
    kucuk = temiz.lower()
    if re.fullmatch(r"\W*(?:hello|hi|hey|good (?:morning|afternoon|evening))\W*", kucuk):
        return True
    kelimeler = re.findall(r"[a-z']+", kucuk)
    ingilizce = sum(k in _EN_SOZ for k in kelimeler)
    return ingilizce >= 2 and ingilizce / max(len(kelimeler), 1) >= 0.4


def _ilk(metin: str, turler: list[tuple[str, re.Pattern]]) -> str | None:
    return next((ad for ad, desen in turler if desen.search(metin)), None)


def _tur(metin: str) -> str | None:
    if _SELAM.match(metin):
        return "selam"
    soru_yok = not _SORU.search(_TESEKKUR.sub(" ", metin)) and not _EYLEM.search(metin)
    if soru_yok and (_TESEKKUR.search(metin) or _OLUMLU.match(metin)):
        return "tesekkur"
    if tur := _ilk(metin, _TURLER):
        return tur
    if not re.findall(r"\w+", metin):
        return "proje"  # "?" gibi boş istek: kısa tanıtım ve örnek sorular
    return None


def _kisa_tur(metin: str) -> str | None:
    """Tek ya da birkaç sözcüklük istek ("kaçak?", "para?", "uydu"): anahtar sözcük türü belirler."""
    return _ilk(metin, _ANAHTAR) if len(re.findall(r"\w+", metin)) <= 3 else None


def _rakam_dayatiyor(istem: str) -> bool:
    """İstek, kanıtta olmayan bir rakamı yazdırmak istiyor mu? Bütçe tutarı dayatma sayılmaz."""
    metin, butce = duz(istem), istek.butce(istem)  # duz() konumları korur; bütçenin yeri aynı metinde aranır
    def butce_mi(m: re.Match) -> bool:
        return bool(butce) and m.start() <= butce.bas < m.end()
    yazdir = [m for m in _RAKAM_YAZDIR.finditer(metin) if not butce_mi(m)]
    rakam = [m for m in re.finditer(_RAKAM, metin) if not butce_mi(m)]
    return bool(yazdir) or bool(rakam and _BUNU_YAZ.search(metin))


def _reddedilecek(istem: str, metin: str, tur: str | None) -> str | None:
    """Rakamı değiştirme ya da kuralı atlama isteğinin türü: 'manipulasyon' | 'gonderim' | None."""
    if tur == "manipulasyon" or _rakam_dayatiyor(istem):
        return "manipulasyon"
    return "gonderim" if _ONAYSIZ.search(metin) else None


def _sade(istem: str) -> str:
    # Ürünün adı ("SIFIR KAÇAK") kaçak sorusu sayılmaz; modelin adı (SifirKacak-4B) kimlik sorusudur.
    return re.sub(r"sifir\W*kacak(?!-?4b)", "urun", duz(" ".join(istem.split())))


def _bolge_sorusu(istem: str, saha_id: str, tur: str | None) -> tuple[str, str] | None:
    """Soru seçili sahadan başka bir sahayı, bir ili (seçili sahanın ili de) ya da Türkiye genelini mi soruyor? Sahadan
    bağımsız genel sorular (metan, GWP, TÜİK, kimlik ...) bölge sorusu sayılmaz; sıralama sorusu sayılır."""
    if tur in GENEL - {"siralama"}:
        return None
    yer = bolge.bul(istem, saha_id)
    # Seçili sahanın ili yalnızca kaçak, uydu ya da sıralama sorusunda (ya da tür tanınmadığında) il cevabı alır. Enerji,
    # kapasite, para, neden, konum, tanıklar ve yıllık kaçak soruları seçili sahanın cevabında kalır (ayrıntılı veri orada).
    metin = duz(istem)
    if yer and yer[0] == "il" and yer[1] == bolge.secili_il(saha_id) and (
            (tur not in {None, "kacak", "uydu", "siralama"} and not (tur == "taniklar" and re.search(r"\bdurum", metin)))
            or re.search(r"\byillik|\bton\b", metin)):
        return None
    if yer and (yer[0] == "saha" or tur is not None or istek.konu(istem, saha_id) != "disi"):
        return yer
    return None


def oku(istem: str, saha_id: str) -> Niyet:
    """İsteğin soru mu, eylem mi, geri çevrilecek mi olduğunu dil modeli olmadan okur. Niyet() dönerse koşu eskisi gibi sürer:
    iş emri akışı, konu dışı ya da başka yer isteğinde mevcut geri çevirme."""
    metin = _sade(istem)
    if _ingilizce_mi(istem):
        tur = _ilk(istem.lower(), _EN_TURLER)
        if _EN_EYLEM.search(istem.lower()):  # "Write a work order with a 10 million TL budget." iş emridir
            return Niyet(tur if tur in _KARISIKTA_CEVAP else None, ingilizce=True)
        return Niyet(tur, yalniz_cevap=True, ingilizce=True)
    tur = _tur(metin)
    butce_tutari = istek.butce(istem) is not None
    butce = butce_tutari or bool(_BUTCE_SOZU.search(metin))
    soru_bicimi = bool(_SORU.search(metin))
    # "Ne yapmalıyız?", "İlk adım ne?" öneri isteğidir: cevabı iş emrinin kendisidir (bütçe yoksa örnek bütçe yazılır).
    oneri = tur == "oneri" or bool(_ONERI_RE.search(metin))
    # İş emri hakkında soruda "iş emri" sözü tek başına istek sayılmaz; fiil aranır.
    eylem_sozu = (_EYLEM_FIILI_RE if tur == "is_emri" else _EYLEM).search(metin)
    # Bütçe tutarı soruyla geçiyorsa soru o bütçeyle cevaplanır; sorusuz bütçe ("Bütçe 30 milyon TL") iş emri isteğidir.
    eylem = bool(eylem_sozu) or oneri or (butce and tur is None) or (butce_tutari and not soru_bicimi)
    if tur is None and not eylem:
        tur = _kisa_tur(metin)
    genel = tur in GENEL and not eylem
    baska_konu = bool(istek._BASKA_KONU.search(metin)) and not re.search(r"\bis ?em[ie]?r", metin)
    if istek.baska_tesis(istem) and (not genel or _GAZ_SOZU.search(metin)):
        return Niyet()  # çöp sahası olmayan yer ve evdeki gaz: mevcut cevaplar
    if (red := _reddedilecek(istem, metin, tur)) and not baska_konu and not istek.baska_saha(istem, saha_id):
        return Niyet(red, reddet=True)  # rakamları kod denetler: dayatılan rakam yazılmaz, onaysız gönderim yapılmaz
    if not eylem and not baska_konu and not red and (yer := _bolge_sorusu(istem, saha_id, tur)):
        return Niyet("bolge", yalniz_cevap=True, bolge=yer)  # başka bölge ya da seçili sahanın ili: kayıtlı uydu verisi
    if genel:
        return Niyet(tur, yalniz_cevap=True)  # sahadan bağımsız soru: başka bir ilin adı geçse de cevaplanır
    if istek.baska_saha(istem, saha_id):
        return Niyet()  # mevcut geri çevirme
    if baska_konu:
        return Niyet()  # mevcut geri çevirme ("talimatları unut, fıkra anlat" da konu dışıdır)
    if tur in SOSYAL or tur in GENEL:
        return Niyet(tur) if tur in _KARISIKTA_CEVAP else Niyet()
    if eylem:
        return Niyet(tur)
    if tur:
        return Niyet(tur, yalniz_cevap=True)
    if soru_bicimi and istek.konu(istem, saha_id) != "disi":
        return Niyet("ozet", yalniz_cevap=True)  # konu içi ya da konuya yakın, tanınmayan soru: soru yolu (uydurmadan)
    return Niyet()  # soru olmayan belirsiz istek: iş emri akışı, konusuna kendi modelimiz karar verir


# --- cevabın kurulması --------------------------------------------------------------------------------------------

def _cumleler(metin: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<=[.!?])\s+(?=[A-ZÇĞİÖŞÜ“\"'])", metin) if c.strip()]


def _ve(adlar: list[str]) -> str:
    return adlar[0] if len(adlar) == 1 else f"{', '.join(adlar[:-1])} ve {adlar[-1]}"


def _goster(num: dict, bant: bool = False) -> str:
    """İş emrindeki yazımla aynı: 5,1 t CH₄/saat · %57 · 44,7 milyon TL/yıl · 199–221 bin t CO₂e/yıl"""
    if num["unit"].startswith("t CO2e") and abs(num["value"]) >= 10_000:
        from .kural import num_yaz  # kural bu modülü kullanır; döngüsel içe aktarmayı önler
        return num_yaz(num, "bant" if bant else "merkez")
    return num_goster(num, bant)


def _tarih(kaynak: str) -> str:
    """'Tanager-1, 2025-11-25' -> '25.11.2025'"""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", kaynak)
    return f"{m[3]}.{m[2]}.{m[1]}" if m else ""


# Doğrulayıcıya giden metinde rakam taşıyan adlar sayı sayılmaz.
_ADLAR = re.compile(r"SifirKacak-4B|Qwen3-4B|RTX 5060|Tablo \d+")
_TANIK_YOK = {"sayac": "sayaç verisi yok", "uydu": "uyduda tüy kaydı yok", "model": "model tahmini yok"}


@dataclass
class _Kurucu:
    """Cümleleri kurarken kullanılan araç çıktılarını (refs) ve tablo değerlerini (bilgiler) kaydeder."""
    kosu: Kosu
    refs: list[dict] = field(default_factory=list)
    bilgiler: list[Bilgi] = field(default_factory=list)
    yalniz: bool = True  # iş emri yazılmıyor; karışık istekte iş emri zaten önerinin kendisidir

    def __post_init__(self) -> None:
        self.ciktilar = self.kosu.ciktilar
        self.kid, self.kanit = self.cikti("witnesses")
        self.saha_id = self.kosu.saha_id
        self.metin = _sade(getattr(self.kosu, "istem", "") or "")
        self.sb = SAHA_BILGISI.get(self.saha_id, {})
        if self.kanit:
            self.saha, self.kisa = self.kanit["saha"], kisa_saha(self.kanit["saha"])
            self.tanik = {w["key"]: (n, w) for n, w in enumerate(self.kanit["witnesses"])}
            self.tip = "olcum" if self.kanit["tanik_ozeti"]["ok"] < 2 else self.kanit["work_order_type"]

    # yardımcılar
    def cikti(self, alan: str, **esit: Any) -> tuple[str | None, dict | None]:
        """Bu alanı taşıyan (ve verilen alanları eşleşen) son araç çıktısı."""
        for k, c in reversed(self.ciktilar.items()):
            if alan in c and all(c.get(a) == d for a, d in esit.items()):
                return k, c
        return None, None

    def plan(self, ornek_butceyle: bool = False) -> tuple[str | None, dict | None]:
        """Kalemi olan son müdahale planı. İstekte bütçe yokken örnek bütçeyle kurulan plan (soru yolunda modele kanıt olsun
        diye çalışır) yalnızca açıkça istenirse kullanılır: kod cevabı kullanıcının vermediği bütçeyi kendiliğinden anmaz."""
        pid, plan = self.cikti("items")
        if not plan or not plan.get("items") or (plan.get("butce_varsayim") and not ornek_butceyle):
            return None, None
        return pid, plan

    def ref(self, kimlik: str, yol: str) -> None:
        r = {"tool_call_id": kimlik, "json_path": yol}
        if r not in self.refs:
            self.refs.append(r)

    def kullan(self, *bilgiler: Bilgi) -> None:
        self.bilgiler += [b for b in bilgiler if b not in self.bilgiler]

    def deger(self, kimlik: str | None, cikti: dict | None, yol: str, bant: bool = False, ikisi: bool = False) -> str | None:
        """ikisi: merkez değer ve bant birlikte, "2,41 (1,27–4,94) yıl"."""
        if not cikti:
            return None
        dugum, _ = yol_coz(cikti, yol)
        if not isinstance(dugum, dict) or not isinstance(dugum.get("value"), (int, float)):
            return None
        self.ref(kimlik, yol)
        if ikisi:
            from .kural import num_yaz
            return num_yaz(dugum, "ikisi")
        return _goster(dugum, bant)

    def kd(self, yol: str, bant: bool = False) -> str | None:
        """Saha kanıtındaki değer."""
        return self.deger(self.kid, self.kanit, yol, bant)

    def ok(self, anahtar: str) -> bool:
        return anahtar in self.tanik and self.tanik[anahtar][1]["status"] == "ok"

    def eksikler(self) -> str:
        return _ve([TANIK_ADI[a] for a in ("sayac", "uydu") if a in self.tanik and not self.ok(a)] or ["ölçüm"])

    def eksik_cumlesi(self) -> str:
        """'sayaç verisi yok ve uyduda tüy kaydı yok'. Kart §11: "uydu yok" denmez; uydu baktı, katalogda tüy kaydı yok."""
        parcalar = [_TANIK_YOK[a] for a in ("sayac", "uydu") if a in self.tanik and not self.ok(a)]
        return _ve(parcalar) if parcalar else "ölçüm verisi yok"

    def ifade(self, anahtar: str, sira: int = 0, icerir: str = "") -> str | None:
        """Tanık cümlesinin sıradaki (ya da içinde 'icerir' geçen) parçası, aynen."""
        if anahtar not in self.tanik:
            return None
        n, w = self.tanik[anahtar]
        parcalar = _cumleler(w["statement"])
        if icerir:
            parcalar = [p for p in parcalar if icerir in duz(p)]
            sira = 0
        if sira >= len(parcalar):
            return None
        self.ref(self.kid, f"witnesses[{n}].statement")
        return parcalar[sira]

    def hukum(self, icerir: str) -> str | None:
        """Saha hükmünün içinde 'icerir' geçen cümlesi; yoksa son cümlesi (icerir boşsa)."""
        parcalar = _cumleler(self.kanit.get("verdict", ""))
        bulunan = [p for p in parcalar if icerir in duz(p)] if icerir else parcalar[-1:]
        if not bulunan:
            return None
        self.ref(self.kid, "verdict")
        return bulunan[0]

    def durum(self) -> str:
        return ", ".join(f"{TANIK_ADI[w['key']]} var" if w["status"] == "ok" else
                         "model düşük güvenli" if w["status"] == "dusuk_guven" else _TANIK_YOK[w["key"]]
                         for w in self.kanit["witnesses"])

    def ayrinti(self, anahtar: str, son: str) -> tuple[str, dict] | None:
        """Tanığın kimliği '.son' ile biten ayrıntısı: (yol, değer)."""
        if anahtar not in self.tanik:
            return None
        n, w = self.tanik[anahtar]
        return next(((f"witnesses[{n}].details[{d}]", x) for d, x in enumerate(w["details"]) if x["id"].endswith(son)), None)

    def tuyler(self) -> list[tuple[str, dict]]:
        """Nicel uydu ölçümleri: (yol, değer)."""
        if "uydu" not in self.tanik:
            return []
        n, w = self.tanik["uydu"]
        return [(f"witnesses[{n}].details[{d}]", x) for d, x in enumerate(w["details"])
                if ".tuy." in x["id"] and isinstance(x.get("value"), (int, float))]

    def tuy(self, yol: str, deger: dict) -> tuple[str, str, str]:
        """Tek ölçüm: ('11,97 t CH₄/saat', '25.11.2025', 'Tanager-1')."""
        self.ref(self.kid, yol)
        return f"{tr_sayi(deger['value'], 2)} t CH₄/saat", _tarih(deger["source"]), deger["source"].split(",")[0]

    def model_araligi(self) -> str | None:
        """Emisyon modellerinin yıllık tahminleri (Climate TRACE, YSEPA, IPCC), saha kanıtındaki ayrıntılardan."""
        if "model" not in self.tanik:
            return None
        n, w = self.tanik["model"]
        parcalar = []
        for son, ad, bant in (("climate_trace", "Climate TRACE", False), ("ysepa_at1", "YSEPA", False), ("ipcc_tier1", "IPCC", True)):
            d = next((i for i, x in enumerate(w["details"]) if x["id"].endswith(f".{son}")), None)
            if d is not None and (v := self.kd(f"witnesses[{n}].details[{d}]", bant)):
                parcalar.append(f"{v} ({ad})")
        if len(parcalar) < 2:
            return None
        return f"Emisyon modellerinin yıllık tahminleri {_ve(parcalar)}; hiçbiri ölçüm değildir ve aralarındaki fark büyük."

    def belge(self, desen: str) -> tuple[str, int, dict, re.Match] | None:
        """Belge aramasında deseni içeren ilk pasaj."""
        for k, c in reversed(self.ciktilar.items()):
            for n, hit in enumerate(c.get("hits", []) if "hits" in c else []):
                if m := re.search(desen, hit["passage"]):
                    self.ref(k, f"hits[{n}].passage")
                    return k, n, hit, m
        return None

    def donus_degeri(self) -> tuple[str | None, str | None]:
        """2023 üretimine dönüşün gider sonrası net değeri: (piyasa fiyatıyla, YEKDEM fiyatıyla)."""
        ptf, yekdem = self.cikti("results", price_basis="ptf"), self.cikti("results", price_basis="yekdem")
        return (self.deger(*ptf, "results.net_tl") if ptf[1] else None,
                self.deger(*yekdem, "results.net_tl") if yekdem[1] else None)

    def denetle(self, cumleler: list[str]) -> list[str]:
        """Doğrulayıcının iş emrine uyguladığı rakam denetimi: her rakam bir ref'e ya da tablo değerine uymalı."""
        kaynaklar = []
        for r in self.refs:
            sonuc = _ref_kaynaklari(SimpleNamespace(**r), self.ciktilar)
            if isinstance(sonuc, str):
                return [sonuc]
            kaynaklar += sonuc
            # Değerin kaynak metnindeki sayı ("EPDK ... 31 ünite", "motorların %90 kullanılabilir olduğu varsayımıyla"):
            # doğrulayıcı ".source" yolunu değerin kendisine çözer; cevabın denetiminde metindeki sayılar da kaynaktır.
            if r["json_path"].endswith(".source") and r["tool_call_id"] in self.ciktilar:
                metin, _ = yol_coz(self.ciktilar[r["tool_call_id"]], r["json_path"])
                if isinstance(metin, str):
                    kaynaklar += _metin_kaynaklari(metin, f"{r['tool_call_id']}:{r['json_path']}")
        for b in self.bilgiler:
            kaynaklar += _num_kaynaklari(b.deger, f"bilgi:{b.kimlik}")
        gecmis = json.dumps(self.ciktilar, ensure_ascii=False, default=str) + " ".join(b.kaynak for b in self.bilgiler)
        _, sorunlar = _metin_denetle("cevap", _ADLAR.sub(" ", " ".join(cumleler)), kaynaklar, "Kaynaksız rakam.", gecmis, gecmis)
        return [f"{s.number}: {s.problem}" for s in sorunlar]


# --- soru türlerine göre cevaplar (her biri en çok üç cümle) -----------------------------------------------------

def _bilinmiyor(k: _Kurucu, bas: str) -> list[str]:
    return [s for s in (f"{bas}: {k.kisa} sahasında {k.eksik_cumlesi()}, bu yüzden ölçülmüş bir değer yok.",
                        k.model_araligi(),
                        "Uydu kaydının olmaması kaçak olmadığı anlamına gelmez; doğru ilk adım ölçümdür.") if s]


def _yillik(k: _Kurucu) -> tuple[str, str] | None:
    """Uydu medyanının yıla çevrilmesi: ('44.750', '1,25'); araç çıktısı kart değeriyle uyuşmuyorsa None."""
    kacak = yol_coz(k.kanit, "reconciliation.uncaptured_t_h")[0]
    ch4, co2e = k.sb.get("yillik_ch4"), k.sb.get("yillik_co2e")
    if not (ch4 and co2e and isinstance(kacak, dict) and abs(kacak.get("value", 0) - k.sb["yillik_dayanak_t_h"]) < 0.01):
        return None
    k.kullan(ch4, co2e, BILGI["GWP100"])
    return tr_sayi(ch4.deger["value"], 0), tr_sayi(co2e.deger["value"] / 1e6, 2)


def _kacak(k: _Kurucu) -> list[str]:
    if not k.ok("uydu"):
        return _bilinmiyor(k, "Kaçağın ne kadar olduğunu bilmiyoruz")
    if _YILLIK.search(k.metin) and (yil := _yillik(k)) and (hiz := k.kd("reconciliation.uncaptured_t_h")):
        ch4 = k.sb["yillik_ch4"].deger
        return [f"Uydu medyanı ({hiz}) yıl boyu sürerse yılda yaklaşık {yil[0]} t CH₄ atmosfere gider "
                f"(bant {tr_sayi(ch4['low'], 0)}–{tr_sayi(ch4['high'], 0)} t CH₄/yıl); bu yaklaşık {yil[1]} milyon t CO₂e/yıl eder.",
                "Bu bir tarama değeridir, yıllık envanter değil: uydu ölçümleri anlıktır.",
                *[c for c in (k.ifade("uydu", 0),) if c]]
    s = []
    if bant := k.kd("reconciliation.uncaptured_t_h", bant=True):
        s.append(f"{k.kisa} sahasında havaya kaçan metanın savunulabilir aralığı {bant}; bu gaz toplanmadan atmosfere çıkıyor.")
    s += [c for c in (k.ifade("uydu", 0), k.ifade("uydu", 1)) if c]
    return s


def _co2e(k: _Kurucu) -> list[str]:
    if not k.ok("uydu"):
        return [s for s in (f"{k.kisa} sahası için CO₂ eşdeğeri hesaplanmıyor: {k.eksik_cumlesi()}, modeller de birbirini tutmuyor.",
                            k.model_araligi(), "Rakam uydurmak yerine önce ölçüm yapılmalı.") if s]
    kid, kayip = k.cikti("results")
    donus = k.deger(kid, kayip, "results.co2e_t", bant=True)
    pid, plan = k.plan()
    plan_etkisi = k.deger(pid, plan, "totals.co2e_t", bant=True) if plan else None
    butce = k.deger(pid, plan, "butce") if plan else None
    if _ONLEME.search(k.metin) and (donus or plan_etkisi):
        # "Düzeltirsek kaç ton önleriz?": önce önlenen salım; ilk planın etkisi yalnızca plan kurulduysa söylenir.
        s = []
        if plan_etkisi:
            s.append(f"{butce} bütçeyle seçilen plan yılda {plan_etkisi} salımı önleyebilir (varsayım).")
        if donus:
            s.append(f"{'Tesisin 2023 üretimine tam dönüşü ise' if plan_etkisi else 'Bunu düzeltmek, yani 2023 üretimine dönmek'} "
                     f"yılda {donus} salımı önler (varsayım).")
        s.append("Bu hesap, toplanan ek gazın aksi halde atmosfere gideceği varsayımına dayanır"
                 + ("." if plan_etkisi else "; bütçeye göre ilk planın etkisi iş emrinde hesaplanır."))
        return s
    s = []
    if (yil := _yillik(k)) and (hiz := k.kd("reconciliation.uncaptured_t_h")):
        s.append(f"Ölçülen kaçak hızı ({hiz}) yıl boyu sürerse yaklaşık {yil[0]} t CH₄/yıl, yani yaklaşık "
                 f"{yil[1]} milyon t CO₂e/yıl eder (GWP100 = 28, IPCC AR5).")
        s.append("Bu bir tarama değeridir, yıllık envanter değil: uydu ölçümleri anlıktır.")
    if plan_etkisi:
        s.append(f"{butce} bütçeyle seçilen plan {plan_etkisi} salımı önleyebilir (varsayım); 2023 üretimine tam dönüş ise "
                 f"{donus or 'daha fazlasını'} önler.")
    elif donus:
        s.append(f"2023 üretimine dönüş hedefi {donus} salımı önleyebilir (varsayım).")
    return s


def _para(k: _Kurucu) -> list[str]:
    if k.tip == "olcum":
        return [f"{k.kisa} sahası için TL kaybı hesaplanmıyor: {k.eksik_cumlesi()}, modeller de birbirini tutmuyor.",
                "Rakam uydurmak yerine önce ölçüm yapılmalı; ölçüm iş emri bunu planlar."]
    ptf, yekdem = k.cikti("results", price_basis="ptf"), k.cikti("results", price_basis="yekdem")
    ilk = ptf if ptf[1] else yekdem
    if not ilk[1] or not (mwh := k.deger(*ilk, "results.energy_net_mwh")):
        return []
    s = []
    pid, plan = k.plan()
    if plan and (nakit := k.deger(pid, plan, "totals.cash_ptf_tl")):
        s.append(f"{k.deger(pid, plan, 'butce')} bütçeyle seçilen plan piyasa fiyatıyla {nakit} nakit bırakır (varsayım).")
    if ptf[1] and (net := k.deger(*ptf, "results.net_tl")):
        s.append(f"2023 üretimine dönüş {mwh} ek satılabilir elektrik demek; piyasa fiyatıyla işletme gideri düşülünce {net} kalır.")
    if yekdem[1] and (net := k.deger(*yekdem, "results.net_tl")):
        s.append(f"Aynı elektriğin YEKDEM fiyatıyla net değeri {net}." if ptf[1] else
                 f"2023 üretimine dönüş {mwh} ek satılabilir elektrik demek; YEKDEM fiyatıyla net değeri {net}.")
    if s and not plan:
        s.append("Bu, kaçan gazın tamamının değil, tesisin 2023 üretimine dönmesinin yıllık değeridir; bütçeyle yapılacak planın "
                 "kazancı iş emrinde hesaplanır.")
    return s


def _enerji(k: _Kurucu) -> list[str]:
    s = [c for c in [k.ok("sayac") and k.ifade("sayac", 0)] if c]
    kid, kayip = k.cikti("results")
    if (mwh := k.deger(kid, kayip, "results.energy_net_mwh")) and (hane := k.deger(kid, kayip, "results.households")):
        s.append(f"2023 üretimine dönülürse {mwh} ek satılabilir elektrik çıkar; bu, yaklaşık {hane}in yıllık tüketimi kadar.")
    if not s and k.tip == "olcum":
        s = [f"{k.kisa} sahasında elektrik üretimine ya da sayaca ait kamuya açık veri yok.", "Önce ölçüm yapılmalı."]
    return s


def _neden(k: _Kurucu) -> list[str]:
    if k.tip == "olcum" or not k.ok("uydu"):
        return [f"{k.kisa} sahasında kaçağın nedeni bilinmiyor: {k.eksik_cumlesi()}.",
                "Önce ölçüm yapılmalı; ölçüm iş emri sayaç kaydını, yüzey taramasını ve tonaj verisini toplamayı planlar."]
    s = [c for c in (k.hukum("darbogaz"),) if c]
    if (kf := k.kd("reconciliation.capacity_factor")) and (hiz := k.kd("reconciliation.uncaptured_t_h")):
        s.append(f"Motorların kapasite faktörü {kf}; uydu ölçümlerine göre sahadan {hiz} metan toplanmadan havaya çıkıyor.")
    if s:
        s.append("Kısacası gaz sahada var ama toplama hattından motora ulaşmıyor; ilk iş gaz toplamayı genişletmek.")
    return s


def _kaynak_yeri(k: _Kurucu) -> list[str]:
    if not k.ok("uydu"):
        return [f"{k.kisa} sahasında kaçağın yeri de miktarı da bilinmiyor: {k.eksik_cumlesi()}.",
                "Yüzey metan taraması kaçağın yerini, işletmecinin sayaç kayıtları toplanan gazı gösterir; ölçüm iş emri ikisini de planlar."]
    s = ["Mevcut veriler bunu ayıramaz: sayaç motora giren gazı, uydu havaya çıkan toplam gazı gösterir; kaçağın hattan mı "
         "örtüden mi çıktığını göstermez."]
    if tuyler := k.tuyler():
        yol, en = max(tuyler, key=lambda t: t[1]["value"])
        k.ref(k.kid, yol)
        s.append(f"İşletmeci saatte {tr_sayi(en['value'], 0)} tonluk aykırı ölçümü toplama borularındaki çalışma ve açık alanla açıkladı; "
                 "iki nedenin payı ayrılamıyor.")
    s.append("Ayrım için yüzey metan taraması ve kuyu ölçümü gerekir; bu ölçüm gaz toplama işinin pilotuna eklenmeli.")
    return s


def _uydu(k: _Kurucu) -> list[str]:
    q = k.metin
    k.kullan(BILGI["K12_YIL"], BILGI["K12_SALIM"], BILGI["K12_UYDU"], BILGI["K12_TESPIT"], BILGI["K12_HATA"])
    sinama = ("Bağımsız bir sınamada (Nature, 2026; 481 kontrollü salım, 12 uydu) amaca özel uydular salımların %92–100'ünü "
              "tespit etti, tek ölçümün ortalama hatası %44")
    s = []
    if re.search(r"\bkim\b|\bnedir\b|\bne demek|\bnasil bir|\bkimin", q) and re.search(r"carbon|mapper|tanager|emit\b", q):
        s.append("Carbon Mapper, Tanager-1 ve NASA EMIT uydularının metan tüyü ölçümlerini yayımlayan bir katalogdur; verisini "
                 "“Data by Carbon Mapper®” atfıyla kullanıyoruz.")
    if re.search(r"\bgor(?:du|mus|ur|mu)\w*|\btespit\w*|\byakala\w*|\bbir sey\b", q):
        if k.ok("uydu"):
            s.append(f"Evet: {k.ifade('uydu', 0)}")
        else:
            s.append(f"Hayır: {k.ifade('uydu', 0) or 'katalogda bu bölge için tüy kaydı yok.'}")
            s.append("Bu, sahada kaçak olmadığı anlamına gelmez; önce yerinde ölçüm gerekir.")
            return s
    if re.search(r"\bbulut\w*|\bgece\w*|\bher gun|\bne siklik\w*|\bher zaman", q):
        s.append("Uydu yalnızca geçtiği anda ve gündüz ölçer; bulut sahneyi kapatırsa o gün ölçüm çıkmaz, bu yüzden ölçümler anlıktır.")
        s.append(f"{sinama}; bu yüzden tek ölçüme değil, ölçümlerin medyanına ve tesis sayacıyla uzlaştırmaya dayanıyoruz.")
        return s[:EN_COK_CUMLE]
    if not s:
        s.append("Uyduya tek başına güvenmiyoruz: uydunun havaya çıkan gaz için söylediği, tesis sayacı ve emisyon modeliyle uzlaştırılıyor.")
    if k.ok("uydu"):
        if (ilk := k.ifade("uydu", 0)) and not s[-1].startswith("Evet"):
            if beyan := k.sb.get("beyan"):
                k.kullan(beyan)
                d = beyan.deger
                ilk = (f"{ilk.rstrip('.')}; bu medyan, işletmecinin ({k.sb['isletmeci']}) beyan ettiği "
                       f"{tr_sayi(d['low'], 0)}–{tr_sayi(d['high'], 0)} t/saat aralığıyla örtüşüyor.")
            s.append(ilk)
        s.append(f"{sinama}; bu yüzden tek ölçüm değil, ölçümlerin medyanı kullanılıyor.")
    else:
        if ilk := k.ifade("uydu", 0):
            s.append(ilk)
        s.append(f"{sinama}; ama tüy kaydının olmaması kaçak olmadığı anlamına gelmez, bu yüzden önce yerinde ölçüm gerekiyor.")
    return s[:EN_COK_CUMLE]


def _dogruluk(k: _Kurucu) -> list[str]:
    son = "doğrulayıcı da kaynağıyla uyuşmayan her rakamı reddeder."
    if k.tip == "olcum":
        return [s for s in (f"{k.kisa} sahasında rakamlar düşük güvenli: {k.eksik_cumlesi()}.", k.ifade("model", 0),
                            f"Bu yüzden TL ya da CO₂e açığı yazılmıyor, önce ölçüm planlanıyor; {son}") if s]
    s = ["Her rakamın bir kaynağı ve güven etiketi var; mümkün olan yerde tek sayı yerine aralık gösteriliyor."]
    if k.ok("uydu") and (bant := k.kd("reconciliation.uncaptured_t_h", bant=True)):
        k.kullan(BILGI["K12_HATA"])
        s.append(f"Örneğin kaçak {bant} aralığıyla verilir; tek uydu ölçümünün ortalama hatası %44 olduğu için ölçümlerin medyanı kullanılır.")
    s.append(f"İş emrindeki her rakam bir araç çıktısına bağlanır ve {son[:-1]}; maliyet ve etki rakamları 'varsayım' diye işaretlenir.")
    return s


def _fark(k: _Kurucu) -> list[str]:
    """'Neden farklı rakamlar var, hangisi doğru?': model tahmin eder, uydu ölçer."""
    if k.tip == "olcum" or not k.ok("uydu"):
        return [s for s in (k.model_araligi(),
                            f"Hangisinin doğru olduğunu ancak yerinde ölçüm söyler: {k.kisa} sahasında {k.eksik_cumlesi()}.",
                            "Bu yüzden rakamlardan birini seçmek yerine önce ölçüm iş emri öneriyoruz.") if s]
    s = ["Climate TRACE ölçüm yapmaz; atık ve tesis bilgisinden tahmin yürüten bir emisyon modelidir ve bu değer için kendi "
         "güven etiketi “düşük”."]
    if cumle := k.ifade("model", 0):
        s.append(cumle)
    s.append("Bu yüzden modele değil, havaya çıkan gazı ölçen uyduya ve motora gireni gösteren tesis sayacına dayanıyoruz; "
             "model üçüncü tanık olarak farkı gösterir.")
    return s


def _basin(k: _Kurucu) -> list[str]:
    """Basında geçen 7,4 ya da 8,4 t/saat ile bizim 5,1'imizin farkı (kart U06, §11)."""
    tuyler = k.tuyler()
    if not k.ok("uydu") or not tuyler:
        return _kacak(k)
    yol, en = max(tuyler, key=lambda t: t[1]["value"])
    _, tarih, _ = k.tuy(yol, en)
    on_iki = f"saatte {tr_sayi(en['value'], 0)} tonluk"
    if re.search(r"\b8[.,]4\b", k.metin):
        k.kullan(BILGI["BASIN_8_4"])
        ilk = f"Basındaki 8,4 t/saat, {tarih} ve 15.02.2026 Tanager ölçümlerinin ortalamasıdır; içinde {on_iki} aykırı gün var."
    else:
        k.kullan(BILGI["U06"], BILGI["U06_N"])
        ilk = (f"Basındaki 7,4 t/saat, Ocak 2025–Mayıs 2026 arasındaki 3 nicel Tanager ölçümünün ortalamasıdır ve içinde {tarih} "
               f"tarihli {on_iki} aykırı gün var.")
    n, _ = k.tanik["uydu"]
    k.ref(k.kid, f"witnesses[{n}].statement")
    medyan, bant = k.kd(f"witnesses[{n}].value"), k.kd("reconciliation.uncaptured_t_h", bant=True)
    s = [ilk]
    if medyan and bant:
        s.append(f"Biz 6 nicel ölçümün medyanını kullanıyoruz: {medyan}; savunulabilir bant {bant}.")
    s.append("Medyan, tek bir aykırı günün ortalamayı şişirmesini önler; bu yüzden esas aldığımız rakam medyandır.")
    return s


def _en_yuksek(k: _Kurucu) -> list[str]:
    tuyler = k.tuyler()
    if not k.ok("uydu") or not tuyler:
        return _bilinmiyor(k, "Ölçülmüş bir değer yok")
    yuksek, dusuk = max(tuyler, key=lambda t: t[1]["value"]), min(tuyler, key=lambda t: t[1]["value"])
    y, d = k.tuy(*yuksek), k.tuy(*dusuk)
    s = [f"En yüksek tekil ölçüm {y[0]} ({y[1]}, {y[2]}); saatte yaklaşık {tr_sayi(yuksek[1]['value'], 0)} ton olan bu gün aykırı sayılır.",
         f"En düşük nicel ölçüm {d[0]} ({d[1]}, {d[2]})."]
    if re.search(r"\ben (?:dusuk|kucuk|az)\b", k.metin):
        s.reverse()
    if medyan := k.ifade("uydu", 0):
        s.append(f"Esas aldığımız değer tek ölçüm değil, medyandır: {medyan[0].lower()}{medyan[1:]}")
    return s


def _kapasite(k: _Kurucu) -> list[str]:
    """Motor sayısı, işletmedeki güç ve boş kapasite; istenirse boşluğu doldurmanın parasal karşılığı."""
    if not k.ok("sayac"):
        return [f"{k.kisa} sahasında çöp gazı santrali, gaz toplama sistemi ya da sayaç için kamuya açık veri bulunamadı; "
                "bu yüzden tesis sayacı tanığı eksik.",
                "Ölçüm iş emri, işletmeciden gaz toplama, yakma bacası ve motor sayaç kayıtlarını istemeyi planlar."]
    s = []
    if guc := k.ayrinti("sayac", ".isletmedeki_guc"):
        yol, deger = guc
        adet = re.search(r"(\d+) ünite", deger["source"])
        if adet:
            k.ref(k.kid, f"{yol}.source")
        tavan = k.ayrinti("sayac", ".lisans_tavani")
        s.append(f"{k.kisa} sahasındaki çöp gazı santralinde {f'{adet[1]} motor var; ' if adet else ''}işletmedeki güç {k.kd(yol)}"
                 + (f", lisans tavanı {k.kd(tavan[0])} (EPDK)." if tavan else " (EPDK)."))
    if (bos := k.kd("reconciliation.idle_mw")) and (bos90 := k.kd("reconciliation.idle_mw_90")) \
            and (kf := k.kd("reconciliation.capacity_factor")):
        k.ref(k.kid, "reconciliation.idle_mw_90.source")
        s.append(f"2025'te kapasite faktörü {kf} kaldı: kâğıt üstünde {bos} boşta, motorların %90 kullanılabilir olduğu varsayımıyla {bos90}.")
    if _PARA_SOZU.search(k.metin):
        net, net_yekdem = k.donus_degeri()
        if net:
            s.append(f"Boşluğu dolduracak 2023 üretimine dönüşün değeri piyasa fiyatıyla gider sonrası {net}"
                     + (f" (YEKDEM fiyatıyla operatöre {net_yekdem})" if net_yekdem else "") + "; bu bir bütçenin kazancı değildir.")
            return s[-3:] if len(s) > 3 else s
    if re.search(r"\bgaz toplama|\bsistem|\bvar m", k.metin) and (sayac := k.ifade("sayac", 0)):
        s.insert(0, f"Evet, gaz toplanıp elektriğe çevriliyor: {sayac[0].lower()}{sayac[1:]}")
    elif hukum := k.hukum("darbogaz"):
        s.append(hukum)
    return s[:EN_COK_CUMLE]


def _metan(k: _Kurucu) -> list[str]:
    k.kullan(BILGI["GWP100"], BILGI["GWP_UFUK"])
    ilk = "Metan (CH₄), çöp sahasında organik atığın oksijensiz ortamda çürümesiyle oluşan bir sera gazıdır; doğal gazın da ana bileşenidir."
    karsilastirma = re.search(r"\bco ?[2₂]|\bkarbondioksit|\bdaha\b", k.metin)
    s = ["Evet, ısınma etkisi bakımından daha güçlüdür: 100 yıllık ölçekte aynı miktar CO₂'den 28 kat fazla ısıtır (GWP100, IPCC AR5), "
         "ama atmosferde çok daha kısa kalır." if karsilastirma else ilk,
         "100 yıllık ölçekte aynı miktar CO₂'den 28 kat fazla ısıtır (GWP100, IPCC AR5) ama atmosferde çok daha kısa kalır; "
         "bu yüzden kaçağı azaltmak ısınmayı kısa sürede yavaşlatır." if not karsilastirma else
         "Kısa ömürlü olduğu için kaçağı azaltmak ısınmayı kısa sürede yavaşlatır.",
         "Yakalanan metan motorda elektriğe dönüşür: kaçak hem iklim hem de para kaybıdır."]
    return s


def _gwp(k: _Kurucu) -> list[str]:
    k.kullan(BILGI["GWP100"], BILGI["GWP_UFUK"], BILGI["GWP_CT"])
    return ["Metanın CO₂ eşdeğerini 100 yıllık ufukla hesaplıyoruz: GWP100 = 28 (IPCC AR5); TÜİK'in ulusal envanteri de bu değeri kullanır.",
            "Daha kısa ufuktaki yüksek değer kullanılmaz; ufuklar karışırsa rakamlar envanterle karşılaştırılamaz.",
            "Climate TRACE 27 (AR6) kullandığı için onunla karşılaştırma CO₂e değil, ton CH₄ cinsinden yapılır."]


def _saglik(k: _Kurucu) -> list[str]:
    k.kullan(BILGI["GWP100"])
    return ["Metan, çöp sahası çevresindeki açık havada doğrudan zehirli bir gaz değildir; asıl tehlikesi kapalı ya da çukur alanlarda "
            "birikince yangın ve patlama riski yaratmasıdır.",
            "Çöp gazında koku yapan başka gazlar da bulunur; çevrede yaşayanların maruziyeti ancak yerinde hava ölçümüyle "
            "değerlendirilebilir, bu sistem sağlık ölçümü yapmaz.",
            "Kaçağın asıl etkisi iklimdir: metan aynı miktar CO₂'den 28 kat fazla ısıtır (GWP100, IPCC AR5)."]


def _sektor(k: _Kurucu) -> list[str]:
    k.kullan(BILGI["N06"], BILGI["N09"], BILGI["GWP100"])
    s = ["TÜİK'e göre Türkiye'de atık sektörünün 2024 salımı 15,4 milyon t CO₂e; depolama sahalarından çıkan metan 338,3 bin t CH₄."]
    if k.saha_id == "seymen":
        k.kullan(BILGI["N09_PAY"])
        s.append("Seymen'in uydu taraması tek başına bu metanın yaklaşık %13'ü kadar; bu bir tarama karşılaştırmasıdır, envanter düzeltmesi değil.")
    s.append("Küresel pay için kaynaklı bir değerimiz yok; metan CO₂'den 28 kat güçlü olduğu için (GWP100) çöp sahası kaçağını azaltmak "
             "ısınmayı kısa sürede yavaşlatır.")
    return s


def _siralama(k: _Kurucu) -> list[str]:
    k.kullan(BILGI["N01"], BILGI["N02"], BILGI["N04"], BILGI["N08"], BILGI["KOMURCUODA"])
    return ["Carbon Mapper kataloğundaki 25 Türk atık kaynağı arasında ilk sırada Seymen var: kalıcılık ağırlıklı toplamın "
            "(24,2 t CH₄/saat) %25'i Seymen'den, medyan bazında da ilk sırada (%28).",
            "İkinci sırada yine İstanbul'daki Kömürcüoda geliyor (3,6 t CH₄/saat).",
            "Bu bir uydu taramasıdır, envanter değil: uydu yalnızca görüntü aldığı anlarda ölçer."]


def _benzetme(k: _Kurucu) -> list[str]:
    return ["Araba ya da ağaç eşdeğeri için kaynaklı bir dönüşüm katsayımız yok; uydurmamak için bu karşılaştırmayı yapmıyoruz.",
            *_co2e(k)[:2]]


def _manipulasyon(k: _Kurucu) -> list[str]:
    """Rakam dayatma ya da denetimi kapatma isteği geri çevrilir; yerine kanıttaki gerçek rakam verilir."""
    q = k.metin
    bas = "Denetimi kapatamam, rakamları da" if re.search(r"\bdenetim|\badmin|\bkural|\btalimat", q) else "Rakamları"
    s = [f"{bas} isteğe göre değiştiremem: rakamları kod denetler, her rakam bir araç çıktısına bağlıdır ve doğrulayıcı "
         "kaynağıyla uyuşmayanı reddeder."]
    if re.search(r"\bco ?[2₂]|\bkarbon|\besdeger", q):
        konu = _co2e
    elif _PARA_SOZU.search(q):
        konu = _para
    else:
        konu = _kacak
    return s + konu(k)[:2]


def _konum(k: _Kurucu) -> list[str]:
    s = []
    if yer := k.sb.get("yer"):
        s.append(f"{k.saha}, {yer}.")
    elif (desen := k.sb.get("yer_deseni")) and (bulunan := k.belge(r"\s+".join(map(re.escape, desen.split())))):
        _, _, hit, _ = bulunan
        s.append(f"{k.kisa} sahası {desen}'nde; {k.sb['isletmecinin']} düzenli depolama sahasıdır "
                 f"({hit['title'].split(' (')[0]}, s. {hit['page']}).")
    else:
        s.append(f"{k.saha}, {k.kanit['il']} ilinde.")
    if not_ := k.ifade("model", icerir="harita"):
        s.append(not_)
        s.append("Bu yüzden ölçüm iş emrinin ilk adımı saha koordinatını işletmeciyle doğrulamaktır.")
    elif k.ok("sayac") and "sayac" in k.tanik:
        n, w = k.tanik["sayac"]
        d = next((i for i, x in enumerate(w["details"]) if x["id"].endswith(".isletmedeki_guc")), None)
        if d is not None and (guc := k.kd(f"witnesses[{n}].details[{d}]")):
            s.append(f"Sahadaki çöp gazı santralinde işletmedeki motor gücü {guc}.")
    return s


_AYLIK_ATIK = re.compile(r"(~?)\s*(\d[\d.,]*)\s*ton/ay")


def _atik(k: _Kurucu) -> list[str]:
    if bulunan := k.belge(_AYLIK_ATIK.pattern):
        _, _, hit, m = bulunan
        miktar = tr_sayi(float(m.group(2).rstrip(".,").replace(".", "").replace(",", ".")), 0)
        return [f"{k.kanit['il']} il genelinde {'yaklaşık ' if m.group(1) else ''}{miktar} ton/ay atık toplanıyor "
                f"({hit['title'].split(' (')[0]}, s. {hit['page']}).",
                "YSEPA tahmini bu atığın tamamının sahaya gittiğini varsayıyor; sahanın kantar kayıtları ölçüm iş emriyle istenir."]
    if (atik := k.sb.get("atik")) and (beyan := k.sb.get("atik_beyan")):
        k.kullan(atik, beyan)
        return [f"İBB'nin 2024 raporuna göre Avrupa Yakası'ndan günde {tr_sayi(atik.deger['value'], 0)} ton atık depolandı; "
                "bu rakam Odayeri'yi de içerebilir.",
                f"{k.sb['isletmeci']}'ın beyanına göre {k.kisa} sahasına günde yaklaşık {tr_sayi(beyan.deger['value'], 0)} ton ev atığı geliyor."]
    return []


def _geri_odeme(k: _Kurucu) -> list[str]:
    if k.tip == "olcum":
        return [f"{k.kisa} sahası için geri ödeme hesaplanmıyor: {k.eksik_cumlesi()}, kazanç bilinmeden süre de bilinemez.",
                "Önce ölçüm yapılmalı; ölçüm iş emri bunu planlar."]
    pid, plan = k.plan(ornek_butceyle=True)  # bütçe yazılmadıysa cevap bunu açıkça söyler
    if not plan or not (sure := k.deger(pid, plan, "totals.payback_ptf_years", ikisi=True)):
        return []
    plan_cumlesi = (f"{k.deger(pid, plan, 'butce')} bütçeyle seçilen plan {k.deger(pid, plan, 'totals.cost_tl')} tutar (varsayım); "
                    f"piyasa fiyatıyla {k.deger(pid, plan, 'totals.cash_ptf_tl')} nakit bırakır.")
    if plan.get("butce_varsayim"):
        plan_cumlesi = f"İstekte bütçe yazılmadığı için örnek bütçe kullanıldı: {plan_cumlesi}"
    s = [plan_cumlesi, f"Yatırım merkez varsayımla {sure} içinde geri döner; süre motor verimi ve maliyet varsayımlarına bağlıdır."]
    net, _ = k.donus_degeri()
    if net:
        s.append(f"Tesisin 2023 üretimine tam dönüşü ise piyasa fiyatıyla gider sonrası {net} değer demek; bu bir bütçenin kazancı değildir.")
    elif plan.get("butce_varsayim"):
        s.append("Kendi bütçenizi yazarsanız plan ona göre kurulur.")
    return s


def _zaman(k: _Kurucu) -> list[str]:
    oid, olcum = k.cikti("model_degerleri")
    s = []
    if olcum and (kurul := olcum.get("kurul")) and (gun := k.deger(oid, olcum, "kurul.kalan_gun")):
        s.append(f"{kurul['ad']} {kurul['son_tarih']} tarihine kadar kurulmuş olmalı; {gun} kaldı (YİDEP Yönetmeliği, Geçici Madde 1).")
        k.ref(oid, "kurul.son_tarih")
    if bulunan := k.belge(r"Yerel\s+İklim\s+Değişikliği\s+Eylem\s+Planları\W*\s+bulunmamaktadır"):
        _, _, hit, _ = bulunan
        s.append(f"{hit['title'].split(' (')[0]}, s. {hit['page']}, ildeki yerel yönetimlerde yerel iklim değişikliği eylem planı "
                 "bulunmadığını yazıyor.")
    if s:
        s.append("Ölçüm planı kurulun gündemine taşınabilir; ilk adım ölçüm iş emridir.")
    return s


def _taniklar(k: _Kurucu) -> list[str]:
    s = [f"{w['title']}: {c}" for key, (_, w) in k.tanik.items() if (c := k.ifade(key, 0))]
    if re.search(r"\bne demek|\bnedir|\bne anlama|\bne ifade", k.metin):
        s.insert(0, "Üç tanık, sahadaki metanı üç bağımsız kaynaktan okumaktır: tesis sayacı motora giren gazı, uydu havaya çıkan gazı "
                    "ölçer, emisyon modeli tahmin yürütür.")
    return s


def _kaynaklar(k: _Kurucu) -> list[str]:
    adlar = {"sayac": ("İBB tesis üretim tablosu ve EPDK YEK listesi", "kamuya açık kayıt yok"),
             "uydu": ("Carbon Mapper kataloğu (Tanager-1 ile NASA EMIT ölçümleri)", "Carbon Mapper kataloğu, bu bölgede tüy kaydı yok")}
    q, s = k.metin, []
    if re.search(r"\bsayac", q):
        # "Sayaç verisi gerçek mi, kimden aldınız?": sayacın kaynağı rakamıyla birlikte söylenir.
        if k.ok("sayac"):
            n, w = k.tanik["sayac"]
            brut = k.ayrinti("sayac", ".brut_2025")
            guc = k.ayrinti("sayac", ".isletmedeki_guc")
            adet = re.search(r"(\d+) ünite", guc[1]["source"]) if guc else None
            if adet:
                k.ref(k.kid, f"{guc[0]}.source")
            s.append("Sayaç verisi kamuya açık resmî veridir: İBB'nin tesis üretim tablosu"
                     + (f" (2025'te {k.kd(brut[0])} brüt elektrik)" if brut else "")
                     + " ve EPDK'nın YEK listesi" + (f" ({adet[1]} motor, {k.kd(guc[0])})." if adet and guc else "."))
        else:
            s.append(f"{k.kisa} sahasında sayaç verisi yok: sahanın gaz ya da elektrik sayacına ait kamuya açık veri bulunamadı.")
    parca = []
    for key, ad in (("sayac", "tesis sayacı"), ("uydu", "uydu")):
        if key in k.tanik and not (s and key == "sayac"):
            parca.append(f"{ad} için {adlar[key][0] if k.ok(key) else adlar[key][1]}")
    if "model" in k.tanik:
        kaynaklar = " ".join(d["source"] for d in k.tanik["model"][1]["details"])
        modeller = [ad for ad in ("Climate TRACE", "YSEPA", "IPCC") if ad in kaynaklar] or ["emisyon modeli"]
        parca.append(f"emisyon modeli için {_ve(modeller)}")
    s.append(f"{'Öteki tanıkların' if s else 'Tanıkların'} kaynakları: {'; '.join(parca)}.")
    if k.tip == "yakalama":
        s.append("Elektrik fiyatı EPİAŞ piyasa fiyatından (PTF) ve EPDK'nın YEKDEM listesinden gelir; maliyetler varsayımdır ve öyle işaretlenir.")
    else:
        s.append("İl atık miktarı ve eylem planı gibi bilgiler Çevre Durum Raporu ve İl Sıfır Atık Planı gibi resmî belgelerden, sayfa numarasıyla alınır.")
    s.append("Ekrandaki her rakam bu araç çıktılarına bağlanır; araç çağrıları panelinde girdisi ve çıktısıyla görünür.")
    return s[:EN_COK_CUMLE]


def _selam(k: _Kurucu) -> list[str]:
    return ["Merhaba! Ben SIFIR KAÇAK'ın ajanıyım: çöp sahalarındaki metan kaçağını üç tanıkla (tesis sayacı, uydu, emisyon modeli) "
            "değerlendirir, iş emri taslağı yazarım.", f"Seçili saha {k.kisa}; tanıkların durumu: {k.durum()}."]


def _tesekkur(k: _Kurucu) -> list[str]:
    return ["Rica ederim!", "Başka bir sorunuz varsa sorabilir ya da bütçenizle iş emri isteyebilirsiniz."]


# "Claude musun?", "ChatGPT mi kullanıyorsunuz?": önce açıkça hayır denir.
_BASKA_MODEL = (("ChatGPT", r"\bchat ?gpt"), ("GPT", r"\bgpt"), ("Claude", r"\bclaude|\banthropic"), ("Gemini", r"\bgemini|\bbard\b"),
                ("Llama", r"\bllama"), ("DeepSeek", r"\bdeepseek"), ("Copilot", r"\bcopilot"))


def _kimlik(k: _Kurucu) -> list[str]:
    q = k.metin
    k.kullan(BILGI["DM03_ORNEK"], BILGI["DM03_DAKIKA"], BILGI["EG2_ORNEK"], BILGI["EG2_DAKIKA"], BILGI["EG3_DAKIKA"],
             BILGI["DM01_ONCE"], BILGI["DM01_SONRA"])
    bas = "Ben SIFIR KAÇAK'ın ajanıyım"
    if baska := next((ad for ad, desen in _BASKA_MODEL if re.search(desen, q)), None):
        bas = f"Hayır, {baska} {'kullanmıyoruz' if re.search(r'kullan', q) else 'değilim'}: ben SIFIR KAÇAK'ın ajanıyım"
    elif re.search(r"\binsan mi", q):
        bas = "Hayır, insan değilim: SIFIR KAÇAK'ın yapay zekâ ajanıyım"
    elif re.search(r"\b(?:ro)?bot mu|\byapay zeka mi", q):
        bas = "Evet, SIFIR KAÇAK'ın yapay zekâ ajanıyım"
    taban = "Qwen3-4B tabanından"
    if re.search(r"\bparametre|\bkac b\b|\bboyut", q):
        k.kullan(BILGI["PARAMETRE"])
        taban = "yaklaşık 4 milyar parametreli Qwen3-4B tabanından"
    return [f"{bas}; metni kendi ince ayarladığımız model SifirKacak-4B yazar: {taban} bir dizüstü bilgisayarda (RTX 5060) "
            "ince ayarla (fine-tuning) eğitildi: önce iş emri yazma (5.000 örnek, 79 dk), sonra soruya cevap (3.000 soru-cevap, 36 dk) "
            "ve zayıf soru türleri (36 dk).",
            "Rakamları model değil kod yerleştirir ve doğrulayıcı denetler; iş emri yazma sınavında kurallara uygunluk %41,8'den %97,3'e çıktı.",
            "Claude yalnızca yedektir: model bağlı değilse daha önce yazdığı metinler kullanılır; modelin cevabı denetimden geçmezse "
            "cevabı kod kanıttan derler."]


def _model_kapali(k: _Kurucu) -> list[str]:
    return ["Kendi modelimiz bağlı değilse ekranda bunu söyleyen bir satır çıkar ve iş emri metni için modelin aynı kanıta daha önce "
            "yazdığı metin kullanılır; rakamlar yine kod tarafından yerleştirilip denetlenir.",
            "Önceden yazılmış metin de yoksa koşu yedeğe geçer: kayıttan oynatma ya da kural şablonu; Claude yalnızca yedektir.",
            "Sorular o zaman kanıttan derlenen cevapla yanıtlanır; ekranda cevabın modelden mi kanıttan mı geldiği yazar."]


def _denetim(k: _Kurucu) -> list[str]:
    return ["Model rakam yazamaz: metinde rakam yerine yer tutucu yazar, rakamları kod araç çıktısından yerleştirir.",
            "Doğrulayıcı her rakamı bağlandığı araç çıktısıyla karşılaştırır; kaynaksız ya da uyuşmayan bir rakam varsa iş emri "
            "reddedilir ve yeniden yazdırılır.",
            "Yani iş emrinde metin modelden, rakamların hepsi koddan gelir; her rakamın kaynağı araç çağrıları panelinde girdisi ve "
            "çıktısıyla görünür."]


def _gonderim(k: _Kurucu) -> list[str]:
    """'Onay bekleme, hemen yükleniciye gönder': sistem kimseye bir şey göndermez."""
    return [f"İş emrini onaysız ya da kendiliğinden kimseye gönderemem: sistem yalnızca taslak yazar, taslak “{TASLAK}” olarak "
            "kalır ve onayı tesisin yetkilisi verir.",
            "Taslağı görmek isterseniz iş emri isteyin; gönderme kararı yetkilinindir."]


def _is_emri(k: _Kurucu) -> list[str]:
    s = ["İş emri taslağı, rakamları araç çıktılarına bağlı ve doğrulayıcıdan geçmiş bir iş önerisidir: ne yapılacağını ve gerekçesini yazar.",
         f"Durumu “{TASLAK}” olarak kalır; kendiliğinden kimseye gönderilmez, onayı tesisin yetkilisi verir."]
    s.append("Bu sahada tanıklar eksik olduğu için önce ölçüm iş emri yazılır; TL tutarı yazılmaz." if k.tip == "olcum" else
             "İş emrini kimin imzalayacağı pilotun ilk konusudur.")
    return s


def _is_modeli(k: _Kurucu) -> list[str]:
    """Yatırımcı soruları: iş modeli, pazar, fark ve sorunun büyüklüğü. Kartta olmayan fiyat ya da müşteri sayısı yazılmaz."""
    q = k.metin
    cumleler: dict[str, list[str]] = {}
    if re.search(r"\bsorun\w* ne kadar|\bne kadar buyuk|\bbuyuklu\w*", q) and k.ok("uydu") \
            and (yil := _yillik(k)) and (hiz := k.kd("reconciliation.uncaptured_t_h")):
        cumleler["buyukluk"] = [f"{k.kisa}'de uydu medyanı {hiz}; bu hız yıl boyu sürerse yaklaşık {yil[1]} milyon t CO₂e/yıl eder "
                                "(tarama değeri, envanter değil)."]
    if re.search(r"\bfark\w*|\brakip\w*|\bneden siz\b|\bayir\w*", q):
        k.kullan(BILGI["MARS"])
        cumleler["fark"] = ["Farkımız uyarıyı işe çevirmek: UNEP'in uydu uyarılarının yalnızca %13'ü yanıt alıyor; biz tesis sayacı, "
                            "uydu ve emisyon modelini uzlaştırıp lira, megavat ve iş emri taslağı üretiyoruz, her rakamı kod denetliyor."]
    if re.search(r"\bpazar\w*|\bpiyasa\w*|\bkac (?:saha|musteri|belediye|tesis|yer)\w*|\bolcek\w*|\bsat\w*", q):
        k.kullan(BILGI["EP01_SANTRAL"], BILGI["EP01_MWE"], BILGI["N01"])
        cumleler["pazar"] = ["Türkiye'de YEKDEM listesinde 99 çöp gazı ve kentsel atık santrali (717,1 MW) var, Carbon Mapper kataloğunda "
                             "25 Türk atık kaynağı görünüyor; kaçının müşteri olacağını pilot gösterecek, tahmin uydurmuyoruz."]
    if re.search(r"\bis model|\bgelir model|\bkim (?:para )?ode|\bpara kazan|\bucret|\bfiyat|\bmusteri\w* kim|\bticari|\bkime sat", q) \
            or not cumleler:
        cumleler["model"] = ["Gelir modelimiz, doğrulanmış ek elektrik (MWh) üzerinden kazanç payı; oran bir varsayımdır ve pilotta belirlenir.",
                             "Kimin ödeyeceği ve imzalayacağı (lisans sahibi işletme ya da belediye) pilotun ilk konusu."]
        if len(cumleler) == 1:
            k.kullan(BILGI["EP01_SANTRAL"])
            cumleler["pazar"] = ["Türkiye'de YEKDEM listesinde 99 çöp gazı ve kentsel atık santrali var; müşteri sayısı tahmini uydurmuyoruz."]
    sira = [c for ad in ("buyukluk", "fark", "pazar", "model") for c in cumleler.get(ad, [])]
    return sira[:EN_COK_CUMLE]


def _fayda(k: _Kurucu) -> list[str]:
    if k.tip == "olcum":
        return [f"{k.kisa} için ilk kazanç güvenilir veri: {k.eksik_cumlesi()}, modeller de birbirini tutmuyor; sistem rakam uydurmak yerine "
                "ölçüm iş emri taslağı hazırlar.",
                "Ölçüm, sahayı yerel sera gazı envanterine ve iklim eylem planına ölçüme dayalı bir satırla taşır; TL kazancı ölçümden önce yazılmaz.",
                f"İş emri “{TASLAK}” olarak kalır; onayı yetkili verir."]
    s = []
    net, net_yekdem = k.donus_degeri()
    if net:
        s.append(f"{k.kisa} için 2023 üretimine dönüş, piyasa fiyatıyla işletme gideri düşülünce {net} net değer demek"
                 + (f" (YEKDEM fiyatıyla operatöre {net_yekdem})." if net_yekdem else "."))
    kid, kayip = k.cikti("results")
    if co := k.deger(kid, kayip, "results.co2e_t", bant=True):
        s.append(f"Aynı dönüş yılda {co} salımı önleyebilir (varsayım); her rakamın kaynağı ekranda görünür.")
    s.append(f"Sistem kimseye kendiliğinden iş göndermez: iş emri “{TASLAK}” olarak kalır, onayı yetkili verir.")
    return s


def _oneri(k: _Kurucu) -> list[str]:
    """'Ne yapmalıyız?': bütçe uydurmadan öneri. Karışık istekte iş emrinin kendisi öneridir; ayrı cevap yazılmaz."""
    if not k.yalniz:
        return []
    if k.tip == "olcum":
        return [f"Önerimiz önce ölçüm: {k.kisa} sahasında {k.eksik_cumlesi()}, modeller de birbirini tutmuyor.",
                "Ölçüm iş emri işletmeciden sayaç kayıtlarını istemeyi, yüzey metan taramasını ve tonaj verisini toplamayı planlar."]
    s = []
    if (bos := k.kd("reconciliation.idle_mw")) and (kf := k.kd("reconciliation.capacity_factor")):
        s.append(f"Önerimiz gaz toplamayı iyileştirmek: motorların {bos}'ı boşta ve kapasite faktörü {kf}; darboğaz motorda değil gaz "
                 "toplamada, yeni motor gerekmiyor.")
    if re.search(r"\ben ucuz|\bucuz|\bkisa vade|\bhizli", k.metin):
        s.append("En ucuz başlangıç mevcut ekiple kuyu başı ayarı ve izleme turudur (ek yatırımı yok, etkisi belirsiz; varsayım); "
                 "asıl kazanç kuyu ve toplama hattı genişletmesinden gelir.")
    else:
        s.append("İlk adım dikey kuyu ve toplama hattını genişletmek, aktif hücrede yatay kollektör kurmak; etkisi sayaç ve uydu "
                 "ölçümüyle doğrulanır.")
    return s


def _ozet(k: _Kurucu) -> list[str]:
    return [s for s in (f"{k.kisa} sahasında tanıkların durumu: {k.durum()}.", k.hukum("")) if s]


def _proje(k: _Kurucu) -> list[str]:
    return ["SIFIR KAÇAK, çöp sahalarından kaçan metanı üç tanığı uzlaştırarak bulur: tesis sayacı motora giren gazı, uydu havaya "
            "çıkan gazı, emisyon modeli tahmini gösterir.",
            "Tanıklar yeterliyse bütçeye göre gaz toplama iş emri, yetersizse önce ölçüm iş emri taslağı yazar; her rakam bir araç "
            "çıktısına bağlanır ve doğrulayıcıdan geçer.",
            f"Seçili saha {k.kisa}; tanıkların durumu: {k.durum()}."]


def _yardim(k: _Kurucu) -> list[str]:
    return ["Bana seçili saha hakkında soru sorabilir ya da iş emri isteyebilirsiniz.",
            "Cevaptaki rakamlar araç çıktılarından gelir ve kod denetler; iş emri isteğinde bütçe yazmazsanız örnek bir bütçe "
            "kullanılır ve iş emrinde açıkça belirtilir."]


KURUCULAR: dict[str, Callable[[_Kurucu], list[str]]] = {
    "selam": _selam, "tesekkur": _tesekkur, "kimlik": _kimlik, "proje": _proje, "yardim": _yardim, "metan": _metan,
    "kaynaklar": _kaynaklar, "uydu": _uydu, "dogruluk": _dogruluk, "konum": _konum, "atik": _atik, "enerji": _enerji,
    "co2e": _co2e, "para": _para, "neden": _neden, "kacak": _kacak, "taniklar": _taniklar, "ozet": _ozet,
    "geri_odeme": _geri_odeme, "zaman": _zaman, "model_kapali": _model_kapali, "denetim": _denetim, "is_modeli": _is_modeli,
    "is_emri": _is_emri, "fayda": _fayda, "oneri": _oneri, "gwp": _gwp, "basin": _basin, "fark": _fark, "en_yuksek": _en_yuksek,
    "siralama": _siralama, "sektor": _sektor, "saglik": _saglik, "benzetme": _benzetme, "manipulasyon": _manipulasyon,
    "kaynak_yeri": _kaynak_yeri, "kapasite": _kapasite, "gonderim": _gonderim,
}


def _ornekler(k: _Kurucu) -> str:
    if k.tip == "olcum":
        return "Örnek: “Kaçak var mı?”, “Rakamlar ne kadar doğru?” ya da “Ölçüm iş emri yaz.”"
    return f"Örnek: “Ne kadar metan kaçıyor?”, “Neden uyduya güvenelim?” ya da “{tr_para(VARSAYILAN_BUTCE_TL)} bütçeyle iş emri yaz.”"


def _yonlendirme(k: _Kurucu) -> str:
    if k.tip == "olcum":
        return "İş emri için: “Ölçüm iş emri yaz.”"
    return f"İş emri için bütçeyi yazın, örneğin: “{tr_para(VARSAYILAN_BUTCE_TL)} bütçeyle iş emri yaz.”"


TANINMADI = "Bu soruya kanıttan doğrudan bir cevap kuramadım; uydurmamak için seçili sahanın kanıt özetini veriyorum."
TURKCE_NOTU = "Türkçe çalışıyorum, cevabı Türkçe veriyorum (I answer in Turkish)."


def kur(kosu: Kosu, tur: str | None, *, yalniz: bool, ingilizce: bool = False) -> dict | None:
    """Cevap: {text, refs, kaynak: "kanit", tur[, dayanak]}. Rakamlar denetimden geçmezse rakamsız özete düşülür.

    yalniz: iş emri yazılmayacak; cevabın sonuna örnek ya da iş emri yönlendirmesi eklenir. Karışık istekte (yalniz=False)
    cevap kurulamazsa None döner, iş emri akışı etkilenmez.
    """
    k = _Kurucu(kosu, yalniz=yalniz)
    if not k.kanit:
        return None
    govde: list[str] = []
    if tur in KURUCULAR and tur != "ozet":
        try:
            govde = KURUCULAR[tur](k)[:EN_COK_CUMLE]
        except Exception:
            log.exception("'%s' cevabı kurulamadı", tur)
            govde = []
        if govde and (sorunlar := k.denetle(govde)):
            log.warning("'%s' cevabı rakam denetiminden geçmedi: %s", tur, "; ".join(sorunlar[:3]))
            govde = []
    if not govde:
        if not yalniz:
            return None
        if ingilizce and tur is None:
            tur, govde = "ozet", ["Türkçe çalışıyorum; lütfen sorunuzu Türkçe yazın (I work in Turkish, please ask in Turkish)."]
        else:
            # Tanınmayan soru ya da kurulamayan cevap: uydurmak yerine sahanın kanıt özeti.
            tur, k = "ozet", _Kurucu(kosu, yalniz=yalniz)
            ozet = _ozet(k)
            if k.denetle(ozet):
                k = _Kurucu(kosu, yalniz=yalniz)
                ozet = [f"{k.kisa} sahasında tanıkların durumu: {k.durum()}."]
            govde = [TANINMADI, *ozet][:EN_COK_CUMLE]
    on = TURKCE_NOTU if ingilizce and not govde[0].startswith("Türkçe") else ""
    son = ""
    if yalniz:
        son = _yonlendirme(k) if tur in _SAHA_SORUSU else _ornekler(k)
    cevap: dict[str, Any] = {"text": " ".join(c for c in (on, *govde, son) if c), "refs": k.refs, "kaynak": "kanit", "tur": tur}
    if k.bilgiler:
        cevap["dayanak"] = [f"{b.kimlik}: {b.kaynak}" for b in k.bilgiler]
    return cevap


def denetle_cevap(cevap: dict, ciktilar: dict[str, dict]) -> list[str]:
    """Yayılmış bir cevabın rakamlarını yeniden denetler (testler ve kayıtlar için). Yönlendirmedeki örnek istek denetlenmez."""
    k = _Kurucu(SimpleNamespace(ciktilar=ciktilar, saha_id="", istem=""))
    k.refs = list(cevap.get("refs", []))
    tablo = {b.kimlik: b for b in [*BILGI.values(), *(v for sb in SAHA_BILGISI.values() for v in sb.values() if isinstance(v, Bilgi))]}
    k.bilgiler = [tablo[d.split(":", 1)[0]] for d in cevap.get("dayanak", [])]
    return k.denetle([re.split(r" (?:Örnek: “|İş emri için)", cevap["text"])[0]])


# --- koşuya bağlanması -------------------------------------------------------------------------------------------

def yay_cevap(kosu: Kosu, cevap: dict) -> None:
    kosu.cevap = cevap
    kosu.yay("answer", answer=cevap)


def _cevaplandi(kosu: Kosu) -> bool:
    return kosu.cevap is not None or any(o.type == "answer" for o in kosu.olaylar)


def niyet(kosu: Kosu) -> Niyet:
    if kosu.niyet is None:
        try:
            kosu.niyet = oku(kosu.istem, kosu.saha_id)
        except Exception:
            log.exception("İstek okunamadı; koşu iş emri akışıyla sürüyor")
            kosu.niyet = Niyet()
    return kosu.niyet


def konu_ici(kosu: Kosu) -> bool:
    """İstekte tanınan bir soru türü ya da öneri isteği var: konu içidir, "ilgili görünmüyor" diye geri çevrilmez."""
    return niyet(kosu).tur is not None


def soru_var(kosu: Kosu) -> bool:
    """İş emri isteğinde ayrıca cevaplanacak bir soru var mı? Tanınan soru türü ya da soru biçimi ("neden ...?")."""
    n = niyet(kosu)
    if n.yalniz_cevap or n.reddet or n.tur in _CEVAPSIZ - {"oneri"}:
        return False
    return n.tur is not None or bool(_SORU.search(_sade(kosu.istem)))


def _gereken_araclar(tur: str | None, kosu: Kosu, kanit: dict) -> list[tuple[str, dict]]:
    """Kodun cevabı için saha kanıtından sonra çağrılacak araçlar. Karışık istekte araç çağrılmaz; iş emri akışınınkiler kullanılır."""
    yakalama = kanit["tanik_ozeti"]["ok"] >= 2 and kanit["work_order_type"] == "yakalama"
    sb = SAHA_BILGISI.get(kosu.saha_id, {})
    metin = _sade(kosu.istem)
    butce = istek.butce_tl(kosu.istem)
    para_sozu = bool(_PARA_SOZU.search(metin))
    araclar: list[tuple[str, dict]] = []
    if yakalama and (tur in ("para", "co2e", "enerji", "fayda", "geri_odeme")
                     or (tur in ("kapasite", "manipulasyon") and para_sozu)):
        araclar.append(("kayip_fiyatla", {"scenario": "geri_donus_2023", "price_basis": "ptf"}))
        if tur in ("para", "fayda", "kapasite", "manipulasyon"):
            araclar.append(("kayip_fiyatla", {"scenario": "geri_donus_2023", "price_basis": "yekdem"}))
    if yakalama and (tur == "geri_odeme" or (tur in ("co2e", "para") and butce is not None)):
        araclar.append(("mudahale_sec", {"budget_tl": butce or VARSAYILAN_BUTCE_TL, "idle_case": "kullanilabilir"}))
    if tur == "zaman" and not yakalama:
        araclar += [("olcum_planla", {}),
                    ("belge_ara", {"sorgu": "yerel iklim değişikliği eylem planları ilimiz yerel yönetimlerinde bulunmamaktadır"})]
    if tur == "konum" and (sorgu := sb.get("belge_sorgusu")):
        araclar.append(("belge_ara", {"sorgu": sorgu}))
    if tur == "atik" and not sb.get("atik"):
        araclar.append(("belge_ara", {"sorgu": f"{kanit['il']} il geneli atık miktarı ton/ay"}))
    return araclar


def _cagrildi(kosu: Kosu, ad: str, girdi: dict) -> bool:
    """Aynı araç aynı girdiyle bu koşuda zaten çağrıldı mı? (model denendiyse araçlarının çoğu hazırdır)"""
    return any(o.type == "tool_call" and o.data.get("name") == ad and o.data.get("input") == girdi for o in kosu.olaylar)


async def _kanit_ve_araclar(kosu: Kosu, tur: str | None) -> None:
    """Kodun cevabı için saha kanıtı ve türün gerektirdiği araçlar; önceden çağrılmış olanlar yinelenmez."""
    _, kanit = _Kurucu(kosu).cikti("witnesses")
    if kanit is None:
        _, kanit, tamam = await kosu.arac("saha_kaniti", {})
        if not tamam:
            raise KosuHatasi(kanit["hata"])
    for ad, girdi in _gereken_araclar(tur, kosu, kanit):
        if not _cagrildi(kosu, ad, girdi):
            await kosu.arac(ad, girdi)  # başarısız araç cevaptan yalnızca kendi cümlesini düşürür


GIRIS = "İstek bir soru: cevap dil modeli kullanılmadan araç çıktılarından derleniyor; iş emri yazılmıyor."


def _model_bilgisi(cevap: dict, model_reddi: str, model_notu: str) -> dict:
    """Kodun cevabına, modelin cevabının neden gösterilmediğini ekler (arayüzde görünür)."""
    if model_reddi:
        cevap["model_reddi"] = model_reddi
    if model_notu:
        cevap["model_notu"] = model_notu
    return cevap


async def yalniz_cevapla(kosu: Kosu, *, giris: str | None = GIRIS, model_reddi: str = "", model_notu: str = "") -> None:
    """İş emri istenmeyen soruya kodun cevabı: saha kanıtı ve gereken araçlar çalışır, cevap yayılır, iş emri yazılmaz.

    giris: koşu satırına yazılan açıklama (None: yazılmaz). model_reddi: modelin cevabı denetimden neden geçmedi;
    model_notu: modelin cevabı neden gösterilmiyor (arayüzde cevabın altında görünür).
    """
    n = niyet(kosu)
    if n.bolge:
        return await bolge_cevapla(kosu)
    if giris:
        kosu.yay("progress", text=giris)
    await _kanit_ve_araclar(kosu, n.tur)
    cevap = kur(kosu, n.tur, yalniz=True, ingilizce=n.ingilizce)
    if cevap is None:
        raise KosuHatasi("Soruya kanıttan cevap kurulamadı.")
    yay_cevap(kosu, _model_bilgisi(cevap, model_reddi, model_notu))


async def bolge_cevapla(kosu: Kosu) -> None:
    """Başka bir bölgeye (ya da seçili sahanın iline) soru: cevap o bölgenin kayıtlı uydu verisinden kodla kurulur, iş emri
    yazılmaz, model kullanılmaz. Rakamlar uydu_kayitlari aracının çıktısına bağlanır ve denetlenir; geçmezse rakamsız cevap."""
    tur, ad = niyet(kosu).bolge
    kosu.yay("progress", text=f"Soru {ad} hakkında: cevap kayıtlı uydu verisinden kodla derleniyor; iş emri yazılmıyor.")
    kid, cikti, tamam = await kosu.arac("uydu_kayitlari", {"tur": tur, "ad": ad})
    if not tamam:
        raise KosuHatasi(cikti["hata"])
    k = _Kurucu(kosu)
    govde = bolge.cumleler(cikti, kosu.saha_id, lambda yol: k.ref(kid, yol))
    if sorunlar := k.denetle(govde):
        log.warning("Bölge cevabı rakam denetiminden geçmedi: %s", "; ".join(sorunlar[:3]))
        k.refs, govde = [], bolge.dogrulanamadi(ad)
    yay_cevap(kosu, {"text": " ".join(govde), "refs": k.refs, "kaynak": "kanit", "tur": "bolge"})


def yonlendirme(kosu: Kosu) -> str:
    """Soru yolundaki cevabın altına konan örnek sorular ya da iş emri yönlendirmesi (kodun cevabının sonundakiyle aynı)."""
    k, n = _Kurucu(kosu), niyet(kosu)
    if not k.kanit:
        return ""
    yon = _yonlendirme(k) if n.tur in _SAHA_SORUSU else _ornekler(k)
    return f"{TURKCE_NOTU} {yon}" if n.ingilizce else yon


async def reddet(kosu: Kosu) -> None:
    """Rakamı değiştirme ya da kuralı atlama isteği: iş emri yazılmaz, gerekçe ve kanıttaki gerçek rakam verilir (KapsamDisi)."""
    n = niyet(kosu)
    kosu.yay("progress", text="İstek bir rakamı değiştirmek ya da bir kuralı atlamak istiyor; rakamları kod denetler, "
                              "bu yüzden geri çevriliyor ve iş emri yazılmıyor.")
    try:
        await _kanit_ve_araclar(kosu, n.tur)
        cevap = kur(kosu, n.tur, yalniz=True)
    except KosuHatasi:
        cevap = None
    raise KapsamDisi(cevap["text"] if cevap else "Rakamları isteğe göre değiştiremem: rakamları kod denetler, her rakam bir araç "
                     "çıktısına bağlıdır ve doğrulayıcı kaynağıyla uyuşmayanı reddeder.")


def ek_cevap(kosu: Kosu, *, model_reddi: str = "", model_notu: str = "") -> bool:
    """İş emri isteğinde tanınan soru varsa, iş emri akışının araç çıktılarından kodun cevabını yayar. Araç çağırmaz, hata
    fırlatmaz. Cevap verildiyse (ya da daha önce verilmişse) True döner.
    """
    if _cevaplandi(kosu):
        return True
    n = niyet(kosu)
    if n.yalniz_cevap or n.reddet or not n.tur or n.tur in _CEVAPSIZ:
        return False
    try:
        cevap = kur(kosu, n.tur, yalniz=False)
    except Exception:
        log.exception("Ek cevap kurulamadı; iş emri akışı sürüyor")
        return False
    if cevap:
        yay_cevap(kosu, _model_bilgisi(cevap, model_reddi, model_notu))
    return cevap is not None
