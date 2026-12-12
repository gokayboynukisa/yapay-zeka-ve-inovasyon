# Mimari

Uçlar, veri tipleri ve modüller arası fonksiyonlar [`SOZLESME.md`](SOZLESME.md) dosyasındadır. Bu belge parçaların neden böyle ayrıldığını anlatır.

## İlkeler

1. **Rakamın tek kaynağı vardır.** Hesaplarda kullanılan sabitler `data/rakam_karti.json`, müdahale maliyetleri `data/mudahaleler.json` dosyasındadır; değer, birim ve kaynak birlikte durur.
2. **Dil modeli hesap yapmaz.** Rakamları deterministik araçlar üretir; model araç seçer ve metni yazar.
3. **Eksik veri de bir sonuçtur.** İkiden az güvenilir tanık varsa TL açığı yazılmaz, ölçüm iş emri çıkar.
4. **Demo ağa bağlı değildir.** Veri donmuş olarak depodadır. Canlı fiyat ve canlı dil modeli yoksa sistem bunu göstererek çalışmayı sürdürür.

## Parçalar

| Katman | Dosya | Görev |
|---|---|---|
| Tanıklar | `api/app/evidence.py` | Sayaç, uydu ve modeli aynı birime (t CH₄/saat) getirir, durumlarını belirler, karar cümlesini kurar |
| Kayıp motoru | `api/app/loss.py` | Senaryo ve fiyat tabanından MWh, TL ve t CO₂e hesaplar |
| Müdahale seçici | `api/app/optimize.py` | Bütçe ve boş motor kapasitesi altında en çok ek metanı yakalayan kümeyi CP-SAT ile seçer; maliyet ve etkiler `data/mudahaleler.json` |
| Fiyat | `api/app/price.py` | Donmuş PTF'yi ve EPİAŞ'ın bugünkü saatlik fiyatını ayrı ayrı verir |
| TüyÖlçer | `api/tuyolcer/` | Metan rasterinden tüy debisini yeniden hesaplar. `python -m tuyolcer.egit` hattı baştan çalıştırır ve `data/tuyolcer.json` dosyasını yazar |
| BelgeBul | `api/app/belgebul.py` | Resmî belgelerde BM25 ile sayfa atıflı arama |
| Envanter satırı | `api/app/eyidep.py` | YSEPA AT1 düzeninde taslak satır |
| Ajan | `api/app/agent/` | Araç döngüsü, doğrulayıcı, kayıt ve kural modları |
| Arayüz | `web/` | React, TypeScript, MapLibre; aynı kapsayıcıdan sunulur |

## Tanık kuralları

Bir tanığın durumu elle yazılmaz, veriden çıkar (`api/app/evidence.py`). En az iki tanık `ok` ise yakalama iş emri, değilse ölçüm iş emri yazılır.

| Tanık | `ok` | `dusuk_guven` | `eksik` |
|---|---|---|---|
| Sayaç | Üretim serisi var | – | Seri yok |
| Uydu | Debisi açıklanmış en az bir tüy var | Tüy var, hiçbirinin debisi açıklanmamış | Tüy kaydı yok |
| Model | Sahaya ait tahminler arasında en çok 2 kat fark var (varsayım) | Tahminler 2 kattan fazla ayrışıyor | Tahmin yok |

`ok`, "konuştu" demektir; "doğru" demek değildir. Seymen'de model uydunun 4,8 kat altında kalır: bu ayrışma modeli susturmaz, raporlanan bulgunun kendisidir. Seymen'in YSEPA satırı Avrupa Yakası toplamına dayandığı için sahaya ait tahmin sayılmaz.

## Bir koşunun akışı

```mermaid
sequenceDiagram
    actor K as Kullanıcı
    participant A as API
    participant L as Dil modeli
    participant T as Araçlar
    participant D as Doğrulayıcı
    K->>A: POST /api/agent/runs
    A-->>K: run_id ve mod
    K->>A: GET .../events (SSE)
    loop Gerekli kanıt toplanana kadar
        A->>L: istem ve araç çıktıları
        L->>A: araç çağrısı
        A->>T: saha_kaniti, kayip_fiyatla, mudahale_sec ...
        T-->>A: rakamlar ve kaynakları
    end
    L->>A: is_emri_gonder
    A->>D: metin ve araç çıktıları
    alt kaynaksız rakam var
        D-->>L: hangi rakam, neden
        L->>A: düzeltilmiş iş emri
    end
    A-->>K: iş emri taslağı (arayüz ve PDF)
```

## Doğrulayıcı

Dil modeli iş emrindeki her cümleyle birlikte kullandığı rakamların adresini de verir: hangi araç çağrısı, çıktının hangi alanı. Doğrulayıcı metindeki sayıları çıkarır ve bu alanlardaki değerlerle karşılaştırır. Yuvarlama payı dışında kalan ya da birimi uyuşmayan tek bir sayı iş emrini geri çevirmeye yeter. Yazıyla yazılmış miktarlar da reddedilir, çünkü denetlenemez. İlk rette sorun listesi dil modeline döner; ikinci rette canlı koşu bırakılır ve yedek moda geçilir. Bu adım düz koddur; ikinci bir dil modeline sorulmaz.

Maliyet kalemleri ve toplamlar modelin metninden alınmaz. Sunucu bunları müdahale seçicinin çıktısından doldurur; doğrulayıcı tabloyu o çıktıyla ayrıca karşılaştırır.

## Dört çalışma modu

| Mod | Ne zaman? | Ne yapar? |
|---|---|---|
| `yerel` | Modelimiz bağlı (canlı yazar) ya da bu kanıt için daha önce yazdığı metin var | Araçları kod sabit sırayla çağırır; metni kendi ince ayarlı modelimiz yazar. Hazır metin yalnızca kanıtın tamamı aynıysa kullanılır ve her koşuda yeniden denetlenir |
| `canli` | Yerel model yok ya da yazamadı; API anahtarı ve geçerli başlık var | Claude araçları kendisi seçer |
| `kayit` | Dil modeli çalışmıyor, uygun kayıt var | Önceki gerçek bir koşuyu oynatır |
| `kural` | Kayıt da yok | Aynı araçları sabit sırayla çağırır, dil modeli kullanmaz |

Bir dil modeli süre sınırını aşarsa ya da hata verirse aynı sırayla yedeğe geçilir. Arayüz modu her zaman gösterir; kayıt canlı gibi sunulmaz. Kendi modelimiz herkese açıktır; `X-Demo-Key` şartı yalnızca Claude yedeği içindir ve herkese açık adresten kredi harcanmasını önler.

## Neden böyle?

- **Neden CP-SAT?** Bütçe ve boş motor kapasitesi aynı anda sınırladığında, müdahaleleri birim maliyetine göre sıralamak en iyi kümeyi garanti etmez. Çözücü eniyi sonucu kanıtlar ve bağlayıcı kısıtı bildirir.
- **Neden BM25?** Derlem küçük, sorgular terim ağırlıklı. Sonuç açıklanabilir ve model indirmeden çalışır.
- **Debiyi neden derin öğrenme hesaplamıyor?** Tüy debisinin fiziği biliniyor ve nicel tüy sayısı az. Fizik modeli ile küçük bir kalibrasyon daha denetlenebilir. İnce ayarlı tüy ağı yalnızca sınırı çizer ve ikinci görüş verir.
- **Neden kendi dil modelimiz?** API anahtarı tanımlanmazsa belediye verisi dışarı çıkmaz, internet gerekmez, koşu başına ücret yoktur. Küçük model yalnızca dar bir iş için eğitildi; onun dışındaki her kararı kod verir.
- **Neden tek kapsayıcı, tek işçi?** Koşuların olayları bellekte tutulur. Bu ölçekte kuyruk ya da veritabanı yalnızca arıza noktası ekler.

## Dağıtım

```
tarayıcı ──HTTPS──▶ ters vekil (Caddy) ──▶ 127.0.0.1:8000 ──▶ kapsayıcı (API + arayüz)
```

- Kapsayıcı portu yalnızca `127.0.0.1` adresine açılır; süreç yetkisiz kullanıcıyla çalışır.
- `deploy/yayinla.sh` depoyu `hack` ssh takma adına kopyalar, imajı yeniden derler ve sağlık ucunu yoklar. Sunucudaki `.env` dosyasına dokunmaz. Önizleme: `deploy/yayinla.sh --kuru`.
- `deploy/routes.caddy` Caddy site bloğuna `import` edilir. Ajan akışında sıkıştırma ve tamponlama kapalıdır; olaylar tek tek ulaşır. Değişiklikten sonra `caddy validate`, ardından `systemctl reload caddy`.
- Anahtarlar yalnızca sunucudaki `.env` dosyasındadır. `api/tests/test_repo_hijyeni.py`, depoya adres, anahtar ya da imzalı bağlantı girerse testi düşürür.
