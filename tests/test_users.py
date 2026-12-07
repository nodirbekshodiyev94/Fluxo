"""Foydalanuvchilarni boshqarish: yaratish, parol, ko'p baza, mehmon roli."""
import os

import fixtures

#: Server manzili. Boshqa portda ishlayotgan bo'lsa:
#:   PowerShell:  $env:FLUXO_URL = "http://127.0.0.1:8010"
#:   bash:        export FLUXO_URL=http://127.0.0.1:8010
HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
import json
import urllib.request
import urllib.error

BASE = HOST
# Har sinov o'z loginlarini ishlatadi: foydalanuvchi o'chirilmaydi (audit jurnali
# uni ushlab turadi), shuning uchun takroriy ishga tushirish to'qnashmasin
import time
SUF = str(int(time.time()))[-5:]
OP_LOGIN = "op_test" + SUF
GUEST_LOGIN = "guest_test" + SUF
fails = []


def call(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b"{}")
        except Exception:
            return e.code, {"raw": raw.decode(errors="replace")[:200]}


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


def login(user, pw):
    st, b = call("POST", "/auth/login", body={"login": user, "password": pw})
    return (b.get("access_token"), b) if st == 200 else (None, b)


admin, _ = login("admin1", "Admin12345")
check("admin kirdi", bool(admin))

st, depots = call("GET", "/refs/depots", admin)
ids = [d["id"] for d in depots if d["is_active"]]
print("     bazalar:", [(d["id"], d["name"]) for d in depots])

# Biriktiriladigan har bir bazada rezervuar bo'lsin — 3-bosqich shunga tayanadi
for _d in ids[:2]:
    fixtures.ensure_tank_in(admin, _d)

print("\n1. Operator yaratish — ikkita bazaga biriktirib")
st, created = call("POST", "/users", admin, {
    "full_name": "Test Operator Aliyev", "login": OP_LOGIN,
    "role": "operator", "depot_ids": ids[:2], "depot_id": ids[0],
    "password": "Operator2026", "shift_password": "12345",
})
print("     ", st, {k: v for k, v in created.items() if k != "message"})
check("yaratildi", st == 201, str(created))
uid = created.get("id")
check("ikkita bazaga biriktirildi", len(created.get("depot_ids", [])) == len(ids[:2]),
      str(created.get("depot_ids")))
check("parol bir marta qaytarildi", created.get("password") == "Operator2026", "")
check("shaxsiy parol qaytarildi", created.get("shift_password") == "12345", "")

print("\n2. Yangi operator kira oladimi")
op_token, info = login(OP_LOGIN, "Operator2026")
check("kirdi", bool(op_token), str(info))
if op_token:
    st, me = call("GET", "/auth/me", op_token)
    print("     ", me)
    check("bazalari ko'rinadi", len(me.get("depot_ids", [])) == len(ids[:2]), str(me))

print("\n3. Operator ikkala bazadagi rezervuarlarni ko'radimi")
if op_token:
    st, tanks = call("GET", "/refs/tanks", op_token)
    seen = sorted({t["depot_id"] for t in tanks})
    print("     ko'rinadigan bazalar:", seen)
    check("ikkala baza ko'rinadi", len(seen) >= min(2, len(ids[:2])), str(seen))

print("\n4. Parol qoidalari")
st, r = call("POST", "/users", admin, {
    "full_name": "Qisqa parol", "login": "qisqa" + SUF, "role": "operator", "password": "1234"})
check("8 belgidan qisqa parol rad etildi", st == 422, str(st))
st, r = call("POST", f"/users/{uid}/shift-password", admin, {"shift_password": "123"})
check("5 raqamdan qisqa shaxsiy parol rad etildi", st == 422, str(r)[:120])

print("\n5. Operator o'z parolini o'zgartiradi")
st, r = call("POST", "/users/change-password", op_token,
             {"old_password": "NotMyPassword1", "new_password": "YangiParol2026"})
check("noto'g'ri eski parol rad etildi", st == 403, str(r)[:100])
st, r = call("POST", "/users/change-password", op_token,
             {"old_password": "Operator2026", "new_password": "YangiParol2026"})
check("to'g'ri eski parol bilan o'zgardi", st == 200, str(r)[:120])
new_token, _ = login(OP_LOGIN, "YangiParol2026")
check("yangi parol bilan kirdi", bool(new_token))

print("\n6. Mehmon roli — faqat ko'rish")
st, guest = call("POST", "/users", admin, {
    "full_name": "Mehmon Nazoratchi", "login": GUEST_LOGIN,
    "role": "guest", "depot_ids": ids[:1], "password": "GuestParol1",
})
check("mehmon yaratildi", st == 201, str(guest)[:150])
g_token, _ = login(GUEST_LOGIN, "GuestParol1")
check("mehmon kirdi", bool(g_token))
if g_token:
    st, r = call("GET", "/refs/tanks", g_token)
    check("mehmon ma'lumotni ko'radi", st == 200, str(st))
    st, r = call("GET", "/documents/journal", g_token)
    check("mehmon hujjatlarni ko'radi", st == 200, str(st))
    st, r = call("POST", "/refs/lookups", g_token, {"kind": "driver", "value": "Mehmon qo'shdi"})
    check("mehmon spravochnikka yoza olmaydi", st == 403, f"{st} {r}")
    st, r = call("POST", "/documents", g_token, {
        "operation": "receipt_auto", "tank_id": 1, "doc_mass_kg": 10, "doc_density": 0.8})
    check("mehmon hujjat yarata olmaydi", st == 403, f"{st} {r}")
    st, r = call("POST", "/shifts/open", g_token, {})
    check("mehmon smena ocholmaydi", st == 403, f"{st}")
    st, r = call("POST", "/users/change-password", g_token,
                 {"old_password": "GuestParol1", "new_password": "MehmonYangi1"})
    check("mehmon o'z parolini o'zgartira oladi", st == 200, f"{st} {r}")

print("\n7. Oxirgi administratorni himoya qilish")
st, users = call("GET", "/users", admin)
admins = [u for u in users if u["role"] == "admin" and u["is_active"]]
print("     faol adminlar:", [u["login"] for u in admins])
if len(admins) == 1:
    st, r = call("PATCH", f"/users/{admins[0]['id']}", admin, {"is_active": False})
    check("yagona adminni arxivlash rad etildi", st == 409, f"{st} {r}")
    st, r = call("PATCH", f"/users/{admins[0]['id']}", admin, {"role": "operator"})
    check("yagona adminning roli o'zgartirilmadi", st == 409, f"{st} {r}")
else:
    print("     (bir nechta admin bor — bu tekshiruv o'tkazib yuborildi)")

print("\n8. Parol ro'yxatda ko'rinmaydi")
st, users = call("GET", "/users", admin)
text_all = json.dumps(users)
check("javobda parol yo'q",
      "password" not in text_all or "has_shift_password" in text_all, "")
check("parol hash'i ham yo'q", "$2b$" not in text_all, "")

print("\n9. Tozalash")
for login_name in (OP_LOGIN, GUEST_LOGIN):
    u = next((x for x in users if x["login"] == login_name), None)
    if u:
        call("PATCH", f"/users/{u['id']}", admin, {"is_active": False})
print("     arxivlandi")

print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))
