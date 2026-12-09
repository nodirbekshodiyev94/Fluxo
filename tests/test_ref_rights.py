"""T2: operatorning spravochnik bilan ishlash huquqlari.

Qoidalar (CLAUDE.md, qarorlar S1, S2, S11, S14):
  * operator spravochnikka faqat ochiq smenasi bo'lganda yozadi;
  * bazaga bog'langan yozuv (rezervuar, kalibrovka, me'yor, bazali
    nomenklatura) — faqat smenasi bazasida; boshqa baza → 403;
  * depot_id yuborilmasa — smena bazasi avtomatik qo'yiladi;
  * umumiy spravochnik (kontragent, bazasiz nomenklatura) — yaratadi,
    tahrirlaydi, arxivlaydi; arxivdan tiklash — faqat admin;
  * neftbazalarning o'zi — faqat admin; mehmon hech narsa yozmaydi;
  * rezervuarga boshqa bazaning mahsuloti biriktirilmaydi (422);
  * admin hamma bazada ishlaydi (regressiya).
"""
import time

import fixtures
from fixtures import call

SUF = str(int(time.time()))[-5:]
PASSWORD = "Huquq2026pass"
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
    return created["id"]


def close_shift(admin, dep):
    st, _ = call("GET", f"/shifts/current?depot_id={dep}", admin)
    if st == 200:
        for status in ("pending_approval", "draft"):
            st, docs = call("GET", f"/documents?status={status}&limit=200", admin)
            for d in docs if isinstance(docs, list) else []:
                if status == "pending_approval":
                    call("POST", f"/documents/{d['document_id']}/approval", admin,
                         {"decision": "rejected", "reason": "Test tozalash"})
                call("POST", f"/documents/{d['document_id']}/cancel", admin, {"reason": "Test tozalash"})
        call("POST", f"/shifts/close?depot_id={dep}", admin, {})


def user(admin, login, role, deps):
    body = {"full_name": f"Huquq {login}", "login": login, "role": role,
            "depot_ids": deps, "depot_id": deps[0], "password": PASSWORD}
    if role == "operator":
        body["shift_password"] = SHIFT_PASSWORD
    st, u = call("POST", "/users", admin, body)
    if st != 201:
        raise RuntimeError(f"Foydalanuvchi yaratilmadi: {u}")
    st, b = call("POST", "/auth/login", body={"login": login, "password": PASSWORD})
    return b["access_token"]


def tank_body(code, **extra):
    return {"code": code, "capacity_l": 50000, "kind": "RGS", "capacity_label": "V-50", **extra}


admin = fixtures.admin_token()
dep_a = ensure_depot(admin, "TEST-HuquqA")
dep_b = ensure_depot(admin, "TEST-HuquqB")
close_shift(admin, dep_a)
close_shift(admin, dep_b)
st, prod_b = call("POST", "/refs/products", admin, {
    "code_1c": f"TEST-HB-{SUF}", "name": f"TEST-HuquqB mahsulot {SUF}", "density": 0.8,
    "depot_id": dep_b})
st, tank_b = call("POST", "/refs/tanks", admin, tank_body(f"TEST-HB1-{SUF}", depot_id=dep_b))
check("admin B bazada rezervuar yaratdi (regressiya)", st == 201, f"{st} {tank_b}")

op = user(admin, f"huq{SUF}", "operator", [dep_a, dep_b])
guest = user(admin, f"meh{SUF}", "guest", [dep_a])

print("\n1. Smenasiz operator spravochnikka yozmaydi (S11)")
st, r = call("POST", "/refs/tanks", op, tank_body(f"TEST-HA0-{SUF}"))
check("rezervuar → 409", st == 409 and "smena" in str(r), f"{st} {r}")
st, r = call("POST", "/refs/counterparties", op, {
    "code_1c": f"TEST-HK0-{SUF}", "name": f"TEST Huquq kontragent0 {SUF}", "kind": "supplier"})
check("kontragent → 409", st == 409, f"{st} {r}")

st, r = call("POST", "/shifts/open", op, {"depot_id": dep_a, "shift_password": SHIFT_PASSWORD})
if st != 201:
    raise RuntimeError(f"Smena ochilmadi: {r}")

print("\n2. Bazaga bog'langan yozuvlar — faqat smena bazasi")
st, tank_a = call("POST", "/refs/tanks", op, tank_body(f"TEST-HA1-{SUF}"))
check("depot_id yuborilmadi — smena bazasiga yozildi", st == 201 and tank_a.get("depot_id") == dep_a,
      f"{st} {tank_a}")
st, r = call("POST", "/refs/tanks", op, tank_body(f"TEST-HA2-{SUF}", depot_id=dep_b))
check("boshqa baza depot_id → 403", st == 403 and "TEST-HuquqA" in str(r), f"{st} {r}")
st, r = call("PATCH", f"/refs/tanks/{tank_b['id']}", op, {"capacity_label": "V-51"})
check("B bazasi rezervuarini tahrirlash → 403", st == 403, f"{st} {r}")
st, r = call("PATCH", f"/refs/tanks/{tank_a['id']}", op, {"capacity_label": "V-52"})
check("o'z rezervuarini tahrirlash → 200", st == 200 and r.get("capacity_label") == "V-52", f"{st} {r}")
rows = [{"level_mm": 0, "volume_l": 0}, {"level_mm": 1000, "volume_l": 50000}]
st, r = call("POST", f"/refs/tanks/{tank_b['id']}/calibration", op,
             {"valid_from": "2026-01-01", "rows": rows})
check("B kalibrovkasi → 403", st == 403, f"{st} {r}")
st, r = call("POST", f"/refs/tanks/{tank_a['id']}/calibration", op,
             {"valid_from": "2026-01-01", "rows": rows})
check("o'z kalibrovkasi → 201", st == 201, f"{st} {r}")

print("\n3. Nomenklatura va me'yor")
st, common = call("POST", "/refs/products", op, {
    "code_1c": f"TEST-HU-{SUF}", "name": f"TEST-Huquq umumiy {SUF}", "density": 0.75})
check("umumiy (bazasiz) mahsulot → 201", st == 201 and common.get("depot_id") is None, f"{st} {common}")
st, r = call("POST", "/refs/products", op, {
    "code_1c": f"TEST-HX-{SUF}", "name": f"TEST-Huquq X {SUF}", "density": 0.75, "depot_id": dep_b})
check("B bazasiga mahsulot → 403", st == 403, f"{st} {r}")
st, own = call("POST", "/refs/products", op, {
    "code_1c": f"TEST-HA-{SUF}", "name": f"TEST-Huquq A {SUF}", "density": 0.75, "depot_id": dep_a})
check("o'z bazasiga mahsulot → 201", st == 201 and own.get("depot_id") == dep_a, f"{st} {own}")
st, r = call("PATCH", f"/refs/products/{prod_b['id']}", op, {"density": 0.81})
check("B mahsulotini tahrirlash → 403", st == 403, f"{st} {r}")
st, r = call("PUT", "/refs/loss-norms", op, {"product_id": own["id"], "percent": 0.5})
check("o'z bazasida me'yor → 200", st == 200 and r.get("depot_id") == dep_a, f"{st} {r}")
st, r = call("PUT", "/refs/loss-norms", op, {"product_id": common["id"], "percent": 0.4, "depot_id": dep_b})
check("B bazasida me'yor → 403", st == 403, f"{st} {r}")

print("\n4. Rezervuarga boshqa baza mahsuloti (S14)")
st, r = call("PATCH", f"/refs/tanks/{tank_a['id']}", op, {"product_id": prod_b["id"]})
check("B mahsuloti → 422", st == 422 and "nomenklatura" in str(r), f"{st} {r}")
st, r = call("PATCH", f"/refs/tanks/{tank_a['id']}", op, {"product_id": common["id"]})
check("umumiy mahsulot → 200", st == 200 and r.get("product_id") == common["id"], f"{st} {r}")
st, r = call("POST", "/refs/tanks", admin, tank_body(f"TEST-HA3-{SUF}", depot_id=dep_a,
                                                      product_id=prod_b["id"]))
check("admin uchun ham 422", st == 422, f"{st} {r}")

print("\n5. Umumiy spravochnik: arxivlash bor, tiklash — faqat admin (S2)")
st, cp = call("POST", "/refs/counterparties", op, {
    "code_1c": f"TEST-HK-{SUF}", "name": f"TEST Huquq kontragent {SUF}", "kind": "supplier"})
check("kontragent yaratildi", st == 201, f"{st} {cp}")
st, r = call("PATCH", f"/refs/counterparties/{cp['id']}", op, {"name": f"TEST Huquq kontragent2 {SUF}"})
check("kontragent tahrirlandi", st == 200, f"{st} {r}")
st, r = call("PATCH", f"/refs/counterparties/{cp['id']}", op, {"is_active": False})
check("kontragent arxivlandi", st == 200 and r.get("is_active") is False, f"{st} {r}")
st, rows_cp = call("GET", "/refs/counterparties", admin)
saved = next((c for c in rows_cp if c["id"] == cp["id"]), {})
check("arxiv serverda saqlandi (avval saqlanmasdi)", saved.get("is_active") is False, str(saved))
st, r = call("PATCH", f"/refs/counterparties/{cp['id']}", op, {"is_active": True})
check("operator tiklay olmaydi → 403", st == 403, f"{st} {r}")
st, r = call("PATCH", f"/refs/counterparties/{cp['id']}", admin, {"is_active": True})
check("admin tikladi", st == 200 and r.get("is_active") is True, f"{st} {r}")
st, r = call("PATCH", f"/refs/tanks/{tank_a['id']}", op, {"status": "decommissioned"})
check("operator rezervuarni hisobdan chiqardi", st == 200, f"{st} {r}")
st, r = call("PATCH", f"/refs/tanks/{tank_a['id']}", op, {"status": "active"})
check("operator qaytara olmaydi → 403", st == 403, f"{st} {r}")
st, r = call("PATCH", f"/refs/tanks/{tank_a['id']}", admin, {"status": "active"})
check("admin qaytardi", st == 200, f"{st} {r}")

print("\n6. Faqat admin va mehmon cheklovlari")
st, r = call("POST", "/refs/depots", op, {"name": f"TEST-Huquq baza {SUF}"})
check("operator neftbaza yaratmaydi → 403", st == 403, f"{st} {r}")
st, r = call("POST", "/refs/counterparties", guest, {
    "code_1c": f"TEST-HG-{SUF}", "name": f"TEST Huquq mehmon {SUF}", "kind": "supplier"})
check("mehmon → 403", st == 403, f"{st} {r}")

print("\n7. Tozalash")
call("PATCH", f"/refs/tanks/{tank_a['id']}", admin, {"status": "decommissioned"})
call("PATCH", f"/refs/tanks/{tank_b['id']}", admin, {"status": "decommissioned"})
st, r = call("POST", f"/shifts/close?depot_id={dep_a}", op, {})
check("smena yopildi", st == 200, f"{st} {r}")

print()
if fails:
    print(f"XATOLAR: {fails}")
    raise SystemExit(1)
print("HAMMASI O'TDI")
