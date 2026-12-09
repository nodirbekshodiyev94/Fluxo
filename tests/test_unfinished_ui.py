"""Tugallanmagan hujjatlar kartochkasi, provodka, admin qarori va hujjatni o'chirish.

Tekshiradi:
  * Boshqaruv panelida operator provodka kutayotgan va tasdiq kutayotgan
    hujjatlarni ko'radi, "O'tkazma" tugmasi ishlaydi.
  * Shubhali hujjat tasdiqqa ketadi, sababi ko'rinadi; operatorda
    "Tasdiqlash" tugmasi yo'q, administratorda bor.
  * Jurnaldagi o'chirish tugmasi hujjatni serverda bekor qiladi
    (avval id turi mos kelmagani uchun hech narsa qilmasdi).
  * "Ochish" tugmasi hujjatni to'ldirilgan tahrirlash formasida ochadi.
  * Hammasi tugallangach smena yopiladi.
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
OP_LOGIN = "op_tug" + SUF
OP_PASSWORD = "Tugallan2026"
SHIFT_PASSWORD = "86420"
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


def receipt(tank_id, ttn, fact_kg=1000, on_road=False):
    body = {"operation": "receipt_auto", "tank_id": tank_id, "ref_number": ttn,
            "cargo_status": "on_road" if on_road else "arrived",
            "auto_number": "01 T 777 UG", "driver": "Test Tugallanmagan",
            "doc_mass_kg": 1000, "doc_density": 0.8}
    if not on_road:
        body.update({"fact_mass_kg": fact_kg, "fact_density": 0.8})
    return body


def status_of(token, doc_id):
    st, d = call("GET", f"/documents/{doc_id}", token)
    return d.get("status") if st == 200 else f"http {st}"


async def wait_for(pg, selector, timeout=10000):
    """Sahifa serverdan ma'lumot olib chizilguncha kutadi (sekin kompyuterda ham)."""
    try:
        await pg.wait_for_selector(selector, timeout=timeout)
    except Exception:
        pass   # topilmasa, keyingi tekshiruv FAIL ko'rsatadi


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


async def main():
    admin = fixtures.admin_token()
    dep = ensure_depot(admin, "TEST-SmenaA")
    tank = fixtures.ensure_tank_in(admin, dep, "TEST-SA1")
    fixtures.set_balance(admin, tank, 100_000)
    st, _ = call("GET", f"/shifts/current?depot_id={dep}", admin)
    if st == 200:
        # Oldingi yugurishdan qolgan qoralamalar smenani yopishga xalaqit bermasin
        st, docs = call("GET", "/documents?status=draft", admin)
        for d in docs if isinstance(docs, list) else []:
            call("POST", f"/documents/{d['document_id']}/cancel", admin, {"reason": "Test tozalash"})
        call("POST", f"/shifts/close?depot_id={dep}", admin, {})

    st, created = call("POST", "/users", admin, {
        "full_name": "Tugallanmagan Operator", "login": OP_LOGIN, "role": "operator",
        "depot_ids": [dep], "depot_id": dep,
        "password": OP_PASSWORD, "shift_password": SHIFT_PASSWORD})
    if st != 201:
        raise RuntimeError(f"Operator yaratilmadi: {created}")
    op_id = created["id"]
    st, b = call("POST", "/auth/login", body={"login": OP_LOGIN, "password": OP_PASSWORD})
    op = b["access_token"]
    st, shift = call("POST", "/shifts/open", op, {"depot_id": dep, "shift_password": SHIFT_PASSWORD})
    if st != 201:
        raise RuntimeError(f"Smena ochilmadi: {shift}")

    docs = {}
    for key, body in {
        "oddiy": receipt(tank, f"TTN-OD-{SUF}"),
        "shubhali": receipt(tank, f"TTN-SH-{SUF}", fact_kg=700),
        "ochirish": receipt(tank, f"TTN-OC-{SUF}"),
        "yolda": receipt(tank, f"TTN-YO-{SUF}", on_road=True),
    }.items():
        st, d = call("POST", "/documents", op, body)
        if st != 201:
            raise RuntimeError(f"{key} hujjati yaratilmadi: {d}")
        docs[key] = d

    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        errs = []
        prompt_answer = {"text": "Sinov uchun sabab"}

        async def on_dialog(dialog):
            await dialog.accept(prompt_answer["text"])

        # ------------------------------------------------------------ operator
        pg = await b.new_page(viewport={"width": 1500, "height": 1200})
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: asyncio.ensure_future(on_dialog(d)))
        await login(pg, "Foydalanuvchi", OP_LOGIN, OP_PASSWORD)

        print("\n1. Operator tugallanmagan hujjatlarni ko'radi")
        await wait_for(pg, "#unfinished_card")
        card = pg.locator("#unfinished_card")
        check("kartochka bor", await card.count() == 1)
        text = (await card.inner_text()) if await card.count() else ""
        for key in docs:
            check(f"'{key}' ro'yxatda", docs[key]["number"] in text, text[:200])
        check("'yo'lda' holati ko'rinadi", "YO'LDA" in text.upper(), text[:300])

        print("\n2. O'tkazma tugmasi")
        await pg.click(f"#unfinished_card tr:has-text('{docs['oddiy']['number']}') button:has-text(\"O'tkazma\")")
        await pg.wait_for_timeout(1500)
        check("oddiy hujjat provodka qilindi", status_of(admin, docs["oddiy"]["document_id"]) == "posted")
        text = await pg.locator("#unfinished_card").inner_text()
        check("ro'yxatdan chiqdi", docs["oddiy"]["number"] not in text)

        await pg.click(f"#unfinished_card tr:has-text('{docs['shubhali']['number']}') button:has-text(\"O'tkazma\")")
        await pg.wait_for_timeout(1500)
        check("shubhali hujjat tasdiqqa ketdi",
              status_of(admin, docs["shubhali"]["document_id"]) == "pending_approval")
        row = pg.locator(f"#unfinished_card tr:has-text('{docs['shubhali']['number']}')")
        row_text = await row.inner_text()
        check("holati 'Tasdiq kutmoqda'", "TASDIQ KUTMOQDA" in row_text.upper(), row_text)
        check("shubha sababi ko'rinadi", "Farq" in row_text, row_text)
        check("operatorda 'Tasdiqlash' yo'q", await row.locator("button:has-text('Tasdiqlash')").count() == 0)

        print("\n3. Jurnaldan o'chirish (bekor qilish)")
        await pg.evaluate("navigate('/prihodAvto')")
        await pg.wait_for_timeout(800)
        ttn = f"TTN-OC-{SUF}"
        await pg.click(f"tr:has-text('{ttn}') button[title=\"O'chirish\"]")
        await pg.wait_for_timeout(400)
        await pg.click("#confirmOverlay .solid-danger")
        await pg.wait_for_timeout(1500)
        check("serverda bekor qilindi", status_of(admin, docs["ochirish"]["document_id"]) == "cancelled")
        body = await pg.inner_text("body")
        check("jurnaldan yo'qoldi", ttn not in body)

        print("\n4. 'Ochish' tahrirlash formasini to'ldirib ochadi")
        await pg.evaluate("navigate('/')")
        await pg.wait_for_timeout(800)
        await pg.click(f"#unfinished_card tr:has-text('{docs['yolda']['number']}') button:has-text('Ochish')")
        await pg.wait_for_timeout(800)
        ttn_val = await pg.evaluate("(document.getElementById('f_prihodAvto_ttn')||{}).value")
        check("forma hujjat ma'lumoti bilan ochildi", ttn_val == f"TTN-YO-{SUF}", str(ttn_val))

        print("\n5. Tugallanmagan hujjat bor — smena yopilmaydi")
        st, r = call("POST", f"/shifts/close?depot_id={dep}", op, {})
        check("smena yopilmadi", st == 409 and "tugallanmagan" in str(r), f"{st} {r}")

        # ------------------------------------------------------- administrator
        print("\n6. Administrator qaror qiladi")
        ap = await b.new_page(viewport={"width": 1500, "height": 1200})
        ap.on("pageerror", lambda e: errs.append(str(e)))
        ap.on("dialog", lambda d: asyncio.ensure_future(on_dialog(d)))
        await login(ap, "Administrator", "admin1", "Admin12345")
        await wait_for(ap, f"#unfinished_card tr:has-text('{docs['shubhali']['number']}')")
        arow = ap.locator(f"#unfinished_card tr:has-text('{docs['shubhali']['number']}')")
        check("administrator tasdiq kutayotganni ko'radi", await arow.count() == 1)
        prompt_answer["text"] = "Qayta o'lchandi, to'g'ri"
        await arow.locator("button:has-text('Tasdiqlash')").click()
        await ap.wait_for_timeout(1500)
        check("tasdiqlandi va provodka qilindi",
              status_of(admin, docs["shubhali"]["document_id"]) == "posted")

        # Yo'ldagi hujjat — bekor qilinadi, shundan keyin smena yopiladi
        call("POST", f"/documents/{docs['yolda']['document_id']}/cancel", op, {"reason": "Test tugadi"})
        st, r = call("POST", f"/shifts/close?depot_id={dep}", op, {})
        check("hammasi tugallangach smena yopildi", st == 200, f"{st} {r}")

        check("sahifada JS xatosi yo'q", not errs, str(errs[:3]))
        await b.close()

    call("PATCH", f"/users/{op_id}", admin, {"is_active": False})
    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))
    raise SystemExit(1 if fails else 0)


asyncio.run(main())
