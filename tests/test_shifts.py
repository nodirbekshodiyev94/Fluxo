"""Smena moduli: baza, shaxsiy parol, bitta operator — bitta smena, vaqtincha ochish.

Test o'zining ikkita bazasini (TEST-SmenaA, TEST-SmenaB) ishlatadi, shuning
uchun boshqa testlarning TEST-Baza dagi ochiq smenasiga tegmaydi.
"""
import time

import fixtures
from fixtures import call

SUF = str(int(time.time()))[-5:]
OP_LOGIN = "op_smena" + SUF
OP_PASSWORD = "Operator2026"
SHIFT_PASSWORD = "24680"
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


def ensure_depot(token, name):
    st, depots = call("GET", "/refs/depots", token)
    found = next((d for d in depots if d["name"] == name), None)
    if found:
        if not found["is_active"]:
            call("PATCH", f"/refs/depots/{found['id']}", token, {"is_active": True})
        return found["id"]
    st, created = call("POST", "/refs/depots", token, {"name": name})
    if st != 201:
        raise RuntimeError(f"Neftbaza yaratilmadi: {created}")
    return created["id"]


def close_if_open(token, depot_id):
    """Oldingi yugurishdan qolgan ochiq smenani yopadi."""
    st, cur = call("GET", f"/shifts/current?depot_id={depot_id}", token)
    if st == 200:
        call("POST", f"/shifts/close?depot_id={depot_id}", token, {})


def receipt(tank_id, ttn, shift_id=None):
    body = {
        "operation": "receipt_auto", "tank_id": tank_id,
        "ref_number": ttn, "cargo_status": "arrived",
        "auto_number": "01 A 100 SM", "driver": "Test Smena",
        "doc_mass_kg": 1000, "doc_density": 0.8,
        "fact_mass_kg": 1000, "fact_density": 0.8,
    }
    if shift_id is not None:
        body["shift_id"] = shift_id
    return body


admin = fixtures.admin_token()
dep_a = ensure_depot(admin, "TEST-SmenaA")
dep_b = ensure_depot(admin, "TEST-SmenaB")
tank_a = fixtures.ensure_tank_in(admin, dep_a, "TEST-SA1")
tank_b = fixtures.ensure_tank_in(admin, dep_b, "TEST-SB1")
fixtures.set_balance(admin, tank_a, 100_000)
fixtures.set_balance(admin, tank_b, 100_000)
close_if_open(admin, dep_a)
close_if_open(admin, dep_b)

st, created = call("POST", "/users", admin, {
    "full_name": "Test Smena Operatori", "login": OP_LOGIN, "role": "operator",
    "depot_ids": [dep_a, dep_b], "depot_id": dep_a,
    "password": OP_PASSWORD, "shift_password": SHIFT_PASSWORD,
})
if st != 201:
    raise RuntimeError(f"Operator yaratilmadi: {created}")
op_id = created["id"]
st, b = call("POST", "/auth/login", body={"login": OP_LOGIN, "password": OP_PASSWORD})
op = b["access_token"]

print("\n1. Smena shaxsiy parol bilan ochiladi")
st, r = call("POST", "/shifts/open", op, {"depot_id": dep_a})
check("parolsiz ochilmaydi", st == 422, f"{st} {r}")
st, r = call("POST", "/shifts/open", op, {"depot_id": dep_a, "shift_password": "11111"})
check("noto'g'ri parol rad etildi", st == 403, f"{st} {r}")
check("qolgan urinishlar aytildi", "urinish" in str(r.get("detail")), str(r))
st, shift_a = call("POST", "/shifts/open", op, {"depot_id": dep_a, "shift_password": SHIFT_PASSWORD})
check("to'g'ri parol bilan ochildi", st == 201, f"{st} {shift_a}")
check("smena tanlangan bazada", shift_a.get("depot_id") == dep_a, str(shift_a))
check("baza nomi qaytdi", shift_a.get("depot_name") == "TEST-SmenaA", str(shift_a))
check("kim ochgani qaytdi", shift_a.get("opened_by_id") == op_id, str(shift_a))

print("\n2. Bitta operatorda bitta ochiq smena")
st, r = call("POST", "/shifts/open", op, {"depot_id": dep_b, "shift_password": SHIFT_PASSWORD})
check("ikkinchi bazada ochilmaydi", st == 409, f"{st} {r}")
check("qaysi bazada ochiqligi aytildi", "TEST-SmenaA" in str(r.get("detail")), str(r))

st, r = call("POST", "/shifts/open", admin, {"depot_id": dep_b})
check("administratorga cheklov yo'q (parolsiz ham)", st == 201, f"{st} {r}")
st, r = call("POST", f"/shifts/close?depot_id={dep_b}", admin, {})
check("administrator smenasi yopildi", st == 200, f"{st} {r}")

print("\n3. Hujjat o'z bazasining smenasiga yoziladi")
st, doc = call("POST", "/documents", op, receipt(tank_a, "TTN-SM-1"))
check("A bazada hujjat yaratildi", st == 201, f"{st} {doc}")
check("A smenasiga yozildi", doc.get("shift_id") == shift_a["shift_id"], str(doc))
st, r = call("POST", f"/documents/{doc.get('document_id')}/post", op)
check("provodka o'tdi", st == 200, f"{st} {r}")
st, r = call("POST", "/documents", op, receipt(tank_b, "TTN-SM-2"))
# Operator smenasi A bazada — B bazaning rezervuariga hujjat kiritolmaydi (T3)
check("smena bazasidan tashqari — rad etildi", st == 403 and "smenangiz bazasida" in str(r), f"{st} {r}")

st, r = call("POST", f"/shifts/close?depot_id={dep_a}", op, {})
check("A smenasi yopildi", st == 200 and r.get("status") == "closed", f"{st} {r}")
st, shift_b = call("POST", "/shifts/open", op, {"depot_id": dep_b, "shift_password": SHIFT_PASSWORD})
check("endi B bazada ochiladi", st == 201, f"{st} {shift_b}")
st, r = call("POST", f"/shifts/close?depot_id={dep_b}", op, {})
check("B smenasi yopildi", st == 200, f"{st} {r}")

print("\n4. Yopilgan smenani vaqtincha ochish")
sid = shift_a["shift_id"]
st, r = call("POST", "/documents", op, receipt(tank_a, "TTN-SM-3", sid))
check("yopiq smenaga yozilmaydi", st == 409, f"{st} {r}")
st, r = call("POST", f"/shifts/{sid}/unlock", op, {"minutes": 30})
check("operator ruxsat bera olmaydi", st == 403, f"{st} {r}")
st, r = call("POST", f"/shifts/{sid}/unlock", admin, {"minutes": 0})
check("0 daqiqa rad etildi", st == 422, f"{st}")
st, r = call("POST", f"/shifts/{sid}/unlock", admin, {"minutes": 100000})
check("juda uzoq muddat rad etildi", st == 422, f"{st}")
st, r = call("POST", f"/shifts/{sid}/unlock", admin, {"minutes": 30})
check("administrator 30 daqiqaga ochdi", st == 200 and r.get("unlocked_until"), f"{st} {r}")
check("kim ochgani ko'rinadi", bool(r.get("unlocked_by")), str(r))

st, shifts = call("GET", f"/shifts?depot_id={dep_a}", op)
row = next((s for s in shifts if s["shift_id"] == sid), {}) if st == 200 else {}
check("operator ro'yxatda ruxsatni ko'radi", bool(row.get("unlocked_until")), str(row))

st, doc2 = call("POST", "/documents", op, receipt(tank_a, "TTN-SM-3", sid))
check("ochib berilgan smenaga hujjat yozildi", st == 201 and doc2.get("shift_id") == sid,
      f"{st} {doc2}")
st, r = call("POST", f"/documents/{doc2.get('document_id')}/post", op)
check("ochib berilgan smenada provodka o'tdi (trigger)", st == 200, f"{st} {r}")
st, r = call("POST", "/documents", op, receipt(tank_b, "TTN-SM-4", sid))
check("boshqa baza rezervuari bu smenaga yozilmaydi", st == 422, f"{st} {r}")

st, draft = call("POST", "/documents", op, receipt(tank_a, "TTN-SM-5", sid))
check("qoralama yaratildi", st == 201, f"{st} {draft}")
st, detail = call("GET", f"/documents/{draft.get('document_id')}", op)
check("hujjat 'unlocked' smenada, tahrirlanadi",
      detail.get("shift_status") == "unlocked" and detail.get("editable") is True, str(detail)[:200])

st, r = call("POST", f"/shifts/{sid}/lock", admin)
check("administrator muddatidan oldin qulfladi", st == 200 and r.get("unlocked_until") is None,
      f"{st} {r}")
check("tugallanmagan hujjat soni aytildi", r.get("documents_unfinished") == 1, str(r))
st, r = call("POST", f"/documents/{draft.get('document_id')}/post", op)
check("qulflangan smenaga provodka yo'q (trigger)", st == 409, f"{st} {r}")
st, r = call("PATCH", f"/documents/{draft.get('document_id')}", op, {"note": "tuzatish"})
check("qulflangan smenadagi qoralama tahrirlanmaydi", st == 409, f"{st} {r}")
st, r = call("POST", f"/documents/{draft.get('document_id')}/cancel", op,
             {"reason": "Test: qulflangan smenadagi qoralama"})
check("qoralamani bekor qilish mumkin", st == 200, f"{st} {r}")
st, r = call("POST", "/documents", op, receipt(tank_a, "TTN-SM-6", sid))
check("qulflangandan keyin yozilmaydi", st == 409, f"{st} {r}")

st, opened = call("POST", "/shifts/open", admin, {"depot_id": dep_a})
st, r = call("POST", f"/shifts/{opened.get('shift_id')}/unlock", admin, {"minutes": 30})
check("ochiq smenaga ruxsat berilmaydi", st == 409, f"{st} {r}")
call("POST", f"/shifts/close?depot_id={dep_a}", admin, {})

print("\n5. Shaxsiy parolni terib topish cheklangan")
for _ in range(5):
    call("POST", "/shifts/open", op, {"depot_id": dep_a, "shift_password": "00000"})
st, r = call("POST", "/shifts/open", op, {"depot_id": dep_a, "shift_password": SHIFT_PASSWORD})
check("5 xatodan keyin to'g'ri parol ham kutadi", st == 429, f"{st} {r}")

# Sinov operatori arxivga olinadi (o'chirilmaydi — audit jurnali bog'langan)
call("PATCH", f"/users/{op_id}", admin, {"is_active": False})

print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))
raise SystemExit(1 if fails else 0)
