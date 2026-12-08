"""T8: rezervuardagi mahsulot Boshqaruv panelida to'g'ri ko'rinadi.

Avvalgi xato: qo'lda o'lchov kiritilmagan rezervuarda zichlik noma'lum
bo'lgani uchun server hajmni (litr) bo'sh qaytarardi va panel rezervuarni
0% — bo'sh ko'rsatardi, holbuki kg da qoldiq bor edi.

Tekshiradi:
  * o'lchovsiz rezervuarda kirimdan keyin hajm va foiz to'g'ri;
  * chiqimdan keyin kamayadi;
  * bo'sh rezervuar 0%, foiz hech qachon NaN emas;
  * o'lchovdan keyingi harakatlar ham litrda to'g'ri qo'shiladi;
  * "Rezervuarlar to'lganligi" kartasi litrni litrga bo'lib hisoblaydi.
"""
import asyncio
import os
import time

from playwright.async_api import async_playwright

import fixtures
from fixtures import call

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
SUF = str(int(time.time()))[-6:]
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


def tank_state(token, tank_id):
    st, tanks = call("GET", "/refs/tanks", token)
    return next(t for t in tanks if t["id"] == tank_id)


def move(token, operation, tank_id, kg, density, ttn):
    body = {"operation": operation, "tank_id": tank_id, "ref_number": ttn,
            "auto_number": "01 H 300 JM", "driver": "Test Hajm",
            "doc_mass_kg": kg, "doc_density": density}
    if operation == "receipt_auto":
        body.update({"cargo_status": "arrived", "fact_mass_kg": kg, "fact_density": density})
    st, d = call("POST", "/documents", token, body)
    if st != 201:
        raise RuntimeError(f"Hujjat yaratilmadi: {d}")
    st, r = call("POST", f"/documents/{d['document_id']}/post", token)
    if st != 200:
        raise RuntimeError(f"Provodka bo'lmadi: {st} {r}")


ctx = fixtures.setup()
admin = ctx["token"]
codes = {"empty": f"TEST-BO{SUF}", "fresh": f"TEST-HJ{SUF}", "measured": f"TEST-OL{SUF}"}
ids = {}
for key, code in codes.items():
    st, t = call("POST", "/refs/tanks", admin, {
        "code": code, "capacity_l": 20_000, "depot_id": ctx["depot_id"], "kind": "RGS",
        "product_id": ctx["product_id"], "capacity_label": "20000"})
    if st != 201:
        raise RuntimeError(f"Rezervuar yaratilmadi: {t}")
    ids[key] = t["id"]

print("\n1. O'lchovsiz rezervuar: kirimdan keyin hajm ma'lum")
move(admin, "receipt_auto", ids["fresh"], 8000, 0.8, f"TTN-HJ1-{SUF}")    # 10 000 l
t = tank_state(admin, ids["fresh"])
check("o'lchov yo'q", t["measured_at"] is None)
check("kg = 8000", abs(float(t["balance_kg"]) - 8000) < 0.01, str(t["balance_kg"]))
check("litr = 10000 (avval bo'sh edi)", t["balance_l"] is not None
      and abs(float(t["balance_l"]) - 10000) < 0.01, str(t["balance_l"]))

print("\n2. Chiqimdan keyin kamayadi")
move(admin, "shipment_auto", ids["fresh"], 2000, 0.8, f"TTN-HJ2-{SUF}")   # −2500 l
t = tank_state(admin, ids["fresh"])
check("litr = 7500", abs(float(t["balance_l"]) - 7500) < 0.01, str(t["balance_l"]))

print("\n3. O'lchovdan keyingi harakatlar litrda qo'shiladi")
st, r = call("PATCH", f"/refs/tanks/{ids['measured']}", admin, {"measurement": {
    "level_cm": 50, "volume_l": 4000, "net_l": 4000, "net_kg": 3000, "density": 0.75}})
check("o'lchov saqlandi", st == 200, f"{st} {r}")
move(admin, "receipt_auto", ids["measured"], 1600, 0.8, f"TTN-OL1-{SUF}")  # +2000 l
t = tank_state(admin, ids["measured"])
check("kg = 4600", abs(float(t["balance_kg"]) - 4600) < 0.01, str(t["balance_kg"]))
check("litr = 6000 (4000 + 2000)", abs(float(t["balance_l"]) - 6000) < 0.01, str(t["balance_l"]))

print("\n4. Boshqaruv paneli")


async def ui():
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--no-sandbox"])
        pg = await b.new_page(viewport={"width": 1500, "height": 1100})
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
        await pg.evaluate(f"DASH_FILTER_BASE = '{ctx['base']}'; renderRoute()")
        await pg.wait_for_timeout(500)
        cards = await pg.evaluate("""() => Object.fromEntries(
            Array.from(document.querySelectorAll('.tank')).map(t => [
              t.querySelector('.name').childNodes[0].textContent.trim(),
              { pct: t.querySelector('.pct').textContent.trim(),
                h: t.querySelector('.fill').style.height } ]))""")
        fresh, empty, measured = (cards.get(codes[k], {}) for k in ("fresh", "empty", "measured"))
        check("o'lchovsiz rezervuar 37.5% (7500 / 20000)", fresh.get("pct") == "37.5%", str(fresh))
        check("vizual daraja ham 37.5%", fresh.get("h") == "37.5%", str(fresh))
        check("bo'sh rezervuar 0%", empty.get("pct") == "0%", str(empty))
        check("o'lchangan rezervuar 30% (6000 / 20000)", measured.get("pct") == "30%", str(measured))
        check("hech qayerda NaN yo'q", all("NaN" not in v["pct"] for v in cards.values()), str(cards)[:200])

        # Statistik karta: hamma rezervuarlar bo'yicha litr / litr
        shown = await pg.evaluate("""() => {
            const st = Array.from(document.querySelectorAll('.stat')).find(s =>
              /to.lganligi/i.test(s.querySelector('.lbl').textContent));
            return st ? parseFloat(st.querySelector('.val').childNodes[0].textContent) : null; }""")
        await pg.evaluate("DASH_FILTER_BASE = ''; renderRoute()")
        expected = await pg.evaluate("""() => {
            const rs = refList('reservoirs');
            const vol = rs.reduce((s, r) => s + num(r.volume), 0);
            const bal = rs.reduce((s, r) => s + reservoirVolumeL(r), 0);
            return vol ? round2(bal / vol * 100) : 0; }""")
        check("to'lganlik kartasi litr bo'yicha", shown is not None and abs(shown - expected) < 0.01,
              f"ko'rsatildi {shown}, kutilgan {expected}")
        check("sahifada JS xatosi yo'q", not errs, str(errs[:3]))
        await b.close()


asyncio.run(ui())

for x in ids.values():
    call("PATCH", f"/refs/tanks/{x}", admin, {"status": "decommissioned"})

print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))
raise SystemExit(1 if fails else 0)
