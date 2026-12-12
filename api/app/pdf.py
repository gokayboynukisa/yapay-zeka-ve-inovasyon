"""İş emri taslağının A4 PDF çıktısı. Gömülü Noto Sans, Türkçe karakterler için zorunludur."""
from __future__ import annotations

from pathlib import Path

from fpdf import FPDF
from fpdf.enums import TableBordersLayout, XPos, YPos
from fpdf.fonts import FontFace

from .card import tr
from .contracts import Claim, Num, WorkOrder

FONTS = Path(__file__).parent / "fonts"
MUREKKEP, GRI, CIZGI, ZEMIN, VURGU = (28, 36, 33), (104, 114, 110), (205, 212, 208), (240, 244, 242), (15, 98, 84)

TIP = {"yakalama": "Yakalama iş emri", "olcum": "Ölçüm iş emri"}
GUVEN = {"yuksek": "Yüksek", "orta": "Orta", "dusuk": "Düşük"}
ETIKET = {
    "budget_tl": "Bütçe", "cost_tl": "Plan maliyeti", "cheapest_tl": "En ucuz iş paketi",
    "captured_t_h": "Ek yakalanan metan", "ch4_t_h": "Metan",
    "energy_gross_mwh": "Brüt elektrik", "energy_net_mwh": "Net elektrik",
    "gross_tl": "Brüt gelir", "net_tl": "Motor işletme gideri sonrası gelir",
    "collection_opex_tl": "Toplama işletme gideri",
    "cash_ptf_tl": "Yıllık nakit (PTF)", "cash_yekdem_tl": "Yıllık nakit (YEKDEM)",
    "payback_ptf_years": "Geri ödeme (PTF)", "payback_yekdem_years": "Geri ödeme (YEKDEM)",
    "co2e_t": "Önlenebilecek salım (varsayım)", "households": "Mesken karşılığı",
    "used_mw": "Planın doldurduğu güç", "idle_mw": "Boş motor kapasitesi",
}
VERI_KAYNAKLARI = {
    "seymen": ["Sayaç: İBB Açık Veri ve İSTAÇ raporu", "Uydu: Carbon Mapper tüy kataloğu", "Model: Climate TRACE v6 (CC BY 4.0)"],
    "karabuk": ["Uydu: Carbon Mapper tüy kataloğu", "Model: Climate TRACE v6 (CC BY 4.0)", "Atık miktarı: Karabük İl Sıfır Atık Yönetim Sistemi Planı"],
}
IMZALAR = ("Hazırlayan", "Kontrol eden", "Onaylayan yetkili")


def _deger(value: float) -> str:
    return tr(value, 0 if abs(value) >= 100 else 2)


def _num_text(num: Num) -> str:
    milyon = num.unit.startswith("TL") and "/MWh" not in num.unit and abs(num.value) >= 1e6
    bin_ton = num.unit.startswith("t CO2e") and abs(num.value) >= 1e4  # varsayımlı rakama sahte kesinlik verilmez

    def yaz(value: float) -> str:
        return tr(value / 1e6, 1) if milyon else tr(value / 1e3, 0) if bin_ton else _deger(value)

    text = f"{yaz(num.value)} {'milyon ' if milyon else 'bin ' if bin_ton else ''}{num.unit}"
    if num.low is not None and num.high is not None and num.low != num.high:
        text += f" ({yaz(num.low)} – {yaz(num.high)})"
    return text


class _Belge(FPDF):
    def __init__(self, durum: str) -> None:
        super().__init__(format="A4")
        self.durum = durum
        self.add_font("Noto", "", FONTS / "NotoSans-Regular.ttf")
        self.add_font("Noto", "B", FONTS / "NotoSans-Bold.ttf")
        self.set_lang("tr-TR")
        self.set_margins(18, 16)
        self.set_auto_page_break(True, margin=20)

    def temiz(self, text: str) -> str:
        """Yazı tipinde olmayan karakter (ör. emoji) boş kutu basmasın."""
        glifler = self.fonts["noto"].cmap
        return "".join(c for c in text.replace("→", "–") if c == "\n" or ord(c) in glifler)

    def header(self) -> None:
        with self.local_context(fill_opacity=0.08), self.rotation(50, self.w / 2, self.h / 2):
            self.set_font("Noto", "B", 96)
            self.set_text_color(*VURGU)
            self.text(self.w / 2 - self.get_string_width("TASLAK") / 2, self.h / 2 + 12, "TASLAK")
        self.set_y(14)
        self.set_font("Noto", "B", 9)
        self.set_text_color(*VURGU)
        self.cell(60, 5, "SIFIR KAÇAK")
        self.set_font("Noto", "", 9)
        self.set_text_color(*GRI)
        self.cell(0, 5, self.temiz(self.durum), align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(*CIZGI)
        self.line(self.l_margin, self.get_y() + 1, self.w - self.r_margin, self.get_y() + 1)
        self.ln(5)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("Noto", "", 7.5)
        self.set_text_color(*GRI)
        self.cell(140, 5, "Bu belge taslaktır; yetkili imzası olmadan uygulanmaz.")
        self.cell(0, 5, f"Sayfa {self.page_no()}/{{nb}}", align="R")

    def baslik(self, text: str) -> None:
        if self.will_page_break(32):  # başlık, tablosunun ilk satırlarından ayrı düşmesin
            self.add_page()
        self.ln(3)
        self.set_font("Noto", "B", 11)
        self.set_text_color(*VURGU)
        self.cell(0, 7, text, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def paragraf(self, text: str, size: float = 9.5, color: tuple = MUREKKEP, indent: float = 0, isaret: str = "") -> None:
        self.set_font("Noto", "", size)
        self.set_text_color(*color)
        height = size * 0.53
        if isaret:
            self.cell(indent, height, isaret)
        else:
            self.set_x(self.l_margin + indent)
        self.multi_cell(0, height, self.temiz(text), align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(1)

    def iddia(self, claim: Claim, isaret: str = "") -> None:
        indent = 6 if isaret else 0
        self.paragraf(claim.text, indent=indent, isaret=isaret)
        izler = ", ".join(dict.fromkeys(ref.json_path for ref in claim.refs))
        if izler:
            self.paragraf(f"Rakam izi: {izler}", size=7, color=GRI, indent=indent)

    def tablo(self, rows: list[tuple[str, ...]], widths: tuple[int, ...], head: bool, aligns: tuple[str, ...]) -> None:
        self.set_font("Noto", "", 8.5)
        self.set_text_color(*MUREKKEP)
        self.set_draw_color(*CIZGI)
        with self.table(
            col_widths=widths, text_align=aligns, first_row_as_headings=head, line_height=4.8, padding=1.1,
            borders_layout=TableBordersLayout.HORIZONTAL_LINES,
            headings_style=FontFace(emphasis="BOLD", color=VURGU, fill_color=ZEMIN),
        ) as table:
            for row in rows:
                table.row([self.temiz(c) for c in row])
        self.ln(1)

    def imza_bloklari(self) -> None:
        yukseklik, bosluk = 34, 4
        if self.will_page_break(yukseklik + 12):
            self.add_page()
        self.baslik("İmza")
        genislik = (self.epw - bosluk * (len(IMZALAR) - 1)) / len(IMZALAR)
        ust = self.get_y()
        for i, ad in enumerate(IMZALAR):
            sol = self.l_margin + i * (genislik + bosluk)
            self.set_draw_color(*CIZGI)
            self.rect(sol, ust, genislik, yukseklik)
            self.set_xy(sol + 2, ust + 2)
            self.set_font("Noto", "B", 8.5)
            self.set_text_color(*MUREKKEP)
            self.cell(genislik - 4, 5, ad)
            self.set_font("Noto", "", 8)
            self.set_text_color(*GRI)
            for j, alan in enumerate(("Adı soyadı:", "Unvanı:", "Tarih ve imza:")):
                self.set_xy(sol + 2, ust + 9 + j * 6)
                self.cell(genislik - 4, 5, alan)
        self.set_xy(self.l_margin, ust + yukseklik + 2)


def work_order_pdf(wo: WorkOrder) -> bytes:
    pdf = _Belge(wo.durum if "TASLAK" in wo.durum else f"TASLAK – {wo.durum}")
    pdf.set_title(pdf.temiz(wo.baslik))
    pdf.add_page()

    pdf.set_font("Noto", "B", 16)
    pdf.set_text_color(*MUREKKEP)
    pdf.multi_cell(0, 8, pdf.temiz(wo.baslik), align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)
    pdf.tablo(
        [("Saha", wo.saha, "Tür", TIP[wo.tip]), ("Tarih", wo.tarih or "–", "Güven", GUVEN[wo.guven])],
        widths=(14, 46, 14, 26), head=False, aligns=("LEFT",) * 4,
    )

    pdf.baslik("Özet")
    pdf.iddia(wo.ozet)
    if wo.gerekce:
        pdf.baslik("Gerekçe")
        for i, claim in enumerate(wo.gerekce, 1):
            pdf.iddia(claim, isaret=f"{i}.")

    if wo.kalemler:
        pdf.baslik("Müdahaleler")
        rows = [("Kod", "Müdahale", "Miktar", "Maliyet (milyon TL)", "Ek metan (t/saat)")]
        for k in wo.kalemler:
            rows.append((k.code, k.name + (" (varsayım)" if k.assumption else ""), k.quantity, tr(k.cost_tl / 1e6, 1), tr(k.captured_t_h, 2)))
        pdf.tablo(rows, widths=(8, 38, 20, 21, 19), head=True, aligns=("LEFT", "LEFT", "LEFT", "RIGHT", "RIGHT"))
    if wo.olcum_adimlari:
        pdf.baslik("Ölçüm adımları")
        for i, adim in enumerate(wo.olcum_adimlari, 1):
            pdf.paragraf(adim, indent=6, isaret=f"{i}.")
    if wo.toplamlar:
        pdf.baslik("Toplamlar")
        rows = [("Kalem", "Değer (bant)", "Güven")]
        rows += [(ETIKET.get(key, key), _num_text(num), GUVEN[num.confidence]) for key, num in wo.toplamlar.items()]
        pdf.tablo(rows, widths=(38, 50, 12), head=True, aligns=("LEFT", "LEFT", "LEFT"))
    if wo.uyarilar:
        pdf.baslik("Uyarılar")
        for uyari in wo.uyarilar:
            pdf.paragraf(uyari, indent=6, isaret="•")

    pdf.imza_bloklari()

    kaynaklar = VERI_KAYNAKLARI.get(wo.saha_id, []) + [f"{ETIKET.get(key, key)}: {num.source}" for key, num in wo.toplamlar.items() if num.source]
    if kaynaklar:
        pdf.baslik("Kaynaklar")
        for kaynak in kaynaklar:
            pdf.paragraf(kaynak, size=7.5, color=GRI, indent=4, isaret="•")
    return bytes(pdf.output())
