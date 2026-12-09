"""2-bosqich: T9B (rezervuarda bitta nomenklatura) va T3 (Neftbaza smena bazasidan).

T9B:
  * mahsuloti biriktirilmagan rezervuarga kirim ham, chiqim ham rad etiladi (S7);
  * API orqali boshqa product_id yuborilsa — 422;
  * product_id yuborilmasa — rezervuar mahsuloti qo'yiladi;
  * qoralamada rezervuar almashtirilsa — mahsulot ham almashadi;
  * hujjatni boshqa bazaga ko'chirib bo'lmaydi.
T3:
  * operator hujjatni faqat o'z smenasi bazasida kiritadi (S1), API orqali ham;
  * smenasi yo'q operator — 409;
  * administrator istalgan bazada kirita oladi.
Interfeys:
  * operator formasida Neftbaza smena bazasi bilan to'ldirilgan va qulflangan;
  * nomenklatura rezervuardan olinadi, qulflangan, rezervuar almashsa almashadi;
  * mahsulotsiz rezervuar tanlansa — tushunarli xabar.
"""
import asyncio
import os
import time

from playwright.async_api import async_playwright

import fixtures
from fixtures import call

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
SUF = str(int(time.time()))[-5:]
OP_LOGIN = "op_nom" + SUF
OP_PASSWORD = "NomTest2026"
SHIFT_PASSWORD = "35791"
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


def ensure_depot(token, name):
    st, depots = call("GET", "/refs/depots", token)
    dep = next((d for d in depots if d["name"] == name), None)
    if dep is None:
        st, dep = call("POST", "/refs/depots", token, {"name": name})
    elif not dep["is_active"]:
        call("PATCH", f"/refs/depots/{dep['id']}", token, {"is_active": True})
    return dep["id"]


def ensure_product(token, name, code, depot_id=None):
    st, products = call("GET", "/refs/products", token)
    p = next((x for x in products if x["name"] == name), None)
    if p is None:
        body = {"code_1c": code, "name": name, "density": 0.75}
        if depot_id:
            body["depot_id"] = depot_id
        st, p = call("POST", "/refs/products", token, body)
    return p["id"]


def new_tank(token, depot_id, code, product_id):
    body = {"code": code, "capacity_l": 100_000, "depot_id": depot_id, "kind": "RGS",
            "capacity_label": "100000"}
    if product_id is not None:
        body["product_id"] = product_id
    st, t = call("POST", "/refs/tanks", token, body)
    if st != 201:
        raise RuntimeError(f"Rezervuar yaratilmadi: {t}")
    return t["id"]


def receipt(tank_id, ttn, **extra):
    return {"operation": "receipt_auto", "tank_id": tank_id, "ref_number": ttn,
            "cargo_status": "arrived", "auto_number": "01 N 500 OM", "driver": "Test Nom",
            "doc_mass_kg": 800, "doc_density": 0.8, "fact_mass_kg": 800, "fact_density": 0.8, **extra}


def close_leftovers(admin, depot_id):
    st, _ = call("GET", f"/shifts/current?depot_id={depot_id}", admin)
    if st == 200:
        st, docs = call("GET", "/documents?status=draft", admin)
        for d in docs if isinstance(docs, list) else []:
            if d.get("depot_id") == depot_id:
                call("POST", f"/documents/{d['document_id']}/cancel", admin, {"reason": "Test tozalash"})
        call("POST", f"/shifts/close?depot_id={depot_id}", admin, {})


ctx = fixtures.setup()
admin = ctx["token"]
dep_a = ensure_depot(admin, "TEST-NomA")
dep_b = ensure_depot(admin, "TEST-NomB")
for d in (dep_a, dep_b):
    close_leftovers(admin, d)
prod_main = ctx["product_id"]
# Umumiy (bazasiz) mahsulotlar: rezervuarga faqat o'z bazasining yoki umumiy
# nomenklatura biriktiriladi (qaror S14), TEST-Mahsulot esa TEST-Baza niki.
# Har yugurishda yangisi: interfeys testlari nomenklaturani bazaga
# biriktirib qo'yishi mumkin, eski nomga tayanib bo'lmaydi.
prod_other = ensure_product(admin, f"TEST-Boshqa {SUF}", f"TEST-BOSHQA-{SUF}")
prod_common = ensure_product(admin, f"TEST-Umumiy {SUF}", f"TEST-UMUMIY-{SUF}")
prod_local = ensure_product(admin, "TEST-NomA mahsulot", "TEST-NOMA", dep_a)
tanks = {
    "a_main": new_tank(admin, dep_a, f"TEST-NA1-{SUF}", prod_common),
    "a_other": new_tank(admin, dep_a, f"TEST-NA2-{SUF}", prod_other),
    "a_empty": new_tank(admin, dep_a, f"TEST-NA0-{SUF}", None),
    "b_main": new_tank(admin, dep_b, f"TEST-NB1-{SUF}", prod_common),
}
st, user = call("POST", "/users", admin, {
    "full_name": "Nomenklatura Test Operatori", "login": OP_LOGIN, "role": "operator",
    "depot_ids": [dep_a, dep_b], "depot_id": dep_a,
    "password": OP_PASSWORD, "shift_password": SHIFT_PASSWORD})
if st != 201:
    raise RuntimeError(f"Operator yaratilmadi: {user}")
st, b = call("POST", "/auth/login", body={"login": OP_LOGIN, "password": OP_PASSWORD})
op = b["access_token"]

print("\n1. T3: smenasiz operator")
st, r = call("POST", "/documents", op, receipt(tanks["a_main"], f"TTN-N0-{SUF}"))
check("smenasiz — 409", st == 409 and "ochiq smena" in str(r), f"{st} {r}")

st, shift = call("POST", "/shifts/open", op, {"depot_id": dep_a, "shift_password": SHIFT_PASSWORD})
if st != 201:
    raise RuntimeError(f"Smena ochilmadi: {shift}")

print("\n2. T3: faqat smena bazasida")
st, d1 = call("POST", "/documents", op, receipt(tanks["a_main"], f"TTN-N1-{SUF}"))
check("smena bazasida — 201", st == 201, f"{st} {d1}")
check("o'z smenasiga yozildi", d1.get("shift_id") == shift["shift_id"], str(d1.get("shift_id")))
st, r = call("POST", "/documents", op, receipt(tanks["b_main"], f"TTN-N2-{SUF}"))
check("boshqa biriktirilgan baza — 403", st == 403 and "smenangiz bazasida" in str(r), f"{st} {r}")
st, r = call("POST", "/documents", admin, receipt(ctx["tank_id"], f"TTN-N3-{SUF}"))
check("admin o'z tanlagan bazada — 201", st == 201, f"{st} {r}")
if st == 201:
    call("POST", f"/documents/{r['document_id']}/cancel", admin, {"reason": "Test tugadi"})

print("\n3. T9B: mahsulot rezervuardan")
st, det = call("GET", f"/documents/{d1['document_id']}", op)
check("product_id yuborilmadi — rezervuar mahsuloti qo'yildi",
      det.get("fields", {}).get("product_id") == prod_common, str(det.get("fields", {}).get("product_id")))
st, r = call("POST", "/documents", op, receipt(tanks["a_main"], f"TTN-N4-{SUF}", product_id=prod_other))
check("boshqa product_id — 422", st == 422 and "boshqa mahsulot" in str(r), f"{st} {r}")
st, r = call("POST", "/documents", op, receipt(tanks["a_empty"], f"TTN-N5-{SUF}"))
check("mahsulotsiz rezervuarga kirim — 422", st == 422 and "biriktirilmagan" in str(r), f"{st} {r}")
st, r = call("POST", "/documents", op, {
    "operation": "shipment_auto", "tank_id": tanks["a_empty"], "ref_number": f"TTN-N6-{SUF}",
    "auto_number": "01 N 501 OM", "driver": "Test", "doc_mass_kg": 100, "doc_density": 0.8})
check("mahsulotsiz rezervuardan chiqim — 422", st == 422 and "biriktirilmagan" in str(r), f"{st} {r}")

print("\n4. T9B: qoralamada rezervuar almashtirish")
st, r = call("PATCH", f"/documents/{d1['document_id']}", op, {"tank_id": tanks["a_other"]})
check("boshqa rezervuarga almashtirildi", st == 200, f"{st} {r}")
st, det = call("GET", f"/documents/{d1['document_id']}", op)
check("mahsulot ham almashdi", det.get("fields", {}).get("product_id") == prod_other,
      str(det.get("fields", {}).get("product_id")))
st, r = call("PATCH", f"/documents/{d1['document_id']}", op, {"tank_id": tanks["a_other"], "product_id": prod_main})
check("PATCH da zid product_id — 422", st == 422, f"{st} {r}")
st, r = call("PATCH", f"/documents/{d1['document_id']}", admin, {"tank_id": tanks["b_main"]})
check("boshqa bazaga ko'chirib bo'lmaydi (admin ham)", st == 422 and "boshqa bazada" in str(r), f"{st} {r}")
call("POST", f"/documents/{d1['document_id']}/cancel", op, {"reason": "Test tugadi"})

print("\n5. Interfeys")


async def login(pg, role_button, user, password):
    await pg.goto(HOST + "/proto")
    await pg.wait_for_timeout(1200)
    if await pg.is_visible("button.auth-role-btn"):
        await pg.click(f"button.auth-role-btn:has-text('{role_button}')")
        await pg.wait_for_timeout(300)
    await pg.fill("#auth_username", user)
    await pg.fill("#auth_password", password)
    await pg.click("button.btn.primary:has-text('Kirish')")
    await pg.wait_for_timeout(2500)


async def open_form(pg):
    await pg.evaluate("navigate('/prihodAvto'); openDocForm('prihodAvto')")
    try:
        await pg.wait_for_selector("#f_prihodAvto_base", timeout=8000)
    except Exception:
        pass


async def ui():
    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox"])
        errs = []
        pg = await browser.new_page(viewport={"width": 1400, "height": 1000})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await login(pg, "Foydalanuvchi", OP_LOGIN, OP_PASSWORD)
        await open_form(pg)
        base = await pg.evaluate("""() => { const e = document.getElementById('f_prihodAvto_base');
            return e ? { v: e.value, dis: e.disabled, n: e.options.length } : null; }""")
        check("operator: Neftbaza = smena bazasi", base and base["v"] == "TEST-NomA", str(base))
        check("operator: Neftbaza qulflangan", base and base["dis"] and base["n"] == 1, str(base))
        opts = await pg.evaluate("Array.from(document.getElementById('f_prihodAvto_reservoir').options).map(o => o.value)")
        check("rezervuarlar faqat smena bazasidan", f"TEST-NB1-{SUF}" not in opts
              and f"TEST-NA1-{SUF}" in opts, str(opts))

        async def pick(code):
            await pg.select_option("#f_prihodAvto_reservoir", code)
            await pg.wait_for_timeout(300)
            return await pg.evaluate("""() => { const e = document.getElementById('f_prihodAvto_nomenclature');
                return { v: e.value, dis: e.disabled, t: e.options[0] ? e.options[0].text : '' }; }""")
        nom = await pick(f"TEST-NA1-{SUF}")
        check("nomenklatura rezervuardan", nom["v"] == f"TEST-Umumiy {SUF}", str(nom))
        check("nomenklatura qulflangan", nom["dis"], str(nom))
        nom = await pick(f"TEST-NA2-{SUF}")
        check("rezervuar almashsa — nomenklatura almashdi", nom["v"] == f"TEST-Boshqa {SUF}", str(nom))
        nom = await pick(f"TEST-NA0-{SUF}")
        check("mahsulotsiz rezervuar — tushuntirish", nom["v"] == "" and "biriktirilmagan" in nom["t"], str(nom))
        await pg.evaluate("saveDoc('prihodAvto')")
        await pg.wait_for_timeout(700)
        toasts = await pg.evaluate("Array.from(document.querySelectorAll('#toast .toastmsg')).map(t => t.textContent)")
        check("saqlashda tushunarli xabar", any("mahsulot biriktirilmagan" in t for t in toasts), str(toasts))

        ap = await browser.new_page(viewport={"width": 1400, "height": 1000})
        ap.on("pageerror", lambda e: errs.append(str(e)))
        await login(ap, "Administrator", "admin1", "Admin12345")
        await open_form(ap)
        base = await ap.evaluate("""() => { const e = document.getElementById('f_prihodAvto_base');
            return e ? { dis: e.disabled, n: e.options.length } : null; }""")
        check("admin: Neftbaza tanlanadi", base and not base["dis"] and base["n"] > 2, str(base))

        # Spravochnik: rezervuarga mahsulot ro'yxatdan tanlanadi. Avval qo'lda
        # yoziladigan matn edi va nom bir harf farq qilsa, jimgina saqlanmasdi.
        code = f"TEST-NA0-{SUF}"
        await ap.evaluate(f"""() => {{ navigate('/malumotnomalar'); REF_TAB = 'reservoirs';
            RESCAL_FILTER_BASE = 'TEST-NomA'; renderRoute();
            const rec = DB.refs.reservoirCalib.main.find(r => r.number === '{code}');
            editReservoirCalibOpen('main', rec.id); }}""")
        await ap.wait_for_timeout(600)
        field = await ap.evaluate("""() => { const e = document.getElementById('rescal_productName');
            return e ? { tag: e.tagName, opts: Array.from(e.options).map(o => o.value) } : null; }""")
        check("rezervuar formasida mahsulot — ro'yxat", field and field["tag"] == "SELECT", str(field))
        # Ro'yxatda shu baza (va bazasiz) mahsulotlari; boshqa bazaniki yo'q
        check("ro'yxatda shu baza mahsuloti bor", field and "TEST-NomA mahsulot" in field["opts"], str(field))
        check("boshqa baza mahsuloti yo'q", field and "TEST-Mahsulot" not in field["opts"], str(field))
        await ap.select_option("#rescal_productName", "TEST-NomA mahsulot")
        await ap.evaluate("saveReservoirCalib()")
        await ap.wait_for_timeout(2500)
        st, all_tanks = call("GET", "/refs/tanks", admin)
        t0 = next(t for t in all_tanks if t["id"] == tanks["a_empty"])
        check("tanlangan mahsulot serverga yozildi", t0["product_id"] == prod_local, str(t0["product"]))

        # Nomenklaturada yo'q nom (masalan, eski ma'lumot) — jim emas, xabar chiqadi
        await ap.evaluate(f"""async () => {{
            const rec = DB.refs.reservoirCalib.main.find(r => r.number === 'TEST-NA2-{SUF}');
            rec.productName = 'Bunday mahsulot yo\\'q'; deriveSimpleReservoirs(); await persist('refs'); }}""")
        await ap.wait_for_timeout(1500)
        body = await ap.inner_text("body")
        check("topilmagan nom haqida xabar", "nomenklaturada topilmadi" in body, body[-300:])
        check("sahifada JS xatosi yo'q", not errs, str(errs[:3]))
        await browser.close()


asyncio.run(ui())

# Tozalash
call("POST", f"/shifts/close?depot_id={dep_a}", op, {})
call("PATCH", f"/users/{user['id']}", admin, {"is_active": False})
for t in tanks.values():
    call("PATCH", f"/refs/tanks/{t}", admin, {"status": "decommissioned"})

print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))
raise SystemExit(1 if fails else 0)
