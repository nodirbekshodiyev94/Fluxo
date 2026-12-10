"""T1: arxivlangan ma'lumotlarni administrator boshqaradi.

Tekshiradi:
  * admin arxivni ko'radi (GET /archive, tur filtri) va tiklaydi;
  * tiklangan yozuv O'SHA id bilan qaytadi, eski hujjat bog'lanishi va
    qoldiq saqlanadi;
  * konfliktlar (409): ota neftbaza arxivda, faol nom band, mahsulot arxivda,
    foydalanuvchi bazasi arxivda, allaqachon faol yozuv; PATCH orqali
    qaytarishda ham xuddi shu tekshiruv;
  * operator va mehmon arxivni ko'rmaydi va tiklay olmaydi (403), operator
    ro'yxatlarida arxivdagi yozuv yo'q;
  * interfeys: "Arxiv" bo'limi faqat adminda, "Tiklash" tugmasi ishlaydi.
"""
import asyncio
import os
import time

from playwright.async_api import async_playwright

import fixtures
from fixtures import call

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
SUF = str(int(time.time()))[-5:]
PASSWORD = "Arxiv2026pass"
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


def archive(token, kind=None):
    st, rows = call("GET", "/archive" + (f"?kind={kind}" if kind else ""), token)
    return st, rows if isinstance(rows, list) else []


def in_archive(token, kind, item_id):
    return any(r["id"] == item_id for r in archive(token, kind)[1])


def restore(token, kind, item_id):
    return call("POST", f"/archive/{kind}/{item_id}/restore", token)


def tank_of(token, tank_id):
    st, tanks = call("GET", "/refs/tanks", token)
    return next((t for t in tanks if t["id"] == tank_id), None) if st == 200 else None


def new_user(admin, login, role, deps):
    body = {"full_name": f"Arxiv {login}", "login": login, "role": role,
            "depot_ids": deps, "depot_id": deps[0], "password": PASSWORD}
    if role == "operator":
        body["shift_password"] = "11223"
    st, u = call("POST", "/users", admin, body)
    if st != 201:
        raise RuntimeError(f"Foydalanuvchi yaratilmadi: {u}")
    st, b = call("POST", "/auth/login", body={"login": login, "password": PASSWORD})
    return u["id"], b["access_token"]


ctx = fixtures.setup()
admin = ctx["token"]
dep = ctx["depot_id"]
op_id, op = new_user(admin, f"arx{SUF}", "operator", [dep])
_, guest = new_user(admin, f"arm{SUF}", "guest", [dep])

print("\n1. Tiklash: id, bog'lanish va qoldiq saqlanadi")
st, tank = call("POST", "/refs/tanks", admin, {
    "code": f"TEST-AR{SUF}", "capacity_l": 100000, "depot_id": dep, "kind": "RGS",
    "product_id": ctx["product_id"], "capacity_label": "V-100"})
tid = tank["id"]
st, doc = call("POST", "/documents", admin, {
    "operation": "receipt_auto", "tank_id": tid, "ref_number": f"TTN-AR-{SUF}",
    "cargo_status": "arrived", "auto_number": "01 A 777 RX", "driver": "Test Arxiv",
    "doc_mass_kg": 1000, "doc_density": 0.8, "fact_mass_kg": 1000, "fact_density": 0.8})
st, r = call("POST", f"/documents/{doc['document_id']}/post", admin)
check("hujjat o'tkazma qilindi", st == 200, f"{st} {r}")
before = tank_of(admin, tid)
st, r = call("PATCH", f"/refs/tanks/{tid}", admin, {"status": "decommissioned"})
check("rezervuar arxivlandi", st == 200, f"{st} {r}")
check("admin arxivida ko'rinadi", in_archive(admin, "tanks", tid))
check("operator ro'yxatida yo'q", tank_of(op, tid) is None)
st, r = restore(admin, "tanks", tid)
check("admin tikladi (200)", st == 200 and r.get("id") == tid, f"{st} {r}")
after = tank_of(admin, tid)
check("o'sha id, holati active", after and after["id"] == tid and after["status"] == "active", str(after))
check("qoldiq saqlandi", after and float(after["balance_kg"]) == float(before["balance_kg"]),
      f"{before and before['balance_kg']} -> {after and after['balance_kg']}")
st, d = call("GET", f"/documents/{doc['document_id']}", admin)
check("eski hujjat shu rezervuarga bog'liq", (d.get("lines") or [{}])[0].get("tank") == tank["code"],
      str(d.get("lines")))
check("arxivdan chiqdi", not in_archive(admin, "tanks", tid))

print("\n2. Huquq: operator va mehmon")
st, _ = call("GET", "/archive", op)
check("operator arxivni ko'rmaydi (403)", st == 403, str(st))
st, _ = call("GET", "/archive", guest)
check("mehmon arxivni ko'rmaydi (403)", st == 403, str(st))
call("PATCH", f"/refs/tanks/{tid}", admin, {"status": "decommissioned"})
st, r = restore(op, "tanks", tid)
check("operator tiklay olmaydi (403)", st == 403, f"{st} {r}")
st, rows = call("GET", "/refs/tanks?include_archived=true", op)
check("operator parametr bilan ham arxiv olmaydi", all(t["id"] != tid for t in rows), "")

print("\n3. Konflikt: ota neftbaza arxivda")
st, d2 = call("POST", "/refs/depots", admin, {"name": f"TEST-Arxiv baza {SUF}"})
st, t2 = call("POST", "/refs/tanks", admin, {"code": f"TEST-AB{SUF}", "capacity_l": 5000,
                                              "depot_id": d2["id"], "kind": "RGS"})
call("PATCH", f"/refs/tanks/{t2['id']}", admin, {"status": "decommissioned"})
st, r = call("PATCH", f"/refs/depots/{d2['id']}", admin, {"is_active": False})
check("baza arxivlandi", st == 200, f"{st} {r}")
st, r = restore(admin, "tanks", t2["id"])
check("arxivdagi bazaga rezervuar → 409", st == 409 and "neftbaza" in str(r).lower(), f"{st} {r}")
st, r = call("PATCH", f"/refs/tanks/{t2['id']}", admin, {"status": "active"})
check("PATCH orqali ham → 409", st == 409, f"{st} {r}")
st, r = restore(admin, "depots", d2["id"])
check("bazani tikladi", st == 200, f"{st} {r}")
st, r = restore(admin, "tanks", t2["id"])
check("endi rezervuar tiklanadi", st == 200, f"{st} {r}")

print("\n4. Konflikt: faol nom band")
st, p1 = call("POST", "/refs/products", admin, {"code_1c": f"TEST-AP1-{SUF}",
                                                "name": f"TEST-Arxiv mahsulot {SUF}", "density": 0.8})
call("PATCH", f"/refs/products/{p1['id']}", admin, {"is_active": False})
st, p2 = call("POST", "/refs/products", admin, {"code_1c": f"TEST-AP2-{SUF}",
                                                "name": f"TEST-Arxiv mahsulot {SUF}", "density": 0.8})
st, r = restore(admin, "products", p1["id"])
check("bir xil nomli faol mahsulot bor → 409", st == 409 and "allaqachon" in str(r), f"{st} {r}")
st, c1 = call("POST", "/refs/counterparties", admin, {"code_1c": f"TEST-AK1-{SUF}",
                                                      "name": f"TEST Arxiv kontragent {SUF}", "kind": "supplier"})
call("PATCH", f"/refs/counterparties/{c1['id']}", admin, {"is_active": False})
st, c2 = call("POST", "/refs/counterparties", admin, {"code_1c": f"TEST-AK2-{SUF}",
                                                      "name": f"TEST Arxiv kontragent {SUF}", "kind": "supplier"})
st, r = call("PATCH", f"/refs/counterparties/{c1['id']}", admin, {"is_active": True})
check("kontragent nomi band → 409 (PATCH)", st == 409, f"{st} {r}")
call("PATCH", f"/refs/counterparties/{c2['id']}", admin, {"is_active": False})
st, r = restore(admin, "counterparties", c1["id"])
check("band nom bo'shagach — tiklandi", st == 200, f"{st} {r}")

print("\n5. Konflikt: me'yorning mahsuloti arxivda, foydalanuvchi bazasi arxivda")
st, p3 = call("POST", "/refs/products", admin, {"code_1c": f"TEST-AP3-{SUF}",
                                                "name": f"TEST-Arxiv me'yor {SUF}", "density": 0.8,
                                                "depot_id": dep})
st, n = call("PUT", "/refs/loss-norms", admin, {"product_id": p3["id"], "percent": 0.2, "depot_id": dep})
call("DELETE", f"/refs/loss-norms/{n['id']}", admin)
call("PATCH", f"/refs/products/{p3['id']}", admin, {"is_active": False})
st, r = restore(admin, "loss_norms", n["id"])
check("me'yor: mahsulot arxivda → 409", st == 409 and "mahsulot" in str(r).lower(), f"{st} {r}")
restore(admin, "products", p3["id"])
st, r = restore(admin, "loss_norms", n["id"])
check("mahsulot tiklangach me'yor tiklandi", st == 200, f"{st} {r}")

st, d3 = call("POST", "/refs/depots", admin, {"name": f"TEST-Arxiv baza2 {SUF}"})
uid3, _ = new_user(admin, f"arc{SUF}", "operator", [d3["id"]])
call("PATCH", f"/users/{uid3}", admin, {"is_active": False})
call("PATCH", f"/refs/depots/{d3['id']}", admin, {"is_active": False})
st, r = restore(admin, "users", uid3)
check("foydalanuvchi bazasi arxivda → 409", st == 409 and "neftbaza" in str(r).lower(), f"{st} {r}")
st, r = call("PATCH", f"/users/{uid3}", admin, {"is_active": True})
check("PATCH orqali ham → 409", st == 409, f"{st} {r}")
st, r = call("PATCH", f"/users/{uid3}", admin, {"is_active": True, "depot_ids": [dep], "depot_id": dep})
check("bazasi almashtirilsa — qaytadi", st == 200, f"{st} {r}")

print("\n6. Chegaraviy holatlar")
st, r = restore(admin, "products", p2["id"])
check("allaqachon faol → 409", st == 409 and "arxivda emas" in str(r), f"{st} {r}")
st, r = restore(admin, "nimadir", 1)
check("noma'lum tur → 422", st == 422, f"{st} {r}")
st, r = restore(admin, "products", 999999999)
check("yo'q yozuv → 404", st == 404, f"{st} {r}")


async def ui():
    async with async_playwright() as p:
        br = await p.chromium.launch(args=["--no-sandbox"])
        errs = []

        async def login(user, pw, role):
            pg = await br.new_page(viewport={"width": 1500, "height": 1100})
            pg.on("pageerror", lambda e: errs.append(str(e)))
            await pg.goto(HOST + "/proto")
            await pg.wait_for_timeout(1200)
            if await pg.is_visible("button.auth-role-btn"):
                await pg.click(f"button.auth-role-btn:has-text('{role}')")
                await pg.wait_for_timeout(300)
            await pg.fill("#auth_username", user)
            await pg.fill("#auth_password", pw)
            await pg.click("button.btn.primary:has-text('Kirish')")
            await pg.wait_for_timeout(2500)
            await pg.evaluate("navigate('/malumotnomalar')")
            await pg.wait_for_timeout(600)
            return pg

        # Operator: bo'lim yo'q
        opg = await login(f"arx{SUF}", PASSWORD, "Foydalanuvchi")
        check("operatorda 'Arxiv' bo'limi yo'q", await opg.locator("#ref_tab_archive").count() == 0)
        await opg.evaluate("REF_TAB='archive'; renderRoute()")
        await opg.wait_for_timeout(400)
        check("operator qo'lda ochsa ham ko'rinmaydi", await opg.locator("#archive_table").count() == 0)

        # Admin: kontragentni tiklaydi
        call("PATCH", f"/refs/counterparties/{c1['id']}", admin, {"is_active": False})
        apg = await login("admin1", "Admin12345", "Administrator")
        check("adminda 'Arxiv' bo'limi bor", await apg.locator("#ref_tab_archive").count() == 1)
        await apg.click("#ref_tab_archive")
        await apg.wait_for_timeout(1500)
        await apg.select_option("#archive_kind", "counterparties")
        await apg.wait_for_timeout(1500)
        row = apg.locator(f"#archive_table tr[data-kind='counterparties'][data-id='{c1['id']}']")
        check("arxivdagi kontragent ro'yxatda", await row.count() == 1)
        await row.locator("button:has-text('Tiklash')").click()
        await apg.wait_for_timeout(400)
        msg = await apg.inner_text("#confirmMsg")
        check("tasdiq oynasi tushunarli", "arxivdan tiklansinmi" in msg, msg)
        await apg.click("#confirmOverlay .solid-danger")
        await apg.wait_for_timeout(2500)
        st, rows = call("GET", "/refs/counterparties", admin)
        cur = next((c for c in rows if c["id"] == c1["id"]), {})
        check("serverda tiklandi", cur.get("is_active") is True, str(cur))
        check("ro'yxatdan chiqdi", await apg.locator(
            f"#archive_table tr[data-id='{c1['id']}'][data-kind='counterparties']").count() == 0)

        # Konflikt xabari interfeysda ko'rinadi
        await apg.select_option("#archive_kind", "products")
        await apg.wait_for_timeout(1500)
        await apg.locator(f"#archive_table tr[data-kind='products'][data-id='{p1['id']}'] button").click()
        await apg.wait_for_timeout(300)
        await apg.click("#confirmOverlay .solid-danger")
        await apg.wait_for_timeout(1500)
        toasts = await apg.evaluate("Array.from(document.querySelectorAll('#toast .toastmsg')).map(t => t.textContent)")
        check("konflikt sababi ko'rsatildi", any("allaqachon" in t for t in toasts), str(toasts))
        check("JS xatosi yo'q", not errs, str(errs[:2]))
        await br.close()

print("\n7. Interfeys")
asyncio.run(ui())

# Tozalash: test yozuvlari arxivda qoladi
call("PATCH", f"/refs/tanks/{t2['id']}", admin, {"status": "decommissioned"})
call("PATCH", f"/refs/tanks/{tid}", admin, {"status": "decommissioned"})
call("PATCH", f"/refs/counterparties/{c1['id']}", admin, {"is_active": False})

print()
if fails:
    print(f"XATOLAR: {fails}")
    raise SystemExit(1)
print("HAMMASI O'TDI")
