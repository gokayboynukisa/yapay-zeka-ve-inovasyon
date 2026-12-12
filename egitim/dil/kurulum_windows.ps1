# SIFIR KAÇAK dil modeli eğitimi: Windows kurulumu.
# Çalıştırma (depo klasöründe):
#   powershell -ExecutionPolicy Bypass -File egitim\dil\kurulum_windows.ps1
# Yeniden çalıştırmak güvenlidir; tamamlanan adımlar atlanır.

$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = "1"
$Klasor = $PSScriptRoot
$Venv = Join-Path $Klasor ".venv"
$VenvPython = Join-Path $Venv "Scripts\python.exe"
$Gereksinim = Join-Path $Klasor "gereksinim_gpu.txt"
$Damga = Join-Path $Venv "kurulum_tamam.txt"

function Adim($metin) { Write-Host ""; Write-Host "== $metin" -ForegroundColor Cyan }
function Tamam($metin) { Write-Host "   $metin" -ForegroundColor Green }
function Dur($metin) {
    Write-Host ""
    Write-Host "DURDU: $metin" -ForegroundColor Red
    Write-Host ""
    exit 1
}

Adim "1/5 Ekran kartı ve sürücü"
$Smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if (-not $Smi) {
    Dur "NVIDIA sürücüsü bulunamadı. nvidia.com/drivers adresinden RTX 5060 Laptop sürücüsünü kur, bilgisayarı yeniden başlat, bu komutu tekrar çalıştır."
}
$Satir = (& nvidia-smi "--query-gpu=name,driver_version,memory.total" "--format=csv,noheader,nounits") | Select-Object -First 1
if ($LASTEXITCODE -ne 0 -or -not $Satir) {
    Dur "nvidia-smi yanıt vermedi. Bilgisayarı yeniden başlat; sürerse sürücüyü yeniden kur."
}
$Parca = $Satir.Split(",") | ForEach-Object { $_.Trim() }
$Surucu = [version]$Parca[1]
if ($Surucu -lt [version]"572.61") {
    Dur "NVIDIA sürücüsü eski ($($Parca[1])). En az 572.61 gerekli. nvidia.com/drivers adresinden güncelle ve bilgisayarı yeniden başlat."
}
Tamam "$($Parca[0]) · sürücü $($Parca[1]) · $($Parca[2]) MB VRAM"

Adim "2/5 Disk ve güç"
$Surucuharfi = (Get-Item $Klasor).PSDrive
$BosGB = [math]::Round($Surucuharfi.Free / 1gb)
$Gerekli = 45
if (Test-Path $Damga) { $Gerekli = 25 }
if ($BosGB -lt $Gerekli) {
    Dur "$($Surucuharfi.Name): diskinde $BosGB GB boş yer var, $Gerekli GB gerekli. Yer aç ya da depoyu başka bir diske taşı."
}
Tamam "$BosGB GB boş"
$Pil = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1
if ($Pil -and $Pil.BatteryStatus -eq 1) {
    Write-Host "   UYARI: Bilgisayar pilden çalışıyor. Eğitime başlamadan önce şarj adaptörünü tak." -ForegroundColor Yellow
}
if ($Klasor -match "OneDrive") {
    Write-Host "   UYARI: Depo OneDrive klasöründe. Eşitleme eğitim dosyalarını kilitleyebilir; depoyu C:\sifir-kacak gibi bir klasöre taşıman iyi olur." -ForegroundColor Yellow
}

Adim "3/5 Python 3.12"
function Python312Bul {
    $Py = Get-Command py -ErrorAction SilentlyContinue
    if ($Py) {
        $Yol = & py -3.12 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $Yol) { return ($Yol | Select-Object -Last 1).Trim() }
    }
    foreach ($Yol in @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe", "$env:ProgramFiles\Python312\python.exe")) {
        if (Test-Path $Yol) { return $Yol }
    }
    return $null
}
$Python = Python312Bul
if (-not $Python) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Dur "Python 3.12 ve winget yok. python.org/downloads adresinden Python 3.12 (64 bit) kur, sonra bu komutu tekrar çalıştır."
    }
    Write-Host "   Python 3.12 kuruluyor (winget)..."
    & winget install --exact --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
    $Python = Python312Bul
    if (-not $Python) { Dur "Python 3.12 kurulamadı. python.org/downloads adresinden elle kur, yeni bir PowerShell penceresi açıp tekrar dene." }
}
Tamam $Python

Adim "4/5 Paketler (ilk seferde yaklaşık 3 GB iner)"
if (-not (Test-Path $VenvPython)) {
    & $Python -m venv $Venv
    if ($LASTEXITCODE -ne 0) { Dur "Sanal ortam kurulamadı: $Venv klasörünü sil ve yeniden dene." }
}
$Ozet = (Get-FileHash $Gereksinim -Algorithm SHA256).Hash
if ((Test-Path $Damga) -and ((Get-Content $Damga -First 1) -eq $Ozet)) {
    Tamam "Zaten kurulu"
} else {
    $Oldu = $false
    foreach ($Deneme in 1..3) {
        & $VenvPython -m pip install --disable-pip-version-check --timeout 60 --retries 10 -r $Gereksinim
        if ($LASTEXITCODE -eq 0) { $Oldu = $true; break }
        Write-Host "   $Deneme. deneme olmadı, yeniden deneniyor. İnen paketler yeniden inmez." -ForegroundColor Yellow
        Start-Sleep -Seconds 5
    }
    if (-not $Oldu) { Dur "Paketler kurulamadı. İnternet bağlantısını denetle (gerekirse telefondan paylaş) ve komutu tekrar çalıştır." }
    Set-Content -Path $Damga -Value $Ozet
    Tamam "Paketler kuruldu"
}

Adim "5/5 Ekran kartı denemesi"
& $VenvPython (Join-Path $Klasor "egit.py") --kontrol --zorla
if ($LASTEXITCODE -ne 0) { Dur "Yukarıdaki iletiyi uygula ve komutu tekrar çalıştır." }

Write-Host ""
Write-Host "KURULUM TAMAM. Sıradaki komutlar:" -ForegroundColor Green
Write-Host "  cd `"$Klasor`""
Write-Host "  .\.venv\Scripts\python.exe indir.py"
Write-Host ""
