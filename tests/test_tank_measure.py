"""T7: rezervuar o'lchovida kg, litr va zichlikni avtomatik hisoblash.

Formulalar (zichlik kg/l): litr = kg / zichlik; kg = litr × zichlik;
zichlik = kg / litr. Yaxlitlash: kg, litr — 3 xona; zichlik — 4 xona.

API:  uchta kombinatsiya; manfiy, nol zichlik, bitta nol, mos kelmaydigan
      uchlik → 422; bo'sh rezervuar (0 kg + 0 l + zichlik) mumkin (S13);
      0,1% ichidagi farq qabul qilinadi (S9); juda kichik qiymat yaxlitlanadi.
UI:   ikki maydon kiritilsa uchinchisi "avto" belgisi bilan hisoblanadi,
      manba o'zgarsa qayta hisoblanadi, mos bo'lmasa saqlanmaydi.
"""
import asyncio
import os
import time

from playwright.async_api import async_playwright

import fixtures
from fixtures import call

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
SUF = str(int(time.time()))[-5:]
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


def measure(token, tank_id, **m):
    return call("PATCH", f"/refs/tanks/{tank_id}", token, {"measurement": m})


def close(a, b):
    return a is not None and abs(float(a) - b) < 1e-9


ctx = fixtures.setup()
admin = ctx["token"]
st, tank = call("POST", "/refs/tanks", admin, {
    "code": f"TEST-OL{SUF}", "capacity_l": 100000, "depot_id": ctx["depot_id"], "kind": "RGS",
    "product_id": ctx["product_id"], "capacity_label": "V-100"})
if st != 201:
    raise RuntimeError(f"Rezervuar yaratilmadi: {tank}")
tid = tank["id"]

print("\n1. Istalgan ikkitasidan uchinchisi")
st, t = measure(admin, tid, net_kg=8000, density=0.8)
check("kg + zichlik → litr = 10000", st == 200 and close(t["measured_net_l"], 10000), f"{st} {t}")
st, t = measure(admin, tid, net_l=5000, density=0.75)
check("litr + zichlik → kg = 3750", st == 200 and close(t["measured_net_kg"], 3750), f"{st} {t}")
st, t = measure(admin, tid, net_kg=7450, net_l=10000)
check("kg + litr → zichlik = 0.745", st == 200 and close(t["measured_density"], 0.745), f"{st} {t}")
check("qoldiq o'lchovdan boshlandi", st == 200 and close(t["balance_kg"], 7450), str(t.get("balance_kg")))

print("\n2. Uchalasi — mosligi tekshiriladi (S9: 0,1%)")
st, t = measure(admin, tid, net_kg=8004, net_l=10000, density=0.8)
check("farq 0,05% — qabul", st == 200, f"{st} {t}")
st, r = measure(admin, tid, net_kg=9000, net_l=10000, density=0.8)
check("farq 12,5% — 422", st == 422 and "mos emas" in str(r), f"{st} {r}")

print("\n3. Noto'g'ri qiymatlar")
st, r = measure(admin, tid, net_kg=-5, density=0.8)
check("manfiy kg — 422", st == 422 and "manfiy" in str(r), f"{st} {r}")
st, r = measure(admin, tid, net_l=100, density=0)
check("nol zichlik — 422", st == 422 and "Zichlik" in str(r), f"{st} {r}")
st, r = measure(admin, tid, net_kg=0, net_l=500)
check("faqat bittasi nol — 422", st == 422 and "0" in str(r), f"{st} {r}")
st, r = measure(admin, tid, net_kg=0, net_l=0)
check("0/0 zichliksiz — 422 (hisoblab bo'lmaydi)", st == 422 and "zichlik" in str(r).lower(), f"{st} {r}")
st, r = measure(admin, tid, density=0.8)
check("bitta qiymat — 422", st == 422 and "ikkitasini" in str(r), f"{st} {r}")

print("\n4. Chegaraviy holatlar")
st, t = measure(admin, tid, net_kg=0, net_l=0, density=0.8)
check("bo'sh rezervuar (S13) — 200", st == 200 and close(t["balance_kg"], 0), f"{st} {t}")
st, t = measure(admin, tid, net_kg=0.001, density=0.7)
check("juda kichik: 0.001 kg / 0.7 → 0.001 l", st == 200 and close(t["measured_net_l"], 0.001), f"{st} {t}")
st, t = measure(admin, tid, net_kg=1000, net_l=1333)
check("zichlik 4 xonaga yaxlitlandi (0.7502)", st == 200 and close(t["measured_density"], 0.7502), f"{st} {t}")


async def ui():
    async with async_playwright() as p:
        br = await p.chromium.launch(args=["--no-sandbox"])
        pg = await br.new_page(viewport={"width": 1500, "height": 1100})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(HOST + "/proto")
        await pg.wait_for_timeout(1200)
        if await pg.is_visible("button.auth-role-btn"):
            await pg.click("button.auth-role-btn:has-text('Administrator')")
            await pg.wait_for_timeout(300)
        await pg.fill("#auth_username", "admin1")
        await pg.fill("#auth_password", "Admin12345")
        await pg.click("button.btn.primary:has-text('Kirish')")
        await pg.wait_for_timeout(2500)
        await pg.evaluate(f"RESCAL_FILTER_BASE={ctx['base']!r}; REF_TAB='reservoirs'; navigate('/malumotnomalar')")
        await pg.wait_for_timeout(600)
        await pg.evaluate(f"editReservoirCalibOpen('main', '{tid}')")
        await pg.wait_for_timeout(800)

        async def val(f):
            return await pg.evaluate(f"document.getElementById('rescal_{f}').value")

        async def is_auto(f):
            return await pg.evaluate(f"document.getElementById('rescal_{f}').classList.contains('autocalc')")

        await pg.fill("#rescal_netVolumeLiter", "")
        await pg.dispatch_event("#rescal_netVolumeLiter", "input")
        await pg.fill("#rescal_density", "0.8")
        await pg.dispatch_event("#rescal_density", "input")
        await pg.fill("#rescal_netWeightKg", "4000")
        await pg.dispatch_event("#rescal_netWeightKg", "input")
        await pg.wait_for_timeout(200)
        check("kg + zichlik → litr 5000", float(await val("netVolumeLiter") or 0) == 5000, await val("netVolumeLiter"))
        check("litr 'avto' belgili", await is_auto("netVolumeLiter"))
        tag = await pg.inner_text("#rescal_netVolumeLiter_tag")
        check("'avto' yozuvi ko'rinadi", tag.strip().lower() == "avto", tag)

        await pg.fill("#rescal_netWeightKg", "4400")
        await pg.dispatch_event("#rescal_netWeightKg", "input")
        await pg.wait_for_timeout(200)
        check("kg o'zgardi → litr qayta hisoblandi (5500)", float(await val("netVolumeLiter") or 0) == 5500,
              await val("netVolumeLiter"))

        await pg.fill("#rescal_netVolumeLiter", "5000")
        await pg.dispatch_event("#rescal_netVolumeLiter", "input")
        await pg.wait_for_timeout(200)
        check("litr qo'lda → endi zichlik avto (0.88)", await is_auto("density")
              and abs(float(await val("density") or 0) - 0.88) < 1e-9, await val("density"))

        await pg.fill("#rescal_density", "0")
        await pg.dispatch_event("#rescal_density", "input")
        await pg.wait_for_timeout(200)
        msg = await pg.inner_text("#rescal_triplet_msg")
        check("nol zichlik — tushunarli xato", "Zichlik" in msg, msg)

        await pg.fill("#rescal_density", "0.8")
        await pg.dispatch_event("#rescal_density", "input")
        await pg.wait_for_timeout(200)
        await pg.click("#rescal_save_btn")
        await pg.wait_for_timeout(2500)
        st, tanks = call("GET", "/refs/tanks", admin)
        t = next(x for x in tanks if x["id"] == tid)
        check("saqlandi: zichlik 0.8, litr 5000, kg 4000",
              close(t["measured_density"], 0.8) and close(t["measured_net_l"], 5000)
              and close(t["measured_net_kg"], 4000), str({k: t[k] for k in
                                                          ("measured_net_kg", "measured_net_l", "measured_density")}))
        check("JS xatosi yo'q", not errs, str(errs[:2]))
        await br.close()

print("\n5. Interfeys")
asyncio.run(ui())

call("PATCH", f"/refs/tanks/{tid}", admin, {"status": "decommissioned"})
print()
if fails:
    print(f"XATOLAR: {fails}")
    raise SystemExit(1)
print("HAMMASI O'TDI")
