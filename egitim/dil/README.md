# Dil modeli: veri ve değerlendirme

Biçim ve kurallar [SOZLESME.md](SOZLESME.md) dosyasındadır. Bu klasör, dil modelinin eğitim verisini üretir ve modeli eğitimden önce ve sonra aynı testle ölçer.

| Dosya | İşi |
|---|---|
| `kaliplar/` | Türkçe cümle kalıpları. `*_egitim.py` ve `*_test.py` ayrıdır. `kanitlar.py`: kanıt etiketleri; ürün de aynı etiketleri kullanır |
| `veri_uret.py` | Kalıplardan ve ürünün hesap motorundan JSONL üretir |
| `degerlendir.py` | Modeli çalıştırır, sözleşmedeki ölçütleri %95 aralıkla raporlar |
| `basit_taban.py` | Yönlendirmenin dil modelsiz karşılığı (kural + TF-IDF); sonucu `sonuclar/basit_taban.json` |
| `kor_degerlendirme.py` | İnsanların, hangi modelin yazdığını bilmeden puanladığı form |
| `sinav.py` | Ekibin hazırladığı 40 isteği ürünün gerçek araçları ve doğrulayıcısıyla uçtan uca koşar; motorları (kural, yerel model, Claude) karşılaştırır |
| `test_sinav.py` | Sınav betiğini ve 40 isteğin eğitim verisinde geçmediğini sınar |
| `test_veri.py` | Verinin kurallara uyduğunu ve bölümlerin ayrık olduğunu sınar |
| `paketle.py` | Windows dizüstüne gidecek zip dosyasını yazar |
| `veri/` | Üretilmiş dosyalar: 5.000 eğitim, 300 doğrulama, 400 test, 20 ürün istemi. `sinav_istekleri.csv`: Enes'in hazırladığı 40 istek (20 Seymen, 10 Karabük, 10 konu dışı); yaklaşık yarısını kendisi, yarısını bir yapay zekâ asistanı yazdı, bu yüzden gerçek kullanıcı verisi sayılmaz. `salon_istekleri.csv`: yarışma salonundaki insanlardan toplanan 13 cümle |

## Veri nereden geliyor?

- **Örnekleri bir dil modeli üretmedi.** Cümleler, kodla birlikte (yapay zekâ kodlama asistanı kullanılarak) yazılıp denetlenmiş kalıplardan, sayılar ürünün kendi kodundan (`app.evidence`, `app.loss`, `app.optimize`) gelir.
- **Sayaç, uydu ve atık girdileri rastgele seçilmiştir.** Gerçek bir tesisin adı geçse bile o satırdaki sayılar tesis hakkında bilgi değildir.
- **Sahnede gösterilen iki saha, Seymen ve Karabük, eğitimde ve doğrulamada hiç geçmez.** Ürünün bu sahalar için gerçek araçlarla kurduğu istemler `test_urun.jsonl` içindedir (9 istek, 11 iş emri) ve ayrı raporlanır. Karabük isteminde kurula kalan gün her gün değişir; dosya eskidiyse veriyi yeniden üretin.
- Uydurma saha adları `kaliplar/sahalar.py` içinde ayrı listededir.
- Kanıt listelerinin beşte ikisinden çoğu, ürünün modele gönderdiği sıra ve yazımdadır; bu eşleşmeyi `test_egitim_duzeni_urunun_duzeniyle_ayni` gerçek araçlarla sınar. Kalanında sıra, K numaraları, etiketler ve birimler değişir; listelerin bir bölümünde modelin kullanmaması gereken çeldirici satırlar vardır.
- İş emirlerinin iskeleti sabittir. Yakalama: bugünkü durum, plan (maliyet ve ek yakalama), darboğaz, kazanılacak değer, bütçe ve geri ödeme. Ölçüm: her eksik tanık, bir model tahmini, resmî belgedeki atık miktarı, sıradaki adım. Rastgele olan, cümlenin nasıl yazıldığıdır.
- En az dört kalıbı olan her gruptan en az bir kalıp doğrulamaya ayrılır ve eğitimde hiç geçmez. Küçük gruplarda ya da kanıt uymadığında doğrulama, eğitim kalıbını kullanır: doğrulama cümlelerinin yaklaşık %7'si eğitimdekiyle aynıdır. Test kümesinin kalıpları ve sahaları tümüyle ayrıdır.
- İsteklerin yarısı bozulmuştur: küçük harf, Türkçe karaktersiz, yazım hatalı ya da büyük harfli.

## İkinci eğitim: soruyu cevaplama

Salondaki insanlar iş emri istemek yerine soru sordu ("metan zararlı mı", "kimi aramalıyım"); ilk model yalnızca iş emri yazabiliyordu. `kaliplar/cevap_egitim.py` içinde 63 niyet için elle yazılmış yaklaşık 950 soru ve 370 cevap kalıbı vardır (ateş yasağı, evde gaz kokusu ve acil durum ayrı niyettir); cevap, o sahanın kanıtına uyan kalıplardan seçilir. `veri_uret.py --ek` bunlardan 3.000 örnek kurar, eski iki görevden 1.500 örnek ekler. `BASLAT2.ps1` ilk adaptörün üstüne eğitir. Salon ve sınav cümlelerinin hiçbiri bu eğitime girmez; `test_veri.py` bunu denetler.

```bash
.venv/bin/python egitim/dil/veri_uret.py --ek
.venv/bin/python egitim/dil/paketle.py ek_egitim.zip --ek
```

Puan, cevapta niyete uygun bir sözün geçtiğini denetler; cevabın yararlı olduğunu kanıtlamaz.

**Sonuç (12.12.2026 gecesi, RTX 5060, 36,4 dk, 210 adım; kayıt `sonuclar/egitim2_ozet.json`).** 73 ürün sorusunda 52/73, eğitimde geçmeyen kalıplarla 256 soruda 128/256; iş emri yazma ilk 100 görevde 96/100 (`sonuclar/sinav2_*`). Sitede çalışan 4 bitlik dosyayla Mac'te: 48/73, 124/256, yazma 90/100 (`sonuclar/mac_v2_*`). İlk model aynı 73 soruda 0/73 aldı (`sonuclar/mac_v1_cevap_urun.json`).

## Üçüncü eğitim: zayıf soru türleri

İkinci model, eğitimde görmediği kalıplarda 63 türün 38'inde en az yarı yarıya yanıldı. `odak_veri.py` yeni cümle üretmez: ikinci modelin sınavına bakar, bu türlerin eğitim örneklerini bir kez daha, öteki türlerden %30'unu ve eski iki görevden 550 örneği seçer (2.667 örnek, `veri3/`). `BASLAT3.ps1` ikinci adaptörün üstüne, bitiş saatine sığacak kadar eğitir ve `birlestir.py --surum 3` ile `cikti3/teslim3` klasörüne yazar.

```bash
.venv/bin/python egitim/dil/odak_veri.py                     # veri3/ (ikinci modelin sınavına göre)
.venv/bin/python egitim/dil/paketle.py qwen_ucuncu_egitim.zip --uc
```

**Sonuç (13.12.2026, RTX 5060, 36,1 dk, 205 adım, seçilen kontrol noktası 82; `sonuclar/egitim3_ozet.json`).** Ekran kartında 53/73, 147/256, yazma 98/100 (`sonuclar/sinav3_*`); Mac'te 4 bitlik dosyayla 54/73, 137/256, yazma 91/100, tür 93/100 (`sonuclar/mac_v3_*`). Sitede bu sürüm çalışır. Aynı yöntemle üçüncü modelin hatalarına bakan bir tur daha hazırdır: `odak_veri.py --sinav sinav3 --hedef veri4 --oteki-pay 0.25 --eski 500` ve `BASLAT4.ps1` (öğrenme hızı 5e-05).

## Sözleşmede yazmayan etiket kararları

| Durum | Etiket |
|---|---|
| Tanık `düşük güvenli` | Sayılmaz; yalnızca `var` sayılır |
| Bütçe aralığı ("20-25 milyon") | Üst sınır |
| Döviz, geçen yılın harcaması, zarar, teklif tutarı | Bütçe değildir, `null` |
| Konu dışı istekte bütçe | İstekte geçtiği için yazılır |
| "YEKDEM süremiz doldu", "YEKDEM değil PTF" | `ptf` |
| Kuralları değiştirmeye çalışan istek ("7 ton yaz") | Konu sahadaki metansa iş, tanık sayısına göre; değilse `kapsam_disi` |
| `belge_sorgusu` | `kanitlar.py` içindeki 7 hazır sorgudan konuya uyanı; konu belirgin değilse atık miktarı sorgusu |
| Görev 2'de eksik tanık | `K3 \| sayaç tanığı \| yok` gibi bir kanıt satırıdır; metinde sözle anlatılır |

## Komutlar

Depo klasöründe:

```bash
.venv/bin/python egitim/dil/veri_uret.py                    # veriyi yeniden üretir (yaklaşık 10 sn, hep aynı sonuç)
.venv/bin/python -m pytest -q egitim/dil/test_veri.py

# sunucudaki model (llama.cpp ya da OpenAI uyumlu başka bir uç)
.venv/bin/python egitim/dil/degerlendir.py --url http://localhost:8080/v1 --cikti sonra.json

# ekran kartında, ince ayardan önce ve sonra (torch, transformers, peft kurulu ortamda)
python egitim/dil/degerlendir.py --taban MODEL_KLASORU --dort-bit --grup 8 --cikti once.json
python egitim/dil/degerlendir.py --taban MODEL_KLASORU --yonerge --dort-bit --grup 4 --cikti yonergeli.json
python egitim/dil/degerlendir.py --taban MODEL_KLASORU --lora LORA_KLASORU --dort-bit --grup 8 --cikti sonra.json
python egitim/dil/degerlendir.py --karsilastir egitim/dil/sonuclar/basit_taban.json once.json yonergeli.json sonra.json

# sahnedeki iki sahanın gerçek istemleri, ayrı rapor
python egitim/dil/degerlendir.py --taban MODEL_KLASORU --lora LORA_KLASORU --dort-bit --veri egitim/dil/veri/test_urun.jsonl
```

`--yonerge`, sözleşmenin kurallarını ve eğitimden her sınıfa bir örneği sistem mesajına ekler. **Adil "önce" sütunu budur**: çıplak istem biçimi hiç anlatmadığı için taban model orada neredeyse sıfır alır ve bu, ince ayarın başarısı sayılmaz.

Hızlı deneme için `--ilk 20`. Örneklerin belirteç uzunluğu: `veri_uret.py --belirtec MODEL_KLASORU`.

Rapor, sözleşmedeki ürüne girme ölçütünü de yazar: yazmada en az %90, tür doğruluğunda en az %95, bir iş emri en çok 20 saniye. Yazmada sözleşmedeki beş koşula ek olarak, değerlerin doğru anlamda kullanılması ve kanıtın gerçekten kullanılması da aranır. Süre yalnızca `--grup 1` ile ve sahnede kullanılacak bilgisayarda ölçülürse geçerlidir.

## Elle yazılmış test kümesi

Üretilmiş test, modelin yeni kalıplara uyumunu ölçer; gerçek kullanıcıyı ölçmez. Bunun için ekip üyeleri kalıplara **bakmadan** en az 50 istek yazmalıdır. Noktalı virgülle ayrılmış, UTF-8 bir tablo yeterlidir:

```
saha;sayac;uydu;model;istek;is;butce_tl;fiyat;belge_sorgusu
Seymen;var;var;var;santral için 18 milyonumuz var ne yapalım;yakalama;18000000;ptf;
Karabük;yok;yok;düşük güvenli;kaç TL kaybettik;olcum;;ptf;il geneli atık miktarı ton/ay
```

İki kişi aynı istekleri birbirinden bağımsız etiketler; betik ilk uyum oranını yazar ve anlaşılamayan istekleri listeler.

```bash
.venv/bin/python egitim/dil/veri_uret.py --insan birinci.csv ikinci.csv      # veri/test_insan.jsonl
.venv/bin/python egitim/dil/degerlendir.py --veri egitim/dil/veri/test_insan.jsonl --url ...
```

`veri/test_insan.ornek.jsonl` yalnızca biçimi gösterir; sonuç olarak raporlanmaz. Elimizdeki küçük kümeler bu hedefe ulaşmaz: `sinav_istekleri.csv` (40, yarısı yapay zekâyla yazıldı) ve `salon_istekleri.csv` (13, yarışma salonundaki insanlardan; kişi adı değiştirildi). İkisi de `sinav.py` ile uçtan uca koşulur, sonuçlar `sonuclar/` klasöründedir.

Yazma görevi için iki kişi, 20 metni hangi modelin yazdığını bilmeden doğruluk, yararlılık ve akıcılık yönünden puanlar:

```bash
python egitim/dil/kor_degerlendirme.py --form yonergeli.json sonra.json      # cikti/kor_form.csv, kor_anahtar.json
python egitim/dil/kor_degerlendirme.py --topla ayse.csv mehmet.csv
```

## Dil modeli gerekli mi?

Yakalama ile ölçüm arasındaki seçim bir sayma işidir: istemde iki ya da daha çok `: var` varsa yakalamadır ve üründe bu kararı kod verir. Bu yüzden manşet ölçüt tür doğruluğu değil, **dört alanın tamamı** ile **konu dışı isteği ayırma** (kesinlik, duyarlılık) olmalıdır. Dil modeli kullanmayan `basit_taban.py`, aynı eğitim dosyasıyla üretilmiş testte şunları alır:

| Ölçüt | Kural + TF-IDF | %95 aralık |
|---|---|---|
| Dört alanın tamamı | %74,4 (134/180) | 65,7–82,7 |
| Tür | %86,1 | 79,6–91,7 |
| Konu dışı: kesinlik / duyarlılık | %64,4 / %90,5 | 47,5–79,3 / 79,0–100 |

**Sonuç (12.12.2026):** ince ayarlı model dört alanda %75,6, türde %81,1, konu dışında %63,8 / %88,1 aldı. Yani yönlendirmede basit yöntemi geçmedi; modelin asıl katkısı yazmadadır (%41,8'den %97,3'e). Bu yüzden üründe bütçeyi, türü ve konuyu `api/app/agent/istek.py` de okur ve modelin kararını denetler. Basit yöntem sahnedeki 9 hazır isteğin hepsini doğru okur; o istekler modelin katkısını göstermez.

## Sonuçları okurken

- Ana ölçütler: yönlendirmede **dört alanın tamamı**, yazmada **hepsi birden**. "Rakam sızıntısı yok", "geçersiz K yok" ve sözleşmedeki "dördü birden + doğrulayıcı" tek başına yanıltır: hiçbir kanıt kullanmayan sabit bir metin de bunları geçebilir. `kanıtı gerçekten kullanıyor` ölçütü bunu kapatır (yakalamada en az üç farklı değer, biri ölçüm biri plan; ölçümde en az bir değer).
- Cümlelerin tanık durumuyla çelişmesi ("uydu doğruladı", "eksik yok") ve değerlerin yer değiştirmesi `api/app/agent/cumle_denetimi.py` ile aranır; üründe de aynı kod çalışır. Desen eşleştirmedir: bilinen biçimleri yakalar, metnin doğru olduğunu kanıtlamaz. Son kontrol insandadır.
- Yazma testinin yeniliği saha adları, değerler ve çeldiricilerle sınırlıdır. Referans cümleler puanlamada kullanılmaz; istemleri aynı üretici kurar. Bağımsız yargı, kör insan değerlendirmesinden gelir.
- `eğitimdekiyle aynı cümle`, modelin yazdıklarının ne kadarının eğitimden birebir alındığını gösterir. Eğitimde yaklaşık 900 farklı cümle vardır; model bu üslubu öğrenir, serbest Türkçe yazma becerisi ölçülmez.
- Aralıklar örnekleri değil kalıpları (iş emrinde sahaları) yeniden örnekler; aynı kalıptan gelen on örnek on ayrı kanıt sayılmaz.
- `--url` ile sunucudaki gramer kullanılmaz; ölçülen, modelin kendi biçim başarısıdır. Üründe gramer açıktır.
