"""Kullanıcının isteğini dil modeli olmadan okur: bütçe, konu ve başka bir sahanın adı.

Kural modu yalnız bunu kullanır. Dil modeli çalışan modlarda modelin okuduğu bütçe ve "konu dışı" kararı bununla denetlenir.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .sayilar import _oku

_DUZ = str.maketrans("ışğüöçâîû", "isguocaiu")


def duz(s: str) -> str:
    """Küçük harf, Türkçe karaktersiz. Uzunluk değişmez; konumlar özgün metinle aynıdır."""
    return s.replace("İ", "i").replace("I", "ı").lower().translate(_DUZ)


# --- tutarlar ------------------------------------------------------------------------------------------------

_SAYI_ADI = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10,
             "yirmi": 20, "otuz": 30, "kirk": 40, "elli": 50, "altmis": 60, "yetmis": 70, "seksen": 80, "doksan": 90}
_PARCA = re.compile(r"(?<!\w)\d{1,2}[./]\d{1,2}[./]\d{4}|(?<![\w.,])\d{1,3}(?: \d{3})+(?![\d.,])|\d+(?:[.,]\d+)*|[^\W\d_]+|[$€₺]")
_OLCEK = re.compile(r"(?:(milyar|milyon|bin)(?:[iu]|[ae]|l[ae]|l[iu]k\w*)?|(mlr|mr)|(mln|mio|mn|m)|(k|b))")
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

_BUTCE_SOZU = r"butce\w*|odene[kg]\w*|tahsisa\w*|ayir\w*|harca(?:ma|ya|r|sa)\w*|kaynag\w*|paramiz\w*|elimiz\w*|kasa(?:da|miz)\w*|yatir\w*|fon\w*"
_BASKA_SOZ = (r"kayip\w*|kayb(?!et)\w*|kac(?:an|ak|iyor|iriyor|irdi|ir|ti|masi)\w*|kacag\w*|bosa|zarar\w*|gelir\w*|kazanc(?!li)\w*"
              r"|deger\w*|bedel\w*|ceza\w*|fiyat\w*|teklif\w*|borc\w*|yilda|senede|yillik|aylik|ayda|harcam[iı]s\w*|harcad\w*|harcan\w*|gecen (?:yil|sene)\w*|onceki yil\w*")
_SOZ = re.compile(rf"\b(?:(?P<geri>butce(?:yle|li\w*|den| ile))|(?P<butce>{_BUTCE_SOZU})|(?P<baska>{_BASKA_SOZ}))")
# Tutarın hemen ardından gelirse onu bütçe yapan sözler: "25 milyon TL ile", "40 milyon TL bütçeyle", "3 milyon liraya kadar"
_ARDINDAN = re.compile(r"['’]?(?:yle|yla|ye|ya)?\s*(?:(?:lik|luk)\s+)?(?P<ara>(?:\w+\s+){0,2}?)"
                       r"(?:ile\b|kadar\b|butce(?:yle|li|den| ile|miz var| var|m var)|ayir|harcaya|odenek|var\b|koy(?:duk|abil))")
_CUMLECIK = re.compile(r"[.!?;:](?=\s|$)|,(?=\s)|\n|\(|\)")


def _turu(once: str, son_parca: str, sonra: str) -> str:
    if re.match(rf"['’]?(?:lik|luk)\s+(?:{_BASKA_SOZ})", sonra):
        return "baska"
    if re.search(r"gecen (?:yil|sene)|onceki yil|komsu bel|\b(?:en az|asgari)\W*$", once):
        return "baska"
    if re.search(r"\b(?:en cok|en fazla|azami)\W*$", once):
        return "butce"
    m = _ARDINDAN.match(sonra)
    if son_parca.endswith(("lirayla", "liraya")) or (m and not re.search(rf"\b(?:{_BASKA_SOZ})", m["ara"])):
        return "butce"
    onceki = [s for s in _SOZ.finditer(once) if not s["geri"]]
    if ilgili := onceki[-1:] or [s for s in _SOZ.finditer(sonra)][:1]:
        return "baska" if ilgili[0]["baska"] else "butce"
    return "belirsiz"


def tutarlar(istem: str) -> list[Tutar]:
    """İstekteki TL tutarları ve türleri. Tür, aynı cümlecikte tutara en yakın sözden okunur."""
    metin = duz(istem)
    ham, sonuc = _ham_tutarlar(metin), []
    sinirlar = [0, *(m.end() for m in _CUMLECIK.finditer(metin)), len(metin)]
    for i, t in enumerate(ham):
        sonraki = ham[i + 1] if i + 1 < len(ham) else None
        if sonraki and metin[t.son:sonraki.bas].strip() in ("ile", "ve") and metin[sonraki.son:].lstrip().startswith(("aras", "band")):
            ham[i + 1] = Tutar(sonraki.deger, t.bas, sonraki.son)  # "20 milyon ile 30 milyon TL arasında": üst sınır
            continue
        sol = max(max(s for s in sinirlar if s <= t.bas), ham[i - 1].son if i and ham[i - 1].son <= t.bas else 0)
        sag = min(min((s for s in sinirlar if s >= t.son), default=len(metin)), ham[i + 1].bas if i + 1 < len(ham) else len(metin))
        sonuc.append(Tutar(t.deger, t.bas, t.son, _turu(metin[sol:t.bas], metin[t.bas:t.son], metin[t.son:sag])))
    return sonuc


def butce(istem: str) -> Tutar | None:
    """Bütçe diye anılan son tutar; yoksa kayıp, gelir ya da geçen yıl diye anılmayan ilk tutar."""
    hepsi = tutarlar(istem)
    return next((t for t in reversed(hepsi) if t.tur == "butce"), None) or next((t for t in hepsi if t.tur == "belirsiz"), None)


def butce_tl(istem: str) -> float | None:
    t = butce(istem)
    return t.deger if t else None


def tutar_adaylari(istem: str) -> set[float]:
    """Dil modelinin bütçe diye seçebileceği tutarlar."""
    return {t.deger for t in tutarlar(istem) if t.tur != "baska"}


# --- konu ve saha ---------------------------------------------------------------------------------------------

# Dar liste modelin "konu dışı" kararını geçersiz kılar; geniş listeden de hiçbir söz yoksa istek modele bakılmadan konu dışıdır.
_KONU = re.compile(
    r"\bmetan|\bis emr|\bmudahale|\bcop(?:lu[kg]|\b|un|ten|ler| )|\bsaha(?!ne|f)|\batik\w*|\batig|\bdepolama|\bdeponi|\bdolgu|\bemisyon|\bsalim|\bsera gaz"
    r"|\bkaca[kg]\b|\bkacag[iı]|\bkacaklar|\bgaz(?:\b|i\b|in\b|ini\b|dan\b|a\b|lar)|\bolcum|\bsizinti|\btani[kg]|\bkollektor|\bkuyu (?:ag|ac|say)|\bbiyogaz|\bcevre (?:bir|mud)|\bmotorlar|\bjenerator")
_KONUYA_YAKIN = re.compile(
    r"\bbutce|\bkayip|\bkayb(?!et)|\bzarar|\byekdem|\bptf\b|\bepias|\bpiyasa|\bkuyu|\bsantral|\buydu\b(?! kanal)|\bsayac|\btesis|\bkurul\b"
    r"|\byatirim|\bonceli[kg]|\beylem plan|\benvanter|\biklim|\bkarbon|\bgorev yazi|\bisler(?:i|in)?\b|\bhangi is|\bton\b|\belektrik uret")
_ILLER = """Adana Adıyaman Afyonkarahisar Afyon Ağrı Aksaray Amasya Ankara Antalya Ardahan Artvin Aydın Balıkesir Bartın Batman
Bayburt Bilecik Bingöl Bitlis Bolu Burdur Bursa Çanakkale Çankırı Çorum Denizli Diyarbakır Düzce Edirne Elazığ Erzincan
Erzurum Eskişehir Gaziantep Antep Giresun Gümüşhane Hakkari Hatay Antakya Iğdır Isparta İstanbul İzmir Kahramanmaraş Maraş
Karabük Karaman Kars Kastamonu Kayseri Kırıkkale Kırklareli Kırşehir Kilis Kocaeli İzmit Konya Kütahya Malatya Manisa Mardin
Mersin Muğla Muş Nevşehir Niğde Ordu Osmaniye Rize Sakarya Adapazarı Samsun Siirt Sinop Sivas Şanlıurfa Urfa Şırnak Tekirdağ
Tokat Trabzon Tunceli Uşak Van Yalova Yozgat Zonguldak""".split()
_GUN_ADI = {"Çarşamba"}  # ilçe adı, haftanın günüyle karışır; sahası il adıyla (Samsun) tanınır
# Yalnız yalın ad ve hâl ekleri: "Aydın'da" eşleşir, "aydınlatma" eşleşmez.
_HAL_EKI = r"(?:['’]\w+|[dt]e(?:ki)?|[dt]a(?:ki)?|n?[iu]n|y?[eaiu])?"
# İl adı ancak bir sahayı gösteriyorsa başka saha sayılır: "Zonguldak için", "Zonguldak'taki saha"; "Ankara'daki Bakanlığa" değil.
_SAHA_SOZU = r"(?:\s+icin\b|\s+(?:\w+\s+){0,2}?(?:saha(?!da ki)|cop|deponi|depolama|duzenli|kati atik|metan|gaz|kaca[kg]))"


def konu_gecmiyor(istem: str) -> bool:
    """İstekte sahayla, atıkla ya da metanla ilgili hiçbir söz yok."""
    return not _KONU.search(duz(istem))


def tumuyle_ilgisiz(istem: str) -> bool:
    """Konuya yakın bir söz ya da tutar da yok: "2053'te ne olacak?", "bu ödevi nasıl yaparım?"."""
    return konu_gecmiyor(istem) and not _KONUYA_YAKIN.search(duz(istem)) and butce(istem) is None


def _geciyor(ad: str, istem: str, ek: str = r"\b") -> bool:
    """Ad istekte doğru yazımla ya da Türkçe karaktersiz geçiyor mu? "karşı" Kars, "karsi" de Kars değildir."""
    for m in re.finditer(rf"\b{re.escape(duz(ad))}(?!{'i' if ad == 'Kars' else '!'}){_HAL_EKI}{ek}", duz(istem)):
        yazilan = istem[m.start():m.start() + len(ad)].replace("İ", "i").replace("I", "ı").lower()
        dogru = ad.replace("İ", "i").replace("I", "ı").lower()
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
    secili_ad = secili.name.split()[0]
    adlar = {s.name.split()[0] for s in sahalar} - _GUN_ADI - set(_ILLER)
    baska = next((ad for ad in sorted(adlar) if _geciyor(ad, istem)), None)
    if baska is None and not _geciyor(secili.province, istem):
        baska = next((il for il in _ILLER if _geciyor(il, istem, _SAHA_SOZU)), None)
    if baska is None:
        return None
    sekmeli = {ad for s in sahalar if s.has_detail for ad in (s.name.split()[0], s.province)}
    yol = f"{baska} için üstteki sekmeyi açın." if baska in sekmeli else f"{baska} için ayrıntılı kanıt yok."
    return f"Bu ekran {secili_ad} içindir; {yol}"
