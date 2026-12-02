# Fluxo serverini ishga tushiradi.
#
# Ishlatish (api papkasida):  .\start.ps1
#
# Maxfiy ma'lumotlar (JWT kaliti va baza paroli) .env faylida saqlanadi.
# Bu fayl .gitignore ro'yxatida, ya'ni GitHub'ga yuborilmaydi.
# Birinchi ishga tushirishda skript kalitni o'zi yaratadi va baza parolini so'raydi.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$envFile = Join-Path $PSScriptRoot ".env"

if (-not (Test-Path $envFile)) {
    Write-Host "Birinchi ishga tushirish: sozlamalar yaratilmoqda" -ForegroundColor Yellow

    $secret = python -c "import secrets; print(secrets.token_urlsafe(48))"
    if (-not $secret) { throw "Kalit yaratilmadi. Python o'rnatilganini tekshiring" }

    $securePassword = Read-Host "neftbaza_app foydalanuvchisining paroli" -AsSecureString
    $password = [System.Net.NetworkCredential]::new("", $securePassword).Password
    if (-not $password) { throw "Parol kiritilmadi" }

    @(
        "JWT_SECRET=$secret",
        "DATABASE_URL=postgresql+asyncpg://neftbaza_app:$password@localhost:5432/neftbaza"
    ) | Set-Content -Path $envFile -Encoding UTF8

    Write-Host ".env fayli yaratildi (GitHub'ga yuborilmaydi)" -ForegroundColor Green
}

# .env faylini o'qib, muhit o'zgaruvchilariga yozamiz
Get-Content $envFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#")) {
        $name, $value = $line -split "=", 2
        Set-Item -Path "Env:$name" -Value $value
    }
}

Write-Host ""
Write-Host "Operator oynasi: http://localhost:8000/app/" -ForegroundColor Cyan
Write-Host "API hujjatlari:  http://localhost:8000/docs" -ForegroundColor Cyan
Write-Host "To'xtatish: Ctrl+C"
Write-Host ""

uvicorn main:app --reload
