"""Foydalanuvchi aytgan kamchiliklar tuzatildimi."""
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


async def login(pg, user="admin1", pw="Admin12345", role="Administrator"):
    await pg.click(f"button.auth-role-btn:has-text('{role}')")
    await pg.wait_for_timeout(300)
    await pg.fill("#auth_username", user)
    await pg.fill("#auth_password", pw)
    await pg.click("button.btn.primary:has-text('Kirish')")
    await pg.wait_for_timeout(2500)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1500, "height": 1050})
        errors = []
        pg.on("pageerror", lambda e: errors.append("PAGEERROR " + str(e)))
        await pg.goto(BASE)
        await pg.wait_for_timeout(1200)
        await login(pg)
        check("admin kirdi", await pg.is_visible("#shell"))

        print("\n1. Neftbaza qo'shish")
        r = await pg.evaluate("""async () => {
            DB.refs.bases.push('Qorovulbozor neftbazasi');
            await persist('refs');
            return { local: DB.refs.bases, server: (await window.apiRequest('/refs/depots')).data.map(d=>[d.name,d.is_active]) };
        }""")
        print("     ", r)
        check("ro'yxatda ko'rindi", "Qorovulbozor neftbazasi" in r["local"], str(r["local"]))
        check("serverda paydo bo'ldi",
              any(x[0] == "Qorovulbozor neftbazasi" and x[1] for x in r["server"]), str(r["server"]))

        print("\n2. Neftbazani o'chirish (arxivga olish)")
        r = await pg.evaluate("""async () => {
            DB.refs.bases = DB.refs.bases.filter(b => b !== 'Qorovulbozor neftbazasi');
            await persist('refs');
            return { local: DB.refs.bases, server: (await window.apiRequest('/refs/depots')).data.map(d=>[d.name,d.is_active]) };
        }""")
        print("     ", r)
        check("ro'yxatdan yo'qoldi", "Qorovulbozor neftbazasi" not in r["local"])
        check("serverda arxivlandi",
              any(x[0] == "Qorovulbozor neftbazasi" and not x[1] for x in r["server"]), str(r["server"]))

        print("\n3. Tashkilot + STIR")
        r = await pg.evaluate("""async () => {
            DB.refs.organizations = DB.refs.organizations || [];
            DB.refs.organizations.push({id:'t1', name:'Petrochem Sphere', inn:'123456789'});
            await persist('refs');
            return DB.refs.organizations;
        }""")
        print("     ", r)
        check("tashkilot saqlandi", any(o["name"] == "Petrochem Sphere" for o in r), str(r))
        check("STIR ko'rinadi", any(o.get("inn") == "123456789" for o in r), str(r))

        print("\n4. Kontragent + STIR")
        r = await pg.evaluate("""async () => {
            DB.refs.contractors.push({id:'c1', name:'Adworoil', inn:'987654321'});
            await persist('refs');
            return DB.refs.contractors;
        }""")
        print("     ", r)
        check("kontragent STIRi ko'rinadi",
              any(o["name"] == "Adworoil" and o["inn"] == "987654321" for o in r), str(r))

        print("\n5. Avtomobil (raqam + tashkilot)")
        r = await pg.evaluate("""async () => {
            DB.refs.autos = DB.refs.autos || [];
            DB.refs.autos.push({id:'a1', number:'01 A 123 BC', org:'Petrochem Sphere'});
            DB.refs.pricepy = DB.refs.pricepy || [];
            DB.refs.pricepy.push({id:'p1', number:'01 P 999 AA', org:'Petrochem Sphere'});
            await persist('refs');
            return { autos: DB.refs.autos, pricepy: DB.refs.pricepy };
        }""")
        print("     ", r)
        check("avto raqami ko'rinadi",
              any(o.get("number") == "01 A 123 BC" for o in r["autos"]), str(r["autos"]))
        check("avto tashkiloti ko'rinadi",
              any(o.get("org") == "Petrochem Sphere" for o in r["autos"]), str(r["autos"]))
        check("pritsep raqami ko'rinadi",
              any(o.get("number") == "01 P 999 AA" for o in r["pricepy"]), str(r["pricepy"]))

        print("\n6. Nomenklatura bazaga biriktirilib ko'rinadi")
        r = await pg.evaluate("""async () => {
            const base = DB.refs.bases[0];
            DB.refs.nomenclature.push({id:'n1', name:'Polufabrikatniy distilyat', base: base});
            await persist('refs');
            return { base, list: DB.refs.nomenclature, visible: nomNamesForBase(base) };
        }""")
        print("     ", r)
        check("nomenklatura o'z bazasida ko'rinadi",
              any(o["name"] == "Polufabrikatniy distilyat" and o["base"] == r["base"]
                  for o in r["list"]), str(r["list"]))
        # Bazasiz (umumiy) mahsulot bazaga biriktirilmaydi (qaror S2), lekin
        # har bir baza ro'yxatida ko'rinadi — avvalgi "ko'rinmay qolish" xatosi yo'q
        common = [o["name"] for o in r["list"] if not o.get("base")]
        check("umumiy mahsulot har bir bazada ko'rinadi",
              all(n in r["visible"] for n in common), f"{common} / {r['visible']}")

        print("\n7. Rezervuar: turi va mahsuloti")
        r = await pg.evaluate("""async () => {
            const base = DB.refs.bases[0];
            DB.refs.reservoirs.push({id:'r1', name:'1020', base: base, kind:'RVS',
                                     volume: 250000, product:'Polufabrikatniy distilyat'});
            await persist('refs');
            return DB.refs.reservoirs;
        }""")
        print("     ", r)
        tank = next((t for t in r if t["name"] == "1020"), None)
        check("rezervuar saqlandi", tank is not None, str(r))
        if tank:
            check("turi saqlandi", tank.get("kind") == "RVS", str(tank))
            check("mahsuloti saqlandi",
                  tank.get("product") == "Polufabrikatniy distilyat", str(tank))
            check("sig'imi saqlandi", float(tank.get("volume")) == 250000, str(tank))

        print("\n8. Sahifa yangilangach qayta login so'ramaydi")
        await pg.reload()
        await pg.wait_for_timeout(3000)
        check("to'g'ridan-to'g'ri kirdi", await pg.is_visible("#shell"),
              "login ekrani chiqdi" if await pg.is_visible("#auth_username") else "?")
        after = await pg.evaluate("""() => ({
            bases: DB.refs.bases, orgs: (DB.refs.organizations||[]).map(o=>[o.name,o.inn]),
            autos: (DB.refs.autos||[]).map(o=>[o.number,o.org]),
            tanks: (DB.refs.reservoirs||[]).map(t=>[t.name,t.kind,t.product]),
        })""")
        print("     ", after)
        check("tashkilotlar saqlanib qoldi", any(o[0] == "Petrochem Sphere" for o in after["orgs"]))
        check("avtomobillar saqlanib qoldi", any(o[0] == "01 A 123 BC" for o in after["autos"]))
        check("rezervuar ma'lumoti to'liq",
              any(t[0] == "1020" and t[1] == "RVS" and t[2] for t in after["tanks"]), str(after["tanks"]))

        await pg.screenshot(path="/tmp/fixes.png")
        check("sahifa xatosi yo'q", not errors, str(errors[:3]))
        await b.close()

    print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))


asyncio.run(main())
