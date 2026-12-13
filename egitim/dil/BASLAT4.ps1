# SIFIR KAÇAK dil modeli, dördüncü eğitim: üçüncü modelin hâlâ yanıldığı soru türlerini düşük öğrenme hızıyla bir tur daha öğretir.
#   powershell -ExecutionPolicy Bypass -File C:\sifir-kacak\egitim\dil\BASLAT4.ps1
# Eğitim -Bitis saatinde (varsayılan 11:00) biter; birleştirme ve küçültme birkaç dakika daha sürer.
# Önceki eğitimlerin çıktıları (cikti, cikti3) değişmez; her şey cikti4 klasörüne yazılır.
# Yarıda kalırsa aynı komut kaldığı yerden sürer.
param([string]$Bitis = "11:00")

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"
$env:USE_HUB_KERNELS = "NO"
Set-Location $PSScriptRoot
$Inv = [System.Globalization.CultureInfo]::InvariantCulture

function Adim($metin) { Write-Host ""; Write-Host "== $metin" -ForegroundColor Cyan }
function Dur($metin) { Write-Host ""; Write-Host "DURDU: $metin" -ForegroundColor Red; exit 1 }
function BosGB { (Get-PSDrive (Split-Path $PSScriptRoot -Qualifier).TrimEnd(":")).Free / 1GB }

Adim "1/5 Hazırlık"
$Python = @("$PSScriptRoot\.venv", "C:\model\.venv") |
    ForEach-Object { "$_\Scripts\python.exe" } | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Python) { Dur "Python ortamı bulunamadı. Bu ekranın görüntüsünü Gökay'a at." }
Write-Host "   $Python"
$Adaptor = "cikti3\egitim_ek\adaptor"
if (-not (Test-Path "$PSScriptRoot\$Adaptor\adapter_model.safetensors")) { Dur "Üçüncü eğitimin sonucu ($Adaptor) bulunamadı. Bu ekranın görüntüsünü Gökay'a at." }
Write-Host "   Başlangıç: $Adaptor (üçüncü model)"
foreach ($Yol in @("model\Qwen3-4B", "araclar\bin", "araclar\kaynak", "veri4\egitim_ek.jsonl", "veri4\dogrulama_ek.jsonl")) {
    if (-not (Test-Path "$PSScriptRoot\$Yol")) { Dur "$Yol yok. Zip C:\ içine açılmamış olabilir; bu ekranın görüntüsünü Gökay'a at." }
}
$Hazir = Test-Path "$PSScriptRoot\cikti4\teslim4\SHA256.txt"
$Gerekli = if ($Hazir) { 1 } else { 26 }
if ((BosGB) -lt $Gerekli) {
    Write-Host ("   Diskte {0:N0} GB boş yer var, en az {1} GB gerekli." -f (BosGB), $Gerekli) -ForegroundColor Yellow
    $Ara = @("cikti\SifirKacak-4B", "cikti\SifirKacak-4B-v2", "cikti3\SifirKacak-4B-v3") | Where-Object { Test-Path "$PSScriptRoot\$_" }
    if ($Ara) {
        Write-Host "   Şu birleştirilmiş ara klasörler yeniden üretilebilir; model dosyaları (teslim, teslim2, teslim3) ve eğitimler korunur:"
        $Ara | ForEach-Object { Write-Host "     $_" }
        if ((Read-Host "   Silinsin mi? E / H") -match "^[EeYy]") {
            $Ara | ForEach-Object { Remove-Item -Recurse -Force "$PSScriptRoot\$_" }
        }
    }
    if ((BosGB) -lt $Gerekli) { Dur ("Diskte yer yok ({0:N0} GB). Bu ekranın görüntüsünü Gökay'a at." -f (BosGB)) }
}
Write-Host ("   Boş disk: {0:N0} GB" -f (BosGB))

$Son = [datetime]::ParseExact($Bitis, "HH:mm", $Inv)
$Dakika = ($Son - (Get-Date)).TotalMinutes - 4  # model yükleme ve hız ölçümü payı
$Saat = [math]::Round([math]::Max(0.25, [math]::Min(0.75, $Dakika / 60)), 2)
if ($Dakika -lt 15) { Write-Host "   Bitiş saatine az kaldı; yine de en az 15 dakika eğitilecek." -ForegroundColor Yellow }

Adim ("2/5 Eğitim (en çok {0} dakika, bitiş yaklaşık {1}). Kapağı kapatma, şarjda bırak, oyun açma." -f [int]($Saat * 60), $Bitis)
& $Python egit.py --ek --adaptor $Adaptor --veri veri4 --cikti cikti4 --ogrenme-hizi 5e-05 --saat $Saat.ToString($Inv)
if ($LASTEXITCODE -ne 0) { Dur "Eğitim durdu. Yukarıdaki nedeni okuyup aynı komutu yeniden çalıştır; kaldığı yerden sürer." }

if (-not $Hazir) {
    Adim "3/5 Birleştirme ve küçültme (birkaç dakika)"
    & $Python birlestir.py --ek --adaptor cikti4\egitim_ek\adaptor --cikti cikti4 --surum 4
    if ($LASTEXITCODE -ne 0) { Dur "Birleştirme tamamlanmadı. Aynı komutu yeniden çalıştır; eğitim tekrarlanmaz." }
}

Adim "4/5 MODEL HAZIR: şimdi yükle"
Get-ChildItem "$PSScriptRoot\cikti4\teslim4" | Where-Object { $_.Name -match 'Q4.K.M\.gguf$' -or $_.Name -eq "SHA256.txt" } |
    ForEach-Object { Write-Host ("   {0}  {1:N2} GB" -f $_.FullName, ($_.Length / 1GB)) -ForegroundColor Green }
Write-Host "   Bu iki dosyayı ŞİMDİ depolama sitesine yükle ve Gökay'a haber ver. Q8 olanı gerekmez." -ForegroundColor Green
Write-Host "   Yükleme sürerken bu pencere sınavı çalıştırır; pencereyi kapatma."

Adim "5/5 Sınav (yaklaşık 12 dakika)"
$Ortak = @("--taban", "model\Qwen3-4B", "--lora", "cikti4\egitim_ek\adaptor", "--dort-bit", "--grup", "8")
& $Python degerlendir.py @Ortak --veri veri\test_cevap_urun.jsonl --cikti cikti4\cevap_urun.json
& $Python degerlendir.py @Ortak --veri veri\test_cevap.jsonl --cikti cikti4\cevap.json
& $Python degerlendir.py @Ortak --ilk 100 --cikti cikti4\sonra4.json

Adim "Bitti"
Write-Host "   Gökay'a 'bitti' yaz. Gönder: cikti4 klasöründeki üç json dosyası, cikti4 içindeki egitim ek klasöründen ozet.json ve kayip.png." -ForegroundColor Green
