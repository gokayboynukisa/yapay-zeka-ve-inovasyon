"""Kendi modelimizin soru cevabını gösterilmeden önce denetler. Dil modeli kullanılmaz; desen eşleştirmedir, yaklaşıktır.

yerel.cevap_coz önce biçimi (tek satır "CEVAP: ", en çok üç cümle), rakamı, yer tutucuyu ve kanıtla çelişkiyi denetler
(cumle_denetimi.py). Buradakiler cevabın gösterilmeye değer olup olmadığına bakar:
- ad: başka bir yapay zekâ ürününün adı geçmez, model kendine başka ad vermez;
- tür: kod soru türünü tanıdıysa cevap o türün sözlerinden birini içerir ve ilgili soruyu geri çevirmez; tanım sorusunda
  (kimlik, proje, GWP ...) sahanın rakamı yazılmaz, miktar sorusunda ("ne kadar?") değer yazılır;
- dil: İngilizce cümle, kod artığı, yarım cümle, tekrar, "{" artığı ve aynı cevapta çelişen iki ifade yoktur;
- adlandırma: her yer tutucunun hemen yanındaki söz kanıt etiketine uyar ("toplanması beklenen gaz {K2}" reddedilir);
- yer: istekte ve seçili sahada geçmeyen bir il ya da saha adı yazılmaz;
- bilgi: bilinen yanlışlar ("metan sera gazı değil", "metan kokar") ve sahanın kanıtıyla çelişen hüküm reddedilir;
- sözcük: her sözcük modelin eğitim cevaplarında (cevap_sozlugu.txt), soruda ya da kanıt listesinde geçer; uydurma ya da bozuk
  sözcük ("azımlar", "değeril") ve eğitimde hiç kurulmamış cümle böylece yakalanır.
Sorunlar kısa Türkçe gerekçelerdir; ilki arayüzde "Modelin cevabı denetimden geçmedi (gerekçe)" diye görünür.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from functools import cache
from pathlib import Path

from .cumle_denetimi import YAKIN, Kanit, cumleler, kucuk
from .istek import _ILLER, _geciyor, duz

# --- ad -------------------------------------------------------------------------------------------------------------

YASAK_AD = re.compile(r"\b(?:chat\s?gpt|gpt(?:[-‐ ]?\d\w*)?|openai|claude|anthropic|gemini|google|llama|meta|mistral|bard|copilot"
                      r"|deepseek|sofi|grok|bing|alexa|siri)\b", re.I)
_BASKA_AD = re.compile(r"\b(?:adım|ismim|bana)\s+(?!sıfır|sifir)\w+(?:\s+denir)?")

# --- tür: kod tanıdıysa cevapta geçmesi beklenen sözler (eğitimdeki niyetlerin 'zorunlu' desenlerinden) ---------------

_TANIM_SORUSU = re.compile(r"\bnedir|\bne demek|\bnasil olus|\bnereden (?:gel|cik)|\bkayna[kg]|\bne\b")
TUR_SOZU: dict[str, str] = {
    "selam": r"metan|saha|yardımcı",
    "tesekkur": r"rica|ne demek|sağ ol|memnun",
    "kimlik": r"sifirkacak|yapay zek|asistan|dil model|qwen|ince ayar|eğitil",  # ürünün adı tek başına kimlik cevabı değildir
    "proje": r"(?=.*(?:uydu|sayaç|tanık))(?=.*(?:metan|kaçak|kaçağ|iş emri|taslak))",
    "yardim": r"sor|iş emri|anlat",
    "kacak": r"kaç|sız|havaya|atmosfer|uydu|ölç|tüy",
    "co2e": r"co₂|co2|karbon|eşdeğer|sera|iklim|ısıt",
    "para": r"\btl\b|lira|değer|gelir|kazanç|kayıp|kayb|fiyat|hesaplan|söyleyemem|ölç",
    "enerji": r"elektrik|enerji|mwh|hane|konut|mesken",
    "neden": r"çünkü|neden|sebeb|yüzünden|dolayı|darboğaz|olası|kaynaklan|yetersiz|azlığ|ulaşmıyor|toplanamıyor|toplanmıyor|eksik",
    "uydu": r"uydu|tüy|ışı|görüntü|carbon mapper|tanager|emit",
    "dogruluk": r"güven|belirsiz|aralık|bant|hata|kaynak|doğrula|varsayım|ölç",
    # Sahanın kendi adı yer bilgisi sayılmaz ("Seymen hakkında bilgi yok" cevap değildir).
    "konum": r"istanbul|silivri|kaleköy|akderebaşı|kaynarca|kar-çev|istaç|mevki|ilçe|mahalle|adres|koordinat|ilinde|bölgesinde",
    "atik": r"atık|çöp|kantar|tonaj",
    "kaynaklar": r"kaynak|sayaç|uydu|model|epdk|epiaş|carbon mapper|climate trace|ipcc|ysepa|belge|rapor",
    "taniklar": r"sayaç|uydu|model|tanık",
    "geri_odeme": r"geri|öde|dön|amorti|hesaplan|ölç",
    "zaman": r"gün|tarih|süre|kurul|yidep|eylem plan|takvim",
    "en_yuksek": r"en yüksek|en düşük|aykırı|tekil|medyan|tüy|ölçüm",
    "siralama": r"sıra|en çok|en büyük|katalog|carbon mapper|türkiye",
    "sektor": r"tüik|ulusal|türkiye|atık sektör|envanter|pay",
    "saglik": r"sağlı|zehir|oksijen|boğ|nefes|patla|yangın|doktor|hava ölçüm|koku|kapalı alan",
    "benzetme": r"araba|araç|egzoz|ağaç|katsayı|karşılaştır",
    "gwp": r"gwp|ısınma potansiyel|ipcc|ar5",
    "model_kapali": r"bağlı değil|kapalı|önceden|daha önce yazdığı|kayıt|kural|yedek",
    "denetim": r"denet|doğrula|kod|yer tutucu|reddet|kaynak",
    "is_modeli": r"gelir|öde|müşteri|pazar|pilot|belediye|işletme|kazanç|lisans|santral",
    "is_emri": r"taslak|onay|yetkili|imza",
    "fayda": r"kazan|fayda|yarar|değer|elektrik|gelir|tasarruf|iklim|ölçüm|veri",
    "basin": r"medyan|ortalama|aykırı|tek ölçüm|ölçümlerin",
    "fark": r"(?=.*(?:tahmin|model|yöntem))(?=.*(?:ölç|uydu|sayaç))",  # karşılaştırmanın iki yanı da anılır
    "kaynak_yeri": r"hat|boru|örtü|kuyu|ayır|tarama|ölç",
    "kapasite": r"motor|güç|kapasite|santral|boş|mw",
    "oneri": r"topla|ört|ölç|kuyu|boru|hat|motor|onar|tara|ilk|önce|plan|yatırım",
}
# Metan sorusu: tanım sorusunda oluşumu ("çürüme", "organik"), önem sorusunda iklim etkisi beklenir.
_METAN_TANIM, _METAN_ONEM = r"çürü|organik|parçala|doğal gaz|bir gaz", r"iklim|sera|ısıt|karbondioksit|co₂|co2"
# Uydu sorusunun odağına göre beklenen söz: "gördü mü?" evet ya da hayır ister, "güvenelim mi?" güvenin gerekçesini.
_UYDU_ODAK = (
    (r"\bgor(?:du|mus|ur|mu)\w*|\btespit\w*|\byakala\w*|\bbir sey\b",
     r"\bevet\b|\bhayır\b|gör(?:dü|medi|emedi|ülmedi|ünmüyor)|tespit (?:etti|edemedi|edilmedi)|tüy (?:kaydı )?yok|kaydı yok|kayıt yok"),
    (r"\bbulut|\bgece|\bher gun|\bsiklik", r"bulut|gece|gündüz|geçtiğ|geçer|anlık|o an|her gün"),
    (r"\b(?:kim|nedir|ne demek)\b", r"carbon mapper|katalog|tanager|emit|nasa|yayımla|kuruluş"),
    (r"\bhata|\bbelirsiz|\bkesin|\bisabet|\bsapma", r"hata|belirsiz|aralık|bant|medyan|sına|sapma"),
    (r"\bguven|\bdogru|\bemin|\binan", r"güven|doğrula|medyan|tek ölçüm|sayaç|örtüş|tespit|sına|beyan"),
)
# "Kaç motor var, toplam gücü ne?" sorusu kurulu gücü ister; boştaki güç ya da kapasite faktörü onun cevabı değildir.
_KAPASITE_ODAK = (r"\bkac motor|\bmotor sayisi|\btoplam guc|\bkurulu guc|\bisletmedeki guc|\bkac mw",
                  r"işletmedeki güç|kurulu güç|toplam güç|lisans|motor sayısı")
# "Hangisine inanalım?" sorusu bir seçim ister; "ikisi birlikte okununca" cevap değildir.
_FARK_SECIM = (r"\bhangisi\w*", r"uyduya|ölçüme|sayaca|dayan|esas|güven")
# Miktar sorusunda ("ne kadar", "kaç") yakalama sahasında değer bilinir: cevap en az bir kanıt değeri yazmalıdır.
_MIKTAR_SORUSU = re.compile(r"\bkac\b|\bne kadar\b|\bmiktar")
_MIKTAR_TURLERI = {"kacak", "para", "co2e", "enerji", "geri_odeme", "kapasite"}
# Soruyu yanlış anlayan cevap: CO₂ eşdeğeri sorusuna "yalnızca metanı ölçüyoruz, karbondioksit için veri yok".
_YANLIS_ANLAMA = {"co2e": r"yalnızca metan|sadece metan|diğer gaz|karbondioksit (?:hakkında|için|ölç)|co₂ (?:hakkında|için)"}
# Cevabı sahanın rakamı olmayan sorular: bu türlerde yer tutucu yazılırsa rakam soruyla ilgisizdir.
YER_TUTUCUSUZ = {"selam", "tesekkur", "kimlik", "proje", "yardim", "gwp", "model_kapali", "denetim", "is_modeli", "is_emri", "saglik",
                 "sektor", "siralama"}
# İlgili soruyu geri çeviren söz: tanınan soruda cevap sayılmaz.
RET = re.compile(r"yardımcı olamam|konum değil|işim değil|alanımın dışında|kapsamım dışında|bunu bilemem|cevap veremiyorum|cevap veremem"
                 r"|yanıt veremiyorum|için eğitildim|bu ekranın konusu değil|hakkında (?:özel )?(?:bir )?bilgi yok|bu konuda (?:bir )?bilgi yok"
                 r"|elimde (?:bu konuda )?bilgi yok")
# --- dil ------------------------------------------------------------------------------------------------------------

_INGILIZCE = re.compile(r"\b(?:the|is|are|was|were|and|of|to|you|your|this|that|with|for|it|in|on|can|will|be|what|how|which|not|or"
                        r"|by|from|we|our|has|have|do|does|if|then|there|here|my|me)\b")
_OZEL_AD = re.compile(r"carbon mapper|climate trace|tanager|emit|data by carbon mapper", re.I)
_KOD = re.compile(r"[`=<>\[\]_\\#*|^~]|https?:|www\.")
_ASILI = {"ve", "veya", "ile", "ama", "fakat", "ancak", "çünkü", "yani", "ya", "da", "de", "ki", "gibi", "için", "olarak", "daha",
          "en", "bu", "şu", "o", "bir", "hem", "ne", "ise", "göre", "olan", "her"}
_TEK_SOZ = {"evet", "hayır", "var", "yok", "merhaba", "selam", "tabii", "elbette", "maalesef", "kısaca"}
_IKILEME = {"kat", "yavaş", "ayrı", "tek", "az", "teker", "sık", "bol", "yer", "zaman", "ara", "çeşit", "adım", "gün", "yıl", "parça"}
# Aynı cevapta "X var" ve "X yok": özne ile yüklem arasında yalnızca "verisi", "kaydı" gibi bir söz olabilir
# ("uydu görüntüsü var ama tüy kaydı yok" çelişki değildir).
_ZIT = (("kaçak", r"kaçak"), ("uydu", r"uydu"), ("sayaç", r"sayaç|sayac"), ("santral", r"santral"), ("plan", r"plan"))
_ARA_SOZ = r"(?:(?:verisi|ölçümü|ölçümleri|kaydı|kayıtları|tanığı|bilgisi)\s+)?"

# --- bilgi ----------------------------------------------------------------------------------------------------------

_YANLIS = (
    (r"\bmetan\w*\b[^.;]{0,60}\bsera gaz\w*[^.;]{0,30}\b(?:değil|girmeyen|olmayan|sayılmaz)", "metan sera gazı değil deniyor"),
    (r"\bmetan\w*\b[^.;]{0,40}\bkok(?:ar|ulu|uyor)\b", "metanın koktuğu söyleniyor; metan kokusuzdur"),
    (r"\bmetan\w*\b[^.;]{0,40}\bzehirli(?:dir)?\b(?!\s+(?:değil|sayılmaz))", "metanın zehirli olduğu söyleniyor"),
    (r"\byanıcı (?:değil|olmayan)|\byanmaz\b|\byanıcı\b[^.;]{0,40}\bsöyleyemem", "metanın yanıcı olmadığı söyleniyor"),
    (r"\bkonum\w*\b[^.;]{0,50}\bmetan\w*\b[^.;]{0,50}\bdeğil\b", "kendi konusunu yanlış söylüyor"),
    (r"\bmetan\w*\b[^.;]{0,30}(?:karbondioksit|co₂|co2)\w*[^.;]{0,20}\b(?:daha az|daha zayıf|zayıf)", "metan CO₂'den zayıf deniyor"),
    (r"\bmetan\w*\b[^.;]{0,40}\bsağlığa zararlı\w*(?!\s+değil)", "metanın sağlığa doğrudan zararlı olduğu söyleniyor"),
    (r"\barıza\w*\s+(?:var|olduğu|yüzünden)", "kanıtta olmayan bir arıza iddiası var"),
    # Modelin kanıt listesinde en yüksek tekil ölçüm yoktur; medyanı "en yüksek değer" diye sunuyordu (cümleler arası da).
    (r"(?s)\bmedyan.*\ben yüksek|\ben yüksek.*\bmedyan", "medyan en yüksek değer gibi sunuluyor"),
)
# Ölçüm sahasında (tanık eksik) hesap ve kaçak hükmü verilemez; yakalama sahasında "hesap yapılamaz" denemez.
_OLCUMDE_YANLIS = (
    (r"hesap(?:lar)? yapılabiliyor|hesaplanabiliyor|hesap yapılıyor", "tanıklar eksikken hesap yapılabiliyor deniyor"),
    (r"\bkaçak\w*\s+(?:var|mevcut)\b(?!\s+(?:m[ıi]\b|olabilir))", "ölçülmüş değer yokken kaçak var deniyor"),
)
_YAKALAMADA_YANLIS = (
    (r"hesaplanam|hesap(?:lar)? yapılam|karar vermeye yetmiyor|veri(?:miz)? yetmiyor|veri yatırım kararı", "bu sahada hesap yapılabiliyor, "
     "cevap yapılamaz diyor"),
    # Tanıklar yeterliyken iş emri gaz toplamayı önerir; "önce ölçüm" kanıtla ve aynı ekrandaki iş emriyle çelişir.
    (r"\bönce (?:sağlam |yerinde )?ölçüm", "tanıklar yeterliyken önce ölçüm öneriliyor"),
)
# Kanıt beklemeyi değil, ölçümü ya da gaz toplamayı önerir.
_BEKLE = (r"\bişi bekle\b|\bbekleyin\b", "beklemek öneriliyor; kanıt bir iş öneriyor")

# --- adlandırma: yer tutucunun yanındaki söz (cumle_denetimi.YAKIN'dan sıkı; pencere tüm cümle değil, cümlecik) --------

_PENCERE = {
    "motora giren metan": YAKIN["motora giren metan"] + r"|toplanan|toplanıp|topladığ|toplanıyor|yakalanan",
    "uydu ölçümlerinin medyanı": YAKIN["uydu ölçümlerinin medyanı"] + r"|kaç",
    "yakalanan gazın payı": YAKIN["yakalanan gazın payı"] + r"|oran|yüzde",
    "boştaki motor gücü": YAKIN["boştaki motor gücü"] + r"|güç",
    "geçmiş üretime dönüşün net değeri, piyasa fiyatıyla": r"net|değer|gelir|kazan|getiri|kayıp|kayb|para|tutar|karşılı",
    "geçmiş üretime dönüşün net değeri, YEKDEM fiyatıyla": r"net|değer|gelir|kazan|getiri|kayıp|kayb|para|tutar|karşılı",
    "geçmiş üretime dönüşte önlenebilecek emisyon (varsayım)": r"emisyon|iklim|sera|salım|co₂|co2|karbon|önle",
    "bütçe": YAKIN["bütçe"] + r"|para",
    "planın geri ödeme süresi, piyasa fiyatıyla (varsayım)": r"geri|öde|kendini|amorti|dön",
    "planın geri ödeme süresi, YEKDEM fiyatıyla (varsayım)": r"geri|öde|kendini|amorti|dön",
    "IPCC yönteminin yıllık tahmin bandı": YAKIN["IPCC yönteminin yıllık tahmin bandı"] + r"|bant|aralık",
    "uydu görüntüleme sayısı": YAKIN["uydu görüntüleme sayısı"] + r"|görüntü|geçiş",
    "il kurulunun kurulması için kalan süre": YAKIN["il kurulunun kurulması için kalan süre"] + r"|süre|gün|kal",
}
# Pencerede geçerse etiketle çelişen ad: sayaç değeri "beklenen" ya da "kaçan" gaz değildir, uydu değeri motora giren gaz değildir.
_YANLIS_AD = {
    "motora giren metan": r"beklen|tahmin|olması gereken|kaçan|kaçak|havaya|uydu",
    "uydu ölçümlerinin medyanı": r"motora giren|sayaç|yakalanan|toplanan",
    "geçmiş üretime dönüşte önlenebilecek emisyon (varsayım)": r"gwp|katsayı|ısınma potansiyel",
}

# --- yer adları ------------------------------------------------------------------------------------------------------

# Eğitim verisinde geçen uydurma saha adları (egitim/dil/kaliplar/sahalar.py): model bunları gerçek saha sanıp yazabilir.
_UYDURMA_SAHALAR = ("Ardıçbaşı", "Yelkovantepe", "Gülpınar", "Çakmaklıdüz", "Sarıkayalık", "Dereüstü", "Kavaklıbağ", "Üçoluk",
                    "İncirardı", "Şahinkonak", "Tuzlubel", "Ortaçayır", "Göğemlik", "Çatalbayır", "Ilgınaltı", "Balpınarı",
                    "Menekşeli", "Bozkuyu", "Zeytinaltı", "Pelitdüzü", "Öküzgözü", "Yağmurkaya", "Cevizdibi", "Hüyükardı")


@cache
def _yer_adlari() -> tuple[str, ...]:
    """Bilinen il ve saha adları (ilk sözcük ve parantez içindeki köy adı)."""
    from .. import evidence
    adlar = set(_ILLER) | set(_UYDURMA_SAHALAR)
    for s in evidence.list_sites():
        adlar.add(s.name.split()[0])
        adlar.update(re.findall(r"\((\w+)\)", s.name))
    return tuple(sorted(adlar, key=len, reverse=True))


# --- denetimler -------------------------------------------------------------------------------------------------------

def _yalin(ham: str) -> str:
    """Modelin kendi sözleri: yer tutucular nötr bir sözle değiştirilir, küçük harf."""
    return kucuk(re.sub(r"\{K\d+\}", " değer ", ham))


def _dil_sorunlari(ham: str, metin: str) -> list[str]:
    sorunlar = []
    if re.search(r"[{}]", metin):
        sorunlar.append("yer tutucu artığı var")
    if _KOD.search(metin):
        sorunlar.append("kod ya da biçim artığı var")
    ingilizce = _INGILIZCE.findall(re.sub(r"['’]\w+", "", _OZEL_AD.sub(" ", kucuk(metin))))
    if len(ingilizce) >= 2:
        sorunlar.append("İngilizce cümle var")
    yalin = _yalin(ham).strip()
    if not re.search(r"[.!?…][)\"”’]*$", yalin):
        sorunlar.append("cevap yarım kalmış")
    for cumle in cumleler(yalin):
        sozler = re.findall(r"\w+", cumle)
        if not sozler or sozler[-1] in _ASILI or (len(sozler) == 1 and sozler[0] not in _TEK_SOZ):
            sorunlar.append("yarım cümle var")
            break
    if yalin.count("(") != yalin.count(")") or yalin.count("“") != yalin.count("”") or yalin.count('"') % 2:
        sorunlar.append("parantez ya da tırnak kapanmamış")
    yer_tutucular = re.findall(r"\{K\d+\}", ham)
    if len(yer_tutucular) != len(set(yer_tutucular)):
        sorunlar.append("aynı kanıt iki kez yazılmış")
    duz_cumleler = [" ".join(re.findall(r"\w+", c)) for c in cumleler(yalin)]
    sozler = re.findall(r"\w+", yalin)
    dortlu = [tuple(sozler[i:i + 4]) for i in range(len(sozler) - 3)]
    if len(duz_cumleler) != len(set(duz_cumleler)) or len(dortlu) != len(set(dortlu)) \
            or any(a == b and a not in _IKILEME for a, b in zip(sozler, sozler[1:])):  # "kat kat" ikilemedir
        sorunlar.append("cevap kendini tekrar ediyor")
    if re.search(r"\bevet\b", yalin) and re.search(r"\bhayır\b", yalin):
        sorunlar.append("aynı cevapta hem evet hem hayır deniyor")
    for ad, desen in _ZIT:
        var = re.search(rf"\b(?:{desen})\w*\s+{_ARA_SOZ}(?:var|mevcut|bulunuyor)\b(?!\s+m[ıi]\b)", yalin)
        yok = re.search(rf"\b(?:{desen})\w*\s+{_ARA_SOZ}(?:yok|bulunmuyor|mevcut değil)\b", yalin)
        if var and yok:
            sorunlar.append(f"aynı cevapta {ad} için hem var hem yok deniyor")
            break
    if re.search(r"hesaplanabil|hesap yapılabil", yalin) and re.search(r"hesaplanam|hesap yapılam|hesaplanmıyor", yalin):
        sorunlar.append("aynı cevapta hem hesaplanır hem hesaplanamaz deniyor")
    return sorunlar


def _adlandirma_sorunlari(ham: str, kanit: Kanit) -> list[str]:
    """Her yer tutucunun cümleciğindeki (en çok altı sözcük önce, beş sözcük sonra) söz kanıt etiketiyle uyuşmalı."""
    parcalar, sorunlar = re.split(r"\{(K\d+)\}", ham), []
    for i in range(1, len(parcalar), 2):
        etiket = kanit.get(parcalar[i], ("", ""))[0]
        desen = _PENCERE.get(etiket) or YAKIN.get(etiket)
        if not desen:
            continue
        sol = kucuk(re.split(r"[.;:!?,]", parcalar[i - 1])[-1]).split()[-6:]
        sag = kucuk(re.split(r"[.;:!?,(]", parcalar[i + 1])[0]).split()[:5]
        pencere = " ".join(sol + sag)
        if not re.search(desen, pencere):
            sorunlar.append(f"{parcalar[i]} kanıt etiketine uymayan bir adla yazılmış: {etiket}")
        elif (yanlis := _YANLIS_AD.get(etiket)) and re.search(yanlis, pencere):
            sorunlar.append(f"{parcalar[i]} başka bir değerin adıyla yazılmış: {etiket}")
    return sorunlar


def _yer_sorunu(metin: str, istem: str, yerler: Iterable[str]) -> str | None:
    izinli = {duz(y) for y in yerler}
    for ad in _yer_adlari():
        if duz(ad) in izinli or _geciyor(ad, istem):
            continue
        if _geciyor(ad, metin):
            return f"istekte ve seçili sahada olmayan bir yerin adı geçiyor: {ad}"
    return None


def _bilgi_sorunlari(ham: str, tip: str) -> list[str]:
    yalin = _yalin(ham)
    sorunlar = [neden for desen, neden in _YANLIS if re.search(desen, yalin)]
    for desen, neden in (*(_OLCUMDE_YANLIS if tip == "olcum" else _YAKALAMADA_YANLIS), _BEKLE):
        if re.search(desen, yalin):
            sorunlar.append(neden)
    return sorunlar


def _beklenen_soz(tur: str | None, istem: str) -> str | None:
    """Kodun tanıdığı soru türünde cevapta geçmesi beklenen sözler (desen); tür tanınmadıysa None."""
    q = duz(istem)
    if tur == "metan":
        tanim = _TANIM_SORUSU.search(q) and not re.search(r"\bonem|\bzarar|\bkotu|\btehlike", q)
        return _METAN_TANIM if tanim else _METAN_ONEM
    if tur == "uydu":
        return next((beklenen for soru, beklenen in _UYDU_ODAK if re.search(soru, q)), TUR_SOZU["uydu"])
    if tur == "fark" and re.search(_FARK_SECIM[0], q):
        return _FARK_SECIM[1]
    if tur == "kapasite" and re.search(_KAPASITE_ODAK[0], q):
        return _KAPASITE_ODAK[1]
    return TUR_SOZU.get(tur or "")


# --- sözcük ---------------------------------------------------------------------------------------------------------

_SOZLUK_DOSYASI = Path(__file__).with_name("cevap_sozlugu.txt")


@cache
def _sozluk() -> frozenset[str]:
    """Eğitim cevaplarının sözcükleri. Dosya yoksa denetim kapanır (boş küme)."""
    try:
        satirlar = _SOZLUK_DOSYASI.read_text(encoding="utf-8").splitlines()
    except OSError:
        return frozenset()
    return frozenset(s.strip() for s in satirlar if s.strip() and not s.startswith("#"))


def yabanci_sozler(ham: str, kanit: Kanit, istem: str = "") -> list[str]:
    """Modelin cevabında, eğitim cevaplarında, soruda ve kanıt listesinde hiç geçmeyen sözcükler (en az üç harf)."""
    sozluk = _sozluk()
    if not sozluk:
        return []
    bilinen = set(re.findall(r"[^\W\d_]+", kucuk(istem)))
    for etiket, deger in kanit.values():
        bilinen |= set(re.findall(r"[^\W\d_]+", kucuk(f"{etiket} {deger}")))
    bilinen |= set(re.findall(r"[^\W\d_]+", kucuk(" ".join(_OZEL_AD.pattern.split("|")))))
    return sorted({s for s in re.findall(r"[^\W\d_]+", _yalin(ham)) if len(s) >= 3 and s not in sozluk and s not in bilinen})


def cevap_sorunlari(ham: str, metin: str, kanit: Kanit, *, tur: str | None, tip: str, istem: str = "",
                    yerler: Iterable[str] = ()) -> list[str]:
    """Soru yolunda modelin cevabı. ham: yer tutuculu metin ("CEVAP: " olmadan), metin: doldurulmuş hali.
    tur: kodun tanıdığı soru türü (None ya da 'ozet': tanınmadı; tür denetimi yapılmaz). tip: 'yakalama' | 'olcum'."""
    sorunlar = []
    if m := YASAK_AD.search(metin):
        sorunlar.append(f"başka bir yapay zekâ adı geçiyor: {m.group()}")
    if _BASKA_AD.search(kucuk(metin)):
        sorunlar.append("model kendine başka bir ad veriyor")
    if (beklenen := _beklenen_soz(tur, istem)) is not None:
        k = kucuk(metin)
        if RET.search(k):
            sorunlar.append("soruyu cevaplamak yerine geri çeviriyor")
        if not re.search(beklenen, k):
            sorunlar.append("cevap soruyla ilgili görünmüyor")
        elif (yanlis := _YANLIS_ANLAMA.get(tur)) and re.search(yanlis, k):
            sorunlar.append("cevap soruyu yanlış anlamış")
    if tur in YER_TUTUCUSUZ and re.search(r"\{K\d+\}", ham):
        sorunlar.append("soruyla ilgisi olmayan bir rakam yazılmış")
    if tip == "yakalama" and tur in _MIKTAR_TURLERI and _MIKTAR_SORUSU.search(duz(istem)) and not re.search(r"\{K\d+\}", ham):
        sorunlar.append("soru bir miktar soruyor, cevapta değer yok")
    sorunlar += _dil_sorunlari(ham, metin)
    sorunlar += _adlandirma_sorunlari(ham, kanit)
    sorunlar += _bilgi_sorunlari(ham, tip)
    if yer := _yer_sorunu(metin, istem, yerler):
        sorunlar.append(yer)
    if yabanci := yabanci_sozler(ham, kanit, istem):
        sorunlar.append(f"eğitimde görülmeyen sözcük: {', '.join(yabanci[:3])}")
    return sorunlar
