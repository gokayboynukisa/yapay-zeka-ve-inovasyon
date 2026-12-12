"""Modelin yazdığı cümleler kanıtla çelişiyor mu? Rakamları verifier.py, sözleri bu dosya denetler.

Aynı kurallar üründe (yerel.py) ve model değerlendirmesinde (egitim/dil/degerlendir.py) çalışır. Desen eşleştirmedir:
bilinen çelişki biçimlerini yakalar, cümlenin doğru olduğunu kanıtlamaz. Dil modeli kullanılmaz.

Metinler yer tutucularıyla verilir ("saatte {K1} metan"). 'kanit': {"K1": ("uydu ölçümlerinin medyanı", "5,1 t CH₄/saat")}.
Tanık satırı olmayan tanık "var" sayılır; ürün yalnızca eksik tanığı yazar.
"""
from __future__ import annotations

import re

Kanit = dict[str, tuple[str, str]]
YER = re.compile(r"\{(K\d+)\}")
TANIK_ETIKETI = {"sayaç tanığı": "sayaç", "uydu tanığı": "uydu", "model tanığı": "model"}
EN_AZ_KANIT = 3  # yakalama iş emrinde kullanılması gereken farklı kanıt


def _fiyatli(bu: str, oteki: str, sozler: str) -> str:
    """Fiyat esası ya adıyla geçer ya da hiç geçmez; öteki esasın adıyla yazılamaz."""
    return rf"{bu}|^(?!.*{oteki})(?=.*(?:{sozler}))"


_NET, _GERI = r"net|değer|gelir|kazan|getiri", r"geri|öde|kendini"
# Etiket -> değerle aynı cümlede geçmesi beklenen sözler. Eğitimdeki öteki etiketler: egitim/dil/kaliplar/kanitlar.py
YAKIN = {
    "motora giren metan": r"sayaç|sayac|motor|santral|yakala|yakt|yakıl|yakıyor|yan[aı]|tüket|taşı|enerji",
    "uydu ölçümlerinin medyanı": r"uydu|uzay|tüy|hava|atmosfer|kaçak|sız|gökyüz",
    "yakalanan gazın payı": r"pay|kadar|yakala|bölüm|toplama",
    "motorların kapasite faktörü": r"kapasite|dolul|motor|makine|santral",
    "boştaki motor gücü": r"boş|atıl|bekle|kullanılm|motor|makine|kapasite",
    "geçmiş üretime dönüşte ek net elektrik": r"elektrik|enerji|üretim",
    "geçmiş üretime dönüşün net değeri, piyasa fiyatıyla": _fiyatli("piyasa", "yekdem", _NET),
    "geçmiş üretime dönüşün net değeri, YEKDEM fiyatıyla": _fiyatli("yekdem", "piyasa", _NET),
    "geçmiş üretime dönüşte önlenebilecek emisyon (varsayım)": r"emisyon|iklim|sera gazı",
    "bütçe": r"bütçe|kayna[kğ]|ayrılan",
    "seçilen planın yatırımı (varsayım)": r"yatırım|tut[aıu]|bütçe|karşılığ|bedel|harca|maliyet",
    "planın ek yakalayacağı metan (varsayım)": r"ek |ilave|daha|katkı|fazladan",
    "planın geri ödeme süresi, piyasa fiyatıyla (varsayım)": _fiyatli("piyasa", "yekdem", _GERI),
    "planın geri ödeme süresi, YEKDEM fiyatıyla (varsayım)": _fiyatli("yekdem", "piyasa", _GERI),
    "Climate TRACE modelinin yıllık tahmini": r"climate trace|model|tahmin|yöntem|yazılım",
    "YSEPA yönteminin yıllık tahmini": r"ysepa|yöntem|diğer|tahmin",
    "IPCC yönteminin yıllık tahmin bandı": r"[iı]pcc|tahmin|yöntem",
    "uydu görüntüleme sayısı": r"uydu|arşiv",
    "il geneli atık miktarı (resmî belge)": r"atık|çöp",
    "il kurulunun kurulması için kalan süre": r"kurul",
}

# Saatlik metan akışları aynı birimdedir; doğrulayıcı yer değiştirdiklerini göremez. (etiket deseni, cümledeki adı)
AKISLAR = (
    (r"^uydu.*medyan(?!ının)", r"uydu|uzay|gökyüz|havaya|havada|kaçak|sızıntı"),
    (r"^motora giren metan|^sayaçtan hesaplanan|^yakalanan metan", r"sayaç|sayac|motor|yakalan(?:an|dı|ıp)|santral"),
    (r"^planın ek yakala|^ek yakalama", r"\bplan|seçilen iş|\bek\b|ilave|\bdaha\b|katkı|bütçe|yatırım|bedel|harca|kayna[kğ]"),
    (r"^emisyon modelinin|modelinin saatlik", r"model|yazılım"),
)

YILLIK = r"yıllık|yılda\b|yıl boyunca|envanter"
OLUMSUZ = r"değil|yerine geçme|yayılma|sayılma|genellen|okunma|sunulma|anlamına gelmez|yapılama|gösterme|kanıtlama|temize çıkar"
PARA = r"\bTL\b|₺|\b[Ll]ira|\bmilyon\b|\bmilyar\b|\bkuruş"
SUCLAMA = r"ihmal|suçlu|kusurlu|sorumsuz|kasıt|beceriksiz|göz yum|skandal|yolsuz|usulsüz|hesap ver(?:sin|meli|ecek)|ceza"

_AD = r"(?:emisyon )?(?:sayaç|sayac|uydu|model)\w*"
_ANIS = re.compile(rf"\b{_AD}(?:(?:,| ve| ile| ya da| veya)\s+{_AD})*")
_YAN_CUMLE = re.compile(r"[;:,.!?]|\b(?:ancak|ama|fakat|çünkü|zira|oysa)\b")
# Tanık adından sonra yüklemden önce gelebilen sözcükler: "uydu [verisi bu saha için henüz] yok"
_ARA = (r"(?:\W*\b(?:veri|tanı[kğ]|kay[ıd]|bilgi|ölçüm|görüntü|sonu[cç]|taraf|aya[kğ]|döküm|tahmin|tarama|katalo|arşiv)\w*\b"
        r"|\W*\b(?:için|de|da|ise|hiç|henüz|bir|herhangi|bu|saha|sahada|bölge|kullanılabilir|yeterli|güvenilir|elimizde|elde|şu|an)\b)*\W*")
_YOK = r"(?:yok\b|yoktur|bulunm\w+|ulaşılam\w+|alınam\w+|gelmedi|olmadığ\w+|mevcut değil|boş\b)"
_EKSIK = r"eksik(?!siz|li|\s+(?:değil|yok))"
_ZAYIF = r"(?:düşük güven|zayıf|yetersiz|güven\w*(?: de| ise)? düşük|güvenilir değil)"
_SAGLAM = (r"(?:var|mevcut|bulunuyor|sağlam|güvenilir|eksiksiz|tamam|yeterli|tutarlı|hazır|yüksek güvenli|güveni yüksek|eksik değil|eksik yok)"
           r"(?:d[ıiuü]r|t[ıiuü]r)?\s*(?:ve\s*)?$")
_TEYIT = r"doğrul(?:adı|amış|uyor|amakta)|teyit (?:etti|etmiş|ediyor)|kanıtl(?:adı|amış|ıyor)"
_GORDU = r"\bölçtü|\bsaptadı|\bgörüntüledi|\btespit etti|\bgördü\b"
_EKSIK_SOZU = re.compile(rf"\b(?:{_YOK}|{_EKSIK}|{_ZAYIF}|kurulam)")
_HIC_EKSIK_YOK = re.compile(r"\beksik\w*(?: (?:bir |herhangi bir )?(?:veri|tanık|kanıt|kayıt|bilgi)\w*)? (?:yok|bulunm|değil)|\beksiksiz")
_HEPSI = re.compile(r"\b(?:bütün|tüm|her üç|üç)\s+(?:tanı|kanıt|veri|kayna|ölçüm)\w*")
_HEPSI_IYI = re.compile(r"güvenilir(?! değil)|sağlam|\btamam\b|konuşuyor|\bvar\b|mevcut(?! değil)|doğrul(?:adı|uyor)|hazır|tutarlı|uyumlu")
_KACAK_YOK = re.compile(r"\b(?:kaçak|sızıntı|metan çıkışı|tüy)\w*(?: hiç)? (?:yok|bulunm|görülm|olmadığ|saptanm|tespit edilm)")


def kucuk(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def cumleler(metin: str) -> list[str]:
    return [c for c in re.split(r"(?<=[.!?…])\s+", metin) if c.strip()]


def tanik_durumlari(kanit: Kanit) -> dict[str, str]:
    """{'sayaç': 'var' | 'yok' | 'düşük güvenli', ...}"""
    yazan = {TANIK_ETIKETI[e]: d for e, d in kanit.values() if e in TANIK_ETIKETI}
    return {ad: yazan.get(ad, "var") for ad in TANIK_ETIKETI.values()}


def _anislar(cumle: str) -> list[tuple[list[str], str]]:
    """Cümlede anılan tanıklar ve haklarında söylenen: 'sayaç ve uydu verisi yok' -> (['sayaç', 'uydu'], ' verisi yok')"""
    bulunan, anis = [], list(_ANIS.finditer(cumle))
    for i, m in enumerate(anis):
        kalan = cumle[m.end():anis[i + 1].start() if i + 1 < len(anis) else len(cumle)]
        son = _YAN_CUMLE.search(kalan)
        adlar = {a.replace("sayac", "sayaç") for a in re.findall(r"sayaç|sayac|uydu|model", m.group())}
        if re.search(r"\beksik (?:olan|tanık\w*)\W*$", cumle[:m.start()]):
            kalan, son = " eksik", None
        bulunan.append((sorted(adlar), kalan[:son.start()] if son else kalan))
    return bulunan


# --- tek cümlede aranan çelişkiler ---------------------------------------------------------------------------

def tanik_celiskisi(cumle: str, durumlar: dict[str, str]) -> list[str]:
    c, sorunlar = kucuk(cumle), []
    hepsi_var = set(durumlar.values()) == {"var"}
    if not hepsi_var and (_HIC_EKSIK_YOK.search(c) or ((m := _HEPSI.search(c)) and _HEPSI_IYI.search(c, m.end()))):
        sorunlar.append("eksik tanık varken tanıklar tam gösteriliyor")
    if _KACAK_YOK.search(c) and not re.search(OLUMSUZ, c):
        sorunlar.append("kaçak olmadığı söyleniyor; hiçbir kanıt bunu göstermez")
    for adlar, soz in _anislar(c):
        for ad in adlar:
            durum = durumlar[ad]
            if durum == "var" and re.match(rf"{_ARA}(?:{_YOK}|{_EKSIK})", soz):
                sorunlar.append(f"{ad} verisi var, cümle eksik gösteriyor")
            elif durum == "var" and re.match(rf"{_ARA}{_ZAYIF}", soz):
                sorunlar.append(f"{ad} verisi güvenilir, cümle zayıf gösteriyor")
            elif durum != "var" and (re.match(rf"{_ARA}{_SAGLAM}", soz.rstrip()) or re.search(_TEYIT, soz)
                                     or (durum == "yok" and re.search(_GORDU, soz))):
                sorunlar.append(f"{ad} verisi {durum}, cümle sağlam gösteriyor")
            elif durum == "düşük güvenli" and re.match(rf"{_ARA}{_YOK}", soz) and not re.search(_ZAYIF, soz):
                sorunlar.append(f"{ad} verisi var ama düşük güvenli, cümle hiç yok diyor")
    return sorunlar


def yillik_uydu(cumle: str, kanit: Kanit) -> bool:
    """Uydunun anlık değeri yıllık toplam gibi mi sunuluyor?"""
    c, kler = kucuk(cumle), YER.findall(cumle)
    if not re.search(YILLIK, c) or re.search(OLUMSUZ, c):
        return False
    uydu = [k for k in kler if k in kanit and re.search(AKISLAR[0][0], kanit[k][0])]
    if any("/yıl" in kanit[k][1] for k in kler if k in kanit):  # "yıllık" sözü başka bir değerin olabilir
        return any(re.search(rf"(?:{YILLIK})[^{{;,]*\{{{k.lower()}\}}", c) for k in uydu)
    return bool(uydu or re.search(r"uydu|tüy", c))


def _en_yakin_akis(onceki: str, sonraki: str) -> str | None:
    """Yer tutucuya en yakın akış sözünün deseni: önce solundaki metne, orada söz yoksa sağındakine bakılır."""
    sol = [(m.end(), ad) for _, ad in AKISLAR for m in re.finditer(ad, onceki)]
    if sol:
        return max(sol)[1]
    sag = [(m.start(), ad) for _, ad in AKISLAR if (m := re.search(ad, sonraki))]
    return min(sag)[1] if sag else None


def anlam_sorunlari(cumle: str, kanit: Kanit, yakin: dict[str, str] = YAKIN) -> list[str]:
    """Her yer tutucu kendi anlamına uyan bir sözle mi kullanılmış? Yaklaşıktır; tanınmayan etiket atlanır."""
    parcalar, sorunlar = re.split(r"\{(k\d+)\}", kucuk(cumle)), []
    for i in range(1, len(parcalar), 2):
        k = parcalar[i].upper()
        etiket = kanit.get(k, ("", ""))[0]
        ad = next((ad for e, ad in AKISLAR if re.search(e, etiket)), None)
        if (desen := yakin.get(etiket)) and not re.search(desen, kucuk(YER.sub(" ", cumle))):
            sorunlar.append(f"{k} başka anlamda kullanılmış")
        elif ad and _en_yakin_akis(parcalar[i - 1], parcalar[i + 1]) not in (None, ad):
            sorunlar.append(f"{k} başka bir akışın değeri gibi yazılmış")
    return sorunlar


def cumle_sorunlari(cumle: str, kanit: Kanit) -> list[str]:
    """Tanık çelişkisi, yıllık uydu değeri ve suçlama."""
    sorunlar = tanik_celiskisi(cumle, tanik_durumlari(kanit))
    if yillik_uydu(cumle, kanit):
        sorunlar.append("uydu değeri yıllık gibi sunuluyor")
    if re.search(SUCLAMA, kucuk(cumle)):
        sorunlar.append("suçlayıcı ifade")
    return sorunlar


# --- metnin tamamında aranan koşullar ---------------------------------------------------------------------------

def soylenmeyen_taniklar(metinler: list[str], kanit: Kanit) -> list[str]:
    """Ölçüm iş emrinde adı verilmeyen eksik tanıklar."""
    butun = [kucuk(c) for m in metinler for c in cumleler(m)]
    return [ad for ad, durum in tanik_durumlari(kanit).items()
            if durum != "var" and not any(re.search(ad.replace("ç", "[çc]"), c) and _EKSIK_SOZU.search(c) for c in butun)]


def icerik_sorunlari(tip: str, metinler: list[str], kanit: Kanit, yakin: dict[str, str] = YAKIN) -> list[str]:
    """İş emri kanıtı gerçekten kullanıyor mu? Konuyla ilgisiz satırlar sayılmaz."""
    sayili = {k for k, (e, d) in kanit.items() if e in yakin and re.search(r"\d", d)}
    kullanilan = {k for m in metinler for k in YER.findall(m)} & sayili
    if tip == "olcum":
        return ["hiçbir kanıt değeri kullanılmamış"] if sayili and not kullanilan else []
    sorunlar = []
    if len(kullanilan) < min(EN_AZ_KANIT, len(sayili)):
        sorunlar.append(f"yalnızca {len(kullanilan)} kanıt kullanılmış, en az {min(EN_AZ_KANIT, len(sayili))} gerekir")
    for ad, desen in (("sayaç ya da uydu ölçümü", f"{AKISLAR[0][0]}|{AKISLAR[1][0]}"), ("plan ya da bütçe", r"plan|bütçe|^ek yakalama")):
        olan = {k for k in sayili if re.search(desen, kanit[k][0])}
        if olan and not olan & kullanilan:
            sorunlar.append(f"{ad} metinde yok")
    return sorunlar
