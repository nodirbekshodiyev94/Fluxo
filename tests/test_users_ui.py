"""Login sozlamalari sahifasi serverga ulanganmi."""
import os

#: Server manzili. Boshqa portda ishlayotgan bo'lsa:
#:   PowerShell:  $env:FLUXO_URL = "http://127.0.0.1:8010"
#:   bash:        export FLUXO_URL=http://127.0.0.1:8010
HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
import asyncio
import time
from playwright.async_api import async_playwright

BASE = HOST + "/proto"
SUF = str(int(time.time()))[-5:]
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1500, "height": 1100})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: asyncio.ensure_future(d.accept("")))
        await pg.goto(BASE)
        await pg.wait_for_timeout(1500)
        if await pg.is_visible("button.auth-role-btn"):
            await pg.click("button.auth-role-btn:has-text('Administrator')")
            await pg.wait_for_timeout(300)
            await pg.fill("#auth_username", "admin1")
            await pg.fill("#auth_password", "Admin12345")
            await pg.click("button.btn.primary:has-text('Kirish')")
            await pg.wait_for_timeout(2500)

        print("\n1. Login sozlamalari sahifasi")
        await pg.click("text=Login sozlamalari")
        await pg.wait_for_timeout(1200)
        body = await pg.inner_text("body")
        check("admin1 ro'yxatda", "admin1" in body, body[:200].replace("\n", " "))
        check("parol ustuni yo'q", "SHAXSIY PAROL" not in body.upper(), "")
        check("rol ustuni bor", "ROL" in body.upper())
        await pg.screenshot(path="/tmp/users_page.png")

        print("\n2. Yangi operator qo'shish")
        await pg.click("button:has-text('Yangi foydalanuvchi')")
        await pg.wait_for_timeout(700)
        await pg.fill("#user_new_fullName", "Ekran Operatori")
        await pg.fill("#user_new_username", "ui_op" + SUF)
        await pg.select_option("#user_new_role", "operator")
        bases = await pg.evaluate(
            "Array.from(document.getElementById('user_new_bases').options).map(o=>o.value)")
        print("      bazalar:", bases)
        await pg.select_option("#user_new_bases", bases[:2])
        await pg.fill("#user_new_password", "EkranParol1")
        await pg.fill("#user_new_shiftPassword", "54321")
        await pg.click("button:has-text(\"Qo'shish\")")
        await pg.wait_for_timeout(2000)

        cred = await pg.is_visible("#cred_box")
        check("parollar oynasi chiqdi", cred)
        if cred:
            txt = await pg.inner_text("#cred_box")
            check("login ko'rsatildi", ("ui_op" + SUF) in txt, txt[:120])
            check("parol ko'rsatildi", "EkranParol1" in txt, txt[:120])
            check("smena paroli ko'rsatildi", "54321" in txt, txt[:120])
            await pg.click("#cred_box button")
            await pg.wait_for_timeout(1200)

        body = await pg.inner_text("body")
        check("ro'yxatda paydo bo'ldi", "Ekran Operatori" in body)
        check("ikkala baza ko'rinadi", body.count(bases[0]) >= 1 and bases[1] in body, "")

        print("\n3. Serverda ham bormi")
        srv = await pg.evaluate("""async () => {
            const r = await window.apiRequest('/users');
            return r.data.map(u => [u.login, u.role, u.depots, u.is_active]);
        }""")
        print("      ", srv)
        row = next((u for u in srv if u[0] == "ui_op" + SUF), None)
        check("serverda yaratildi", row is not None, str(srv))
        if row:
            check("roli operator", row[1] == "operator", str(row))
            check("ikkita bazaga biriktirildi", len(row[2]) == 2, str(row))

        print("\n4. Yangi operator bilan kirish")
        await pg.evaluate("window.apiLogout(); localStorage.clear();")
        await pg.goto(BASE)
        await pg.wait_for_timeout(1500)
        await pg.click("button.auth-role-btn:has-text('Foydalanuvchi')")
        await pg.wait_for_timeout(300)
        await pg.fill("#auth_username", "ui_op" + SUF)
        await pg.fill("#auth_password", "EkranParol1")
        await pg.click("button.btn.primary:has-text('Kirish')")
        await pg.wait_for_timeout(2500)
        check("operator kirdi", await pg.is_visible("#shell"))
        me = await pg.evaluate("({role: CURRENT_ROLE, user: CURRENT_USER})")
        print("      ", me)
        check("roli user", me["role"] == "user", str(me))

        print("\n5. Mehmon roli interfeysda")
        await pg.evaluate("window.apiLogout(); localStorage.clear();")
        await pg.goto(BASE)
        await pg.wait_for_timeout(1200)
        g = await pg.evaluate("""async () => {
            // mehmon yaratish uchun admin bo'lib kiramiz
            const t = await (await fetch('/auth/login', {method:'POST',
                headers:{'Content-Type':'application/json'},
                body: JSON.stringify({login:'admin1', password:'Admin12345'})})).json();
            const r = await fetch('/users', {method:'POST',
                headers:{'Content-Type':'application/json','Authorization':'Bearer '+t.access_token},
                body: JSON.stringify({full_name:'Ekran Mehmoni', login:'ui_guest""" + SUF + """',
                    role:'guest', depot_ids:[], password:'MehmonParol1'})});
            return {status: r.status};
        }""")
        print("      mehmon yaratish:", g)
        await pg.click("button.auth-role-btn:has-text('Mehmon')")
        await pg.wait_for_timeout(300)
        await pg.fill("#auth_username", "ui_guest" + SUF)
        await pg.fill("#auth_password", "MehmonParol1")
        await pg.click("button.btn.primary:has-text('Kirish')")
        await pg.wait_for_timeout(2500)
        check("mehmon kirdi", await pg.is_visible("#shell"))
        role = await pg.evaluate("CURRENT_ROLE")
        check("roli guest", role == "guest", str(role))

        await pg.screenshot(path="/tmp/guest_view.png")
        real = [e for e in errs if "favicon" not in e]
        check("sahifa xatosi yo'q", not real, str(real[:3]))
        await b.close()

    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))


asyncio.run(main())
