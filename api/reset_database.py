"""Bazani to'liq tozalash — tizimni noldan boshlash uchun.

O'CHIRILADI (hammasi):
  hujjatlar va ularning qatorlari, harakatlar jurnali, o'lchovlar, tasdiqlar,
  1C navbati, audit jurnali, smenalar, rezervuarlar va kalibrovka jadvallari,
  yo'qotish normalari, nomenklatura, kontragentlar, ro'yxat qiymatlari,
  neftbazalar, administratordan boshqa barcha foydalanuvchilar.

QOLADI:
  * administrator rolidagi foydalanuvchilar (login va paroli o'zgarmaydi,
    neftbaza biriktiruvi olinadi) — tizimga kirib, spravochniklarni
    qaytadan yaratish uchun;
  * rollar ro'yxati (admin, operator, guest) va migratsiya versiyasi.

Raqamlash (id) birdan boshlanadi: birinchi smena — 1, birinchi hujjat — 1.

Ishlatish (server TO'XTATILGAN bo'lsin):
  python reset_database.py           — ko'rish rejimi: nima o'chishini sanaydi,
                                       hech narsani saqlamaydi
  python reset_database.py --apply   — o'chiradi (tasdiq so'zi so'raladi)

Hammasi bitta tranzaksiyada: biror xato bo'lsa, hech narsa o'zgarmaydi.
Ulanish: api/.env dagi MIGRATION_DATABASE_URL (baza egasi).
"""
import asyncio
import os
import pathlib
import sys

import asyncpg

S = "neftbaza"
CONFIRM_WORD = "TOZALASH"

# To'liq tozalanadigan jadvallar (TRUNCATE ... RESTART IDENTITY).
# Bir-biriga bog'langan jadvallar bitta buyruqda beriladi.
TRUNCATE = [
    ("1C navbati", "export_1c_queue"),
    ("Kamomad tasdiqlari", "discrepancy_approvals"),
    ("O'lchovlar", "measurements"),
    ("Harakatlar jurnali", "movement_ledger"),
    ("Hujjat qatorlari", "document_lines"),
    ("Hujjatlar", "documents"),
    ("Audit jurnali", "audit_log"),
    ("Smenalar", "shifts"),
    ("Kalibrovka jadvallari", "tank_calibration"),
    ("Rezervuarlar", "tanks"),
    ("Yo'qotish normalari", "loss_norms"),
    ("Foydalanuvchi-neftbaza biriktiruvlari", "user_depots"),
    ("Nomenklatura", "products"),
    ("Kontragentlar", "counterparties"),
    ("Ro'yxat qiymatlari", "lookup_values"),
]


def database_url() -> str:
    """MIGRATION_DATABASE_URL: muhit o'zgaruvchisi yoki api/.env fayli."""
    url = os.getenv("MIGRATION_DATABASE_URL")
    env_file = pathlib.Path(__file__).with_name(".env")
    if not url and env_file.exists():
        # PowerShell 5 UTF-8 faylga BOM qo'yadi — utf-8-sig uni olib tashlaydi
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("MIGRATION_DATABASE_URL="):
                url = line.split("=", 1)[1].strip()
    if not url:
        sys.exit("MIGRATION_DATABASE_URL topilmadi: api/.env faylini tekshiring "
                 "(start.ps1 uni birinchi ishga tushirishda yozadi)")
    return url.replace("postgresql+asyncpg://", "postgresql://")


async def main(apply: bool):
    conn = await asyncpg.connect(database_url())
    tr = conn.transaction()
    await tr.start()
    finished = False
    try:
        # Server ishlab tursa jadval qulfini kutib qolmaymiz — tushunarli xabar beramiz
        await conn.execute("SET LOCAL lock_timeout = '5s'")

        admins = await conn.fetch(f"""
            SELECT u.id, u.login, u.full_name FROM {S}.users u
              JOIN {S}.roles r ON r.id = u.role_id
             WHERE r.code = 'admin' ORDER BY u.id""")
        if not admins:
            sys.exit("Bazada administrator yo'q — tozalashdan keyin tizimga kirib bo'lmaydi. "
                     "To'xtatildi, hech narsa o'zgarmadi.")

        print("QOLADIGAN administrator(lar) — shu login bilan tizimga kirasiz:")
        for a in admins:
            print(f"   - {a['login']}  ({a['full_name']})")

        print("\nO'chiriladi:")
        total = 0
        for title, table in TRUNCATE:
            n = await conn.fetchval(f"SELECT count(*) FROM {S}.{table}")
            total += n
            print(f"   {title:<40} {n:>8}")
        n_users = await conn.fetchval(f"""SELECT count(*) FROM {S}.users WHERE role_id <>
            (SELECT id FROM {S}.roles WHERE code = 'admin')""")
        n_depots = await conn.fetchval(f"SELECT count(*) FROM {S}.depots")
        print(f"   {'Foydalanuvchilar (administratordan tashqari)':<40} {n_users:>8}")
        print(f"   {'Neftbazalar':<40} {n_depots:>8}")
        total += n_users + n_depots
        print(f"   {'JAMI qator':<40} {total:>8}")

        if apply:
            print(f"\nDIQQAT: bu amalni ortga qaytarib bo'lmaydi.")
            answer = input(f"Davom etish uchun {CONFIRM_WORD} so'zini yozing: ").strip()
            if answer != CONFIRM_WORD:
                print("Tasdiqlanmadi. Hech narsa o'zgarmadi.")
                return

        # TRUNCATE qatorma-qator triggerlarni (append-only) ishga tushirmaydi
        tables = ", ".join(f"{S}.{t}" for _, t in TRUNCATE)
        await conn.execute(f"TRUNCATE {tables} RESTART IDENTITY")
        await conn.execute(f"""DELETE FROM {S}.users WHERE role_id <>
            (SELECT id FROM {S}.roles WHERE code = 'admin')""")
        await conn.execute(f"UPDATE {S}.users SET depot_id = NULL WHERE depot_id IS NOT NULL")
        await conn.execute(f"DELETE FROM {S}.depots")
        await conn.execute(f"SELECT setval(pg_get_serial_sequence('{S}.depots', 'id'), 1, false)")
        await conn.execute(f"""SELECT setval(pg_get_serial_sequence('{S}.users', 'id'),
            (SELECT max(id) FROM {S}.users))""")

        if apply:
            await tr.commit()
            finished = True
            print("\nBAZA TOZALANDI. Serverni ishga tushiring, administrator bilan kiring va "
                  "spravochniklarni yarating: neftbazalar -> nomenklatura -> rezervuarlar -> "
                  "foydalanuvchilar.")
        else:
            await tr.rollback()
            finished = True
            print("\nHECH NARSA O'CHIRILMADI (ko'rish rejimi; o'chirish buyruqlari xatosiz o'tdi). "
                  "Zaxira nusxa olib, `python reset_database.py --apply`")
    except asyncpg.exceptions.LockNotAvailableError:
        sys.exit("Jadval band — server ishlab turibdi. Serverni to'xtating (Ctrl+C) va qayta urinib ko'ring.")
    finally:
        if not finished:
            try:
                await tr.rollback()          # xato yoki to'xtatish — hech narsa saqlanmaydi
            except Exception:
                pass
        await conn.close()


if __name__ == "__main__":
    # Windows konsoli (cp1251) ba'zi belgilarni chiqara olmaydi — yiqilmasin
    sys.stdout.reconfigure(errors="replace")
    asyncio.run(main("--apply" in sys.argv))
