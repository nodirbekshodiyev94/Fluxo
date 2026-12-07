"""Smena moduli interfeysda: baza tanlash, shaxsiy parol, ochib berilgan smenaga kirish.

Operator ekran orqali smena ochadi va yopadi; administrator Login
sozlamalari sahifasidagi "Smena boshqaruvi" jadvalidan ruxsat beradi.
API qismi test_shifts.py da tekshiriladi.
"""
import asyncio
import os
import time

from playwright.async_api import async_playwright

import fixtures
from fixtures import call

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
BASE = HOST + "/proto"
SUF = str(int(time.time()))[-5:]
OP_LOGIN = "ui_smena" + SUF
OP_PASSWORD = "EkranSmena1"
SHIFT_PASSWORD = "13579"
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


async def login(pg, role_button, user, password):
    await pg.goto(BASE)
    await pg.wait_for_timeout(1200)
    if await pg.is_visible("button.auth-role-btn"):
        await pg.click(f"button.auth-role-btn:has-text('{role_button}')")
        await pg.wait_for_timeout(300)
    await pg.fill("#auth_username", user)
    await pg.fill("#auth_password", password)
    await pg.click("button.btn.primary:has-text('Kirish')")
    await pg.wait_for_timeout(2500)


async def toasts(pg):
    return await pg.evaluate("Array.from(document.querySelectorAll('#toast .toastmsg')).map(t=>t.textContent)")


async def main():
    admin = fixtures.admin_token()
    dep_a = ensure_depot(admin, "TEST-SmenaA")
    dep_b = ensure_depot(admin, "TEST-SmenaB")
    for d in (dep_a, dep_b):
        st, _ = call("GET", f"/shifts/current?depot_id={d}", admin)
        if st == 200:
            call("POST", f"/shifts/close?depot_id={d}", admin, {})
    st, created = call("POST", "/users", admin, {
        "full_name": "Ekran Smena Operatori", "login": OP_LOGIN, "role": "operator",
        "depot_ids": [dep_a, dep_b], "depot_id": dep_a,
        "password": OP_PASSWORD, "shift_password": SHIFT_PASSWORD,
    })
    if st != 201:
        raise RuntimeError(f"Operator yaratilmadi: {created}")
    op_id = created["id"]

    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        errs = []

        # ------------------------------------------------------------ operator
        pg = await b.new_page(viewport={"width": 1500, "height": 1100})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await login(pg, "Foydalanuvchi", OP_LOGIN, OP_PASSWORD)

        print("\n1. Smena ochish formasida baza tanlanadi")
        await pg.click("button:has-text('Smena ochish')")
        await pg.wait_for_timeout(400)
        opts = await pg.evaluate("""() => {
            const s = document.getElementById('shift_depot');
            return s ? Array.from(s.options).map(o => o.textContent) : null; }""")
        check("baza tanlovi bor", opts is not None, str(opts))
        check("ikkala baza ro'yxatda", opts and "TEST-SmenaA" in opts and "TEST-SmenaB" in opts, str(opts))

        print("\n2. Noto'g'ri shaxsiy parol serverda rad etiladi")
        await pg.select_option("#shift_depot", str(dep_b))
        await pg.fill("#shift_password", "99999")
        await pg.click("button:has-text('Tasdiqlash va ochish')")
        await pg.wait_for_timeout(1200)
        t = await toasts(pg)
        check("xato xabari chiqdi", any("noto'g'ri" in x for x in t), str(t))
        st, cur = call("GET", f"/shifts/current?depot_id={dep_b}", admin)
        check("serverda smena ochilmadi", st == 404, f"{st} {cur}")

        print("\n3. To'g'ri parol bilan B bazada ochiladi")
        await pg.select_option("#shift_depot", str(dep_b))
        await pg.fill("#shift_password", SHIFT_PASSWORD)
        await pg.click("button:has-text('Tasdiqlash va ochish')")
        await pg.wait_for_timeout(1500)
        st, cur = call("GET", f"/shifts/current?depot_id={dep_b}", admin)
        check("serverda B bazada smena ochildi", st == 200 and cur.get("opened_by_id") == op_id,
              f"{st} {cur}")
        body = await pg.inner_text("body")
        check("panelda faol smena ko'rinadi", "FAOL SMENA" in body.upper() and "TEST-SMENAB" in body.upper(),
              body[:300].replace("\n", " "))
        work = await pg.evaluate("CURRENT_USER.assignedBase")
        check("ishchi baza B ga o'tdi", work == "TEST-SmenaB", str(work))
        shift_b = cur.get("shift_id")

        print("\n4. Smenani yopish")
        await pg.click("button:has-text('Smenani yopish')")
        await pg.wait_for_timeout(500)
        label = await pg.inner_text("#confirmOverlay .solid-danger")
        check("tasdiq tugmasi 'yopish' deydi", "yopish" in label.lower(), label)
        await pg.click("#confirmOverlay .solid-danger")
        await pg.wait_for_timeout(1500)
        st, cur = call("GET", f"/shifts/current?depot_id={dep_b}", admin)
        check("serverda smena yopildi", st == 404, f"{st} {cur}")
        body = await pg.inner_text("body")
        check("panelda 'Smena yopiq'", "SMENA YOPIQ" in body.upper(), body[:300].replace("\n", " "))

        # ------------------------------------------------------- administrator
        print("\n5. Administrator yopilgan smenani ochib beradi")
        ap = await b.new_page(viewport={"width": 1500, "height": 1100})
        ap.on("pageerror", lambda e: errs.append(str(e)))
        await login(ap, "Administrator", "admin1", "Admin12345")
        await ap.click("text=Login sozlamalari")
        await ap.wait_for_timeout(1200)
        has_row = await ap.evaluate(f"!!document.getElementById('unlockdur_{shift_b}')")
        check("smena jadvalda, ruxsat tugmasi bor", has_row, "")
        await ap.select_option(f"#unlockdur_{shift_b}", "30")
        await ap.click(f"button[onclick*=\"unlockShiftFor('{shift_b}'\"]")
        await ap.wait_for_timeout(1500)
        st, shifts = call("GET", f"/shifts?depot_id={dep_b}", admin)
        row = next((s for s in shifts if s["shift_id"] == shift_b), {})
        check("ruxsat serverda saqlandi", bool(row.get("unlocked_until")), str(row))

        print("\n6. Operator ochib berilgan smenaga kiradi")
        await pg.evaluate("window.loadDB()")
        await pg.evaluate("renderRoute()")
        await pg.wait_for_timeout(800)
        body = await pg.inner_text("body")
        check("'Qayta ochilgan smena' ko'rinadi", "QAYTA OCHILGAN SMENA" in body.upper(),
              body[:400].replace("\n", " "))
        await pg.click("button:has-text('Kirish / Davom ettirish')")
        await pg.wait_for_timeout(600)
        eff = await pg.evaluate("effectiveShiftId()")
        check("ish smenasi — ochib berilgan smena", eff == shift_b, str(eff))

        print("\n7. Administrator qulflaydi — operatorda yo'qoladi")
        await ap.click(f"button[onclick*=\"toggleShiftLock('{shift_b}')\"]")
        await ap.wait_for_timeout(1500)
        st, shifts = call("GET", f"/shifts?depot_id={dep_b}", admin)
        row = next((s for s in shifts if s["shift_id"] == shift_b), {})
        check("serverda qulflandi", row.get("unlocked_until") is None, str(row))
        await pg.evaluate("window.loadDB()")
        eff = await pg.evaluate("effectiveShiftId()")
        check("operatorda ish smenasi qolmadi", eff is None, str(eff))

        check("sahifada JS xatosi yo'q", not errs, str(errs[:3]))
        await b.close()

    call("PATCH", f"/users/{op_id}", admin, {"is_active": False})
    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))
    raise SystemExit(1 if fails else 0)


asyncio.run(main())
