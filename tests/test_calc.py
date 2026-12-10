"""Kamomad hisobi.

Tekshiriladi: nakladnoy 24000, fakt 22000 bo'lganda tizim kamomadni 2000 kg
deb ko'rsatadimi va rezervuarga FAKT miqdorini yozadimi.

Me'yor farqni yashirmasligi kerak — u faqat dalolatnoma kerakmi-yo'qmi
degan savolga javob beradi.
"""
import asyncio
import os

from playwright.async_api import async_playwright

import fixtures
from fixtures import call

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
BASE = HOST + "/proto"
fails = []

DOC_KG = 24000
FACT_KG = 22000
DIFF_KG = FACT_KG - DOC_KG          # -2000


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


async def main():
    # Sinov muhiti: o'z bazasi, mahsuloti va rezervuari
    ctx = fixtures.setup(balance_kg=50_000, norm_percent=10)
    # Oldingi yugurishlardan qolgan shubhali test hujjatlari (TTN-CALC-*) —
    # faqat TEST-Baza ning shu smenasida, faqat shu testniki
    st, sh = call("GET", f"/shifts/current?depot_id={ctx['depot_id']}", ctx["token"])
    if st == 200 and sh.get("shift_id"):
        st, old = call("GET", f"/documents?status=pending_approval&shift_id={sh['shift_id']}&limit=200",
                       ctx["token"])
        for d in old if isinstance(old, list) else []:
            if d.get("shift_id") == sh["shift_id"] and str(d.get("ttn_number") or "").startswith("TTN-CALC"):
                call("POST", f"/documents/{d['document_id']}/approval", ctx["token"],
                     {"decision": "rejected", "reason": "Test tozalash"})
                call("POST", f"/documents/{d['document_id']}/cancel", ctx["token"],
                     {"reason": "Test tozalash"})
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

        print("\n1. Me'yor 10% — farq me'yor ICHIDA")
        r = await pg.evaluate("""async ([tankId, docKg, factKg]) => {
            const doc = await window.apiRequest('/documents', {method:'POST', body: JSON.stringify({
                operation:'receipt_auto', tank_id: tankId,
                ref_number:'TTN-CALC-1', cargo_status:'arrived',
                auto_number:'01 A 111 AA', driver:'Test',
                doc_mass_kg: docKg, doc_density: 0.807,
                fact_mass_kg: factKg, fact_density: 0.800,
            })});
            const before = (await window.apiRequest('/refs/tanks')).data
                .find(t => t.id === tankId).balance_kg;
            const post = await window.apiRequest(
                `/documents/${doc.data.document_id}/post`, {method:'POST'});
            const after = (await window.apiRequest('/refs/tanks')).data
                .find(t => t.id === tankId).balance_kg;
            return {line: doc.data.lines[0], warnings: post.data.warnings,
                    delta: Number(after) - Number(before)};
        }""", [ctx["tank_id"], DOC_KG, FACT_KG])
        print("     ", r["line"])
        check("farq -2000 kg", abs(float(r["line"]["diff_kg"]) - DIFF_KG) < 0.01,
              str(r["line"]["diff_kg"]))
        check("qabul qilingan = fakt", abs(float(r["line"]["accepted_kg"]) - FACT_KG) < 0.01,
              str(r["line"]["accepted_kg"]))
        check("rezervuarga fakt tushdi", abs(r["delta"] - FACT_KG) < 0.01, str(r["delta"]))
        check("me'yor ichida — dalolatnoma shart emas",
              abs(float(r["line"]["shortage_surplus_kg"])) < 0.01,
              str(r["line"]["shortage_surplus_kg"]))

        print("\n2. Me'yor 1% — farq me'yordan OSHDI")
        fixtures.set_norm(ctx["token"], ctx["depot_id"], ctx["product_id"], 1)
        r2 = await pg.evaluate("""async ([tankId, docKg, factKg]) => {
            const doc = await window.apiRequest('/documents', {method:'POST', body: JSON.stringify({
                operation:'receipt_auto', tank_id: tankId,
                ref_number:'TTN-CALC-2', cargo_status:'arrived',
                auto_number:'01 A 222 AA', driver:'Test',
                doc_mass_kg: docKg, doc_density: 0.807,
                fact_mass_kg: factKg, fact_density: 0.800,
            })});
            const post = await window.apiRequest(
                `/documents/${doc.data.document_id}/post`, {method:'POST'});
            return {line: doc.data.lines[0], status: post.status,
                    warnings: post.data.warnings, id: doc.data.document_id};
        }""", [ctx["tank_id"], DOC_KG, FACT_KG])
        print("     ", r2["line"])
        print("      ogohlantirish:", r2["warnings"])
        check("farq o'zgarmadi", abs(float(r2["line"]["diff_kg"]) - DIFF_KG) < 0.01,
              str(r2["line"]["diff_kg"]))
        check("qabul qilingan hali ham fakt",
              abs(float(r2["line"]["accepted_kg"]) - FACT_KG) < 0.01,
              str(r2["line"]["accepted_kg"]))
        # 24000 * 1% = 240 chegara; 2000 - 240 = 1760 me'yordan oshgan
        check("me'yordan oshgan qism hisoblandi",
              abs(float(r2["line"]["shortage_surplus_kg"]) + 1760) < 1,
              str(r2["line"]["shortage_surplus_kg"]))
        check("dalolatnoma haqida ogohlantirildi",
              any("alolatnoma" in w for w in (r2["warnings"] or [])), str(r2["warnings"]))
        # Shubhali hujjat tasdiqqa ketgan — test o'zidan keyin tozalaydi. Avval u
        # TEST-Baza'da qolib ketardi va admin kartochkasida boshqa testlarning
        # bir xil raqamli hujjatlari bilan to'qnashardi.
        if r2.get("id"):
            call("POST", f"/documents/{r2['id']}/approval", ctx["token"],
                 {"decision": "rejected", "reason": "Test tozalash"})
            call("POST", f"/documents/{r2['id']}/cancel", ctx["token"], {"reason": "Test tozalash"})

        print("\n3. Formadagi jonli hisob")
        await pg.evaluate("window.loadDB()")
        await pg.wait_for_timeout(1500)
        await pg.click("text=Kirim")
        await pg.wait_for_timeout(400)
        await pg.click("text=Avtotransport")
        await pg.wait_for_timeout(800)
        await pg.click("button:has-text('Yangi hujjat')")
        await pg.wait_for_timeout(900)
        await pg.select_option("#f_prihodAvto_base", ctx["base"])
        await pg.wait_for_timeout(500)
        await pg.select_option("#f_prihodAvto_reservoir", ctx["tank"])
        await pg.wait_for_timeout(600)
        await pg.select_option("#f_prihodAvto_cargoStatus", "Yetib kelgan")
        await pg.wait_for_timeout(400)
        await pg.fill("#f_prihodAvto_docKg", str(DOC_KG))
        await pg.fill("#f_prihodAvto_factKg", str(FACT_KG))
        await pg.wait_for_timeout(700)
        vals = await pg.evaluate("""() => ({
            short: document.getElementById('av_short')?.textContent,
            surplus: document.getElementById('av_surplus')?.textContent,
            acc: document.getElementById('av_acc')?.textContent,
            warn: document.getElementById('av_norm_warning')?.style.display,
            warnText: document.getElementById('av_norm_warning')?.textContent,
        })""")
        print("     ", vals)
        digits = lambda s: "".join(c for c in (s or "") if c.isdigit())
        check("formada kamomad 2000", digits(vals["short"]).startswith("2000"), str(vals))
        check("formada ortiqcha nol", digits(vals["surplus"]).rstrip("0") == "",
              str(vals["surplus"]))
        check("formada qabul 22000", digits(vals["acc"]).startswith("22000"), str(vals))
        # Me'yor 1% — 2000 kg undan oshadi, demak ogohlantirish ko'rinishi kerak
        check("me'yor ogohlantirishi ko'rindi", vals["warn"] == "block", str(vals))

        await pg.screenshot(path="/tmp/calc.png")
        check("sahifa xatosi yo'q", not errs, str(errs[:3]))
        await b.close()

    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))


asyncio.run(main())
