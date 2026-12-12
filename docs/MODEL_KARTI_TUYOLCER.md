# Model kartı: TüyÖlçer

Uydunun metan konsantrasyon rasterinden (ppm·m) tüyü ayıran ve emisyon hızını belirsizlik bandıyla hesaplayan görüntü işleme + regresyon hattı. Sürüm 12.12.2026.

## Önce sınırlar

1. **Bağımsız ölçüm değildir.** Sağlayıcıyla (Carbon Mapper) aynı rasteri ve aynı rüzgârı kullanır. Yaptığı iş, yayımlanmış yöntemi açık kodla yeniden hesaplamaktır.
2. **Hata oranları sağlayıcının değerine göredir, gerçek salıma göre değildir.** Kontrollü salım deneylerinde amaca özel uyduların ortalama mutlak yüzde hatası %44'tür ([Nature, 14.10.2026](https://www.nature.com/articles/s41586-026-11115-0)). Aşağıdaki %7'lik hata bunun yerine geçmez.
3. **Anlık debidir, yıllık envanter değildir.**
4. **Değeri gizli tüylere sayı verilmez.** Türkiye'de sağlayıcının değerini yayımlamadığı 37 metan tüyü var; hiçbiri için tahmin üretilmez.
5. **Ham rasterler de sağlayıcının kestiği bir dairedir.** Dairenin çapı tüyün boyu hakkında ipucu taşır; tüm sahneden tüy *bulma* sınanmadı.
6. Rüzgâr tek kaynaklıdır (katalogdaki 10 m rüzgârı). Bant bu yüzden geniştir.

Kullanım amacı tarama ve tutarlılık kontrolüdür. Uygunluk denetimi ya da bir kurum hakkında hüküm için kullanılmaz.

## Veri

| | |
|---|---|
| Kaynak | Carbon Mapper kataloğu, `plumes/annotated`; yalnızca `mission_phase = production`, değeri yayımlanmış CH₄ tüyleri |
| Çekim | 12.12.2026 |
| Türkiye | **113 tüy, 23 saha** (93 Tanager, 20 EMIT; 110'u atık sektörü); 27.08.2022 – 09.11.2026 |
| Dış sınama | 43 tüy, 9 saha: arama kutusuna giren Suriye ve Irak tüyleri. Eğitime girmez. |
| Saha | Kökenleri 2 km'den yakın tüyler aynı sahadır |

Raster iki ayrı biçimde geliyor ve bu fark sonuçları okumak için belirleyicidir:

- **Maskesi hazır** (v3, v3a; Türkiye'de 54 tüy): yalnızca tüy pikselleri dolu. Burada sınanan şey aritmetiktir.
- **Ham daire** (v3b ve sonrası; Türkiye'de 59 tüy): arka plan ve gürültü içinde. Maskeyi TüyÖlçer çıkarır. **Asıl sınama budur**; 16.12.2025'ten sonraki tüylerin hepsi bu biçimde.

## Yöntem

**Bölütleme.** Medyan + k·σ eşiği (σ, medyan mutlak sapmadan), 8 komşulu bağlı bileşen, kökene en fazla 8 piksel uzaktaki en büyük küme, kökenden 2.500 m kırpma.

**Üç model.** IME = α · ΣΩ · A ve Q = IME · U10 / L; α = 6,785×10⁻⁷ kg/m² (ppm·m başına), L = maskenin azami Feret çapı.

| Model | Ne yapar |
|---|---|
| Model 0 | Yayımlanmış fizik ([ATBD v3.0.1](https://assets.carbonmapper.org/documents/L3_L4%20Algorithm%20Theoretical%20Basis%20Document_021726.pdf)), katsayı yok |
| Model A | Aynı fizik × veriden öğrenilen tek katsayı (0,972) |
| Model B | Ridge regresyonu: log IME, log L, log U10, cihaz |

**Doğrulama.** Saha-gruplu 5 katlı çapraz doğrulama: hiçbir tüy, kendi sahasını görmüş bir modelle tahmin edilmez. Eşik çarpanı k de yalnızca eğitim katlarında seçilir (dört katta 1,0, birinde 0,75). Maske çıkarılamayan 2 tüy elenmez, hatası %100 sayılır.

## Sonuçlar

MdAPE = medyan mutlak yüzde hata; köşeli ayraç, sahalar yeniden örneklenerek bulunan %95 aralığı.

**Kendi bölütlediğimiz 59 tüy (asıl sonuç)**

| Model | MdAPE | ±%30 içinde | Spearman |
|---|---|---|---|
| Model 0 | %8,7 [6,7–11,9] | %81,4 | 0,961 |
| **Model A** | **%7,3** [5,5–9,6] | %86,4 | 0,960 |
| Model B | %8,6 [6,2–13,4] | %88,1 | 0,964 |

**Diğer kümeler (MdAPE)**

| Küme | n | Model 0 | Model A | Model B |
|---|---|---|---|---|
| Türkiye, hepsi | 113 | %5,9 | %5,7 | %7,4 |
| Maskesi hazır | 54 | %2,5 | %3,5 | %6,7 |
| Dış sınama (Suriye, Irak) | 43 | %2,9 | %3,0 | %2,8 |

Nasıl okunmalı:

- Aralıklar örtüşüyor; üç model arasında kesin bir sıralama yok. Öğrenme, fiziğin üzerine az şey ekliyor. Katsayının 1'e yakın çıkması, formülün doğru uygulandığını gösteriyor.
- Ridge'e fizik formülü verilmedi; öğrendiği üsler IME^0,97 · L^−0,98 · U^1,05. Formül 1, −1, 1 der. Hedef değerler zaten bu formülle üretildiği için bu bir keşif değil, hattın sağlamasıdır.
- Dış sınamadaki 43 tüyün 36'sının maskesi hazır; o satır bölütlemeyi neredeyse hiç sınamaz.
- Yayımlanan tahmin Model A'dır: ham rasterlerde en düşük MdAPE, tek ve açıklanabilir bir katsayı.

### Bölütleme sağlayıcının maskesiyle ne kadar örtüşüyor?

Doğrudan ölçülemiyor: maskesi hazır rasterde arka plan silinmiş, ham rasterde ise maske yayımlanmamış. Bu yüzden **yarı sentetik** bir sınama kurduk: maskesi bilinen 49 gerçek Tanager tüyü, başka sahnelerin 42 gerçek arka planına yerleştirildi (1.114 deneme).

| Örtüşme (IoU), medyan | Çeyrekler arası | Kesinlik | Duyarlılık |
|---|---|---|---|
| **0,86** | 0,57 – 0,92 | 0,90 | 1,00 |

Alt çeyreğin 0,57 olması, zayıf tüylerin gürültülü zeminde kaybolduğunu ya da arka planla birleştiğini gösterir (örtüşme, tüyün ortalama derişimiyle artıyor). k bu sınamaya göre ayarlanmadı.

### Seymen

Her tahmin, Seymen'i hiç görmemiş kattan gelir. Bant, 4.000 çekimlik Monte Carlo'nun %5–95 aralığıdır: rüzgâr ±1 m/s, α ±%5 (varsayım), boy ±1 piksel, eşik komşuluğu ve katlar arası katsayı.

| Tüy | Maske | Carbon Mapper (kg/saat) | TüyÖlçer (kg/saat) | Bant |
|---|---|---|---|---|
| EMIT 11.06.2024 | sağlayıcı | 5.299 | 5.037 | 2.149 – 7.877 |
| EMIT 16.08.2024 | sağlayıcı | 4.024 | 3.936 | 2.826 – 5.084 |
| Tanager 25.11.2025 | sağlayıcı | 11.969 | 11.935 | 6.595 – 17.129 |
| Tanager 15.02.2026 | TüyÖlçer | 4.919 | 6.412 | 4.260 – 8.254 |
| Tanager 26.04.2026 | TüyÖlçer | 5.451 | 5.179 | 1.763 – 8.310 |
| Tanager 08.11.2026 | TüyÖlçer | 4.802 | 5.107 | 2.296 – 7.629 |

![Seymen'in ham rasterleri (üst) ve TüyÖlçer'in çıkardığı maske (alt)](tuyolcer_bolutleme.png)

Üstte ham raster, altta çıkarılan maske; soldan sağa 15.02.2026, 26.04.2026, 08.11.2026.

## İkinci görüş: ince ayarlı derin ağ

ImageNet ön eğitimli ResNet-18 kodlayıcılı bir U-Net'i, tüy sınırını eşik kuralı olmadan bulması için ince ayarladık. Türkiye kutusundaki hiçbir görüntü eğitime ya da model seçimine girmedi.

| Deneme | Eğitim verisi | Türkiye'de ortanca sapma | Tüyü bulamadığı |
|---|---|---|---|
| Eşik yöntemi (üründeki) | — | %6,2 (4,3–9,6) | 2 / 59 |
| Ağ, 1. deneme | gerçek tüy + başka sahanın gerçek arka planı, birleştirilmiş | %12,3 (6,6–18,7) | 11 / 59 |
| Ağ, 2. deneme | + 854 gerçek ham görüntü, zayıf etiketli | %8,4 (5,1–12,6) | **0 / 59** |

- **Zayıf etiket:** ham görüntülerin maskesi yayımlanmıyor, debisi yayımlanıyor. Etiket, eşiği sahne sahne değiştirip debiyi yayımlanan değere %5 içinde getiren maskedir.
- **Karar:** Kabul kuralı sonuçtan önce yazıldı (`egitim/goruntu/degerlendir.py`) ve ağ kuralı geçmedi. Ana ölçüm eşik yöntemidir. Ağ, iki yöntemin ayrıştığı görüntüleri yakalayan ikinci görüştür.
- **Ağın daha iyi olduğu yer:** kenarı yumuşak tüylerde örtüşme 0,77'ye karşı 0,69 (farkın %95 aralığı 0,03–0,11). 15.02.2026 Seymen görüntüsünde eşik yöntemi yan yana iki tüyü birleştirip 6.412 kg/saat buldu; ağ 5.447, Carbon Mapper 4.919. Tek örnek, kanıt değildir.
- **Daha kötü olduğu yer:** keskin kenarlı yarı sentetik sınamada örtüşme 0,82'ye karşı 0,88.
- Türkiye sınamasına iki kez bakıldı; bu yüzden üçüncü bir deneme yapılmadı. Bu tabloda iki yöntem de sabit eşikle yarıştı, o nedenle eşik yönteminin değeri yukarıdaki sonuçtan biraz farklıdır.
- Veri: Data by Carbon Mapper®, ticari olmayan kullanım. Ağırlıklar için de aynı sınır geçerlidir.

## Bilinen hatalar

- **Komşu tüyler birleşebiliyor.** 15.02.2026'da yan yana iki tüy tek küme sayıldı; değerin sağlayıcıdan yüksek çıkmasının olası nedeni bu.
- **Çok küçük rasterlerde maske çıkmıyor** (2 tüy, 6×6 piksel): arka planı kestirecek piksel kalmıyor.
- **En büyük sapma %136** (25.01.2026, 345 kg/saat): zayıf tüy gürültüyle birleşti.
- Bant, sağlayıcı değerini 113 tüyün tamamında içeriyor. Bu başarı değil, bandın genişliğidir: rüzgâr ikimizde de aynı olduğu için aramızdaki fark rüzgâr belirsizliğinden çok daha küçük.

## Yeniden üretim

```
cd api
python -m tuyolcer.indir     # katalog + con_tif → data/raw/tuyolcer (repoya girmez)
python -m tuyolcer.egit      # data/tuyolcer.json ve yukarıdaki şekil; CPU'da birkaç saniye
pytest tests/test_tuyolcer.py
```

Katalog büyüdükçe sayılar değişir; buradakiler 12.12.2026 çekimine aittir. numpy 2.5.5, scikit-learn 1.10.0, scipy 1.18.1.

Veri: Data by Carbon Mapper®, ticari olmayan kullanım, atıfla.
