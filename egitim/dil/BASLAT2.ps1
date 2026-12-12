# SIFIR KAÇAK dil modeli, ikinci eğitim: modele soruya cevap vermeyi öğretir (yaklaşık 75 dakika).
#   powershell -ExecutionPolicy Bypass -File C:\sifir-kacak\egitim\dil\BASLAT2.ps1
# İlk eğitimin çıktısı (cikti\egitim, cikti\teslim) değişmez. Yarıda kalırsa aynı komut kaldığı yerden sürer.
param([double]$Saat = 0.75)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"
$env:USE_HUB_KERNELS = "NO"
Set-Location $PSScriptRoot

function Adim($metin) { Write-Host ""; Write-Host "== $metin" -ForegroundColor Cyan }
function Dur($metin) { Write-Host ""; Write-Host "DURDU: $metin" -ForegroundColor Red; exit 1 }

Adim "1/5 Python ortamı"
$Python = @("$PSScriptRoot\.venv", "C:\model\.venv") |
    ForEach-Object { "$_\Scripts\python.exe" } | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Python) { Dur "Kurulum klasörü bulunamadı. Önce: powershell -ExecutionPolicy Bypass -File kurulum_windows.ps1" }
Write-Host "   $Python"
& $Python -m pip install --quiet --disable-pip-version-check matplotlib psutil sentencepiece pydantic
if ($LASTEXITCODE -ne 0) { Dur "Küçük paketler kurulamadı. İnternet bağlantısını denetleyip aynı komutu yeniden çalıştır." }

# İlk eğitimin sonucu; klasör yoksa aynı ağırlıkları taşıyan kontrol noktası kullanılır.
$Adaptor = @("cikti\egitim\adaptor", "cikti\egitim\checkpoint-546") | Where-Object { Test-Path "$PSScriptRoot\$_\adapter_model.safetensors" } | Select-Object -First 1
if (-not $Adaptor) { Dur "İlk eğitimin sonucu (cikti\egitim\adaptor) bulunamadı. Klasörü silmediysen bu ekranın görüntüsünü Gökay'a at." }
Write-Host "   Başlangıç: $Adaptor"
foreach ($Klasor in @("model\Qwen3-4B", "araclar\bin", "araclar\kaynak")) {
    if (-not (Test-Path "$PSScriptRoot\$Klasor")) { Dur "$Klasor klasörü yok. Bu ekranın görüntüsünü Gökay'a at." }
}
$Bos = (Get-PSDrive (Split-Path $PSScriptRoot -Qualifier).TrimEnd(":")).Free / 1GB
$Gerekli = if (Test-Path "$PSScriptRoot\cikti\teslim2\SHA256.txt") { 2 } elseif (Test-Path "$PSScriptRoot\cikti\egitim_ek\ozet.json") { 25 } else { 28 }
if ($Bos -lt $Gerekli) { Dur ("Diskte {0:N0} GB boş yer var, en az {1} GB gerekli. cikti\SifirKacak-4B klasörünü silebilirsin (yeniden üretilebilir, yaklaşık 8 GB). cikti\egitim ve cikti\teslim klasörlerini SİLME." -f $Bos, $Gerekli) }
Write-Host ("   Boş disk: {0:N0} GB" -f $Bos)
if (-not (Test-Path "$PSScriptRoot\veri\egitim_ek.jsonl")) { Dur "Yeni veri dosyaları yok. Zip dosyası C:\ içine açılmamış; Gökay'ın gönderdiği satırı yeniden yapıştır." }

$Sayac = [System.Diagnostics.Stopwatch]::StartNew()
Adim "2/5 Eğitim (en çok $([int]($Saat * 60)) dakika). Kapağı kapatma, şarjda bırak."
& $Python egit.py --ek --adaptor $Adaptor --saat $Saat
if ($LASTEXITCODE -ne 0) { Dur "Eğitim durdu. Yukarıdaki nedeni okuyup aynı komutu yeniden çalıştır; kaldığı yerden sürer." }

Adim "3/5 Birleştirme ve küçültme"
& $Python birlestir.py --ek
if ($LASTEXITCODE -ne 0) { Dur "Birleştirme tamamlanmadı. Aynı komutu yeniden çalıştır; eğitim tekrarlanmaz." }

Adim "4/5 Sınav (yaklaşık 12 dakika). Model dosyası hazır; istersen bu sırada teslim2 klasörünü USB'ye kopyala."
$Ortak = @("--taban", "model\Qwen3-4B", "--lora", "cikti\egitim_ek\adaptor", "--dort-bit", "--grup", "8")
& $Python degerlendir.py @Ortak --veri veri\test_cevap.jsonl --cikti cikti\cevap.json
& $Python degerlendir.py @Ortak --veri veri\test_cevap_urun.jsonl --cikti cikti\cevap_urun.json
& $Python degerlendir.py @Ortak --ilk 100 --cikti cikti\sonra2.json

Adim "5/5 Bitti ($([int]$Sayac.Elapsed.TotalMinutes) dakika)"
Get-ChildItem "$PSScriptRoot\cikti\teslim2" -Filter "*Q4_K_M.gguf" | ForEach-Object { Write-Host ("   {0}  {1:N1} GB" -f $_.FullName, ($_.Length / 1GB)) -ForegroundColor Green }
Write-Host "   Gökay'a 'bitti' yaz. USB'ye: teslim2 klasöründeki Q4 dosyası ve SHA256.txt; cikti klasöründeki cevap.json, cevap_urun.json, sonra2.json; cikti\egitim_ek içindeki ozet.json ve kayip.png."
