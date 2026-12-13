"""Kullanıcının isteğini dil modeli olmadan okur: bütçe, konu ve başka bir sahanın adı.

Kural modu yalnız bunu kullanır. Dil modeli çalışan modlarda modelin okuduğu bütçe ve "konu dışı" kararı bununla denetlenir.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from .sayilar import _oku

_DUZ = str.maketrans("ışğüöçâîû", "isguocaiu")


def duz(s: str) -> str:
    """Küçük harf, Türkçe karaktersiz. Uzunluk değişmez; konumlar özgün metinle aynıdır."""
    return s.replace("İ", "i").replace("I", "ı").lower().translate(_DUZ)


_ILLER = """Adana Adıyaman Afyonkarahisar Afyon Ağrı Aksaray Amasya Ankara Antalya Ardahan Artvin Aydın Balıkesir Bartın Batman
Bayburt Bilecik Bingöl Bitlis Bolu Burdur Bursa Çanakkale Çankırı Çorum Denizli Diyarbakır Düzce Edirne Elazığ Erzincan
Erzurum Eskişehir Gaziantep Antep Giresun Gümüşhane Hakkari Hatay Antakya Iğdır Isparta İstanbul İzmir Kahramanmaraş Maraş
Karabük Karaman Kars Kastamonu Kayseri Kırıkkale Kırklareli Kırşehir Kilis Kocaeli İzmit Konya Kütahya Malatya Manisa Mardin
Mersin Muğla Muş Nevşehir Niğde Ordu Osmaniye Rize Sakarya Adapazarı Samsun Siirt Sinop Sivas Şanlıurfa Urfa Şırnak Tekirdağ
Tokat Trabzon Tunceli Uşak Van Yalova Yozgat Zonguldak""".split()

# --- tutarlar ------------------------------------------------------------------------------------------------

_SAYI_ADI = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10,
             "yirmi": 20, "otuz": 30, "kirk": 40, "elli": 50, "altmis": 60, "yetmis": 70, "seksen": 80, "doksan": 90}
_ONLUK, _BIRLIK = "yuz|on|yirmi|otuz|kirk|elli|altmis|yetmis|seksen|doksan", "bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz"
_PARCA = re.compile(
    r"(?<!\w)\d{1,2}[./]\d{1,2}[./]\d{4}|(?<![\w.,])\d{1,3}(?: \d{3})+(?![\d.,])|\d+(?:[.,]\d+)*"
    rf"|(?:{_ONLUK})(?=(?:{_ONLUK}|{_BIRLIK})+\b)|(?:milyar|milyon|bin)(?=(?:tl|lira)\w*)"  # "yüzelli", "40milyonTL"
    r"|[^\W\d_]+|[$€₺]")
# İngilizce istekteki "10 million TL" de okunur.
_OLCEK = re.compile(r"(?:(milyar|milyon|bin)(?:[iu]|[ae]|l[ae]|l[iu]k\w*)?|(mlr|mr|billion|bn)|(mln|mio|mn|m|miliyon|milyn|mlyon|million)"
                    r"|(k|b|thousand))")
_OLCEK_DEGERI = {"milyar": 10**9, "milyon": 10**6, "bin": 1000}
_DUZ_TUTAR = re.compile(r"[1-9]\d{0,2}(?:[., ]\d{3})+|[1-9]\d{4,}")  # ölçek sözcüğü olmadan yazılmış tutar
_TL = re.compile(r"tl|try|₺|lira\w*|turk")
_DOVIZ = re.compile(r"dolar\w*|avro\w*|euro\w*|usd|eur|sterlin\w*|[$€]")
_BIRIM = re.compile(r"ton\w*|[kmg]wh?|megavat\w*|kilovat\w*|kg|kilo\w*|m|km|metre\w*|ha|hektar\w*|kisi\w*|adet|gun\w*|yil\w*|saat\w*|ch|co|litre\w*")


@dataclass(frozen=True)
class Tutar:
    deger: float
    bas: int
    son: int  # para birimi dahil
    tur: str = "belirsiz"  # butce | baska (kayıp, gelir, geçen yıl ...) | belirsiz


def _olcek(sozcuk: str) -> int:
    m = _OLCEK.fullmatch(sozcuk)
    return _OLCEK_DEGERI.get(m[1]) or (10**9 if m[2] else 10**6 if m[3] else 1000) if m else 0


def _sayi_oku(s: list[str], i: int) -> tuple[float | None, int]:
    """i'den başlayan sayı ("25", "yüz elli", "iki buçuk") ve bittiği yer."""
    if s[i][0].isdigit():
        if "/" in s[i] or re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", s[i]):  # tarih
            return None, i
        deger, i = float(s[i].replace(" ", "")) if " " in s[i] else _oku(s[i])[0], i + 1
    elif s[i] == "yarim":
        return 0.5, i + 1
    else:
        deger, bas = 0, i
        while i < len(s) and (s[i] == "yuz" or s[i] in _SAYI_ADI):
            deger = max(deger, 1) * 100 if s[i] == "yuz" else deger + _SAYI_ADI[s[i]]
            i += 1
        if i == bas:
            return None, i
    return (deger + 0.5, i + 1) if i < len(s) and s[i] == "bucuk" else (deger, i)


def _ham_tutarlar(metin: str) -> list[Tutar]:
    """'25 mn', 'kırk milyonluk', '12 milyon 500 bin', '40 000 000 TL'. Döviz ve ton, MWh gibi birimli sayılar tutar değildir."""
    parcalar = list(_PARCA.finditer(metin))
    s, bulunan, i = [p.group() for p in parcalar], [], 0
    while i < len(s):
        bas = i
        deger, j = _sayi_oku(s, i)
        if deger is None:
            i += 1
            continue
        toplam, onceki = 0.0, 10**12
        while deger is not None and j < len(s) and 0 < (olcek := _olcek(s[j])) < onceki:
            toplam, onceki, i = toplam + deger * olcek, olcek, j + 1
            deger, j = _sayi_oku(s, i) if i < len(s) else (None, i)
        olcekli = bool(toplam)
        if olcekli and onceki == 1000 and deger is not None and deger < 1000 and s[i][0].isdigit():  # "4 bin 500 kW"
            toplam, i = toplam + deger, j
        if not olcekli:
            toplam, i = deger, j
        sonraki = s[i] if i < len(s) else ""
        onceki_isaret = s[bas - 1] if bas else ""
        tl = bool(_TL.fullmatch(sonraki)) or onceki_isaret == "₺"
        if _DOVIZ.fullmatch(sonraki) or onceki_isaret in ("$", "€") or (not tl and _BIRIM.fullmatch(sonraki)):
            continue
        if tl or olcekli or _DUZ_TUTAR.fullmatch(s[bas]):
            son = i if _TL.fullmatch(sonraki) else i - 1
            bulunan.append(Tutar(float(round(toplam, 2)), parcalar[bas].start(), parcalar[son].end()))
    return bulunan


# --- tutarların anlamı ----------------------------------------------------------------------------------------
# Tutar, aksi açıkça yazmadıkça bütçedir. Kayıp, gelir, geçen yıl ya da düzeltilen tutar olduğunu hemen yanındaki söz gösterir.

_ARA = r"(?:(?:yilda|yillik|senede|ayda|aylik|yaklasik|toplam|tam|ise|de|da|su an|simdi|olarak|tutari|rakami|en az)\W+)*"
_KAYIP = (r"(?:kayip\w*|kayb(?!et)\w*|zarar(?!li)\w*|bedel\w*|deger\w*|gelir\w*|kazanc(?!li)\w*|ceza\w*|borc\w*|teklif\w*|acik|acig\w*"
          r"|kacan\w*|kaciyor\w*|kacirdi\w*|maliyet\w*)")
_ONCE_BASKA = re.compile(rf"(?:\b{_KAYIP}\W+{_ARA}|\b(?:yilda|yillik|senede|her yil|ayda|aylik)\W+(?:yaklasik\W+)?|\ben az\W+|\basgari\W+)$")
_SONRA_BASKA = re.compile(
    r"['’]?(?:(?:lik|luk|[iu]n)?\W+)?(?:(?:yilda|yillik|civari|kadar)\W+)?"
    r"(?:kac(?:iyor|iriyor|irdi|ti\b|an)\w*|kayip\w*|kayb\w*|zarar(?!li)\w*|gelir (?:kayb|elde|eder)\w*|kazanc\w*|ceza\w*|bosa|teklif\w*"
    r"|harcam[iı]s\w*|harcad\w*|harcan\w*|nasil hesap\w*|degil|idi|yerine)"
    r"|['’]?(?:[dt][iu]r?|yd[iu])\b|['’]?[dt][ea]n\b|\W*pardon")
_BAGLAM_BASKA = re.compile(r"gecen (?:yil|sene)|onceki (?:yil|donem)|komsu bel|baska (?:bir )?bel")
_BUTCE = r"(?:butce\w*|odene[kg]\w*|tahsisa\w*)"
_ONCE_BUTCE = re.compile(rf"\b{_BUTCE}\W+(?:(?!de\b)\w+\W+){{0,3}}$")
_SONRA_BUTCE = re.compile(rf"['’]?\w{{0,4}}\W+(?:\w+\W+)?{_BUTCE}")
_UST_SINIR = re.compile(r"\b(?:en cok|en fazla|azami|tavani\w*)\W*$")
# Para birimi yazılmamış "50 bin ev", "16 milyonluk İstanbul" gibi sayılar tutar değildir.
_SAYILAN = re.compile(rf"\W*(?:luk\W+|lik\W+)?(?:ev\b|evin|evler|hane|konut|kisi|insan|nufus|arac|agac|abone|yolcu|ogrenci|sehir|kent|metropol|adim|defa|kere|{'|'.join(map(duz, _ILLER))})")
_DUZELTME = re.compile(r"\b(?:pardon|daha dogrusu|yok yok|duzeltiyorum)\W+$")
_CUMLECIK = re.compile(r"[.!?;:](?=\s|$)|,(?=\s)|\n|\(|\)")


def _turu(once: str, sonra: str) -> str:
    yakin_butce = _SONRA_BUTCE.match(sonra) or _ONCE_BUTCE.search(once) or _DUZELTME.search(once)
    if _SONRA_BASKA.match(sonra) or _BAGLAM_BASKA.search(once) or (_ONCE_BASKA.search(once) and not _SONRA_BUTCE.match(sonra)):
        return "baska"
    return "butce" if yakin_butce or (_UST_SINIR.search(once) and "harca" in sonra) else "belirsiz"


def tutarlar(istem: str) -> list[Tutar]:
    """İstekteki TL tutarları ve türleri. Tür, aynı cümlecikte tutarın hemen yanındaki sözden okunur."""
    metin = duz(istem)
    ham, sonuc = _ham_tutarlar(metin), []
    sinirlar = [0, *(m.end() for m in _CUMLECIK.finditer(metin)), len(metin)]
    for i, t in enumerate(ham):
        sonraki = ham[i + 1] if i + 1 < len(ham) else None
        if sonraki and metin[t.son:sonraki.bas].strip() in ("ile", "ve") and metin[sonraki.son:].lstrip().startswith(("aras", "band")):
            ham[i + 1] = Tutar(sonraki.deger, t.bas, sonraki.son)  # "20 milyon ile 30 milyon TL arasında": üst sınır
            continue
        sol = max(max(s for s in sinirlar if s <= t.bas), ham[i - 1].son if i and ham[i - 1].son <= t.bas else 0)
        sag = min(min((s for s in sinirlar if s >= t.son), default=len(metin)), sonraki.bas if sonraki else len(metin))
        if re.search(r"tl|try|₺|lira|turk", metin[max(t.bas - 1, 0):t.son]) or not _SAYILAN.match(metin[t.son:sag]):
            sonuc.append(Tutar(t.deger, t.bas, t.son, _turu(metin[sol:t.bas], metin[t.son:sag])))
    return sonuc


def butce(istem: str) -> Tutar | None:
    """'Bütçe' sözüne bağlı son tutar; yoksa kayıp, gelir ya da geçen yıl diye anılmayan son tutar."""
    hepsi = tutarlar(istem)
    return next((t for tur in ("butce", "belirsiz") for t in reversed(hepsi) if t.tur == tur), None)


def butce_tl(istem: str) -> float | None:
    t = butce(istem)
    return t.deger if t else None


def tutar_adaylari(istem: str) -> set[float]:
    """Dil modelinin bütçe diye seçebileceği tutarlar."""
    return {t.deger for t in tutarlar(istem) if t.tur != "baska"}


_FIYAT_SOZU = re.compile(r"\b(?:(?P<yekdem>yekdem\w*|sabit (?:tarife|alim|fiyat)\w*)|(?P<ptf>ptf\w*|epias\w*|(?:serbest |spot )?piyasa\w*))")
_ISTENMIYOR = re.compile(r"\W*(?:\w+\W+){0,4}?(?:degil|yerine|haric|olmadan|olmasin|kullanma(?!k|l)\w*|istemi\w*|katma\b|ciktik|cikti\b|cikmis|ayril\w*"
                         r"|girmed\w*|yararlanm\w*|bitti\w*|doldu\w*|sona er\w*|yok\b|disinda)")


def fiyat(istem: str) -> str:
    """'yekdem' yalnızca açıkça isteniyorsa: "YEKDEM değil PTF", "YEKDEM yerine PTF", "YEKDEM'den çıktık" piyasa fiyatıdır."""
    metin = re.sub(r"['’]", "", duz(istem))
    sozler = list(_FIYAT_SOZU.finditer(metin))
    for i, s in enumerate(sozler):
        sonra = metin[s.end():sozler[i + 1].start() if i + 1 < len(sozler) else len(metin)]
        if s["yekdem"] and "yekdemsiz" not in s["yekdem"] and not _ISTENMIYOR.match(sonra):
            return "yekdem"
    return "ptf"


# --- konu ve saha ---------------------------------------------------------------------------------------------

# Sahayla ilgili açık söz: istek modele sorulmadan konu içi sayılır.
_KONU = re.compile(
    r"\bmetan|\bch4\b|\bis ?em[ie]?ri?\w*|\bmudahale|\bcop(?:lu[kg]\w*|\b|un|u|e|ten|ler\w*)\b|\bsaha(?!ne|f)|\batik|\batig|\bdepolama|\bdeponi|\bdolgu|\bemisyon|\bsalim"
    r"|\bsera ?gaz|\bkaca[kg]\w*|\bgaz(?:\b|[ia]\b|in\w*|im\w*|dan\b|lar\w*)|\bolcum|\bsizinti|\btani[kg]|\bkollektor|\bkuyu (?:ag|ac|say)|\bbiyogaz"
    r"|\bcevre (?:bir|mud)|\bmotor(?!siklet|lu )|\bjenerator|\buydu(?!\w* (?:kanal|yayin|anten|alici))|\bkoku(?!l)|\bkapasite fakt|\bkanit|\bsayac"
    r"|\bwork ?orders?\b|\blandfill|\bmethane")  # İngilizce istek de konu içidir; cevap ve iş emri Türkçe yazılır
# Konuya yakın söz: karar modelindir. Bunlardan biri de yoksa istek konu dışıdır.
_KONUYA_YAKIN = re.compile(
    r"\bbutce|\bkayip|\bkayb(?!et)|\bzarar(?!li)|\byekdem|\bptf\b|\bepias|\bpiyasa|\bkuyu|\bsantral|\btesis|\bkurul\b"
    r"|\byatirim|\bonceli[kg]|\beylem plan|\benvanter|\biklim|\bkarbon|\bgorev yazi|\bisler(?:i|in)?\b|\bhangi is(?:ler|i|e)?\b|\bton\b|\belektrik uret")
# Açıkça başka bir konu. "İş emri" istenmedikçe yukarıdaki sözlerin önüne geçer: "motorlar hakkında şiir yaz", "midemde gaz var".
_BASKA_KONU = re.compile(
    r"\bsiir|\bhikaye|\bmasal|\bfikra|\bsarki|\bfilm|\bdizi\b|\btarif(?:i|ini)?\b(?! uzerinden| et)|\byemek(?! art)|\bcorba|\bmidem|\bkarnim|\bfutbol|\bbasketbol|\bmac[i]?\b|\bderbi|\bsigara|\bcop adam"
    r"|\btatil|\btelefon|\bbilgisayar|\byazilim|\bisletim sis|\bodev|\bsinav|\bsevgil|\bburc|\bdugun|\boyun|\bkelime|\bkoken|\banlami\b|\bhava (?:nasil|durum)|\bgezi|\bgezil"
    r"|\bnufus|\bplaka|\bmail\b|\btercume|\bceviri|\btelaffuz|\bdoviz|\bdolar kur|\baltin (?:fiyat|yuksel)|\bfatura|\bsu kayip|\bmeydan duzen|\bjeotermal|\bkanaliz|\bkonteyner|\bkamyon|\btoplama saat|\bmarka oner")
_GUN_ADI = {"Çarşamba"}  # ilçe adı, haftanın günüyle karışır; sahası il adıyla (Samsun) tanınır
# Yalnız yalın ad ve hâl ekleri: "Aydın'da" eşleşir, "aydınlatma" eşleşmez.
_HAL_EKI = r"(?:['’]\w+|[dt]e(?:ki)?|[dt]a(?:ki)?|n?[iu]n|y?[eaiu])?"
# İstekte başka bir ilin adı geçiyorsa soru orası içindir. Atığın geldiği yer ("Zonguldak'tan gelen"), alıcı ("Ankara'ya
# gönderilecek"), "Ankara'daki Bakanlık" ve "Karabük'teki yarışma" gibi kullanımlar sahayı göstermez.
_IL_SAHASI = (
    r"(?:\b(?!['’]?\w)(?!\W+(?:birim\w*|valili\w*|universite\w*|juri\w*|yarisma\w*))|['’]?n?[iu]n\b|['’]?[dt][ea]\b"
    r"|['’]?[dt][ea]ki\W+(?:cop(?:luk\w*|\b)|saha\w*|tesis\w*|deponi|depolama|duzenli|kati atik|metan|kaca[kg]))")
# Çöp sahası olmayan yerler: buradaki metan ürünün konusu değildir.
_BASKA_TESIS = re.compile(
    r"\b(kardemir|demir ?celik|fabrika|termik santral|rafineri|petrokimya|dogal ?gaz (?:hatti|boru|tesis)|boru hatti|maden|ahir|ciftlik|hayvancilik"
    r"|cimento|organize sanayi|hastane|okul|akaryakit|benzinlik|otomobil|pirinc|aritma)\w*")
_EV_GAZI = re.compile(r"\b(?:ev(?:im|de)\w*|apartman\w*|bina\w*|bodrum\w*|mutfak\w*|kombi\w*|ocak|soba\w*|tup ?gaz\w*|dogal ?gaz\w*)\b")
EV_GAZI_CEVABI = ("Bu sistem çöp sahaları içindir, ama evde gaz kokusu acildir: ateş yakmayın, elektrik düğmelerine dokunmayın, vanayı kapatıp "
                  "pencereleri açın ve dışarı çıkın. Dışarıdan 187 doğal gaz acil hattını ya da 112'yi arayın.")


def baska_tesis(istem: str) -> str | None:
    """Soru çöp sahası olmayan bir yerdeki gaz içinse kullanıcıya gösterilecek cevap."""
    metin = duz(istem)
    if re.search(r"\bcop|\batik|\bdeponi|\bdepolama|\bdolgu|\bsaha", metin):
        return None
    if _EV_GAZI.search(metin) and re.search(r"\bkoku|\bkacag?|\bkacir|\bsiz|\bgaz", metin):
        return EV_GAZI_CEVABI
    m = _BASKA_TESIS.search(metin)
    if not m:
        return None
    yer = re.sub(r"['’].*$", "", istem[m.start():m.end()])
    return (f"Bu sistem yalnızca çöp sahalarındaki metanı inceler; sorduğunuz yer ({yer}) bir çöp sahası değil, elimde oraya ait ölçüm yok. "
            "Oradaki bir gaz kaçağını tesisin işletmecisine ve ilin çevre müdürlüğüne bildirin; gaz kokusu ya da patlama tehlikesi varsa 112'yi arayın.")


def konu(istem: str, saha_id: str) -> Literal["acik", "belirsiz", "disi"]:
    """acik: sahayla ilgili; belirsiz: karar modelin; disi: konuyla ilgisi yok."""
    metin = duz(istem)
    if _BASKA_KONU.search(metin) and not re.search(r"\bis ?em[ie]?r", metin):
        return "disi"
    if _KONU.search(metin) or saha_adi_geciyor(istem, saha_id):
        return "acik"
    return "belirsiz" if _KONUYA_YAKIN.search(metin) or butce(istem) else "disi"


# Soru eki: "musun", "misiniz", "mıyız". Türkçe karaktersiz yazılan "Muş'un" ile aynı harflerdir; "Claude musun?" Muş sorusu değildir.
_SORU_EKI = re.compile(r"m[iıuü](?:s[iıuü]n(?:[iıuü]z)?|y[iıuü][mz]|d[iıuü]r)?")


def _geciyor(ad: str, istem: str, ek: str = _HAL_EKI + r"\b") -> bool:
    """Ad istekte doğru yazımla ya da Türkçe karaktersiz geçiyor mu? "karşı" Kars, "karsi" de Kars değildir."""
    for m in re.finditer(rf"\b{re.escape(duz(ad))}(?!{'i' if ad == 'Kars' else '!'}){ek}", duz(istem)):
        yazilan = istem[m.start():m.start() + len(ad)].replace("İ", "i").replace("I", "ı").lower()
        dogru = ad.replace("İ", "i").replace("I", "ı").lower()
        kelime = re.match(r"\w*", istem[m.start():]).group().replace("İ", "i").replace("I", "ı").lower()
        if _SORU_EKI.fullmatch(kelime):
            continue
        if all(y in (d, duz(d)) or (y, d) == ("ı", "i") for y, d in zip(yazilan, dogru)):
            return True
    return False


def saha_adi_geciyor(istem: str, saha_id: str) -> bool:
    from .. import evidence
    return _geciyor(evidence.get_site(saha_id).summary.name.split()[0], istem)


def baska_saha(istem: str, saha_id: str) -> str | None:
    """İstek yalnızca başka bir sahayı soruyorsa kullanıcıya gösterilecek açıklama."""
    from .. import evidence
    if saha_adi_geciyor(istem, saha_id):
        return None
    sahalar = evidence.list_sites()
    secili = next(s for s in sahalar if s.id == saha_id)
    adlar = {s.name.split()[0] for s in sahalar} - _GUN_ADI - set(_ILLER)
    baska = next((ad for ad in sorted(adlar) if _geciyor(ad, istem)), None)
    if baska is None and not _geciyor(secili.province, istem):
        baska = next((il for il in _ILLER if _geciyor(il, istem, _IL_SAHASI)), None)
    if baska is None:
        return None
    sekmeli = {ad for s in sahalar if s.has_detail for ad in (s.name.split()[0], s.province)}
    yol = f"{baska} için üstteki sekmeyi açın." if baska in sekmeli else f"{baska} için ayrıntılı kanıt yok."
    ad = secili.name.split()[0]
    from . import bolge  # bolge bu modülü kullanır
    ozet = bolge.ozet_cumlesi(baska)  # bölgenin kayıtlı uydu özeti; rakamları denetimden geçmezse eklenmez
    return f"Bu ekran {ad} içindir; {yol}{f' {ozet}' if ozet else ''} Burada {ad} için soru sorabilirsiniz, örneğin “Ne kadar metan kaçıyor?”"
