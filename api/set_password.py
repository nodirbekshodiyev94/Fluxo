"""Foydalanuvchi uchun parol hash'ini yaratadi va tayyor SQL chiqaradi.

Ishlatish:  python set_password.py admin1
Parol terminalda yashirin so'raladi. Chiqqan SQL'ni pgAdmin'da bajaring.
"""
import getpass
import os
import sys

os.environ.setdefault("JWT_SECRET", "x" * 32)  # faqat auth modulini import qilish uchun
from auth import hash_password  # noqa: E402

if len(sys.argv) != 2:
    sys.exit("Ishlatish: python set_password.py <login>")
login = sys.argv[1]
pw = getpass.getpass("Yangi parol (kamida 8 belgi): ")
if len(pw) < 8 or pw != getpass.getpass("Parolni takrorlang: "):
    sys.exit("Parol juda qisqa yoki mos kelmadi")
print(f"\nUPDATE neftbaza.users SET password_hash = '{hash_password(pw)}' WHERE lower(login) = lower('{login}');")
