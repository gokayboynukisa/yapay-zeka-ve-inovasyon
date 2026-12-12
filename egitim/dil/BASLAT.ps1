# SIFIR KAÇAK dil modeli: denetim, deneme, eğitim ve birleştirme tek komutta.
#   powershell -ExecutionPolicy Bypass -File C:\sifir-kacak\egitim\dil\BASLAT.ps1
# Yarıda kalırsa aynı komut kaldığı yerden sürer.
param([double]$Saat = 3)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"
$env:USE_HUB_KERNELS = "NO"
Set-Location $PSScriptRoot

function Adim($metin) { Write-Host ""; Write-Host "== $metin" -ForegroundColor Cyan }
function Dur($metin) { Write-Host ""; Write-Host "DURDU: $metin" -ForegroundColor Red; exit 1 }

Adim "1/7 Python ortamı"
$Python = @("$PSScriptRoot\.venv", "C:\model\.venv") |
    ForEach-Object { "$_\Scripts\python.exe" } | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Python) { Dur "Kurulum klasörü bulunamadı. Önce: powershell -ExecutionPolicy Bypass -File kurulum_windows.ps1" }
Write-Host "   $Python"
& $Python -m pip install --quiet --disable-pip-version-check matplotlib psutil sentencepiece pydantic
if ($LASTEXITCODE -ne 0) { Dur "Küçük paketler kurulamadı. İnternet bağlantısını denetleyip aynı komutu yeniden çalıştır." }

Adim "2/7 Model dosyaları"
$Hedef = "$PSScriptRoot\model\Qwen3-4B"
if (-not (Test-Path $Hedef)) {
    $Kaynak = "C:\model\qwen3-4b" | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($Kaynak) {
        New-Item -ItemType Directory -Force "$PSScriptRoot\model" | Out-Null
        Move-Item $Kaynak $Hedef
        Write-Host "   $Kaynak buraya taşındı"
    }
}
& $Python indir.py
if ($LASTEXITCODE -ne 0) { Dur "Model dosyaları tamamlanamadı. Yukarıdaki nedeni okuyup aynı komutu yeniden çalıştır." }

if (-not (Test-Path "$PSScriptRoot\cikti\egitim")) {
    Adim "3/7 Kısa deneme (birkaç dakika)"
    & $Python egit.py --duman
    if ($LASTEXITCODE -ne 0) { Dur "Deneme geçmedi. Bu ekranın görüntüsünü Gökay'a at." }
}

Adim "4/7 Eğitim (en çok $Saat saat). Kapağı kapatma, şarjda bırak."
& $Python egit.py --saat $Saat
if ($LASTEXITCODE -ne 0) { Dur "Eğitim durdu. Yukarıdaki nedeni okuyup aynı komutu yeniden çalıştır; kaldığı yerden sürer." }

Adim "5/7 Birleştirme ve küçültme"
& $Python birlestir.py
if ($LASTEXITCODE -ne 0) { Dur "Birleştirme tamamlanmadı. Aynı komutu yeniden çalıştır; eğitim tekrarlanmaz." }

Adim "6/7 Sınav: ince ayarlı model ve ham model aynı sorularda (yaklaşık yarım saat)"
& $Python degerlendir.py --taban model\Qwen3-4B --lora cikti\egitim\adaptor --dort-bit --grup 8 --cikti cikti\sonra.json
& $Python degerlendir.py --taban model\Qwen3-4B --yonerge --dort-bit --grup 4 --cikti cikti\once_yonergeli.json

Adim "7/7 Bitti"
Get-ChildItem "$PSScriptRoot\cikti" -Recurse -Filter "*Q4_K_M.gguf" | ForEach-Object { Write-Host ("   {0}  {1:N1} GB" -f $_.FullName, ($_.Length / 1GB)) -ForegroundColor Green }
Write-Host "   Gökay'a 'eğitim bitti' yaz; bu ekranın görüntüsünü ve cikti klasöründeki .json dosyalarını gönder."
