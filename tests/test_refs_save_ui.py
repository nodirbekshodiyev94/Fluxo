"""Spravochnikni saqlash faqat o'zgargan narsani serverga yuboradi.

Avval har saqlashda (masalan, bitta rezervuar arxivlanganda ham) barcha
yo'qotish me'yorlari qayta PUT qilinardi va audit jurnalida bo'sh
"o'zgardi" yozuvlari to'planardi. Endi o'zgarmagan me'yor yuborilmaydi.
"""
import asyncio
import os

from playwright.async_api import async_playwright

import fixtures

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
BASE = HOST + "/proto"
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


async def main():
    ctx = fixtures.setup(norm_percent=0.5)

    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1400, "height": 900})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        calls = []
        pg.on("request", lambda r: calls.append((r.method, r.url.split("?")[0].replace(HOST, ""))))

        await pg.goto(BASE)
        await pg.wait_for_timeout(1200)
        if await pg.is_visible("button.auth-role-btn"):
            await pg.click("button.auth-role-btn:has-text('Administrator')")
            await pg.wait_for_timeout(300)
        await pg.fill("#auth_username", "admin1")
        await pg.fill("#auth_password", "Admin12345")
        await pg.click("button.btn.primary:has-text('Kirish')")
        await pg.wait_for_timeout(2500)

        print("\n1. Hech narsa o'zgarmagan holda saqlash")
        calls.clear()
        await pg.evaluate("persist('refs')")
        await pg.wait_for_timeout(500)
        puts = [c for c in calls if c == ("PUT", "/refs/loss-norms")]
        writes = [c for c in calls if c[0] in ("POST", "PUT", "PATCH", "DELETE")]
        check("me'yorlar qayta yuborilmadi", not puts, str(puts))
        check("serverga hech qanday yozuv ketmadi", not writes, str(writes))

        print("\n2. Bitta me'yor o'zgarsa — faqat o'sha yuboriladi")
        changed = await pg.evaluate(f"""() => {{
            const row = (DB.refs.normPotr || []).find(n => n.base === '{ctx["base"]}'
                                                      && n.nomenclature === '{ctx["product"]}');
            if (!row) return false;
            row.percent = 0.55;
            return true; }}""")
        check("sinov me'yori ro'yxatda", changed)
        calls.clear()
        await pg.evaluate("persist('refs')")
        await pg.wait_for_timeout(500)
        puts = [c for c in calls if c == ("PUT", "/refs/loss-norms")]
        check("faqat bitta PUT ketdi", len(puts) == 1, str(puts))

        check("sahifada JS xatosi yo'q", not errs, str(errs[:3]))
        await b.close()

    # Me'yorni boshlang'ich holatiga qaytaramiz
    fixtures.set_norm(ctx["token"], ctx["depot_id"], ctx["product_id"], 0.5)
    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))
    raise SystemExit(1 if fails else 0)


asyncio.run(main())
