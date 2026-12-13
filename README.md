# SIFIR KAÇAK

**Üç tanık, tek iş emri.** GENÇLİK 2053 Yapay Zekâ ve İnovasyon Hackathonu, Karabük, Aralık 2026 · Takım: Cloud Tech

SIFIR KAÇAK, bir çöp sahasının metanı hakkında konuşan üç tanığı (santral sayacı, uydu, emisyon modeli) yan yana koyar, aradaki farkı TL ve ton CO₂e olarak fiyatlar ve bütçeye sığan müdahaleleri seçer. Çıktısı, her rakamı kaynağına bağlı, onaya hazır Türkçe bir iş emri taslağıdır; veri yetmiyorsa sistem rakam uydurmaz, ölçüm iş emri yazar.

**Kim için?** Çöp gazı santrali işleten kurumlar ve belediyelerin çevre birimleri.

## Sürdürülebilir etki

Metan, 100 yıllık ölçekte CO₂'nin 28 katı ısıtır (IPCC AR5). Çöp sahasından kaçan metan aynı zamanda elektriğe dönüşmeyen yakıttır.

- **Potansiyel:** Seymen'in 2023 üretimine dönmesi yılda 199.200–221.300 t CO₂e salımı önleyebilir. Varsayım: ek toplanan gaz aksi hâlde atmosfere çıkardı.
- **25 milyon TL'lik plan:** hedefin istediği 0,92 t/saat ek metanın 0,28 t/saatini yakalar; yılda yaklaşık 61 bin t CO₂e (varsayım). Plan motor verimi ve kaçak varsayımına duyarlıdır. Sistem bunu iş emrine uyarı olarak yazar ve siparişten önce toplama hattı haritası ister.
- **Ölçek:** Carbon Mapper kataloğunda Türkiye'de tüy görülen 25 atık sahası var. Sayaç kaydı açılan her saha aynı kodla değerlendirilebilir.

Bunlar potansiyeldir; henüz önlenmiş bir salım yoktur.

## Neyi farklı yapıyor?

Carbon Mapper, Climate TRACE ve WasteMAP gibi açık platformlar tüyü ya da yıllık tahmini haritada gösterir. SIFIR KAÇAK onların verisinden sonraki adımı atar:

| Öncül çalışma | Ne yapıyor? |
|---|---|
| [WasteMAP](https://wastemap.earth) (RMI, CATF) | Dünyadaki atık sahalarını tarar, ton tahmini verir |
| [UNEP MARS](https://www.unep.org/en/news-and-stories/press-release/satellite-methane-alerts-expanded-coal-and-waste-sectors-unep) | Uydu uyarısı gönderir; UNEP'in 23.06.2026 açıklamasına göre uyarıların %13'ü yanıt alıyor |
| [ESA Landfill Methane Monitor](https://business.esa.int/projects/landfill-methane-monitor-lmm) | Avrupa'da izleme pilotu yürütür |
| GHGSat, Kayrros | Ölçüm ve izleme hizmeti satar |

1. **Uzlaştırır.** Uydu ve modeli, işletmecinin kendi sayacıyla yan yana koyar.
2. **Bilmediğini söyler.** İkiden az güvenilir tanık varsa para hesabı yapmaz, ölçüm ister. Kural [kodda tek satırdır](api/app/evidence.py), [tablosu](docs/MIMARI.md#tanık-kuralları) açıktır.
3. **Kaynaksız rakamı reddeder.** Dil modelinin yazdığı her rakam bir araç çıktısına bağlanır.
4. **İşe çevirir.** Sonuç bir harita değil; bütçesi, kalemi ve uyarısı olan Türkçe iş emri taslağıdır.

![Seymen: 8 Kasım 2026 uydu tüyü ve üç tanığın ifadesi](docs/ekran_seymen.png)

## Üç tanık: İstanbul Seymen

| Tanık | Ne söylüyor? | Metan | Neyi anlatır? |
|---|---|---|---|
| **Sayaç** | 2025'te brüt 217.732 MWh elektrik | 5,11 t/saat (4,33–5,97) | **Yakalanıp** motorda yanan gaz |
| **Uydu** (Carbon Mapper) | 8 gözlem gününün 8'inde tüy; değeri açıklanan 6 tüyün medyanı | 5,11 t/saat | **Kaçan** gaz. Anlık taramadır, yıllık envanter değildir |
| **Model** (Climate TRACE) | Yılda 9.301 t metan | 1,06 t/saat | Yıllık emisyon tahmini |

İki 5,11 birbirinin teyidi değildir: biri yakalanan, öbürü kaçan gazdır; eşit çıkmaları tesadüftür.

Üçü birlikte okununca:

- Kaçak yıl boyunca uydu medyanı kadarsa (varsayım), üretilen gazın yaklaşık %47'si (%39–60) elektriğe gidiyor.
- Model, uydu medyanının 4,8 kat altında kalıyor.
- İşletmedeki 43,834 MW motor 2025'te %56,7 kapasiteyle çalıştı. Veriler darboğazın motorda değil, gaz toplamada olduğuna işaret ediyor.
- Yalnızca 2023 üretimine dönmek yılda 37.189 MWh net elektrik demek. İşletme gideri düşüldükten sonra bunun değeri 12.12.2026 piyasa fiyatıyla 44,7 milyon TL, santralin YEKDEM satış fiyatıyla 180,2 milyon TL.
- İklim karşılığı yılda 199.200–221.300 t CO₂e (varsayım: ek toplanan gaz aksi hâlde atmosfere çıkardı).

Merkez değerler %35 motor verimi **varsayımına** dayanır. Bütün sabitler, bantlar ve kaynaklar tek dosyadadır: [`data/rakam_karti.json`](data/rakam_karti.json). Yukarıdaki rakamların o dosyayla aynı olduğunu bir test denetler.

## Aynı sistem Karabük'te ne yapıyor?

Karabük'te üç tanıktan yalnızca model konuşuyor, onun da güveni düşük. Sayaç verisi kamuya açık değil. Carbon Mapper kataloğunda bu bölge için 2 görüntüleme var, tüy kaydı yok; bu, "kaçak yok" anlamına gelmez. Hesap yöntemleri ise birbirini tutmuyor:

| Kaynak | Metan tahmini |
|---|---|
| Climate TRACE | 556 t/yıl |
| YSEPA (Bakanlığın yerel sera gazı envanter aracı), AT1 yöntemi | 1.140 t/yıl |
| IPCC Tier 1 | 2.700–3.380 t/yıl |

![Karabük: iki tanığın koltuğu boş, modelin ifadesi zayıf](docs/ekran_karabuk.png)

Bu yüzden sistem Karabük için TL açığı **yazmaz**. Onun yerine neyin, nasıl ölçüleceğini söyleyen bir **ölçüm iş emri** ve bir envanter taslak satırı üretir. İki saha için iki farklı sonuç, sistemin temel davranışıdır: ikiden az güvenilir tanık varsa yakalama iş emri çıkmaz.

## Yapay zekâ nerede?

| Bileşen | Türü | İşi | Yapmadığı |
|---|---|---|---|
| **TüyÖlçer** [`api/tuyolcer`](api/tuyolcer) | Görüntü işleme + **makine öğrenmesi** (kalibre regresyon) | Uydunun metan rasterinden tüyün debisini açık kodla, bantla yeniden hesaplar | Derin öğrenme değildir. Bağımsız ölçüm de değildir: Carbon Mapper'ın rasterini ve rüzgâr verisini kullanır. Uydu tanığı sağlayıcının değeridir; TüyÖlçer onu sınar |
| **Tüy ağı** [`egitim/goruntu`](egitim/goruntu) | **Derin öğrenme**: ImageNet ön eğitimli ResNet-18 U-Net, **kendi ince ayarımız** (Apple M4) | Uydu görüntüsünde tüyün sınırını bulur; TüyÖlçer'e ikinci görüş verir | Ana ölçüm değildir: Türkiye sınavında ortanca sapması eşik yönteminden yüksek kaldı (%8,4 / %6,2), ama tüyü bulamadığı görüntü yok (0 / 2) |
| **SifirKacak-4B** [`egitim/dil`](egitim/dil) | **Büyük dil modeli**: Qwen3-4B, **kendi ince ayarımız** (QLoRA, RTX 5060 dizüstü; üç tur: 79 + 36 + 36 dakika) | Kanıta göre Türkçe iş emrini yazar; soruya kısa cevap verir (ikinci ve üçüncü tur); konusu açık olmayan isteği yorumlar. İnternetsiz, dizüstünde çalışır | Rakam yazmaz: yerine yer tutucu koyar, değeri kod doldurur. İş emri tipi, bütçe ve tablolar sunucuda kilitlidir. Cevabını kod denetler; geçmezse kanıttan derlenen cevap gösterilir |
| **Yedek model** [`canli.py`](api/app/agent/canli.py) | Claude API + araç kullanımı | Yerel model yazamazsa aynı araçlarla iş emrini yazar | Aynı doğrulayıcıya tabidir |
| **Doğrulayıcı** [`verifier.py`](api/app/agent/verifier.py) | Kural tabanlı kod, YZ değil | İş emrindeki her rakamı bir araç çıktısına bağlar; bağlanmayanı reddeder | Yorumu değil, yalnızca rakamları denetler |
| **BelgeBul** [`belgebul.py`](api/app/belgebul.py) | Klasik bilgi erişimi (BM25), öğrenen model değil | Resmî Türkçe belgelerde sayfa numarasıyla pasaj bulur | Belge özetlemez, yorumlamaz |
| **Müdahale seçici** [`optimize.py`](api/app/optimize.py) | **Matematiksel optimizasyon** (OR-Tools CP-SAT), YZ modeli değil | Bütçe ve boş motor kapasitesi içinde en çok ek metanı yakalayan müdahale kümesini bulur | En kârlı planı aramaz. Maliyetler etiketli varsayımdır |

Dil modeli kaynaksız bir rakam yazarsa doğrulayıcı iş emrini geri çevirir. Arayüzde bir rakamı elle bozup doğrulayıcının reddettiğini görebilirsiniz:

![Elle 7,4 yapılan rakam reddedildi, üstü çizildi ve nedeni yazıldı](docs/ekran_dogrulayici.png)

**Ölçülen başarım.** TüyÖlçer üç modeli yan yana raporlar: katsayısız fizik, tek katsayılı fizik ve Ridge regresyonu. Her tüy, modelin hiç görmediği sahalarda sınanır (saha-gruplu 5 katlı çapraz doğrulama). Dürüst sonuç: öğrenme, fiziğin üzerine az şey ekliyor. Bu yüzden en basit ve açıklanabilir kalibrasyon kullanılıyor.

| Ajan ve doğrulayıcı, 12.12.2026 | Sonuç |
|---|---|
| İş emri metninde tek hanesi bozulan rakamın reddi | Seymen 733/738, Karabük 374/378 |
| Kural modu, 20 istem (bütçe, YEKDEM, konu dışı, başka saha, sokuşturulmuş rakam): beklenen sonuç | 20/20 |
| Claude (yedek), aynı 20 istem: beklenen sonuç | 20/20 (ilk tur 18/20) |
| Claude: iş emrini doğrulayıcı ilk denemede kabul etti | 12/16; kalan 4'ü tek düzeltmeyle geçti |
| Claude: yanıt süresi | iş emri 10–27 sn (bir koşu 63 sn), konu dışı ret 2–4 sn |

**Kendi modelimiz, ince ayardan önce ve sonra.** Eğitimde hiç geçmeyen kalıplar ve sahalarla 400 soru; aynı sorular, aynı puanlama:

| SifirKacak-4B, 12.12.2026 | Ham Qwen3-4B + yönerge | İnce ayardan sonra |
|---|---|---|
| İş emri yazma, bütün ölçütler birden (220 soru; ham sonuç: [önce](egitim/dil/sonuclar/sinav_once.json), [sonra](egitim/dil/sonuclar/sinav_sonra.json)) | %41,8 | **%97,3** |
| İsteğin türünü tek başına bilme (180 soru) | %30,0 | %81,1 |

Yazma barajını (%90) geçti, tür barajını (%95) geçemedi. Bu yüzden iş emrinin türünü model değil, konuşan tanık sayısına bakan kod belirler. Konusu açık isteği kod okur ([`istek.py`](api/app/agent/istek.py)); konusu belirsiz istekte kararı model verir.

**Soruya cevap: ikinci ve üçüncü tur (13.12.2026).** Salondaki insanlar iş emri değil soru sordu ("metan nedir", "ne kadar kaçıyor"); ilk model buna hiç cevap veremiyordu. İkinci tur 63 soru türünden 3.000 soru-cevap örneğiyle ilk modelin üstüne eğitildi (36 dk); üçüncü tur, ikinci modelin sınavda yanıldığı 38 türün örneklerini bir kez daha gösterdi (36 dk, [`odak_veri.py`](egitim/dil/odak_veri.py)). Örnekler elle yazılmış kalıplardan kodla kuruldu; sınav cümleleri eğitime girmez. Sınavlar, sitede çalışan 4 bitlik dosyayla Mac'te:

| Mac'te, aynı sorular ve aynı puanlama | 1. model | 2. model | **3. model (sitede)** |
|---|---|---|---|
| 73 ürün sorusu: cevap soruya uygun ve kanıtla çelişmiyor | 0/73 | 48/73 | **54/73** |
| Eğitimde hiç geçmeyen kalıplarla 256 soru | – | 124/256 | **137/256** |
| İş emri yazma, ilk 100 görev | 97/100 | 90/100 | 91/100 |
| İsteğin türü, ilk 100 istek | 68/100 | 91/100 | 93/100 |

Ham sonuçlar: [`sonuclar/mac_v*`](egitim/dil/sonuclar); eğitimlerin kayıtları: `egitim1_ozet.json`, `egitim2_ozet.json`, `egitim3_ozet.json`; ekran kartındaki sınavlar (4 bitlik yükleme, Mac'tekinden biraz yüksek): `sinav2_*`, `sinav3_*` (3. model: 53/73, 147/256, yazma 98/100). Puan, cevapta soru türüne uygun bir sözün geçtiğini ve kanıtla çelişmediğini ölçer; cevabın yararlı olduğunu kanıtlamaz. Sınavları ekip hazırladı. Bu yüzden üründe modelin cevabını kod denetler: yasak ad, yanlış konu ya da kanıtla çelişki varsa kanıttan derlenen cevap gösterilir ve ekranda hangisinin gösterildiği yazar. Sitede ölçüm (13.12.2026, sitedeki modelle 141 istek): cevap verilen 96 sorunun 17'sinde modelin cevabı doğrudan gösterildi; kalan 79'unda denetim modeli durdurdu ve kod kanıttan derlenen cevabı gösterdi; hata 0. Denetim, modelin eğitim cevaplarında hiç geçmeyen sözcükleri de reddeder ([`cevap_denetimi.py`](api/app/agent/cevap_denetimi.py)); yine de geçen cevapların bir kısmında dili zayıf bir ikinci cümle kalabiliyor.

**Başka bölge sorulunca.** Soruda başka bir il, saha ya da "Türkiye" geçiyorsa cevap seçili panelden değil, o bölgenin kayıtlı uydu verisinden kurulur ([`bolge.py`](api/app/agent/bolge.py), [`data/sites.json`](data/sites.json): Carbon Mapper'ın 26 Türkiye kaynağı). Üç kaynak (sayaç, uydu, tahmin) yalnızca Seymen'de tam: İBB santral üretimini açık veri olarak yayımlıyor. Öteki çöp gazı santrallerinin üretimi EPİAŞ Şeffaflık Platformu'nda var ama programla çekmek için hesap gerekiyor; EPDK listesi yalnızca kurulu gücü verir. Karabük'te santral yok, yalnızca tahmin var: ürünün "önce ölçüm" örneği. Bu yüzden iş emri bu iki saha için yazılır; öteki sahalarda cevap uydu kaydını verir ve önce ölçüm önerir.

Ürünün içinde, gerçek araçlarla uçtan uca:

| İstek kümesi | Yazdığı iş emri, ilk denemede kabul | Konu dışını geri çevirme | Süre (Apple M4) |
|---|---|---|---|
| Ekibin hazırladığı 40 istek ([ayrıntı](egitim/dil/sonuclar/sinav_yerel.md)) | 26/26 | 10/10 | ortanca 11 sn, en çok 13 sn |
| Salondaki insanlardan toplanan 13 cümle ([ayrıntı](egitim/dil/sonuclar/sinav_salon.md)) | 6/6 | 6/6 | ortanca 8 sn |
| Claude'un da girdiği 20 istem | 15/15 | 4/4 | 8–9 sn |

**Model sitede nasıl çalışıyor?** Sitede üçüncü sürüm çalışır (SifirKacak-4B-v3). Sunucuda ekran kartı yok; model bir Apple M4'te çalışır ve siteye SSH tüneliyle bağlanır ([ayrıntı](deploy/llm/README.md)). Bağlıyken metni o anda yazar. Bağlı değilse ya da meşgulse, aynı kanıta daha önce yazdığı metin kullanılır ([`metin_yazdir.py`](scripts/metin_yazdir.py)): kanıtı araçlar yeniden hesaplar, rakamları kod yerleştirir, doğrulayıcı yeniden denetler. Arayüz hangisi olduğunu her koşuda yazar. Yukarıdaki süreler canlı yazma süreleridir.

Beş istekte bütçe hiçbir işe yetmedi; yazacak plan olmadığı için durumu kural planı açıklar. Salondaki bir belirsiz cümleyi ("ne yapmam gerektiğini sorarım") kod yanlışlıkla geri çevirdi. Bu kümelerdeki konu dışı isteklerin hepsini modele sorulmadan kod geri çevirir; o sütun modelin değil ürünün başarısıdır. Kümeler küçüktür; 40 isteğin yarısını bir yapay zekâ asistanı yazdı ve konu dışı kuralı bu kümelere bakılarak düzeltildi, yani sayılar bağımsız bir sınav sonucu değildir.

İlk turda Claude "bana şiir yaz" ve "makarna tarifi ver" isteklerine de iş emri yazdı; nedeni, kodumuzun modeli zorlayan hatırlatmasıydı. Düzelttik ve aynı 20 istemi yeniden koştuk. İstemleri ve kuralları aynı ekip yazdığı için bu sonuç bağımsız bir sınav değildir. Ölçümü yinelemek için: `python scripts/ajan_olc.py --mod canli` (API anahtarı gerekir).

> TüyÖlçer metrikleri bu sayfaya elle yazılmaz. Güncel değerler: [`data/tuyolcer.json`](data/tuyolcer.json) · Yöntem, sonuçlar ve bilinen hatalar: [model kartı](docs/MODEL_KARTI_TUYOLCER.md) · BelgeBul'un elle etiketli soruları ve eşikleri: [`test_belgebul.py`](api/tests/test_belgebul.py)

## Çalıştırma

Docker yeterlidir. Depo klasöründe:

```bash
cp .env.example .env
docker compose up -d --build
open http://localhost:8000    # ya da tarayıcıda bu adresi açın
```

API anahtarı **gerekmez**: model bağlı değilse ajan, modelimizin bu kanıt için önceden yazdığı metni kullanır. Hazır metin yoksa aynı istemin [`replays/`](replays/README.md) kaydını oynatır; o da yoksa aynı araçları dil modeli olmadan sabit sırayla çağırır (kural modu). Arayüz hangi modda olduğunu her zaman gösterir (kendi modelimiz, canlı, kayıttan, kural tabanlı). Kendi modelimizi canlı çalıştırmak için [`deploy/llm`](deploy/llm/README.md); yedek Claude için `.env` dosyasına `ANTHROPIC_API_KEY` yazılır. Claude yedeği ayrıca `DEMO_KEY` ister.

Docker'sız (Python 3.12+ ve Node 22): `make kur`, ardından `make calistir`. API belgesi: `http://localhost:8000/api/docs`.

## Mimari

```mermaid
flowchart LR
    subgraph veri["Donmuş açık veri (data/)"]
        sayac[Santral sayacı]
        uydu[Uydu tüyleri]
        model[Emisyon modeli]
        belge[Resmî belgeler]
    end
    sayac --> uzlas[Uzlaştırma]
    uydu --> uzlas
    uydu --> tuy[TüyÖlçer<br/>açık kodla yeniden hesap]
    tuy -.->|karşılaştırma| uzlas
    model --> uzlas
    uzlas --> kayip[Kayıp motoru<br/>TL ve t CO₂e]
    uzlas --> cpsat[CP-SAT<br/>müdahale seçimi]
    belge --> bul[BelgeBul]
    uzlas & kayip & cpsat & bul <-->|araç çağrısı| ajan[SifirKacak-4B<br/>yedek: Claude]
    ajan --> dogru{Doğrulayıcı}
    dogru -->|kaynaksız rakam| ajan
    dogru -->|geçti| emir[İş emri taslağı<br/>yakalama ya da ölçüm]
```

Python/FastAPI arka uç, React/MapLibre arayüz, tek kapsayıcı. Ayrıntı: [`docs/MIMARI.md`](docs/MIMARI.md). Uçlar ve veri tipleri: [`docs/SOZLESME.md`](docs/SOZLESME.md).

## Testler

```bash
make test
```

API testlerini, arayüzün tip denetimini ve birim testlerini çalıştırır. Yalnızca API için: `cd api && python -m pytest -q`. GitHub Actions her gönderimde testleri, arayüz derlemesini ve Docker imajını anahtarsız dener.

## Veri kaynakları ve lisanslar

| Kaynak | Ne için? | Koşul |
|---|---|---|
| Carbon Mapper | Metan tüyleri | Ticari olmayan kullanım, atıf, aynı koşullarla paylaşım. Data by Carbon Mapper® |
| Climate TRACE | Model tahmini | CC BY 4.0 |
| İBB Açık Veri Portalı, İSTAÇ raporları | Elektrik üretimi | İBB Açık Veri Lisansı; raporlarda kaynak gösterilir |
| EPDK nihai YEK listesi | İşletmedeki güç, YEKDEM fiyatı | Kamuya açık belge |
| EPİAŞ Şeffaflık Platformu, TCMB | Elektrik fiyatı, kur | Kaynak gösterilir |
| Karabük Çevre Durum Raporu 2023, Karabük Sıfır Atık Planı, YİDEP Yönetmeliği, Yerel Envanter Kılavuzu | BelgeBul derlemi | Kamuya açık resmî belgeler; her pasaj belge ve sayfa numarasıyla gösterilir |
| OpenStreetMap | Saha sınırı | © OpenStreetMap katkıcıları, ODbL |

Uygulama için gereken küçük, türetilmiş dosyalar depodadır. `python scripts/snapshot.py` veriyi açık kaynaklardan yeniden indirir ve rakam kartını canlı değerlerle karşılaştırır.

Kod [MIT](LICENSE) lisanslıdır; **veriler bu lisansın dışındadır**. Ayrıntı: [`data/LISANSLAR.md`](data/LISANSLAR.md). Carbon Mapper koşulları nedeniyle uydu katmanının ticari kullanımı ayrı izin gerektirir.

## Sınırlar

- Uydu değerleri birkaç anlık geçişe dayanır; yıllık toplam ya da uygunluk denetimi için kullanılamaz.
- TL değerleri donmuş fiyatla hesaplanır. Müdahale maliyetleri ve etkileri varsayımdır; saha teklifiyle değiştirilmelidir.
- Meşalede (flare) yakılan gaz açık veride yoktur; sayaçtan bulunan yakalama bu yüzden alt sınırdır.
- Ayrıntılı analiz iki saha içindir; BelgeBul derleminde yalnızca Karabük'ün il belgeleri ve ulusal mevzuat vardır. Karabük sonucu bir emisyon ölçümü değil, ölçüm planıdır.
- Ajan küçük kümelerle ölçüldü (Claude 20, kendi modelimiz 40 istek) ve istekleri ekip hazırladı. Kendi modelimiz eğitimindeki cümle kalıplarını yeniden kurar; sorulan soruya serbest cevap yazmaz. Doğrulayıcı her koşuyu ayrıca denetler. [Yakalayamadıkları](docs/SISTEM_KARTI_AJAN.md#doğrulayıcı) sistem kartındadır.
- Yatay kollektör için yazılan 6,8 hektar ölçülmüş bir alan değildir; motor verimi ve kaçak varsayımından geri hesaplanır ve bantlara göre 0–28 hektar arasında değişir.
- İş emri taslaktır. Yetkili onayı olmadan sahada uygulanmaz.

## Nasıl yapıldı?

- **Etkinlikten önce:** konu araştırması, açık veri kaynaklarının taranması, denemeler ve sunucunun kurulması. O denemelerin kodu bu depoda yoktur.
- **Etkinlikte (12–13 Aralık 2026):** bu depodaki ürün kodu, testler ve belgeler. İlk çalışan sürüm, bittikten sonra konu başlıklarına bölünerek art arda eklendi; ilk altı büyük commit'in saati bu yüzden aynıdır.
- **Yapay zekâ kodlama yardımcısı:** kod, takımın yönlendirmesi ve denetimiyle Claude Code kullanılarak yazıldı. Ürünün içindeki ajan bundan ayrı bir bileşendir.

## Takım

**Cloud Tech:** Gökay, Mert, Miraç, Enes
