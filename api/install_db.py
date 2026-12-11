"""Yangi kompyuterda Fluxo bazasini NOLDAN yaratadi.

install.ps1 chaqiradi; qo'lda ham ishlatsa bo'ladi (api papkasida):
    python install_db.py

Bajariladigan ishlar:
  1. neftbaza bazasini yaratadi (bunday baza bo'lsa — TO'XTAYDI, hech narsaga tegmaydi);
  2. database/schema.sql — jadvallar, triggerlar, funksiyalar;
  3. neftbaza_app — ilovaning cheklangan foydalanuvchisi va uning huquqlari;
  4. rollar: admin, operator (guest — migratsiya qo'shadi);
  5. api/.env — JWT kaliti va ulanish satrlari (fayl bor bo'lsa — TO'XTAYDI);
  6. alembic upgrade head — barcha migratsiyalar;
  7. birinchi administrator (login va parolni siz kiritasiz).

Neftbaza, rezervuar, nomenklatura va boshqa foydalanuvchilar yaratilMAYDI —
ularni administrator tizimga kirib, spravochniklar orqali kiritadi.
"""
import asyncio
import getpass
import os
import pathlib
import secrets
import subprocess
import sys
from urllib.parse import quote

import asyncpg
import bcrypt

API_DIR = pathlib.Path(__file__).resolve().parent
REPO_DIR = API_DIR.parent
SCHEMA_SQL = REPO_DIR / "database" / "schema.sql"
ENV_FILE = API_DIR / ".env"
APP_ROLE = "neftbaza_app"          # migratsiyalar shu nomga huquq beradi — o'zgartirilmaydi
PASSWORD_MIN = 8


def ask(prompt: str, default: str = "") -> str:
    value = input(f"{prompt}{f' (Enter = {default})' if default else ''}: ").strip()
    return value or default


def ask_password(prompt: str, min_len: int = 1) -> str:
    while True:
        first = getpass.getpass(f"{prompt}: ")
        if len(first) < min_len:
            print(f"   Kamida {min_len} belgi bo'lishi kerak.")
            continue
        if min_len > 1 and getpass.getpass("   Takrorlang: ") != first:
            print("   Parollar mos kelmadi, qaytadan kiriting.")
            continue
        return first


def url(user: str, password: str, host: str, port: str, db: str, asyncpg_driver=True) -> str:
    scheme = "postgresql+asyncpg" if asyncpg_driver else "postgresql"
    return f"{scheme}://{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}/{db}"


def step(text: str):
    print(f"\n>> {text}")


async def main():
    print("=" * 60)
    print(" Fluxo: bazani noldan yaratish")
    print("=" * 60)
    if ENV_FILE.exists():
        sys.exit(f"\napi/.env allaqachon bor — Fluxo bu kompyuterda o'rnatilganga o'xshaydi.\n"
                 f"Qayta o'rnatish kerak bo'lsa, avval {ENV_FILE} ni boshqa joyga ko'chiring. "
                 f"Hech narsa o'zgarmadi.")

    host = os.getenv("FLUXO_PG_HOST", "localhost")
    port = os.getenv("FLUXO_PG_PORT", "5432")
    db = os.getenv("FLUXO_DB_NAME", "neftbaza")

    # install.ps1 PostgreSQL'ni o'zi o'rnatgan bo'lsa, parolni qayta so'ramaymiz
    pg_user = os.getenv("FLUXO_PG_USER", "")
    pg_password = os.getenv("FLUXO_PG_PASSWORD", "")
    if not (pg_user and pg_password):
        print("\nPostgreSQL administratori (PostgreSQL o'rnatilganda kiritilgan parol):")
        pg_user = ask("   Foydalanuvchi", "postgres")
        pg_password = ask_password("   Parol")

    try:
        sys_conn = await asyncpg.connect(user=pg_user, password=pg_password,
                                         host=host, port=int(port), database="postgres")
    except (asyncpg.InvalidPasswordError, asyncpg.InvalidAuthorizationSpecificationError):
        sys.exit("\nPostgreSQL paroli noto'g'ri. Hech narsa o'zgarmadi.")
    except OSError:
        sys.exit(f"\nPostgreSQL'ga ulanib bo'lmadi ({host}:{port}). U o'rnatilgan va "
                 f"ishga tushganini tekshiring. Hech narsa o'zgarmadi.")

    try:
        if await sys_conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", db):
            sys.exit(f"\n'{db}' bazasi allaqachon bor. Ma'lumotlarni yo'qotmaslik uchun "
                     f"skript to'xtadi, hech narsa o'zgarmadi.")

        print(f"\nIlova foydalanuvchisi ({APP_ROLE}) uchun yangi parol o'ylab toping "
              f"(uni eslab qolish shart emas — .env fayliga yoziladi):")
        app_password = ask_password("   Parol", PASSWORD_MIN)

        print("\nBirinchi administrator (shu login bilan tizimga kirasiz):")
        admin_login = ask("   Login", "admin")
        admin_name = ask("   To'liq ismi", "Administrator")
        admin_password = ask_password("   Parol", PASSWORD_MIN)

        step(f"'{db}' bazasi yaratilmoqda")
        await sys_conn.execute(f'CREATE DATABASE "{db}" ENCODING \'UTF8\' TEMPLATE template0')

        role_exists = await sys_conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", APP_ROLE)
        # Parolni server tomonida xavfsiz qo'yish uchun format() va literal ishlatiladi
        pw_sql = await sys_conn.fetchval("SELECT quote_literal($1)", app_password)
        if role_exists:
            step(f"{APP_ROLE} foydalanuvchisi bor — paroli yangilanmoqda")
            await sys_conn.execute(f"ALTER ROLE {APP_ROLE} LOGIN PASSWORD {pw_sql}")
        else:
            step(f"{APP_ROLE} foydalanuvchisi yaratilmoqda")
            await sys_conn.execute(f"CREATE ROLE {APP_ROLE} LOGIN PASSWORD {pw_sql}")
    finally:
        await sys_conn.close()

    conn = await asyncpg.connect(user=pg_user, password=pg_password,
                                 host=host, port=int(port), database=db)
    try:
        step("Jadvallar yaratilmoqda (database/schema.sql)")
        await conn.execute(SCHEMA_SQL.read_text(encoding="utf-8-sig"))

        step("Huquqlar va rollar")
        await conn.execute(f"""
            ALTER FUNCTION neftbaza.calc_volume_l(integer, integer, date) SET search_path = neftbaza, public;
            ALTER FUNCTION neftbaza.check_shift_open() SET search_path = neftbaza, public;
            GRANT CONNECT ON DATABASE "{db}" TO {APP_ROLE};
            GRANT USAGE ON SCHEMA neftbaza TO {APP_ROLE};
            GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA neftbaza TO {APP_ROLE};
            REVOKE UPDATE, DELETE ON neftbaza.movement_ledger, neftbaza.audit_log FROM {APP_ROLE};
            ALTER DEFAULT PRIVILEGES IN SCHEMA neftbaza
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE};
            INSERT INTO neftbaza.roles (code, name)
                 VALUES ('admin', 'Administrator'), ('operator', 'Operator');
        """)
    finally:
        await conn.close()

    step("api/.env yozilmoqda")
    env = {
        "JWT_SECRET": secrets.token_urlsafe(48),
        "DATABASE_URL": url(APP_ROLE, app_password, host, port, db),
        "MIGRATION_DATABASE_URL": url(pg_user, pg_password, host, port, db),
    }
    ENV_FILE.write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8")

    step("Migratsiyalar (alembic upgrade head)")
    result = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                            cwd=API_DIR, env={**os.environ, **env})
    if result.returncode != 0:
        sys.exit("\nMigratsiya bajarilmadi — yuqoridagi xatoni skrinshot qilib yuboring.")

    step("Administrator yaratilmoqda")
    conn = await asyncpg.connect(user=pg_user, password=pg_password,
                                 host=host, port=int(port), database=db)
    try:
        await conn.execute("""
            INSERT INTO neftbaza.users (role_id, login, password_hash, full_name)
            SELECT id, $1, $2, $3 FROM neftbaza.roles WHERE code = 'admin'""",
            admin_login, bcrypt.hashpw(admin_password.encode(), bcrypt.gensalt()).decode(),
            admin_name)
    finally:
        await conn.close()

    print("\n" + "=" * 60)
    print(" TAYYOR. Fluxo bazasi yaratildi.")
    print(f" Administrator logini: {admin_login}")
    print(" Serverni ishga tushirish:  cd C:\\Fluxo\\api ;  .\\start.ps1")
    print(" Brauzerda:                 http://localhost:8000/proto")
    print("=" * 60)


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit("\nTo'xtatildi.")
