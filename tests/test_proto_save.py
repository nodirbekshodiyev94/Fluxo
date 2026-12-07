"""Prototip formasidan kiritilgan hujjat serverga tushadimi.

Bu eng muhim zanjir: Fluxo prototipining o'z formasi -> API -> PostgreSQL ->
jurnalga qaytish.
"""
import asyncio
import os
import time

from playwright.async_api import async_playwright

import fixtures

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
BASE = HOST + "/proto"
TTN = "TTN-PROTO-" + str(int(time.time()))[-5:]
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


async def main():
    ctx = fixtures.setup(balance_kg=20_000)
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

        print("\n1. Forma to'ldiriladi")
        await pg.click("text=Kirim")
        await pg.wait_for_timeout(400)
        await pg.click("text=Avtotransport")
        await pg.wait_for_timeout(800)
        await pg.click("button:has-text('Yangi hujjat')")
        await pg.wait_for_timeout(900)

        await pg.fill("#f_prihodAvto_ttn", TTN)
        await pg.select_option("#f_prihodAvto_base", ctx["base"])
        await pg.wait_for_timeout(500)
        await pg.select_option("#f_prihodAvto_reservoir", ctx["tank"])
        await pg.wait_for_timeout(600)
        # Rezervuarga mahsulot biriktirilgan — nomenklatura o'zi to'ladi
        nom = await pg.input_value("#f_prihodAvto_nomenclature")
        check("nomenklatura o'zi to'ldi", nom == ctx["product"], nom)

        await pg.fill("#f_prihodAvto_autoNum", "01 A 123 BC")
        await pg.fill("#f_prihodAvto_driver", "Aziz Karimov")
        await pg.fill("#f_prihodAvto_docKg", "15000")
        await pg.fill("#f_prihodAvto_docDensity", "0.800")
        await pg.wait_for_timeout(400)

        print("\n2. Saqlaymiz")
        await pg.click("button:has-text('Saqlash')")
        await pg.wait_for_timeout(2500)
        await pg.screenshot(path="/tmp/proto_saved.png")

        print("\n3. Serverda bormi")
        server = await pg.evaluate("""async (ttn) => {
            const r = await window.apiRequest('/documents/journal?limit=100');
            const mine = r.data.filter(d => (d.fields || {}).ref_number === ttn);
            return mine.map(d => ({n: d.number, s: d.status,
                                   kg: (d.fields||{}).doc_mass_kg}));
        }""", TTN)
        print("     ", server)
        check("serverda hujjat paydo bo'ldi", len(server) == 1, str(server))
        if server:
            check("qoralama holatida", server[0]["s"] == "draft", str(server[0]))
            check("miqdor saqlandi", str(server[0]["kg"]).startswith("15000"),
                  str(server[0]["kg"]))

        print("\n4. Jurnalda ko'rinadimi")
        journal = await pg.evaluate("""(ttn) =>
            (DB.docs.prihodAvto||[]).filter(d => d.ttn === ttn)
                .map(d => ({ttn: d.ttn, kg: d.docKg, st: d.status}))""", TTN)
        print("     ", journal)
        check("jurnalda ko'rindi", len(journal) == 1, str(journal))

        text = await pg.inner_text("body")
        check("TTN jadvalda ko'rinadi", TTN in text)

        real = [e for e in errs if "favicon" not in e]
        check("sahifa xatosi yo'q", not real, str(real[:3]))
        await b.close()

    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))


asyncio.run(main())
