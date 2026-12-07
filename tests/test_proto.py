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


async def main():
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
        await pg.fill("#auth_username", "operator1")
        await pg.fill("#auth_password", "Operator12345")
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
        await pg.wait_for_timeout(900)
        check("forma ochildi", await pg.is_visible("#f_prihodAvto_opDate"))
        await pg.screenshot(path="/tmp/proto_form.png")

        real = [e for e in errors if "favicon" not in e and "ERR_TUNNEL" not in e
                and "fonts.googleapis" not in e]
        check("konsolda xato yo'q", not real, str(real[:4]))
        await b.close()

    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))


asyncio.run(main())
