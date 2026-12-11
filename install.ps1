# =============================================================================
# Fluxo - yangi kompyuterga o'rnatish (bazani NOLDAN yaratadi)
#
# Ishga tushirish (PowerShell'ni ADMINISTRATOR sifatida oching):
#   powershell -ExecutionPolicy Bypass -File C:\Fluxo\install.ps1
#
# Skript:
#   1. Python 3.12 ni o'rnatadi (yo'q bo'lsa);
#   2. PostgreSQL 18 ni o'rnatadi (yo'q bo'lsa) - postgres parolini siz berasiz;
#   3. Python kutubxonalarini o'rnatadi (api/requirements.txt);
#   4. api/install_db.py ni chaqiradi: baza, jadvallar, ilova foydalanuvchisi,
#      api/.env, migratsiyalar va birinchi administrator.
#
# Ma'lumotlar (neftbaza, rezervuar, nomenklatura...) ko'chirilMAYDI -
# administrator tizimga kirib, spravochniklar orqali kiritadi.
# Fayl ataylab faqat ASCII belgilarda: Windows PowerShell 5 boshqasini buzadi.
# =============================================================================

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
$ApiDir = Join-Path $Root "api"

function Step($text) { Write-Host ""; Write-Host ">> $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host ""; Write-Host "XATO: $text" -ForegroundColor Red; exit 1 }

function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                [Environment]::GetEnvironmentVariable("Path", "User")
}

function Test-RealPython {
    # Windows Store'ning "python" yorlig'i haqiqiy Python emas - versiyasini tekshiramiz
    try { $v = & python --version 2>&1; return ($v -match "^Python 3\.(1[0-9])") } catch { return $false }
}

Write-Host "============================================================"
Write-Host " Fluxo: yangi kompyuterga o'rnatish"
Write-Host "============================================================"

# --- 0. Tekshiruvlar -------------------------------------------------------
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
           ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Fail "PowerShell'ni ADMINISTRATOR sifatida oching (Start -> PowerShell -> o'ng tugma -> Run as administrator) va qayta ishga tushiring."
}
if (-not (Test-Path (Join-Path $ApiDir "install_db.py"))) {
    Fail "api\install_db.py topilmadi. Skript Fluxo papkasining ichida turishi kerak."
}
if (Test-Path (Join-Path $ApiDir ".env")) {
    Fail "api\.env allaqachon bor - Fluxo bu kompyuterda o'rnatilgan. Hech narsa o'zgarmadi."
}
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    Fail "winget topilmadi. Microsoft Store'dan 'App Installer' ni o'rnating yoki Windows'ni yangilang."
}

# ZIP orqali yuklangan fayllar "internetdan olingan" deb bloklanadi - blokni olamiz
Get-ChildItem -Path $Root -Recurse -File | Unblock-File

# --- 1. Python -------------------------------------------------------------
Step "Python tekshirilmoqda"
Refresh-Path
if (Test-RealPython) {
    Write-Host "   Python bor: $(& python --version 2>&1)"
} else {
    Write-Host "   Python o'rnatilmoqda (bir necha daqiqa)..."
    winget install --id Python.Python.3.12 --exact --silent `
        --accept-source-agreements --accept-package-agreements `
        --override "/quiet InstallAllUsers=1 PrependPath=1 Include_launcher=1"
    Refresh-Path
    if (-not (Test-RealPython)) {
        Fail "Python o'rnatilmadi. Ekrandagi xatoni skrinshot qilib yuboring."
    }
    Write-Host "   Python o'rnatildi: $(& python --version 2>&1)"
}

# --- 2. PostgreSQL ---------------------------------------------------------
Step "PostgreSQL tekshirilmoqda"
$pgService = Get-Service -Name "postgresql*" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($pgService) {
    Write-Host "   PostgreSQL bor: $($pgService.DisplayName)"
    if ($pgService.Status -ne "Running") {
        Write-Host "   Xizmat ishga tushirilmoqda..."
        Start-Service $pgService.Name
    }
    Write-Host "   Keyingi qadamda uning 'postgres' parolini kiritasiz."
} else {
    Write-Host "   PostgreSQL o'rnatiladi. 'postgres' administratori uchun parol o'ylab toping"
    Write-Host "   (kamida 8 belgi, bo'sh joy va qo'shtirnoqsiz). Uni YOZIB QO'YING."
    while ($true) {
        $p1 = [System.Net.NetworkCredential]::new("", (Read-Host "   postgres paroli" -AsSecureString)).Password
        $p2 = [System.Net.NetworkCredential]::new("", (Read-Host "   Takrorlang" -AsSecureString)).Password
        if ($p1.Length -lt 8)          { Write-Host "   Kamida 8 belgi bo'lsin." -ForegroundColor Yellow; continue }
        if ($p1 -match '[\s"''`]')     { Write-Host "   Bo'sh joy va qo'shtirnoq ishlatmang." -ForegroundColor Yellow; continue }
        if ($p1 -ne $p2)               { Write-Host "   Parollar mos kelmadi." -ForegroundColor Yellow; continue }
        break
    }
    Write-Host "   PostgreSQL o'rnatilmoqda (5-10 daqiqa, oyna yopilmasin)..."
    $override = "--mode unattended --unattendedmodeui none --superpassword $p1 --serverport 5432"
    $installed = $false
    foreach ($ver in @("18", "17")) {
        winget install --id "PostgreSQL.PostgreSQL.$ver" --exact --silent `
            --accept-source-agreements --accept-package-agreements --override $override
        if ($LASTEXITCODE -eq 0) { $installed = $true; break }
        Write-Host "   PostgreSQL $ver o'rnatilmadi, boshqa versiya sinab ko'rilmoqda..." -ForegroundColor Yellow
    }
    if (-not $installed) { Fail "PostgreSQL o'rnatilmadi. Ekrandagi xatoni skrinshot qilib yuboring." }
    Start-Sleep -Seconds 5
    $pgService = Get-Service -Name "postgresql*" -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $pgService -or $pgService.Status -ne "Running") {
        Fail "PostgreSQL xizmati ishga tushmadi. Kompyuterni qayta yoqib, skriptni qayta ishga tushiring."
    }
    $env:FLUXO_PG_USER = "postgres"
    $env:FLUXO_PG_PASSWORD = $p1
    Write-Host "   PostgreSQL o'rnatildi: $($pgService.DisplayName)"
}

# --- 3. Python kutubxonalari ----------------------------------------------
Step "Python kutubxonalari o'rnatilmoqda"
& python -m pip install --upgrade pip --quiet
& python -m pip install -r (Join-Path $ApiDir "requirements.txt") --quiet
if ($LASTEXITCODE -ne 0) { Fail "Kutubxonalar o'rnatilmadi. Internet ulanishini tekshiring." }

# --- 4. Baza ---------------------------------------------------------------
Step "Baza yaratilmoqda"
Push-Location $ApiDir
try {
    & python install_db.py
    $code = $LASTEXITCODE
} finally {
    Pop-Location
    Remove-Item Env:FLUXO_PG_PASSWORD -ErrorAction SilentlyContinue
}
if ($code -ne 0) { Fail "Baza yaratilmadi (yuqoridagi xabarni o'qing)." }

# start.ps1 keyinchalik oddiy ".\start.ps1" bilan ishga tushishi uchun
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " O'RNATISH TUGADI." -ForegroundColor Green
Write-Host " Serverni ishga tushirish (oddiy PowerShell'da):"
Write-Host "    cd $ApiDir"
Write-Host "    .\start.ps1"
Write-Host " Brauzerda: http://localhost:8000/proto"
Write-Host "============================================================" -ForegroundColor Green
