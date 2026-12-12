# Windows'ta model eğitimi: adım adım

Hedef: RTX 5060 Laptop (8 GB) ile `Qwen/Qwen3-4B` modelini ince ayarlamak ve tek bir dosya teslim etmek: `SifirKacak-4B-Q4_K_M.gguf`.

**Kısa yol:** Kurulumu ve modeli daha önce indirdiysen hepsini tek komut yapar: `powershell -ExecutionPolicy Bypass -File C:\sifir-kacak\egitim\dil\BASLAT.ps1`. Aşağısı aynı işin adım adım hâlidir.

Her adım tek komuttur. Bir şey yarıda kalırsa **aynı komutu yeniden çalıştır**; kaldığı yerden sürer. Komut `DURDU:` yazarsa nedeni ve çözümü aynı satırdadır.

## Başlamadan önce

- Şarj adaptörünü tak, üreticinin uygulamasından **Performans** modunu seç.
- Diskte en az **45 GB** boş yer olsun.
- Sana gelen eğitim paketini (zip) `C:\` içine çıkar (sağ tık > Tümünü ayıkla > `C:\`). `C:\sifir-kacak\egitim\dil` klasörü oluşmalı. OneDrive, Masaüstü ve Belgeler klasörlerinden kaçın.
- Oyun, Chrome, Discord, OBS gibi ekran kartını kullanan uygulamaları kapat.
- Eğitim sürerken **kapağı kapatma**. Betik otomatik uykuyu önler ama kapak kapanınca bilgisayar yine uyur.
- Windows Update'i eğitim süresince duraklat (Ayarlar > Windows Update > Güncellemeleri duraklat).

İnternet yalnızca 1. ve 2. adımda gerekir: yaklaşık 3 GB paket ve 8 GB model iner.

## 1. Kurulum

PowerShell aç (Başlat > "PowerShell"), sırayla:

```powershell
cd C:\sifir-kacak
```
```powershell
powershell -ExecutionPolicy Bypass -File egitim\dil\kurulum_windows.ps1
```

Sonunda `KURULUM TAMAM` görmelisin. Sonraki bütün komutlar şu klasörde çalışır:

```powershell
cd C:\sifir-kacak\egitim\dil
```

## 2. Modeli indir

```powershell
.\.venv\Scripts\python.exe indir.py
```

Model başka bir bilgisayarda varsa `model\Qwen3-4B` klasörünü USB ile kopyala, aynı komutu çalıştır: yalnızca eksikler iner ve her dosyanın sha256 değeri denetlenir.

## 3. Deneme (en çok 3 dakika hedeflenir)

```powershell
.\.venv\Scripts\python.exe egit.py --duman
```

Bak:
- `MASKE DENETİMİ` altında "Öğretilen bölüm" yalnızca asistanın yanıtı mı?
- `VRAM denemesi ... sığıyor` yazdı mı?
- Sonda `Deneme başarılı` yazdı mı? Üretilen metin bu aşamada kötü olabilir; model henüz eğitilmedi.

## 4. Eğitim

```powershell
.\.venv\Scripts\python.exe egit.py --saat 4
```

- Eğitim bitince betik kalan üç kontrol noktasına 60 doğrulama örneğini yazdırır, en çok kurala uyanı seçer (birkaç dakika). Sonuç `cikti\egitim\ozet.json` içindeki `kontrol_noktalari` alanındadır.
- `--saat 4` eğitimi yaklaşık dört saate sığdırır. Betik önce hızını ölçer, sonra bitiş saatini yazar. Süre boldaysa `--saat` yazmadan çalıştır (en çok 3 tur).
- Doğrulama kaybı üç ölçüm üst üste iyileşmezse kendiliğinden erken biter; en iyi nokta kullanılır.
- Durdurmak için `Ctrl+C`. Sürdürmek için aynı komut. En fazla son ölçümden sonraki bölüm kaybolur.
- Kayıp eğrisi: `cikti\egitim\kayip.png` ve `kayip.csv`. İki çizgi birlikte iniyorsa iyi. Doğrulama çizgisi yükselirken eğitim çizgisi iniyorsa model ezberliyordur; erken durdurma bunun içindir.
- Veri değiştiyse baştan başlat: `egit.py --sifirdan --saat 4`. Eski çıktı silinmez, `egitim_eski_...` adıyla saklanır.

## 5. Birleştir ve küçült

```powershell
.\.venv\Scripts\python.exe birlestir.py
```

Sırasıyla: adaptörü modele işler, GGUF'a çevirir, Q8_0 ve Q4_K_M üretir, modeli `llama-server` ile açıp iki örnek yanıt yazdırır. Her yanıtın yanında **kaç saniye sürdüğü** yazar; iş emri 20 saniyeyi geçmemeli.

Betiğin yaptığını elle yapmak istersen:

```powershell
.\.venv\Scripts\python.exe araclar\kaynak\convert_hf_to_gguf.py cikti\SifirKacak-4B --outfile ham.gguf --outtype bf16
.\araclar\bin\llama-quantize.exe ham.gguf SifirKacak-4B-Q8_0.gguf Q8_0
.\araclar\bin\llama-quantize.exe ham.gguf SifirKacak-4B-Q4_K_M.gguf Q4_K_M
```

## 6. Ölç: ince ayardan önce ve sonra

Üç koşu gerekir. İkincisi atlanmaz: taban model kuralları bilmeden sınanırsa karşılaştırma adil olmaz.

```powershell
.\.venv\Scripts\python.exe degerlendir.py --taban model\Qwen3-4B --dort-bit --grup 8 --cikti cikti\once.json
```
```powershell
.\.venv\Scripts\python.exe degerlendir.py --taban model\Qwen3-4B --yonerge --dort-bit --grup 4 --cikti cikti\yonergeli.json
```
```powershell
.\.venv\Scripts\python.exe degerlendir.py --taban model\Qwen3-4B --lora cikti\egitim\adaptor --dort-bit --grup 8 --cikti cikti\sonra.json
```
```powershell
.\.venv\Scripts\python.exe degerlendir.py --karsilastir sonuclar\basit_taban.json cikti\once.json cikti\yonergeli.json cikti\sonra.json
```

Sahnede gösterilen iki saha (Seymen, Karabük) eğitimde yoktur; onların gerçek istemleri ayrı dosyadadır ve ayrı raporlanır:

```powershell
.\.venv\Scripts\python.exe degerlendir.py --taban model\Qwen3-4B --lora cikti\egitim\adaptor --dort-bit --veri veri\test_urun.jsonl --cikti cikti\urun.json
```

İnsan değerlendirmesi için 20 metinlik kör form (iki kişi ayrı ayrı doldurur, sonra `--topla`):

```powershell
.\.venv\Scripts\python.exe kor_degerlendirme.py --form cikti\yonergeli.json cikti\sonra.json
```

VRAM hatası alırsan `--grup 2` yaz. Teslim edilen dosyanın kendisini ölçmek için 8. adımdaki sunucuyu aç, ikinci bir pencerede:

```powershell
.\.venv\Scripts\python.exe degerlendir.py --url http://localhost:8080/v1 --cikti cikti\teslim.json
```

## 7. Teslim

Tek dosya: `cikti\teslim\SifirKacak-4B-Q4_K_M.gguf`. sha256 değeri ekrana ve `cikti\teslim\SHA256.txt` dosyasına yazılır. Kopyaladıktan sonra karşı bilgisayarda karşılaştır:

```powershell
Get-FileHash SifirKacak-4B-Q4_K_M.gguf -Algorithm SHA256
```
```bash
shasum -a 256 SifirKacak-4B-Q4_K_M.gguf    # Mac / Linux
```

Sunum için `kayip.png`, `ozet.json`, `once.json`, `yonergeli.json`, `sonra.json`, `urun.json` ve `kor_form.csv` dosyalarını da gönder.

## 8. Modeli çalıştır

```powershell
.\araclar\bin\llama-server.exe -m cikti\teslim\SifirKacak-4B-Q4_K_M.gguf --port 8080 -c 4096 -np 1 --reasoning off
```

`--reasoning off` zorunludur: model düşünme kapalı eğitildi. Açılış günlüğünde NVIDIA kartının adı görünmeli.

## Sorun çıkarsa

| Belirti | Çözüm |
|---|---|
| `NVIDIA sürücüsü eski` | nvidia.com/drivers > RTX 5060 Laptop GPU. En az 572.61. Kurduktan sonra yeniden başlat |
| `Boş VRAM ... GB` | Görev Yöneticisi > Ayrıntılar > sütunlara "Ayrılmış GPU belleği" ekle, çok kullanan uygulamayı kapat |
| `torch'un ekran kartı desteği olmayan sürümü` | `.venv` klasörünü sil, 1. adımı yeniden çalıştır |
| Eğitim tahminden çok yavaş | Pil/sessiz mod kapalı mı bak. Görev Yöneticisi > Performans > GPU'da "Paylaşılan GPU belleği" artıyorsa başka uygulamaları kapat |
| `VRAM doldu` | Uygulamaları kapat, aynı komutu çalıştır |
| `Kayıp sayı olmaktan çıktı` | `egit.py --sifirdan --ogrenme-hizi 1e-4` |
| Paket indirme kopuyor | Telefondan internet paylaş, 1. adımı yeniden çalıştır |
| Antivirüs `llama-server.exe` dosyasını engelliyor | Dosya resmî llama.cpp sürümünden iner ve sha256 ile denetlenir; güvenmiyorsan engeli kaldırma, ekibe haber ver |

## Ne kuruldu?

Her şey `egitim\dil` altındadır: `.venv` (paketler), `model` (taban model), `araclar` (llama.cpp), `cikti` (sonuçlar). Bu klasörleri silmek kurulumu geri alır. Yalnızca Python 3.12 bilgisayara ayrıca kurulur.

| Parça | Sürüm | Neden |
|---|---|---|
| Python | 3.12 | bütün paketlerin Windows sürümü var |
| torch | 2.11.0 + CUDA 12.8 | RTX 50 serisini destekleyen en düşük sürücü şartı (572.61) |
| transformers / peft / bitsandbytes | 5.27.1 / 0.22.0 / 0.51.0 | QLoRA |
| llama.cpp | v1.1.1 (b12977), Vulkan | GGUF; ayrıca CUDA kurulumu istemez |

Eğitim ayarı: nf4 4 bit, LoRA r=16, alpha=32, öğrenme hızı 2e-4 (kosinüs), etkin yığın 16, en çok 3 tur, tohum 2053. Kayıp yalnızca asistan yanıtında hesaplanır.
