"""Prototip API bilan ishlayaptimi — brauzerda tekshirish."""
import os

#: Server manzili. Boshqa portda ishlayotgan bo'lsa:
#:   PowerShell:  $env:FLUXO_URL = "http://127.0.0.1:8010"
#:   bash:        export FLUXO_URL=http://127.0.0.1:8010
HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
import asyncio
from playwright.async_api import async_playwright

BASE = HOST + "/proto"
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


# Test o'z operatorini, bazasini va smenasini yaratadi. Avval operator1
# ishlatilardi va test faqat uning tasodifan ochiq smenasi bo'lsa o'tardi:
# smena moduli qo'shilgach, operator hujjat formasini faqat o'z ochiq smenasi
# bo'lsa ochadi.
import time
import fixtures
from fixtures import call

SUF = str(int(time.time()))[-5:]
OP_LOGIN = "op_proto" + SUF
OP_PASSWORD = "ProtoTest2026"
SHIFT_PASSWORD = "97531"


def prepare_operator():
    admin = fixtures.admin_token()
    st, depots = call("GET", "/refs/depots", admin)
    dep = next((d for d in depots if d["name"] == "TEST-Proto"), None)
    if dep is None:
        st, dep = call("POST", "/refs/depots", admin, {"name": "TEST-Proto"})
    elif not dep["is_active"]:
        call("PATCH", f"/refs/depots/{dep['id']}", admin, {"is_active": True})
    fixtures.ensure_tank_in(admin, dep["id"], "TEST-PR1")
    st, cur = call("GET", f"/shifts/current?depot_id={dep['id']}", admin)
    if st == 200:
        call("POST", f"/shifts/close?depot_id={dep['id']}", admin, {})
    st, user = call("POST", "/users", admin, {
        "full_name": "Proto Test Operatori", "login": OP_LOGIN, "role": "operator",
        "depot_ids": [dep["id"]], "depot_id": dep["id"],
        "password": OP_PASSWORD, "shift_password": SHIFT_PASSWORD})
    if st != 201:
        raise RuntimeError(f"Operator yaratilmadi: {user}")
    st, b = call("POST", "/auth/login", body={"login": OP_LOGIN, "password": OP_PASSWORD})
    st, shift = call("POST", "/shifts/open", b["access_token"],
                     {"depot_id": dep["id"], "shift_password": SHIFT_PASSWORD})
    if st != 201:
        raise RuntimeError(f"Smena ochilmadi: {shift}")
    return admin, dep["id"], user["id"], b["access_token"]


async def main():
    admin, depot_id, op_id, op_token = prepare_operator()
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1500, "height": 1000})
        errors = []
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append("PAGEERROR " + str(e)))
        await pg.goto(BASE)
        await pg.wait_for_timeout(1500)

        print("\n1. Adapter yuklandi")
        has = await pg.evaluate("typeof window.apiLogin === 'function'")
        check("apiLogin mavjud", has)
        over = await pg.evaluate("window.persist.toString().includes('docs')")
        check("persist ustiga yozildi", over)

        print("\n2. Server orqali kirish")
        await pg.click("button.auth-role-btn:has-text('Foydalanuvchi')")
        await pg.wait_for_timeout(400)
        await pg.fill("#auth_username", OP_LOGIN)
        await pg.fill("#auth_password", OP_PASSWORD)
        await pg.click("button.btn.primary:has-text('Kirish')")
        await pg.wait_for_timeout(2500)
        shell = await pg.is_visible("#shell")
        check("tizimga kirildi", shell, await pg.inner_text("#auth_error") if not shell else "")
        tok = await pg.evaluate("sessionStorage.getItem('fluxo_api_token')")
        check("token saqlandi", bool(tok))

        print("\n3. Spravochniklar serverdan keldi")
        refs = await pg.evaluate("""() => ({
            bases: (DB.refs.bases||[]).length,
            nomen: (DB.refs.nomenclature||[]).length,
            tanks: (DB.refs.reservoirs||[]).length,
            tankNames: (DB.refs.reservoirs||[]).map(r=>r.name).slice(0,5),
            nomenNames: (DB.refs.nomenclature||[]).map(n=>n.name).slice(0,5),
        })""")
        print("     ", refs)
        check("neftbazalar keldi", refs["bases"] > 0)
        check("nomenklatura keldi", refs["nomen"] > 0)
        check("rezervuarlar keldi", refs["tanks"] > 0)

        print("\n4. Hujjatlar bo'sh (yangi baza)")
        docs = await pg.evaluate("Object.fromEntries(Object.entries(DB.docs).map(([k,v])=>[k,v.length]))")
        print("     ", docs)
        check("barcha hujjat turlari bor", len(docs) >= 8 and all(k in docs for k in ["prihodAvto","spisaniya"]), str(docs))

        await pg.screenshot(path="/tmp/proto_dash.png")

        print("\n5. Kirim — Avtotransport formasi")
        await pg.click("text=Kirim")
        await pg.wait_for_timeout(500)
        await pg.click("text=Avtotransport")
        await pg.wait_for_timeout(900)
        await pg.click("button:has-text('Yangi hujjat')")
        try:
            await pg.wait_for_selector("#f_prihodAvto_opDate", timeout=8000)
        except Exception:
            pass
        check("forma ochildi", await pg.is_visible("#f_prihodAvto_opDate"))
        await pg.screenshot(path="/tmp/proto_form.png")

        real = [e for e in errors if "favicon" not in e and "ERR_TUNNEL" not in e
                and "fonts.googleapis" not in e]
        check("konsolda xato yo'q", not real, str(real[:4]))
        await b.close()

    # Tozalash: smena yopiladi, sinov operatori arxivga olinadi
    call("POST", f"/shifts/close?depot_id={depot_id}", op_token, {})
    call("PATCH", f"/users/{op_id}", admin, {"is_active": False})
    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))


asyncio.run(main())
