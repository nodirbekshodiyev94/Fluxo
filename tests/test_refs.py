"""Spravochniklarni prototipdan qo'shish serverga yetib boryaptimi."""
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
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: errors.append("PAGEERROR " + str(e)))
        await pg.goto(BASE)
        await pg.wait_for_timeout(1200)
        await pg.click("button.auth-role-btn:has-text('Administrator')")
        await pg.wait_for_timeout(300)
        await pg.fill("#auth_username", "admin1")
        await pg.fill("#auth_password", "Admin12345")
        await pg.click("button.btn.primary:has-text('Kirish')")
        await pg.wait_for_timeout(2500)
        check("admin kirdi", await pg.is_visible("#shell"))

        before = await pg.evaluate("""async () => {
            const r = await window.apiRequest('/refs/products');
            const l = await window.apiRequest('/refs/lookups');
            const t = await window.apiRequest('/refs/tanks');
            return {products: r.data.length, lookups: l.data.length, tanks: t.data.length};
        }""")
        print("     boshida:", before)

        print("\n1. Yangi haydovchi qo'shamiz (oddiy ro'yxat)")
        added = await pg.evaluate("""async () => {
            DB.refs.drivers = DB.refs.drivers || [];
            DB.refs.drivers.push('Test Haydovchi Aliyev');
            await persist('refs');
            const l = await window.apiRequest('/refs/lookups');
            return l.data.filter(x => x.kind === 'driver').map(x => x.value);
        }""")
        print("     serverdagi haydovchilar:", added)
        check("haydovchi serverga yozildi", "Test Haydovchi Aliyev" in added, str(added))

        print("\n2. Yangi nomenklatura qo'shamiz")
        prods = await pg.evaluate("""async () => {
            DB.refs.nomenclature = DB.refs.nomenclature || [];
            DB.refs.nomenclature.push({id: 'tmp1', name: 'Dizel yoqilgisi L-0.2-62'});
            await persist('refs');
            const r = await window.apiRequest('/refs/products');
            return r.data.map(x => ({n: x.name, c: x.code_1c, d: x.density}));
        }""")
        print("     serverdagi mahsulotlar:", prods)
        check("nomenklatura serverga yozildi",
              any("Dizel" in x["n"] for x in prods), str(prods))

        print("\n3. Yangi rezervuar qo'shamiz")
        tanks = await pg.evaluate("""async () => {
            const base = DB.refs.bases[0];
            DB.refs.reservoirs = DB.refs.reservoirs || [];
            DB.refs.reservoirs.push({name: 'R-77', base: base, kind: 'RVS', volume: 75000});
            await persist('refs');
            const t = await window.apiRequest('/refs/tanks');
            return t.data.map(x => ({c: x.code, cap: x.capacity_l}));
        }""")
        print("     serverdagi rezervuarlar:", tanks)
        check("rezervuar serverga yozildi", any(x["c"] == "R-77" for x in tanks), str(tanks))

        print("\n4. Me'yoriy yo'qotish o'rnatamiz")
        norms = await pg.evaluate("""async () => {
            DB.refs.normPotr = DB.refs.normPotr || [];
            DB.refs.normPotr.push({base: DB.refs.bases[0], nomenclature: 'AI-92', percent: 0.4});
            await persist('refs');
            const n = await window.apiRequest('/refs/loss-norms');
            return n.data.map(x => ({p: x.product, pct: x.percent}));
        }""")
        print("     serverdagi me'yorlar:", norms)
        check("me'yor serverga yozildi", any(x["p"] == "AI-92" for x in norms), str(norms))

        print("\n5. Sahifa yangilangach saqlanib qoladimi")
        await pg.reload()
        await pg.wait_for_timeout(3000)
        # Sessiya tiklanadi — qayta login so'ralmasligi kerak
        check("qayta login so'ralmadi", await pg.is_visible("#shell"))
        after = await pg.evaluate("""() => ({
            drivers: DB.refs.drivers || [],
            nomen: (DB.refs.nomenclature||[]).map(n => n.name),
            tanks: (DB.refs.reservoirs||[]).map(r => r.name),
        })""")
        print("     ", after)
        check("haydovchi saqlanib qoldi", "Test Haydovchi Aliyev" in after["drivers"])
        check("nomenklatura saqlanib qoldi", any("Dizel" in n for n in after["nomen"]))
        check("rezervuar saqlanib qoldi", "R-77" in after["tanks"])

        await pg.screenshot(path="/tmp/refs_after.png")
        real = [e for e in errors if "favicon" not in e and "ERR_TUNNEL" not in e
                and "fonts.googleapis" not in e]
        check("konsolda xato yo'q", not real, str(real[:3]))
        await b.close()

    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))


asyncio.run(main())
