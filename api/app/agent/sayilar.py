"""Türkçe metindeki sayıları ve birimlerini okur. Doğrulayıcının gözü burasıdır."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

CEVRE = 40
OLCEK = {"bin": 1e3, "milyon": 1e6, "milyar": 1e9}

# Birim -> (boyut, temel birime çarpan). Uzun yazımlar önce denenir.
BIRIMLER: dict[str, tuple[str, float]] = {
    "t co2e/mwh": ("emisyon faktörü", 1), "tl/mwh": ("fiyat", 1), "tl/usd": ("kur", 1),
    "t co2e/t ch4": ("katsayı", 1), "mwh/t ch4": ("katsayı", 1), "kwh/yil": ("enerji", 1e-3),
    "t co2e": ("co2e", 1), "ton co2e": ("co2e", 1), "tco2e": ("co2e", 1), "mt co2e": ("co2e", 1e6),
    "kg/saat": ("debi", 1e-3), "kg/sa": ("debi", 1e-3), "kg/h": ("debi", 1e-3),
    "ton/saat": ("debi", 1), "t/saat": ("debi", 1), "t/sa": ("debi", 1), "t/h": ("debi", 1),
    "t ch4/saat": ("debi", 1), "ton ch4/saat": ("debi", 1), "kg ch4/saat": ("debi", 1e-3),
    **{f"{b}/{s}": (f"kütle/{s}", c) for s in ("yil", "ay", "gun")
       for b, c in (("t", 1), ("ton", 1), ("t ch4", 1), ("ton ch4", 1), ("kg", 1e-3))},
    "gwh": ("enerji", 1e3), "mwh": ("enerji", 1), "kwh": ("enerji", 1e-3),
    "twh": ("enerji", 1e6), "gw": ("güç", 1e3), "mwe": ("güç", 1), "mw": ("güç", 1), "kw": ("güç", 1e-3),
    **{d: ("döviz", 1) for d in ("dolar", "usd", "$", "avro", "euro", "eur", "€")},
    "tl": ("para", 1), "lira": ("para", 1), "₺": ("para", 1),
    "ton": ("kütle", 1), "t ch4": ("kütle", 1), "t": ("kütle", 1), "kg": ("kütle", 1e-3),
    "m/s": ("hız", 1), "gun": ("gün", 1), "yil": ("yıl", 1), "ha": ("alan", 1), "%": ("oran", 1e-2), "oran": ("oran", 1),
}

# Kaynağın boyutu -> metinde kabul edilen yazımlar ("saatte 5,1 ton" debidir, "ton" yazılabilir).
UYUMLU = {"debi": {"debi", "kütle"}, "co2e": {"co2e", "kütle"}, "fiyat": {"fiyat", "para"},
          **{f"kütle/{s}": {f"kütle/{s}", "kütle"} for s in ("yil", "ay", "gun")}}

_AYLAR = "ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık"
_ATLA = re.compile(
    rf"\b\d{{1,2}}[./]\d{{1,2}}[./]\d{{4}}\b"               # 31.12.2026
    rf"|\b(?:19|20)\d{{2}}-\d{{2}}-\d{{2}}\b"               # 2026-12-31
    rf"|\b\d{{1,2}}\s+(?:{_AYLAR})(?:\s+(?:19|20)\d{{2}})?"  # 31 Aralık 2026
    rf"|\b\d{{1,2}}:\d{{2}}\b"                              # 12:50
    rf"|(?:^|\n)\s*\(?\d{{1,2}}[.)](?=\s)"                  # satır başı madde sırası
    # Adın parçası olan sayı: "IPCC Tier 1", "Tanager-1", "Geçici Madde 1". Ardından birim gelirse yine denetlenir.
    rf"|\b(?:Tier|Tanager|Kapsam|Madde)[\s-]+\d{{1,2}}\b(?!\s*(?:bin|milyon|milyar|%|[a-z]*/|TL|ton|t\b|[MGk]W))",
    re.IGNORECASE)
_TARIH = re.compile(rf"\b(\d{{1,2}})(?:[./](\d{{1,2}})[./]|\s+({_AYLAR})\s+)(\d{{4}})\b", re.IGNORECASE)
_SAYFA = re.compile(r"\b(?:s\.|sayfa)\s*$", re.IGNORECASE)
_YIL = re.compile(r"^(?:19[5-9]\d|20[0-9]\d)$")
SAYI = re.compile(r"\d+(?:[.,]\d+)*")
_ARALIK = re.compile(r"\s*[-–—]\s*%?\s*\d")
_SOZ = ("(?:yarım|çeyrek|bir|iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|yirmi|otuz|kırk|elli|altmış|yetmiş|seksen"
        "|doksan|yüz)")
_YAZIYLA = re.compile(
    rf"\b{_SOZ}(?:\s+(?:buçuk|bin|milyon|milyar))*\s+"
    rf"(?:bin|milyon|milyar|ton|TL|lira|kg|[kMG]Wh?|megavat|dolar|avro|euro)\b"
    rf"|\byüzde\s+{_SOZ}\b", re.IGNORECASE)
_BANT = re.compile(r"\s*\(%?[\d.,]+\s*[-–—]\s*%?[\d.,]+\)")  # "5,11 (4,33–5,97) t/saat" yazımındaki ayraç
_OLCEK_YA_DA_PARA = re.compile(r"\s*(?:bin|milyon|milyar|TL|₺)")
_ISO_TARIH = re.compile(r"\b(?:19|20)\d{2}-\d{2}-\d{2}\b")


@dataclass(frozen=True)
class Sayi:
    ham: str                  # yalnızca rakam, ör. "124,9"
    gorunum: str              # birimiyle birlikte, ör. "124,9 milyon TL"
    deger: float              # temel birimde değer
    tolerans: float           # yazılan hassasiyetin yuvarlama payı
    boyut: str | None         # "para", "enerji" ... ; birim yazılmamışsa None
    konum: int = 0            # metinde bittiği yer
    eksi: bool = False
    yil: bool = False
    sayfa: bool = False       # "s. 7"
    aralik: bool = False      # "4,3–6,0" gibi bir bandın parçası mı
    belirsiz_nokta: bool = False


def sade(s: str) -> str:
    """Birim karşılaştırması için sade yazım."""
    s = s.replace("₂", "2").replace("₄", "4").replace("İ", "i").replace("I", "ı").lower()
    return s.replace("ı", "i").replace("ü", "u")


_BIRIM_RE = re.compile(
    r"^\s*(" + "|".join(re.escape(b) for b in sorted(BIRIMLER, key=len, reverse=True)) + r")(?![a-zçğıöşü0-9])")


def birim_coz(birim: str) -> tuple[str, float] | None:
    """Araç çıktısındaki birim metnini boyuta çevirir; tanınmayan birim None döner."""
    m = _BIRIM_RE.match(sade(birim))
    return BIRIMLER[m.group(1)] if m else None


def _oku(ham: str) -> tuple[float, int, bool]:
    """(değer, ondalık hane, '43.834' gibi iki türlü okunabilir mi)"""
    if "," in ham and "." in ham:
        ondalik = max(ham.rfind(","), ham.rfind("."))
        tam = re.sub(r"[.,]", "", ham[:ondalik])
        return float(f"{tam}.{ham[ondalik + 1:]}"), len(ham) - ondalik - 1, False
    if ham.count(",") > 1 or (ham.count(".") > 1):
        return float(re.sub(r"[.,]", "", ham)), 0, False
    if "," in ham:
        return float(ham.replace(",", ".")), len(ham.split(",")[1]), False
    if "." in ham:
        tam, kesir = ham.split(".")
        # Türkçe yazımda 1.234 binliktir; 0.567 ve 5.11 ise düz ondalık yazımdır.
        if len(kesir) == 3 and len(tam) <= 3 and not tam.startswith("0"):
            return float(tam + kesir), 0, True
        return float(ham), len(kesir), False
    return float(ham), 0, False


def _tolerans(deger: float, hane: int, olcek: float, ham: str) -> float:
    pay = 0.5 * 10 ** -hane * olcek
    if hane == 0:
        # "20.400" gibi yuvarlak yazımlarda sondaki sıfırlar kadar, en çok binde 5 pay.
        sifir = len(ham) - len(ham.rstrip("0.,")) - ham[len(ham.rstrip("0.,")):].count(".")
        pay = max(pay, min(0.5 * 10 ** min(sifir, 15) * olcek, 0.005 * abs(deger)))
    return pay


def sayilari_bul(metin: str) -> list[Sayi]:
    """Metindeki denetlenecek sayılar. Tarih, saat, madde sırası ve CO2/CH4/J420 gibi adlar atlanır."""
    atla = [m.span() for m in _ATLA.finditer(metin)]
    bulunan: list[Sayi] = []
    eslesmeler = [m for m in SAYI.finditer(metin) if not any(a <= m.start() < b for a, b in atla)]
    for i, m in enumerate(eslesmeler):
        ham, (bas, son) = m.group(), m.span()
        onceki = metin[bas - 1] if bas else " "
        # Harfe bitişik sayı addır (CO2, J420); ardından para ya da ölçek geliyorsa tutardır ("TL90 milyon").
        if onceki.isalpha() and sade(onceki) != "x" and not _OLCEK_YA_DA_PARA.match(metin, son):
            continue
        # Birim ve işaret sayının hemen yanındadır; uzun metinde yalnızca yakın çevreye bakılır.
        on, kalan = metin[max(0, bas - CEVRE):bas], metin[son:son + CEVRE]
        olcek, boyut, carpan = 1.0, None, 1.0

        # "199–221 bin t" aralığında ölçek ve birim ilk sayı için de geçerlidir.
        birim_metni, aralik_basi = kalan, bool(_ARALIK.match(kalan))
        if aralik_basi and i + 1 < len(eslesmeler):
            birim_metni = metin[(j := eslesmeler[i + 1].end()):j + CEVRE]
        elif bant := _BANT.match(kalan):  # birim ayracın arkasındadır
            birim_metni = metin[(j := son + bant.end()):j + CEVRE]
        birim_metni = re.sub(r"^[\s)]*", " ", birim_metni)
        kuyruk = ""
        if o := re.match(r"\s(bin|milyon|milyar)\b", birim_metni):
            olcek, kuyruk = OLCEK[o.group(1)], o.group(1)
            birim_metni = birim_metni[o.end():]
        if b := _BIRIM_RE.match(sade(birim_metni)):
            boyut, carpan = BIRIMLER[b.group(1)]
            kuyruk = f"{kuyruk} {birim_metni[:b.end()].strip()}".strip()
            donem = re.match(r"/(ay|gun|hafta|saat)\b", sade(birim_metni[b.end():]))
            if donem and "/" not in b.group(1):  # kaynaklar yıllıktır: "TL/ay" ayrı bir boyuttur
                boyut = f"{boyut}/{donem.group(1)}"
                kuyruk += birim_metni[b.end():b.end() + donem.end()]
        if re.search(r"(?:%|yüzde)\s*(?:[-−+~≈]\s*)?(?:[\d.,]+\s*[-–—]\s*)?$", on, re.IGNORECASE):
            boyut, carpan, olcek, kuyruk = "oran", 1e-2, 1.0, ""
            onek = "%"
        else:
            onek = ""

        sayi, hane, belirsiz = _oku(ham)
        temel = olcek * carpan
        eksi = bool(re.search(r"(?:^|[\s(%])[-−]\s*%?$", on))
        bulunan.append(Sayi(
            ham=ham, gorunum=f"{onek}{ham} {kuyruk}".strip(),
            deger=sayi * temel, tolerans=_tolerans(sayi * temel, hane, temel, ham),
            boyut=boyut, konum=son, eksi=eksi, yil=not onek and not kuyruk and bool(_YIL.match(ham)),
            sayfa=bool(_SAYFA.search(on)),
            aralik=aralik_basi or bool(re.search(r"\d\s*[-–—]\s*%?\s*$", on)),
            belirsiz_nokta=belirsiz))
    return bulunan


def tarihleri_bul(metin: str) -> list[tuple[str, date | None]]:
    """Gün, ay ve yılı yazılmış tarihler; takvimde olmayan tarih None döner."""
    bulunan = []
    for m in _ISO_TARIH.finditer(metin):
        try:
            bulunan.append((m.group(), date.fromisoformat(m.group())))
        except ValueError:
            bulunan.append((m.group(), None))
    for m in _TARIH.finditer(metin):
        gun, ay, ay_adi, yil = m.groups()
        try:
            bulunan.append((m.group(), date(int(yil), int(ay or _AYLAR.split("|").index(ay_adi.lower()) + 1), int(gun))))
        except ValueError:
            bulunan.append((m.group(), None))
    return bulunan


def yaziyla_yazilmis(metin: str) -> list[str]:
    """'beş milyon TL' gibi denetimden kaçabilecek yazımlar."""
    return [m.group() for m in _YAZIYLA.finditer(metin)]


def hane_sec(x: float) -> int:
    """Büyüklüğe göre gösterilecek ondalık hane."""
    return 0 if abs(x) >= 100 or float(x).is_integer() else 1 if abs(x) >= 10 else 2


def tr_sayi(x: float, hane: int | None = None) -> str:
    """1234.5 -> '1.234,5'. hane verilmezse büyüklüğe göre seçilir."""
    hane = hane_sec(x) if hane is None else hane
    return f"{x:,.{hane}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def tr_para(tl: float) -> str:
    """124_900_000 -> '124,9 milyon TL'"""
    if abs(tl) >= 1e6:
        return f"{tr_sayi(tl / 1e6, 0 if (tl / 1e6).is_integer() else 1)} milyon TL"
    return f"{tr_sayi(tl, 0)} TL"
