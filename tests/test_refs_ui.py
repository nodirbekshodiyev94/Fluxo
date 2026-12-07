"""Ma'lumotnomalar sahifasidan tugma bosib qo'shish serverga yetadimi."""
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
        pg = await b.new_page(viewport={"width": 1500, "height": 1050})
        errors = []
        pg.on("pageerror", lambda e: errors.append("PAGEERROR " + str(e)))
        await pg.goto(BASE)
        await pg.wait_for_timeout(1200)
        await pg.click("button.auth-role-btn:has-text('Administrator')")
        await pg.wait_for_timeout(300)
        await pg.fill("#auth_username", "admin1")
        await pg.fill("#auth_password", "Admin12345")
        await pg.click("button.btn.primary:has-text('Kirish')")
        await pg.wait_for_timeout(2500)

        await pg.click("text=Ma'lumotnomalar")
        await pg.wait_for_timeout(1200)
        await pg.screenshot(path="/tmp/refs_page.png")

        print("\n1. Viloyatlar bo'limiga o'tamiz")
        await pg.click("text=Viloyatlar")
        await pg.wait_for_timeout(800)
        visible = await pg.is_visible("#ref_new_flat")
        check("qo'shish maydoni bor", visible)

        if visible:
            await pg.fill("#ref_new_flat", "Buxoro viloyati")
            await pg.click("button:has-text(\"Qo'shish\")")
            await pg.wait_for_timeout(2200)

            server = await pg.evaluate("""async () => {
                const l = await window.apiRequest('/refs/lookups');
                return l.data.filter(x => x.kind === 'region').map(x => x.value);
            }""")
            print("     serverdagi viloyatlar:", server)
            check("viloyat serverga yozildi", "Buxoro viloyati" in server, str(server))

            text = await pg.inner_text("body")
            check("ro'yxatda ko'rindi", "Buxoro viloyati" in text)

        await pg.screenshot(path="/tmp/refs_region.png")
        check("sahifa xatosi yo'q", not errors, str(errors[:3]))
        await b.close()

    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))


asyncio.run(main())
