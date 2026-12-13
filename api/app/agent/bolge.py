"""Seçili sahanın dışındaki bir bölge (il, saha adı ya da Türkiye geneli) sorulduğunda cevap o bölgenin kayıtlı uydu verisinden
kodla kurulur. Model bu cevapları yazmaz.

Kaynak data/sites.json: Carbon Mapper kaynak kataloğundaki Türkiye çöp sahaları (çekim zamanı data/meta.json). emission_t_h,
Carbon Mapper'ın kalıcılık ağırlıklı kaynak ortalamasıdır (emission_auto: tespit sıklığı × tespit günlerindeki tüylerin
ortalaması; rakam kartı U05, §3; meta.json "not"). Yıllık envanter değildir ve Seymen sekmesindeki uydu değerinden (6 nicel
ölçümün medyanı, 5,1 t/saat; rakam kartı U02) farklı bir istatistiktir: cevap ikisini de adıyla söyler. Ayrıntılı saha sayfası
yalnızca Seymen (sayaç, uydu, model) ve Karabük (yalnızca model tahmini) için vardır; iş emri bu iki saha için yazılır.
Bölge, istek.baska_saha ile aynı kurallarla tanınır; farkı seçili sahanın ilinin de bölge sayılmasıdır.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from types import SimpleNamespace
from typing import Literal

from .. import evidence
from ..contracts import Num
from .istek import _GUN_ADI, _IL_SAHASI, _ILLER, _geciyor, duz, saha_adi_geciyor
from .sayilar import tr_sayi

BolgeTuru = Literal["il", "saha", "turkiye"]
OLCUT = "Carbon Mapper'ın kalıcılık ağırlıklı kaynak ortalaması"
# _ILLER'deki halk adları; kayıtlarda resmî il adı geçer.
_RESMI_IL = {"Afyon": "Afyonkarahisar", "Antep": "Gaziantep", "Antakya": "Hatay", "Maraş": "Kahramanmaraş", "İzmit": "Kocaeli",
             "Adapazarı": "Sakarya", "Urfa": "Şanlıurfa"}


def _kayitlar() -> list[dict]:
    return evidence._data("sites.json")["sites"]


def _kisa(kayit: dict) -> str:
    return kayit["name"].split()[0]


def _saha_adlari() -> set[str]:
    """Saha adıyla tanınan kayıtlar; il adıyla başlayanlar ("Ankara Batı ...", "Karabük – ...") il olarak tanınır."""
    return {_kisa(k) for k in _kayitlar()} - _GUN_ADI - set(_ILLER)


# Sahaların ilçeleri (rakam kartı §3); veri dosyasında ilçe yok. Seçili sahanın kendi ilçesi o sahanın sorusudur.
_ILCE = {"Silivri": "Seymen", "Şile": "Kömürcüoda", "Eyüpsultan": "Odayeri", "Çiğli": "Harmandalı", "Osmangazi": "Yenikent",
         "Sarıçam": "Sofulu", "Kepez": "Kızıllı"}
# Türkiye geneli yalnızca saha, kaçak ya da sıralama sorusunda bölge sayılır ("Türkiye'nin metan taahhüdü ne?" sayılmaz).
_TURKIYE_KONUSU = re.compile(r"\bsaha\b|\bsahalar|\bsahasi|\bcop sahas|\bdepolama|\bkaca[kg]|\bkacir|\bsalim|\ben cok|\bsira|\btuy")


def secili_il(saha_id: str) -> str | None:
    return next((k["province"] for k in _kayitlar() if k["id"] == saha_id), None)


def bul(istem: str, saha_id: str) -> tuple[BolgeTuru, str] | None:
    """İstekte seçili sahadan başka bir saha adı (ya da ilçesi), bir il (seçili sahanın ili de) ya da Türkiye geneli geçiyor
    mu? Seçili sahanın adı ya da ilçesi geçiyorsa soru o sahanındır: None."""
    if saha_adi_geciyor(istem, saha_id):
        return None
    if ad := next((a for a in sorted(_saha_adlari()) if _geciyor(a, istem)), None):
        return "saha", ad
    if ilce := next((i for i in _ILCE if _geciyor(i, istem, _IL_SAHASI)), None):
        secili = next((_kisa(k) for k in _kayitlar() if k["id"] == saha_id), None)
        return None if _ILCE[ilce] == secili else ("saha", _ILCE[ilce])
    if il := next((i for i in _ILLER if _geciyor(i, istem, _IL_SAHASI)), None):
        return "il", _RESMI_IL.get(il, il)
    metin = duz(istem)
    if re.search(r"\bturkiye", metin) and _TURKIYE_KONUSU.search(metin) and not re.search(r"\bsantral", metin):
        return "turkiye", "Türkiye"
    return None


def tur_bul(ad: str) -> tuple[BolgeTuru, str]:
    """istek.baska_saha'nın bulduğu ad: saha adı mı, il mi?"""
    return ("saha", ad) if ad in _saha_adlari() else ("il", _RESMI_IL.get(ad, ad))


# --- uydu_kayitlari aracının çıktısı -------------------------------------------------------------------------------

def _sekme_medyani(saha_id: str) -> dict | None:
    """Ayrıntılı sahanın sekmesinde gösterilen uydu değeri (nicel ölçümlerin medyanı); yoksa None."""
    try:
        uydu = next(w for w in evidence.get_site(saha_id).witnesses if w.key == "uydu")
    except (KeyError, StopIteration):
        return None
    return uydu.value.model_dump() if uydu.value else None


def _sekme_eksik(saha_id: str) -> list[str]:
    """Ayrıntılı sahanın sekmesinde verisi olmayan tanıklar (Karabük: sayaç ve uydu)."""
    from .kanit_listesi import TANIK_ADI
    try:
        return [TANIK_ADI[w.key] for w in evidence.get_site(saha_id).witnesses if w.status == "eksik"]
    except KeyError:
        return []


def kayitlar(tur: BolgeTuru, ad: str) -> dict:
    """Bölgedeki sahaların uydu kayıtları, değeri büyükten küçüğe; değeri olmayanlar sonda."""
    hepsi = _kayitlar()
    if tur == "il":
        secilen = [k for k in hepsi if k["province"] == ad]
    elif tur == "saha":
        secilen = [k for k in hepsi if _kisa(k) == ad]
    else:
        secilen = list(hepsi)
    secilen.sort(key=lambda k: (k["emission_t_h"] is None, -(k["emission_t_h"] or 0), -(k.get("detections") or 0)))
    meta = evidence._data("meta.json")
    sahalar = []
    for k in secilen:
        deger = None
        if k["emission_t_h"] is not None:
            deger = Num(id=f"{k['id']}.kaynak_ortalamasi", value=k["emission_t_h"], unit="t CH4/saat", confidence="orta",
                        source=f"{OLCUT}; tespit sıklığıyla ağırlıklı, yıllık envanter değildir").model_dump()
        ayrintili = k["id"] in evidence.DETAILS
        sahalar.append({"id": k["id"], "ad": k["name"], "kisa_ad": _kisa(k), "il": k["province"], "deger": deger,
                        "tespit_gunu": k.get("detections"), "gozlem_gunu": k.get("observations"),
                        "ilk_tespit": k.get("first_detection"), "son_tespit": k.get("last_detection"),
                        "ayrintili": ayrintili, "sekme_medyani": _sekme_medyani(k["id"]) if ayrintili else None,
                        "sekme_eksik": _sekme_eksik(k["id"]) if ayrintili else []})
    return {
        "bolge": ad, "tur": tur,
        "kaynak": f"{meta['kaynaklar']['carbon_mapper']['ad']}, kaynak kataloğu", "cekim": meta["cekim"][:10],
        "olcut": f"{OLCUT}: tespit sıklığıyla ağırlıklı ortalama, t CH4/saat; yıllık envanter değildir. "
                 "Ayrıntılı sahanın sekmesindeki değer ise nicel ölçümlerin medyanıdır.",
        "kayitli_saha": len(secilen),
        "tuy_gorulen_saha": sum((k.get("detections") or 0) > 0 for k in secilen),
        "nicel_saha": sum(k["emission_t_h"] is not None for k in secilen),
        "sahalar": sahalar,
    }


# --- cevabın cümleleri --------------------------------------------------------------------------------------------

_BIRLER = {1: "inde", 2: "sinde", 3: "ünde", 4: "ünde", 5: "inde", 6: "sında", 7: "sinde", 8: "inde", 9: "unda"}
_ONLAR = {1: "unda", 2: "sinde", 3: "unda", 4: "ında", 5: "sinde", 6: "ında", 7: "inde", 8: "inde", 9: "ında"}


def _inde(n: int) -> str:
    """8 -> "8'inde", 7 -> "7'sinde", 10 -> "10'unda", 23 -> "23'ünde"."""
    ek = _BIRLER[n % 10] if n % 10 else _ONLAR[n // 10 % 10] if n % 100 else "ünde"
    return f"{n}'{ek}"


def _de(ad: str) -> str:
    """Bulunma eki: "İstanbul'da", "Karabük'te", "Rize'de", "Kahramanmaraş'ta"."""
    unlu = next((h for h in reversed(ad.lower()) if h in "aeıioöuü"), "e")
    son = ad[-1].lower()
    return f"{ad}'{'t' if son in 'fstkçşhp' else 'd'}{'a' if unlu in 'aıou' else 'e'}"


def _sayi(v: float) -> str:
    return tr_sayi(v, 2) if v >= 0.1 else tr_sayi(v, 3).rstrip("0").rstrip(",")


def _tarih(iso: str) -> str:
    y, a, g = iso.split("-")
    return f"{g}.{a}.{y}"


def _ve(adlar: list[str]) -> str:
    return adlar[0] if len(adlar) == 1 else f"{', '.join(adlar[:-1])} ve {adlar[-1]}"


def kapanis() -> str:
    adlar = [_kisa(k) for k in _kayitlar() if k["id"] in evidence.DETAILS]
    return (f"Ayrıntılı saha sayfası yalnızca {_ve(adlar)} için var; iş emri "
            f"{'bu iki saha' if len(adlar) == 2 else 'bu sahalar'} için yazılır.")


def _gorulme(s: dict, i: int, ref: Callable[[str], None]) -> str:
    """'8 gözlem gününün 7'sinde tüy görüldü'; tüy görülmediyse '4 gözlem gününde tüy görülmedi'."""
    gozlem, tespit = s["gozlem_gunu"], s["tespit_gunu"]
    if gozlem:
        ref(f"sahalar[{i}].gozlem_gunu")
    if not tespit:
        return f"{f'{gozlem} gözlem gününde ' if gozlem else ''}tüy görülmedi"
    ref(f"sahalar[{i}].tespit_gunu")
    gorulme = f"{gozlem} gözlem gününün {_inde(tespit)} tüy görüldü" if gozlem else "tüy görüldü"
    return gorulme if s["deger"] else f"{gorulme} ama debisi ölçülemedi"


def _kayit(s: dict, i: int, ref: Callable[[str], None], adli: bool = True) -> str:
    """'Kömürcüoda Atık Bertaraf Tesisi 3,59 t CH₄/saat (8 gözlem gününün 7'sinde tüy görüldü, son 07.10.2026)'"""
    ad = f"{s['ad']} " if adli else ""
    gorulme = _gorulme(s, i, ref)
    if not s["tespit_gunu"]:
        return f"{ad}({gorulme})"
    deger = ""
    if s["deger"]:
        ref(f"sahalar[{i}].deger")
        deger = f"{_sayi(s['deger']['value'])} t CH₄/saat "
    son = f", son {_tarih(s['son_tespit'])}" if s["son_tespit"] else ""
    return f"{ad}{deger}({gorulme}{son})"


def _adi_ili(s: dict) -> str:
    """'Mamak Atık Sahası (Ankara)'; adında parantez varsa 'Onikişubat Atık Sahası (Kürtül), Kahramanmaraş'."""
    return f"{s['ad']}, {s['il']}" if "(" in s["ad"] else f"{s['ad']} ({s['il']})"


def _medyan_notu(s: dict, i: int, ref: Callable[[str], None], secili: bool, burada: str = "listedeki") -> str:
    """Ayrıntılı saha için: sekmesinde hangi veri var, sekmedeki uydu değeri hangi istatistik."""
    if s["sekme_eksik"]:  # Karabük: sekmesinde sayaç ve uydu verisi yok, yalnızca model tahmini
        return f"{s['kisa_ad']} sekmesinde {_ve(s['sekme_eksik'])} verisi yok; doğru ilk adım ölçüm."
    medyan = ""
    if s["sekme_medyani"]:
        ref(f"sahalar[{i}].sekme_medyani")
        medyan = f"{tr_sayi(s['sekme_medyani']['value'], 1)} t/saat ise nicel ölçümlerin medyanıdır, {burada} değer ortalama bazlıdır"
    if secili:
        return f"{s['kisa_ad']} seçili saha: ayrıntılı üç kaynak verisi (sayaç, uydu, model) bu sahada var" + \
            (f"; paneldeki {medyan}." if medyan else ".")
    return f"{s['kisa_ad']} için ayrıntılı üç kaynak verisi var, üstteki sekmeden açabilirsiniz" + \
        (f"; oradaki {medyan}." if medyan else ".")


def ilk_cumle(cikti: dict, ref: Callable[[str], None]) -> str:
    """Bölgenin kayıt cümlesi: liste ya da "metan bulutu yok". İş emri geri çevirmesine de eklenir."""
    tur, ad, sahalar = cikti["tur"], cikti["bolge"], cikti["sahalar"]
    if tur == "turkiye":
        ref("tuy_gorulen_saha")
        ref("nicel_saha")
        return (f"Uydu kayıtlarında Türkiye'de {cikti['tuy_gorulen_saha']} atık kaynağında metan tüyü görüldü, "
                f"{_inde(cikti['nicel_saha'])} debi ölçülebildi ({cikti['kaynak']}, çekim {_tarih(cikti['cekim'])}).")
    if not cikti["tuy_gorulen_saha"]:
        yer = _de(ad) if tur == "il" else f"{ad} için"
        return f"Uydu kayıtlarında {yer} metan bulutu yok; bu, kaçak olmadığı anlamına gelmez, uydu her sahayı her gün görmez."
    if tur == "saha" and len(sahalar) == 1:
        tek = sahalar[0]
        if not tek["deger"]:
            son = f" (son {_tarih(tek['son_tespit'])})" if tek["son_tespit"] else ""
            return f"Uydu kayıtlarında {_adi_ili(tek)}: {_gorulme(tek, 0, ref)}{son}; sayısal değer yok."
        return f"Uydu kayıtlarında {_adi_ili(tek)} için {OLCUT} {_kayit(tek, 0, ref, adli=False)}."
    liste = "; ".join(_kayit(s, i, ref) for i, s in enumerate(sahalar))
    ref("kayitli_saha")
    yer = _de(ad) if tur == "il" else f"{ad} adıyla"
    olcut = f"değerler {OLCUT}dır" if any(s["deger"] for s in sahalar) else "sayısal değer yok"
    return f"Uydu kayıtlarında {yer} {cikti['kayitli_saha']} çöp sahası var; {olcut}: {liste}."


def cumleler(cikti: dict, saha_id: str, ref: Callable[[str], None]) -> list[str]:
    """Bölge cevabı: kayıt cümlesi, gerekirse ayrıntılı saha notu ya da ölçüm notu, sonda dürüst kapanış."""
    tur, sahalar = cikti["tur"], cikti["sahalar"]
    s = [ilk_cumle(cikti, ref)]
    if tur == "turkiye":
        ilk_bes = [(i, x) for i, x in enumerate(sahalar) if x["deger"]][:5]
        for i, _ in ilk_bes:
            ref(f"sahalar[{i}].deger")
        s.append(f"{OLCUT}na göre ilk beş saha (t CH₄/saat, yıllık envanter değil): "
                 + "; ".join(f"{x['kisa_ad']} ({x['il']}) {_sayi(x['deger']['value'])}" for _, x in ilk_bes) + ".")
        if medyanli := next(((i, x) for i, x in ilk_bes if x["sekme_medyani"]), None):
            i, x = medyanli
            ref(f"sahalar[{i}].sekme_medyani")
            s.append(f"{x['kisa_ad']} sekmesindeki {tr_sayi(x['sekme_medyani']['value'], 1)} t/saat ise nicel ölçümlerin medyanıdır; "
                     "listedeki değer ortalama bazlıdır.")
    elif ayrintili := [(i, x) for i, x in enumerate(sahalar) if x["ayrintili"]]:
        burada = "listedeki" if len(sahalar) > 1 else "buradaki"
        s += [_medyan_notu(x, i, ref, x["id"] == saha_id, burada) for i, x in ayrintili]
    elif cikti["tuy_gorulen_saha"] and not any(x["deger"] for x in sahalar):
        s.append("Sayaç verisi de yok; ne kadar kaçtığını bilmek için önce ölçüm gerekir.")
    elif cikti["tuy_gorulen_saha"]:
        s.append("Bu değerler anlık uydu ölçümlerinden türetilir, yıllık envanter değildir; bu sahalarda sayaç verisi yok, "
                 "ne kadar kaçtığını kesinleştirmek için önce ölçüm gerekir." if len(sahalar) > 1 else
                 "Bu değer anlık uydu ölçümlerinden türetilir, yıllık envanter değildir; sayaç verisi yok, ne kadar kaçtığını "
                 "kesinleştirmek için önce ölçüm gerekir.")
    s.append(kapanis())
    return s


def dogrulanamadi(ad: str) -> list[str]:
    """Rakamlar denetimden geçmezse rakamsız cevap."""
    return [f"{ad} için kayıtlı uydu verisini şu an doğrulayamadım; uydurmamak için rakam vermiyorum.", kapanis()]


def ozet_cumlesi(ad: str) -> str | None:
    """İş emri geri çevirmesine eklenen kayıt cümlesi. Rakamlar veri dosyasındaki değerlerle denetlenir; geçmezse None."""
    from .verifier import _metin_denetle, _ref_kaynaklari
    try:
        cikti = kayitlar(*tur_bul(ad))
        yollar: list[str] = []
        metin = ilk_cumle(cikti, yollar.append)
        if medyanli := next(((i, x) for i, x in enumerate(cikti["sahalar"]) if x["sekme_medyani"]), None):
            i, x = medyanli
            yollar.append(f"sahalar[{i}].sekme_medyani")
            metin += (f" {x['kisa_ad']} sekmesindeki {tr_sayi(x['sekme_medyani']['value'], 1)} t/saat ise nicel ölçümlerin "
                      f"medyanıdır; {'listedeki' if len(cikti['sahalar']) > 1 else 'buradaki'} değer ortalama bazlıdır.")
        kaynaklar = []
        for yol in yollar:
            sonuc = _ref_kaynaklari(SimpleNamespace(tool_call_id="kayit", json_path=yol), {"kayit": cikti})
            if isinstance(sonuc, str):
                return None
            kaynaklar += sonuc
        gecmis = json.dumps(cikti, ensure_ascii=False)
        _, sorunlar = _metin_denetle("ozet", metin, kaynaklar, "Kaynaksız rakam.", gecmis, gecmis)
    except Exception:  # geri çevirme her durumda gösterilir; özet yalnızca eklentidir
        return None
    return None if sorunlar else metin
