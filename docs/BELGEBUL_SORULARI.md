# BelgeBul bağımsız soru seti

Hazırlayan: Enes (soruları bir yapay zekâ asistanı yazdı, sayfalar ve cevaplar PDF metninden denetlendi) · 12.12.2026 · Test: [`test_belgebul_bagimsiz.py`](../api/tests/test_belgebul_bagimsiz.py)

İki resmî PDF'ten 20 soru: Karabük Çevre Durum Raporu 2023 (10 soru) ve Karabük İl Sıfır Atık Yönetim Sistemi Planı, Ocak 2025 (10 soru). Sayfa numarası PDF görüntüleyicinin gösterdiği sayfadır. Her sorunun cevabının o sayfada geçtiğini test denetler. Sorular aramayı geçirmek için değiştirilmedi; mevcut `test_belgebul.py` sorularıyla örtüşmez.

**Sonuç:** doğru sayfa ilk sırada 15/20, ilk 3 içinde 19/20.

| No | Soru | Belge | Sayfa | Doğru cevap | BelgeBul |
|---|---|---|---|---|---|
| Y01 | Karabük ne zaman ve kaçıncı il olarak kuruldu? | Çevre Durum Raporu 2023 | 10 | 1995'te, Türkiye'nin 78. ili | ilk 3'te yok |
| Y02 | İlde kaç tesiste sürekli emisyon ölçüm sistemi bulunuyor? | Çevre Durum Raporu 2023 | 17 | 2 tesis (atık yakma ve metalurji), toplam 14 baca | 1. sırada |
| Y03 | Yeraltı suyu kaç metre derinlikte bulunuyor? | Çevre Durum Raporu 2023 | 37 | 1 ile 130 metre arasında | 1. sırada |
| Y04 | Karabük içme suyu arıtma tesisi 2023'te ne kadar su üretti? | Çevre Durum Raporu 2023 | 40 | 19.246.180 m³/yıl | 1. sırada |
| Y05 | 2023'te sulamaya açılan alanın ne kadarı gerçekten sulandı? | Çevre Durum Raporu 2023 | 41 | 1.126 ha'nın 148,4 ha'ı | 1. sırada |
| Y06 | 2020 yılında ilde ne kadar tıbbi atık oluştu? | Çevre Durum Raporu 2023 | 63 | 555,408 ton | 2. sırada |
| Y07 | Karabük'te toplam orman alanı ne kadar? | Çevre Durum Raporu 2023 | 71 | 287.761 ha | 1. sırada |
| Y08 | İlde özel çevre koruma bölgesi var mı? | Çevre Durum Raporu 2023 | 76 | Yok | 1. sırada |
| Y21 | Safranbolu'nun atıksuları nerede arıtılıyor? | Çevre Durum Raporu 2023 | 43 | 2003'ten beri Karabük Belediyesi atıksu arıtma tesisinde; hat götürülemeyen yerlerde paket arıtma tesislerinde | 1. sırada |
| Y22 | Atık getirme merkezinin alanı kaç metrekare? | Çevre Durum Raporu 2023 | 54 | 1.000 m² (Karabük Belediyesi) | 1. sırada |
| S01 | İlde kaç bina ve yerleşkenin sıfır atık temel belgesi onaylandı? | Sıfır Atık Planı 2025 | 16 | 683 bina/yerleşke | 1. sırada |
| S02 | Kaç konaklama işletmesi sıfır atık temel belgesi aldı? | Sıfır Atık Planı 2025 | 17 | 97 işletme | 2. sırada |
| S03 | Bayır Mahallesinde atıklar günde kaç kez toplanıyor? | Sıfır Atık Planı 2025 | 8 | Günde 2 sefer | 1. sırada |
| S04 | Sıfır Atık Yönetmeliği hangi Resmî Gazete'de yayımlandı? | Sıfır Atık Planı 2025 | 5 | 12.07.2019 tarihli, 30829 sayılı Resmî Gazete | 1. sırada |
| S05 | İl sıfır atık planı en son hangi mahalli çevre kurulu kararıyla revize edildi? | Sıfır Atık Planı 2025 | 5 | 30.01.2025 tarihli, 64 nolu Mahalli Çevre Kurulu | 1. sırada |
| S06 | Sıfır atık projesi kapsamında ilde toplam kaç kişiye eğitim verildi? | Sıfır Atık Planı 2025 | 29 | 42.275 kişi | 2. sırada |
| S07 | Sıfır atık izleme raporları Bakanlığa hangi sıklıkla gönderiliyor? | Sıfır Atık Planı 2025 | 30 | 3 ayda bir | 1. sırada |
| S08 | İl merkezi dışındaki belediyelerde sıfır atık sistemine geçiş oranı nedir? | Sıfır Atık Planı 2025 | 16 | 6 belediyenin 4'ü (yaklaşık %67; belge %75 yazıyor) | 1. sırada |
| S09 | İlde kaç tehlikesiz atık geri kazanım tesisi faaliyette? | Sıfır Atık Planı 2025 | 20 | 11 tesis | 2. sırada |
| S10 | Valilik ve belediye binalarında sıfır atık sistemi ne zaman başladı? | Sıfır Atık Planı 2025 | 27 | 2019 yılı sonunda | 1. sırada |

## Iska

- **Y01:** Arama ilgisiz sayfalar getiriyor; sıra sorusu ("kaçıncı il") kelime eşleşmesiyle zor bulunuyor.

## Belgelerin kendi tutarsızlıkları

Cevaplar ikinci kez PDF'ten denetlendi; aşağıdaki farklar belgelerin kendisindedir, cevap belgede yazdığı gibi verildi.

- **S08:** Plan s.16 "6 belediyenin 4'ü" için %75 yazıyor; hesap yaklaşık %67 eder.
- **S06:** Plan s.29 toplam 42.275 kişi diyor; s.20–27'deki eğitim satırlarının toplamı yaklaşık 14.600.
- **S02:** Plan s.17 metninde 97, aynı bölümün tablosunda 92 konaklama işletmesi var.
- Karabük Belediyesinin atık getirme merkezi sayısı iki belgede farklı: Sıfır Atık Planı s.7 ve s.17 "5 mobil atık getirme merkezi", Çevre Durum Raporu s.54 "1 sabit + 4 mobil". Bu yüzden bu konuda soru sorulmadı.
