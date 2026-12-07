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

# Migratsiyalar uchun imtiyozli ulanish: .env da yo'q bo'lsa, bir marta so'raymiz.
# Sabab: jadval tuzilishini o'zgartirish huquqi neftbaza_app da yo'q (va kerak emas).
if (-not (Select-String -Path $envFile -Pattern "^MIGRATION_DATABASE_URL=" -Quiet)) {
    Write-Host "Migratsiyalar uchun imtiyozli foydalanuvchi kerak" -ForegroundColor Yellow
    $pgUser = Read-Host "PostgreSQL administratori (Enter = postgres)"
    if (-not $pgUser) { $pgUser = "postgres" }
    $pgSecure = Read-Host "$pgUser foydalanuvchisining paroli" -AsSecureString
    $pgPassword = [System.Net.NetworkCredential]::new("", $pgSecure).Password
    if (-not $pgPassword) { throw "Parol kiritilmadi" }
    Add-Content -Path $envFile -Encoding UTF8 -Value `
        "MIGRATION_DATABASE_URL=postgresql+asyncpg://${pgUser}:${pgPassword}@localhost:5432/neftbaza"
    Write-Host ".env yangilandi" -ForegroundColor Green
}

# .env faylini o'qib, muhit o'zgaruvchilariga yozamiz
Get-Content $envFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#")) {
        $name, $value = $line -split "=", 2
        Set-Item -Path "Env:$name" -Value $value
    }
}

# Baza sxemasini oxirgi holatga keltiramiz (yangi migratsiyalar bo'lsa, qo'llanadi)
Write-Host "Baza migratsiyalari tekshirilmoqda..." -ForegroundColor DarkGray
alembic upgrade head
if ($LASTEXITCODE -ne 0) { throw "Migratsiya bajarilmadi. Baza ishlayaptimi?" }

Write-Host ""
Write-Host "Fluxo:           http://localhost:8000/proto" -ForegroundColor Cyan
Write-Host "API hujjatlari:  http://localhost:8000/docs" -ForegroundColor Cyan
Write-Host "To'xtatish: Ctrl+C"
Write-Host ""

uvicorn main:app --reload
