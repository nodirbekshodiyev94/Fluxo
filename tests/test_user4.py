"""Foydalanuvchi aytgan to'rtta kamchilik tuzatildimi."""
import asyncio
import os

from playwright.async_api import async_playwright

import fixtures

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
#: Sinov rezervuari — fixtures yaratadi, shuning uchun har qanday bazada ishlaydi
TANK = fixtures.TANK_CODE

BASE = HOST + "/proto"
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


async def main():
    ctx = fixtures.setup(balance_kg=50000)
    print(f"     muhit: {ctx['base']} / {ctx['tank']}")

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

        print("\n1. Boshqa bazadagi rezervuarga kirim qilish mumkinmi")
        r = await pg.evaluate("""async () => {
            const tank = (window.API_REF.tanks||[]).find(t => t.code === '__TANK__');
            if (!tank) return {err:'1019 serverda yo\\'q', codes:(window.API_REF.tanks||[]).map(t=>t.code)};
            const cur = await window.apiRequest(`/shifts/current?depot_id=${tank.depot_id}`).catch(()=>null);
            if (!cur || cur.data.status !== 'open')
                await window.apiRequest('/shifts/open', {method:'POST', body: JSON.stringify({depot_id: tank.depot_id})});
            try {
                const doc = await window.apiRequest('/documents', {method:'POST', body: JSON.stringify({
                    operation:'receipt_auto', tank_id: tank.id,
                    ref_number:'TTN-1019', cargo_status:'arrived',
                    auto_number:'01 A 555 AA', driver:'Test',
                    doc_mass_kg: 22000, doc_density: 0.806,
                    fact_mass_kg: 21500, fact_density: 0.803,
                })});
                const post = await window.apiRequest(`/documents/${doc.data.document_id}/post`, {method:'POST'});
                return {ok:true, status: post.status, number: doc.data.number};
            } catch(e) { return {ok:false, msg:e.message, status:e.status}; }
        }""".replace("__TANK__", TANK))
        print("     ", r)
        check("1019 ga hujjat kiritildi", r.get("ok") is True, str(r))
        check("provodka o'tdi", r.get("status") in (200, 202), str(r))

        print("\n2. Spravochnik va boshqaruv paneli bir xil rezervuarlarni ko'rsatadimi")
        await pg.evaluate("window.loadDB()")
        await pg.wait_for_timeout(1500)
        r = await pg.evaluate("""() => ({
            calib: (DB.refs.reservoirCalib.main||[]).map(x=>x.number).sort(),
            dash: (DB.refs.reservoirs||[]).map(x=>x.name).sort(),
            server: (window.API_REF.tanks||[]).filter(t=>t.status==='active').map(t=>t.code).sort(),
        })""".replace("__TANK__", TANK))
        print("     ", r)
        check("spravochnik = server", r["calib"] == r["server"], str(r))
        check("panel = server", r["dash"] == r["server"], str(r))

        print("\n3. Qoldiq va to'lish foizi")
        r = await pg.evaluate("""() => {
            const t = (window.API_REF.tanks||[]).find(x => x.code === '__TANK__');
            const d = (DB.refs.reservoirs||[]).find(x => x.name === '__TANK__');
            const c = (DB.refs.reservoirCalib.main||[]).find(x => x.number === '__TANK__');
            return {server:{bal:t.balance_kg, balL:t.balance_l, cap:t.capacity_l},
                    dash:{kg:d.balanceKg, l:d.balanceL, vol:d.volume},
                    table:{kg:c.netWeightKg, l:c.netVolumeLiter}};
        }""".replace("__TANK__", TANK))
        print("     ", r)
        # 28035 o'lchov + 22000 qabul qilingan = 50035 kg
        check("qoldiq o'lchovdan oshdi", float(r["server"]["bal"]) > 28035, str(r["server"]))
        check("panel va spravochnik bir xil",
              abs(float(r["dash"]["kg"]) - float(r["table"]["kg"])) < 0.01, str(r))
        check("sig'im litrda to'g'ri",
              abs(float(r["dash"]["vol"]) - fixtures.TANK_CAPACITY_L) < 1, str(r["dash"]))

        print("\n4. Boshqaruv panelida ko'rinish")
        await pg.click("text=Boshqaruv paneli")
        await pg.wait_for_timeout(1500)
        shown = await pg.evaluate("""() => Array.from(document.querySelectorAll('.tank')).map(t => ({
            name: t.querySelector('.name')?.textContent.trim(),
            pct: t.querySelector('.pct')?.textContent.trim(),
            fill: t.querySelector('.fill')?.getAttribute('style'),
            lines: Array.from(t.querySelectorAll('.qty')).map(q=>q.textContent.trim()),
        }))""".replace("__TANK__", TANK))
        for sh in shown:
            print("     ", sh)
        t = next((x for x in shown if TANK in (x["name"] or "")), None)
        check("1019 panelda bor", t is not None, str(shown))
        if t:
            pct = float(t["pct"].replace("%", ""))
            # Foiz hajm bo'yicha hisoblanadi: litrdagi qoldiq / litrdagi sig'im.
            # Qattiq son yozmaymiz — testda nechta hujjat o'tganiga bog'liq.
            kutilgan = round(float(r["dash"]["l"]) / fixtures.TANK_CAPACITY_L * 100, 2)
            check("to'lish foizi nolga teng emas", pct > 0, t["pct"])
            check("to'lish foizi hajmdan hisoblangan", abs(pct - kutilgan) < 0.05,
                  f"{pct}% vs {kutilgan}%")
            check("ustun to'ldirilgan", "height:0%" not in (t["fill"] or ""), str(t["fill"]))
        names = {x["name"].split(" ")[0] for x in shown}
        check("panelda faqat spravochnikdagi rezervuarlar",
              names == set(r_ for r_ in (await pg.evaluate(
                  "(DB.refs.reservoirCalib.main||[]).map(x=>x.number)"))), str(names))

        await pg.screenshot(path="/tmp/user4.png")
        check("sahifa xatosi yo'q", not errs, str(errs[:3]))
        await b.close()

    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))


asyncio.run(main())
