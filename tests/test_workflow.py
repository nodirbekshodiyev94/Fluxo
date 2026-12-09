"""T4: hujjatlar jarayoni — kim nimani ko'radi va kim nima qila oladi.

Qoidalar (CLAUDE.md, qarorlar S3–S5):
  * tugallanmagan hujjat (qoralama, tasdiq kutayotgan) — muallifning shaxsiy
    ishi: boshqa operator uni ro'yxatda, jurnalda ko'rmaydi, ochsa 404;
  * o'tkazma qilingan hujjat baza doirasida hammaga ko'rinadi;
  * o'tkazmani faqat muallif qiladi (administrator ham boshqaning
    qoralamasini o'tkazma qilmaydi), administrator favqulodda bekor qila oladi;
  * administrator rad etsa — hujjat sababi bilan muallifga qoralama bo'lib
    qaytadi; tasdiqlasa — darhol o'tkazma qilinadi;
  * bitta hujjatni bir vaqtda ikki marta o'tkazma qilib bo'lmaydi.

Ikki operator ikki bazaga ham biriktiriladi: shunda "ko'rmaydi" natijasi
baza chegarasidan emas, aynan muallif qoidasidan kelib chiqadi.
"""
import time
from concurrent.futures import ThreadPoolExecutor

import fixtures
from fixtures import call

SUF = str(int(time.time()))[-5:]
PASSWORD = "Oqim2026pass"
SHIFT_PASSWORD = "97531"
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
    return created["id"]


def clean_depot(admin, dep):
    """Oldingi yugurishdan qolgan ochiq smena va tugallanmagan hujjatlarni yopadi."""
    st, _ = call("GET", f"/shifts/current?depot_id={dep}", admin)
    if st != 200:
        return
    for status in ("pending_approval", "draft"):
        st, docs = call("GET", f"/documents?status={status}&limit=200", admin)
        for d in docs if isinstance(docs, list) else []:
            if status == "pending_approval":
                call("POST", f"/documents/{d['document_id']}/approval", admin,
                     {"decision": "rejected", "reason": "Test tozalash"})
            call("POST", f"/documents/{d['document_id']}/cancel", admin, {"reason": "Test tozalash"})
    call("POST", f"/shifts/close?depot_id={dep}", admin, {})


def operator(admin, name, deps):
    login = f"{name}{SUF}"
    st, u = call("POST", "/users", admin, {
        "full_name": f"Oqim {name}", "login": login, "role": "operator",
        "depot_ids": deps, "depot_id": deps[0],
        "password": PASSWORD, "shift_password": SHIFT_PASSWORD})
    if st != 201:
        raise RuntimeError(f"Operator yaratilmadi: {u}")
    st, b = call("POST", "/auth/login", body={"login": login, "password": PASSWORD})
    return b["access_token"]


def receipt(tank_id, ttn, fact_kg=1000):
    return {"operation": "receipt_auto", "tank_id": tank_id, "ref_number": ttn,
            "cargo_status": "arrived", "auto_number": "01 O 555 QM", "driver": "Test Oqim",
            "doc_mass_kg": 1000, "doc_density": 0.8,
            "fact_mass_kg": fact_kg, "fact_density": 0.8}


def create(token, tank_id, ttn, fact_kg=1000):
    st, d = call("POST", "/documents", token, receipt(tank_id, ttn, fact_kg))
    if st != 201:
        raise RuntimeError(f"Hujjat yaratilmadi ({ttn}): {d}")
    return d["document_id"]


def tank_kg(token, tank_id):
    st, tanks = call("GET", "/refs/tanks", token)
    return float(next(t for t in tanks if t["id"] == tank_id)["balance_kg"])


def journal_ids(token):
    st, rows = call("GET", "/documents/journal", token)
    return {r["document_id"] for r in rows} if st == 200 else set()


def list_ids(token):
    st, rows = call("GET", "/documents?limit=200", token)
    return {r["document_id"] for r in rows} if st == 200 else set()


admin = fixtures.admin_token()
dep_a = ensure_depot(admin, "TEST-OqimA")
dep_b = ensure_depot(admin, "TEST-OqimB")
tank_a = fixtures.ensure_tank_in(admin, dep_a, "TEST-OA1")
tank_b = fixtures.ensure_tank_in(admin, dep_b, "TEST-OB1")
fixtures.set_balance(admin, tank_a, 100_000)
fixtures.set_balance(admin, tank_b, 100_000)
clean_depot(admin, dep_a)
clean_depot(admin, dep_b)

op_a = operator(admin, "oqa", [dep_a, dep_b])
op_b = operator(admin, "oqb", [dep_a, dep_b])
st, r = call("POST", "/shifts/open", op_a, {"depot_id": dep_a, "shift_password": SHIFT_PASSWORD})
if st != 201:
    raise RuntimeError(f"A smenasi ochilmadi: {r}")
st, r = call("POST", "/shifts/open", op_b, {"depot_id": dep_b, "shift_password": SHIFT_PASSWORD})
if st != 201:
    raise RuntimeError(f"B smenasi ochilmadi: {r}")

draft_a = create(op_a, tank_a, f"TTN-QA-{SUF}")
posted_a = create(op_a, tank_a, f"TTN-PA-{SUF}")
st, r = call("POST", f"/documents/{posted_a}/post", op_a)
check("muallif o'z qoralamasini o'tkazma qildi", st == 200, f"{st} {r}")
draft_b = create(op_b, tank_b, f"TTN-QB-{SUF}")

print("\n1. Boshqa operatorning tugallanmagan hujjati ko'rinmaydi")
check("ro'yxatda yo'q", draft_a not in list_ids(op_b))
check("jurnalda yo'q", draft_a not in journal_ids(op_b))
st, _ = call("GET", f"/documents/{draft_a}", op_b)
check("ochsa 404", st == 404, str(st))
check("o'zinikini ko'radi", draft_b in journal_ids(op_b) and draft_b in list_ids(op_b))
check("A ham B ning qoralamasini ko'rmaydi", draft_b not in journal_ids(op_a))

print("\n2. O'tkazma qilingan hujjat hammaga ko'rinadi")
check("jurnalda bor", posted_a in journal_ids(op_b))
st, d = call("GET", f"/documents/{posted_a}", op_b)
check("ochiladi (200)", st == 200 and d.get("status") == "posted", f"{st}")

print("\n3. Boshqaning qoralamasiga tegib bo'lmaydi")
st, _ = call("POST", f"/documents/{draft_a}/post", op_b)
check("o'tkazma → 404", st == 404, str(st))
st, _ = call("PATCH", f"/documents/{draft_a}", op_b, {"fact_mass_kg": 999})
check("tahrirlash → 404", st == 404, str(st))
st, _ = call("POST", f"/documents/{draft_a}/cancel", op_b, {"reason": "Begona hujjat"})
check("bekor qilish → 404", st == 404, str(st))
st, d = call("GET", f"/documents/{draft_a}", op_a)
check("hujjat o'zgarmadi (qoralama)", d.get("status") == "draft", d.get("status"))

print("\n4. Administrator: hammasini ko'radi, o'tkazma qilmaydi, bekor qila oladi (S5)")
check("jurnalda A va B qoralamalari bor",
      {draft_a, draft_b} <= journal_ids(admin))
st, r = call("POST", f"/documents/{draft_b}/post", admin)
check("boshqaning qoralamasini o'tkazma → 403", st == 403, f"{st} {r}")
st, r = call("POST", f"/documents/{draft_b}/cancel", admin, {"reason": "Favqulodda bekor"})
check("favqulodda bekor qildi", st == 200 and r.get("status") == "cancelled", f"{st} {r}")

print("\n5. Rad etish — qoralama bo'lib, sababi bilan qaytadi (S4)")
sus = create(op_a, tank_a, f"TTN-SA-{SUF}", fact_kg=700)        # 30% farq
st, r = call("POST", f"/documents/{sus}/post", op_a)
check("shubhali → tasdiqqa (202)", st == 202, f"{st} {r}")
st, _ = call("GET", f"/documents/{sus}", op_b)
check("tasdiq kutayotgani ham boshqaga ko'rinmaydi", st == 404, str(st))
st, r = call("POST", f"/documents/{sus}/approval", admin,
             {"decision": "rejected", "reason": "Qayta o'lchang"})
check("rad etildi → draft", st == 200 and r.get("status") == "draft", f"{st} {r}")
st, d = call("GET", f"/documents/{sus}", op_a)
check("muallif sababni ko'radi", d.get("rejection_reason") == "Qayta o'lchang", str(d.get("rejection_reason")))
st, rows = call("GET", "/documents/journal", op_a)
row = next((x for x in rows if x["document_id"] == sus), {})
check("jurnalda ham sabab bor", row.get("rejection_reason") == "Qayta o'lchang", str(row.get("rejection_reason")))
st, r = call("PATCH", f"/documents/{sus}", op_a, {"fact_mass_kg": 1000})
check("muallif tuzatdi", st == 200, f"{st} {r}")
st, r = call("POST", f"/documents/{sus}/post", op_a)
check("qayta o'tkazma (200)", st == 200, f"{st} {r}")
st, d = call("GET", f"/documents/{sus}", op_a)
check("o'tkazmadan keyin sabab ko'rinmaydi", not d.get("rejection_reason"), str(d.get("rejection_reason")))

print("\n6. Tasdiqlash — darhol o'tkazma (S3)")
sus2 = create(op_a, tank_a, f"TTN-SB-{SUF}", fact_kg=700)
call("POST", f"/documents/{sus2}/post", op_a)
st, r = call("POST", f"/documents/{sus2}/approval", admin,
             {"decision": "approved", "reason": "Qayta o'lchandi"})
check("tasdiqlandi → posted", st == 200 and r.get("status") == "posted", f"{st} {r}")
st, r = call("POST", f"/documents/{sus2}/approval", admin,
             {"decision": "rejected", "reason": "Ikkinchi qaror"})
check("ikkinchi qaror → 409", st == 409, str(st))

print("\n7. Bir vaqtda ikki marta o'tkazma — bittasi o'tadi")
par = create(op_a, tank_a, f"TTN-PR-{SUF}")
before = tank_kg(admin, tank_a)
with ThreadPoolExecutor(2) as pool:
    codes = sorted(f.result()[0] for f in
                   [pool.submit(call, "POST", f"/documents/{par}/post", op_a) for _ in range(2)])
check("[200, 409]", codes == [200, 409], str(codes))
diff = tank_kg(admin, tank_a) - before
check("qoldiq bir marta oshdi (+1000 kg)", abs(diff - 1000) < 0.01, str(diff))

print("\n8. Tozalash: smenalar yopiladi")
call("POST", f"/documents/{draft_a}/cancel", op_a, {"reason": "Test tugadi"})
st, r = call("POST", f"/shifts/close?depot_id={dep_a}", op_a, {})
check("A smenasi yopildi", st == 200, f"{st} {r}")
st, r = call("POST", f"/shifts/close?depot_id={dep_b}", op_b, {})
check("B smenasi yopildi", st == 200, f"{st} {r}")

print()
if fails:
    print(f"XATO: {len(fails)} ta tekshiruv o'tmadi")
    raise SystemExit(1)
print("HAMMASI O'TDI")
