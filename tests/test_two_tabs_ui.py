"""Bitta brauzerda ikki oyna: administrator va operator bir-biriga xalaqit bermaydi.

Avval kirish kaliti barcha oynalar uchun umumiy edi: ikkinchi oynada
operator bo'lib kirilsa, admin oynasi serverga operator nomidan so'rov
yuborardi va hujjatni tahrirlashda "faqat muallif yoki administrator"
xatosi chiqardi. Bu test o'sha holatni takrorlaydi.
"""
import asyncio
import os

from playwright.async_api import async_playwright

import fixtures
from fixtures import call

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
BASE = HOST + "/proto"
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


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


import time
SUF = str(int(time.time()))[-5:]
OP_LOGIN = "op_oyna" + SUF
OP_PASSWORD = "OynaTest2026"
SHIFT_PASSWORD = "24613"


def prepare():
    """O'z bazasi, rezervuari, operatori va smenasi. operator1 ga tegilmaydi."""
    admin = fixtures.admin_token()
    st, depots = call("GET", "/refs/depots", admin)
    dep = next((d for d in depots if d["name"] == "TEST-Oyna"), None)
    if dep is None:
        st, dep = call("POST", "/refs/depots", admin, {"name": "TEST-Oyna"})
    tank_id = fixtures.ensure_tank_in(admin, dep["id"], "TEST-OY1")
    st, _ = call("GET", f"/shifts/current?depot_id={dep['id']}", admin)
    if st == 200:
        st, docs = call("GET", "/documents?status=draft", admin)
        for d in docs if isinstance(docs, list) else []:
            if d.get("depot_id") == dep["id"]:
                call("POST", f"/documents/{d['document_id']}/cancel", admin, {"reason": "Test tozalash"})
        call("POST", f"/shifts/close?depot_id={dep['id']}", admin, {})
    st, user = call("POST", "/users", admin, {
        "full_name": "Oyna Test Operatori", "login": OP_LOGIN, "role": "operator",
        "depot_ids": [dep["id"]], "depot_id": dep["id"],
        "password": OP_PASSWORD, "shift_password": SHIFT_PASSWORD})
    st, b = call("POST", "/auth/login", body={"login": OP_LOGIN, "password": OP_PASSWORD})
    op = b["access_token"]
    st, shift = call("POST", "/shifts/open", op, {"depot_id": dep["id"], "shift_password": SHIFT_PASSWORD})
    if st != 201:
        raise RuntimeError(f"Smena ochilmadi: {shift}")
    return admin, op, dep["id"], tank_id, user["id"]


async def main():
    admin, op, depot_id, tank_id, op_id = prepare()
    # Operator yaratgan qoralama — admin uni tahrirlay olishi kerak
    st, doc = call("POST", "/documents", op, {
        "operation": "receipt_auto", "tank_id": tank_id, "ref_number": "TTN-OYNA-1",
        "cargo_status": "arrived", "auto_number": "01 O 111 YN", "driver": "Ikki Oyna",
        "doc_mass_kg": 1000, "doc_density": 0.8, "fact_mass_kg": 1000, "fact_density": 0.8})
    if st != 201:
        raise RuntimeError(f"Qoralama yaratilmadi: {doc}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(args=["--no-sandbox"])
        context = await browser.new_context()          # bitta brauzer, umumiy xotira

        print("\n1. Birinchi oynada administrator")
        a = await context.new_page()
        await login(a, "Administrator", "admin1", "Admin12345")
        check("administrator kirdi", await a.evaluate("CURRENT_ROLE") == "admin")

        print("\n2. Ikkinchi oyna alohida kirishni so'raydi")
        o = await context.new_page()
        await o.goto(BASE)
        await o.wait_for_timeout(1500)
        check("ikkinchi oyna admin sessiyasini olmadi", not await o.is_visible("#shell"))
        await login(o, "Foydalanuvchi", OP_LOGIN, OP_PASSWORD)
        check("operator kirdi", await o.evaluate("CURRENT_ROLE") == "user")

        print("\n3. Birinchi oyna hamon administrator nomidan ishlaydi")
        who = await a.evaluate("window.apiRequest('/auth/me').then(r => r.data.login)")
        check("serverga admin1 nomidan so'rov ketadi", who == "admin1", str(who))
        res = await a.evaluate(f"""window.apiRequest('/documents/{doc["document_id"]}', {{
                method: 'PATCH', body: JSON.stringify({{note: 'Admin tuzatdi'}}) }})
            .then(r => r.status).catch(e => e.status + ' ' + e.message)""")
        check("admin operator hujjatini tahrirladi", res == 200, str(res))

        who_op = await o.evaluate("window.apiRequest('/auth/me').then(r => r.data.login)")
        check("ikkinchi oyna operator nomidan", who_op == OP_LOGIN, str(who_op))
        await browser.close()

    call("POST", f"/documents/{doc['document_id']}/cancel", admin, {"reason": "Test tugadi"})
    call("POST", f"/shifts/close?depot_id={depot_id}", op, {})
    call("PATCH", f"/users/{op_id}", admin, {"is_active": False})
    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))
    raise SystemExit(1 if fails else 0)


asyncio.run(main())
