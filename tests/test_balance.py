"""Rezervuar qoldig'i: o'lchov + kirim - chiqim, spravochnik va panelda bir xil."""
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
    ctx = fixtures.setup(balance_kg=10000)
    print(f"     muhit: {ctx['base']} / {ctx['tank']}")

    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1500, "height": 1100})
        errors = []
        pg.on("pageerror", lambda e: errors.append("PAGEERROR " + str(e)))
        toasts = []
        await pg.goto(BASE)
        await pg.wait_for_timeout(1200)
        if await pg.is_visible("#auth_username") or await pg.is_visible("button.auth-role-btn"):
            await pg.click("button.auth-role-btn:has-text('Administrator')")
            await pg.wait_for_timeout(300)
            await pg.fill("#auth_username", "admin1")
            await pg.fill("#auth_password", "Admin12345")
            await pg.click("button.btn.primary:has-text('Kirish')")
            await pg.wait_for_timeout(2500)

        print("\n1. O'lchov kiritamiz (sath, hajm, zichlik, sof og'irlik)")
        r = await pg.evaluate("""async () => {
            const t = DB.refs.reservoirCalib.main.find(x => x.number === '__TANK__');
            if (!t) return {err: 'rezervuar topilmadi', list: DB.refs.reservoirCalib.main.map(x=>x.number)};
            t.levelCm = 200; t.volumeLiter = 190000; t.density = 0.8;
            t.netVolumeLiter = 187500; t.netWeightKg = 150000;
            t.capacity = 'V-250';
            deriveSimpleReservoirs();
            await persist('refs');
            const tank = (window.API_REF.tanks||[]).find(x => x.code === '__TANK__');
            return {
                server: {net: tank.measured_net_kg, bal: tank.balance_kg,
                         balL: tank.balance_l, level: tank.measured_level_cm,
                         cap: tank.capacity_l, label: tank.capacity_label},
                table: DB.refs.reservoirCalib.main.find(x => x.number === '__TANK__'),
            };
        }""".replace("__TANK__", TANK))
        print("     ", r)
        check("o'lchov serverga yozildi",
              r.get("server", {}).get("net") is not None, str(r)[:200])
        check("qoldiq o'lchovga teng",
              abs(float(r["server"]["bal"]) - 150000) < 1, str(r.get("server")))

        print("\n2. Kirim qilamiz — qoldiq oshishi kerak")
        r2 = await pg.evaluate("""async () => {
            const tank = (window.API_REF.tanks||[]).find(x => x.code === '__TANK__');
            const cur = await window.apiRequest('/shifts/current').catch(()=>null);
            if (!cur || cur.data.status !== 'open') {
                await window.apiRequest('/shifts/open', {method:'POST', body:'{}'});
            }
            const doc = await window.apiRequest('/documents', {method:'POST', body: JSON.stringify({
                operation: 'receipt_auto', tank_id: tank.id,
                ref_number: 'TTN-BAL-1', cargo_status: 'arrived',
                auto_number: '01 A 777 AA', driver: 'Test',
                doc_mass_kg: 5000, doc_density: 0.8,
                fact_mass_kg: 5000, fact_density: 0.8,
            })});
            const post = await window.apiRequest(`/documents/${doc.data.document_id}/post`, {method:'POST'});
            await window.loadDB();
            const t2 = (window.API_REF.tanks||[]).find(x => x.code === '__TANK__');
            return {
                posted: post.status,
                balance: t2.balance_kg, balanceL: t2.balance_l,
                table: DB.refs.reservoirCalib.main.find(x => x.number === '__TANK__'),
                dash: (DB.refs.reservoirs||[]).find(x => x.name === '__TANK__'),
            };
        }""".replace("__TANK__", TANK))
        print("     ", r2)
        check("hujjat provodka qilindi", r2.get("posted") == 200, str(r2)[:250])
        check("qoldiq 155 000 kg bo'ldi",
              abs(float(r2["balance"]) - 155000) < 1, str(r2.get("balance")))
        check("spravochnik jadvali ham yangilandi",
              abs(float(r2["table"]["netWeightKg"]) - 155000) < 1, str(r2.get("table")))
        check("panel ma'lumoti ham bir xil",
              abs(float(r2["dash"]["balanceKg"]) - 155000) < 1, str(r2.get("dash")))

        print("\n3. Boshqaruv panelida ko'rinishi")
        await pg.click("text=Boshqaruv paneli")
        await pg.wait_for_timeout(1500)
        shown = await pg.evaluate("""() => Array.from(document.querySelectorAll('.tank')).map(t => ({
            name: t.querySelector('.name')?.textContent.trim(),
            pct: t.querySelector('.pct')?.textContent.trim(),
            lines: Array.from(t.querySelectorAll('.qty')).map(q => q.textContent.trim()),
        }))""".replace("__TANK__", TANK))
        print("     ", shown)
        t = next((x for x in shown if TANK in (x["name"] or "")), None)
        check("rezervuar panelda bor", t is not None, str(shown))
        if t:
            # 155000 kg / 0.8 = 193750 l, sig'im 250000 l -> 77.5%
            check("to'lish foizi to'g'ri", t["pct"].startswith("77"), str(t))
            check("kg va litr ko'rsatilgan",
                  any("kg" in l and "l" in l for l in t["lines"]), str(t["lines"]))
            check("NaN/undefined yo'q", "NaN" not in str(t) and "undefined" not in str(t), str(t))

        await pg.screenshot(path="/tmp/balance_dash.png")
        check("sahifa xatosi yo'q", not errors, str(errors[:3]))
        await b.close()

    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))


asyncio.run(main())
