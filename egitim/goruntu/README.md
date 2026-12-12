# Tüy bölütleme ağı

Uydunun metan rasterinde tüyün piksellerini bulan U-Net. Kodlayıcısı ImageNet ile ön eğitilmiş ResNet-18'dir; gerçek uydu rasterleriyle ince ayar yapılır. Bugünkü yöntemin (medyan + k·σ eşiği, `api/tuyolcer/bolutle.py`) yerine geçebilir, ama **yalnızca onu geçerse**. Kararı `degerlendir.py` verir.

## Çalıştırma

Depo kökünden, ayrı bir sanal ortamda (API'nin ortamına torch kurulmaz):

```
python3 -m venv egitim/.venv && . egitim/.venv/bin/activate
pip install torch segmentation-models-pytorch onnx onnxscript onnxruntime tifffile scipy scikit-learn httpx pillow pytest

python egitim/goruntu/indir.py             # en çok 3.000 raster, anahtar istemez
python egitim/goruntu/indir.py --agirlik   # ImageNet ResNet-18 ağırlığı, 45 MB
python egitim/goruntu/egit.py              # en çok 40 dakika (Apple M4) → cikti/tuy_unet.onnx
python egitim/goruntu/degerlendir.py       # → cikti/degerlendirme.json
python -m pytest egitim/goruntu/test_goruntu.py -q
```

`egit.py --duman` hattı eldeki küçük veriyle 1 dakikada dener. `egit.py --rastgele` aynı eğitimi ImageNet ağırlığı olmadan yapar; ön eğitimin katkısı bu iki koşunun farkıdır.

## Etiket nedir, ne değildir

Carbon Mapper rasterleri iki biçimde geliyor:

- **Maskeli** (v3, v3a): yalnızca tüy pikselleri dolu. Maske var, arka plan yok.
- **Ham daire** (v3b ve sonrası): arka plan ve gürültü içinde. Maske yayımlanmamış.

İkisini birden içeren bir kayıt bulamadık. `plume_tif` dosyasının saydamlık katmanı maske gibi görünüyor ama değil: maskesi hazır 5 Seymen kaydında, debi hesabındaki maskenin 2–6 katı büyüklüğünde bir görsel siluet.

Bu yüzden eğitim çifti kurulur: **maskesi bilinen gerçek bir tüy, en az 5 km uzaktaki başka bir sahanın gerçek arka planına yerleştirilir.** Yani:

- Etiket sağlayıcının algoritmasının çıktısıdır, yer gerçeği değildir. Ağ en iyi ihtimalle onu taklit eder.
- Girdi yarı sentetiktir. Örneklerin en az beşte birinde arka plan, ölçülen istatistiklerle üretilmiş ilişkili gürültüdür.
- Arka plandaki eski tüy, eşik yöntemiyle silinir. Bu, karşılaştırmada eşik yöntemine küçük bir avantaj verir.

Eğitimde tüy zayıflatılır, gürültü ölçeklenir, şerit ve kenar halesi eklenir, daire bazen büyütülür. Gürültü istatistikleri eldeki 46 arka plandan ölçüldü: σ medyanı 340 ppm·m, komşu piksel ilişkisi Tanager'de 0,34–0,74. Belirgin şerit ölçülmedi; şeritler yalnızca dayanıklılık içindir.

## Ayırma

| Küme | Ne içerir |
|---|---|
| Sınama | **Türkiye'deki bütün tüyler.** Eğitime ve doğrulamaya hiç girmez. |
| Dışarıda bırakılan | Türkiye'yi saran kutudaki Suriye, Irak ve diğer komşu tüyleri. Yalnızca `--duman` kullanır. |
| Doğrulama | Dünyanın kalanından 5°×5° hücreler, yaklaşık %15. Karar eşiği ve en iyi adım burada seçilir. |
| Eğitim | Geri kalan; doğrulama tüylerine 5 km'den yakın olanlar atılır. |

Katalogda ülke alanı yok. Türkiye dışındaki ayırma ülkeye göre değil, coğrafi hücreye göredir.

## Kabul kuralı

Sonuçlar görülmeden yazıldı. Üçü birden sağlanmazsa eşik yöntemi kalır:

1. Zayıf uçta kazanç: örtüşmenin (IoU) alt çeyreğindeki farkın %95 alt sınırı sıfırın üstünde.
2. Medyan örtüşme gerilemiyor (en çok 0,01).
3. Gerçek ham dairelerde debi hatası kötüleşmiyor (en çok 1 puan).

İlk ikisi hem keskin hem haleli kurulumda aranır. Keskin kurulum model kartındaki 0,86'lık sınamayla aynıdır; tek fark, yalnızca Türkiye tüyleri ve başka sahanın arka planı kullanılır. Haleli kurulum, ağın yapıştırma kenarını ezberleyip ezberlemediğini gösterir.

## Sonuçlar

**Güncel sonuç:** yayımlanan, ImageNet ön eğitimli ağ 59 Türk tüyünde ortanca %8,4 sapıyor; eşik yöntemi %6,2. Ayrıntı: [`docs/MODEL_KARTI_TUYOLCER.md`](../../docs/MODEL_KARTI_TUYOLCER.md). Aşağısı ilk denemeye aittir.

**Ağ henüz eşik yöntemini geçmedi; varsayılan eşik yöntemidir.**

Aşağıdaki ağ, ImageNet ağırlığı **olmadan**, 9 dakikada (yaklaşık 950 adım, GPU başka bir eğitimle paylaşılırken) eğitildi. Yayımlanacak model değildir; hattın çalıştığını ve tarifin yönünü gösterir. ImageNet'li 40 dakikalık koşunun sayıları `cikti/degerlendirme.json` dosyasından alınıp buraya yazılmalıdır.

| Türkiye sınaması | Eşik | Ağ (rastgele başlangıç, 9 dk) |
|---|---|---|
| Keskin kurulum, IoU medyan [çeyrekler] | **0,88** [0,71–0,92] | 0,79 [0,69–0,88] |
| · kesinlik / duyarlılık | 0,92 / 1,00 | 0,96 / 0,85 |
| · debi MdAPE (bilinen maskeye göre) | %4,0 | %4,1 |
| Haleli kurulum, IoU medyan [çeyrekler] | 0,69 [0,58–0,77] | **0,75** [0,67–0,82] |
| · kesinlik / duyarlılık | 0,78 / 1,00 | 0,85 / 0,91 |
| · debi MdAPE (bilinen maskeye göre) | %8,5 | %8,4 |
| 59 gerçek ham daire, debi MdAPE (Model A) | **%6,2** [4,3–9,6] | %9,2 [5,4–11,9] |
| · maske çıkmayan tüy | 2 | 1 |

Yarı sentetik sınama: 41 tüy, 35 arka plan, 785 deneme. Haleli kurulumda medyan farkının %95 aralığı 0,009–0,081; alt çeyrekteki kazanç kesin değil (−0,041–0,176).

Okurken:

- Keskin kurulum eşik yöntemine yakındır: etiketin kendisi eşik benzeri bir algoritmadan gelir ve dışarıda yarım dolu piksel yoktur. Haleli kurulum bizim varsayımımızdır. Gerçek hangisine yakın, bilmiyoruz; bu yüzden ikisi de raporlanır.
- Gerçek ham dairelerdeki %6,2, model kartındaki %7,3'ten farklıdır: burada k sabittir (1,0) ve katsayı yalnızca ham dairelerden öğrenilir. Ayrıca k = 1,0 bu tüylerle seçildi; bu da eşik yöntemine avantajdır.
- İlk tarif çok daha kötüydü (keskin alt çeyrek 0,25; 59 tüyün 15'inde maske yok). Neden, eğitim dairelerinin gerçektekinden geniş olmasıydı. Hata dünya doğrulama kümesinde teşhis edilip düzeltildi. Türkiye sınamasına iki tarifte de bakıldı; tarif ona göre ayarlanmadı.

## Üründe kullanma

`api/tuyolcer/ag.py`, `bolutle.maske` ile aynı imzayı taşır. Geçiş için `api/tuyolcer/egit.py` ve `sekil.py` içinde tek satır değişir:

```python
from .ag import maske        # eskisi: from .bolutle import maske
```

Ardından `TUYOLCER_MASKE=ag` ağı, `esik` ya da boş değer bugünkü yöntemi seçer. Model dosyası yoksa sessizce eşiğe dönmez, hata verir. `onnxruntime` gerekir; web API'si yalnızca hazır `data/tuyolcer.json` dosyasını okuduğu için sunucuda çalışması gerekmez.

Ağ seçilirse `tuyolcer.egit` bandının eşik komşuluğu bileşeni kaybolur (ağın çıktısı k'ye bağlı değildir) ve bant daralır. Bandı yayımlamadan önce bunun yerine karar eşiği oynatılmalıdır.

## Sınırlar

- Ham dairenin çapı tüyün boyu hakkında ipucu taşır. Tüm sahneden tüy bulma sınanmadı.
- EMIT için gerçek ham daire az; EMIT sonuçları ayrı raporlanmıyor.
- Komşu iki tüyün birleşmesi ayrıca eğitilmedi.
- Model dosyası 48 MB'tır ve repoya kendiliğinden girmez.

Veri: Data by Carbon Mapper®, ticari olmayan kullanım, atıfla. Bu veriyle eğitilen ağırlıklar da aynı sınırla kullanılmalıdır.
