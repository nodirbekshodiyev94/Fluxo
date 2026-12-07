"""Rezervuar va mahsulot bog'lanishi, hamda boshqaruv panelidagi ko'rinish.

Bir rezervuarda bir vaqtda bitta mahsulot turadi. Shuning uchun rezervuar
tanlanganda nomenklatura o'sha mahsulotga qotiriladi — formada ham,
serverda ham.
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
    ctx = fixtures.setup(balance_kg=80_000)
    print(f"     muhit: {ctx['base']} / {ctx['tank']} / {ctx['product']}")

    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1500, "height": 1150})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(BASE)
        await pg.wait_for_timeout(1500)
        if await pg.is_visible("button.auth-role-btn"):
            await pg.click("button.auth-role-btn:has-text('Administrator')")
            await pg.wait_for_timeout(300)
            await pg.fill("#auth_username", "admin1")
            await pg.fill("#auth_password", "Admin12345")
            await pg.click("button.btn.primary:has-text('Kirish')")
            await pg.wait_for_timeout(2500)

        print("\n1. Formada rezervuar tanlanganda nomenklatura qotiriladi")
        await pg.click("text=Kirim")
        await pg.wait_for_timeout(400)
        await pg.click("text=Avtotransport")
        await pg.wait_for_timeout(800)
        await pg.click("button:has-text('Yangi hujjat')")
        await pg.wait_for_timeout(900)
        await pg.select_option("#f_prihodAvto_base", ctx["base"])
        await pg.wait_for_timeout(500)
        await pg.select_option("#f_prihodAvto_reservoir", ctx["tank"])
        await pg.wait_for_timeout(700)

        nom = await pg.input_value("#f_prihodAvto_nomenclature")
        check("nomenklatura avtomatik to'ldi", nom == ctx["product"], nom)
        opts = await pg.evaluate(
            "Array.from(document.getElementById('f_prihodAvto_nomenclature').options||[])"
            ".map(o=>o.value)")
        check("boshqa mahsulot tanlab bo'lmaydi", opts == [ctx["product"]], str(opts))
        check("izoh chiqdi", await pg.is_visible("#nomlock_prihodAvto"))
        await pg.screenshot(path="/tmp/tanklock.png")

        print("\n2. Server ham mos kelmagan mahsulotni rad etadi")
        r = await pg.evaluate("""async ([tankId, productId]) => {
            const other = (window.API_REF.products||[]).find(p => p.id !== productId);
            if (!other) return {skipped: true};
            try {
                await window.apiRequest('/documents', {method:'POST', body: JSON.stringify({
                    operation: 'receipt_auto', tank_id: tankId, product_id: other.id,
                    ref_number: 'TTN-LOCK', cargo_status: 'on_road',
                    doc_mass_kg: 1000, doc_density: 0.75,
                })});
                return {ok: true};
            } catch (e) { return {ok: false, msg: e.message, status: e.status}; }
        }""", [ctx["tank_id"], ctx["product_id"]])
        print("     ", r)
        if r.get("skipped"):
            print("      (bazada boshqa mahsulot yo'q — tekshiruv o'tkazib yuborildi)")
        else:
            check("server rad etdi", r.get("ok") is False and r.get("status") == 422, str(r))
            check("xabarda rezervuar nomi bor", ctx["tank"] in str(r.get("msg", "")),
                  str(r.get("msg")))

        print("\n3. Boshqaruv panelida rezervuar ko'rinishi")
        await pg.click("text=Boshqaruv paneli")
        await pg.wait_for_timeout(1500)
        shown = await pg.evaluate("""() => Array.from(document.querySelectorAll('.tank')).map(t => ({
            name: t.querySelector('.name')?.textContent.trim(),
            pct: t.querySelector('.pct')?.textContent.trim(),
            product: t.querySelectorAll('.qty')[0]?.textContent.trim(),
            fill: t.querySelector('.fill')?.getAttribute('style'),
        }))""")
        mine = next((s for s in shown if ctx["tank"] in (s["name"] or "")), None)
        print("     ", mine)
        check("rezervuar panelda bor", mine is not None,
              str([s["name"] for s in shown]))
        if mine:
            check("turi ko'rinadi", "RVS" in mine["name"], mine["name"])
            check("mahsuloti ko'rinadi", ctx["product"] in (mine["product"] or ""),
                  str(mine["product"]))
            check("undefined yo'q", "undefined" not in str(mine), str(mine))
            # 80 000 kg / 0.8 = 100 000 l; sig'im 1 000 000 l -> 10%
            check("to'lish foizi hisoblandi",
                  mine["pct"] not in (None, "", "0%"), str(mine["pct"]))
        await pg.screenshot(path="/tmp/dash_fixed.png")

        check("sahifa xatosi yo'q", not errs, str(errs[:3]))
        await b.close()

    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))


asyncio.run(main())
