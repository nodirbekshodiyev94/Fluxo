"""T6: me'yoriy yo'qotishni tahrirlash va o'chirish (arxivlash).

Tekshiradi:
  * tahrirlash foizni o'zgartiradi, o'chirish — arxivlaydi (ro'yxatda yo'q,
    include_archived bilan is_active=false);
  * o'chirilgan me'yorni qayta kiritish yangi qator yaratmaydi (S12);
  * eski hujjatdagi foiz o'chirishdan keyin o'zgarmaydi;
  * yangi hujjatda me'yor 0%, o'tkazmada ogohlantirish chiqadi (S8);
  * operator boshqa baza me'yorini o'chira olmaydi (403);
  * interfeys: "Tahrirlash" foizni yangilaydi, "O'chirish" tasdiqdan keyin
    serverda arxivlaydi va qayta yuklashda qaytib chiqmaydi.
"""
import asyncio
import os
import time

from playwright.async_api import async_playwright

import fixtures
from fixtures import call

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
SUF = str(int(time.time()))[-5:]
PASSWORD = "Meyor2026pass"
SHIFT_PASSWORD = "13579"
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


def ensure_depot(token, name):
    st, depots = call("GET", "/refs/depots", token)
    found = next((d for d in depots if d["name"] == name), None)
    if found:
        return found["id"]
    st, created = call("POST", "/refs/depots", token, {"name": name})
    return created["id"]


def close_shift(admin, dep):
    st, _ = call("GET", f"/shifts/current?depot_id={dep}", admin)
    if st == 200:
        for status in ("pending_approval", "draft"):
            st, docs = call("GET", f"/documents?status={status}&limit=200", admin)
            for d in docs if isinstance(docs, list) else []:
                if status == "pending_approval":
                    call("POST", f"/documents/{d['document_id']}/approval", admin,
                         {"decision": "rejected", "reason": "Test tozalash"})
                call("POST", f"/documents/{d['document_id']}/cancel", admin, {"reason": "Test tozalash"})
        call("POST", f"/shifts/close?depot_id={dep}", admin, {})


def norms(token, archived=False):
    st, rows = call("GET", "/refs/loss-norms" + ("?include_archived=true" if archived else ""), token)
    return rows if st == 200 else []


def receipt(tank_id, ttn):
    # 1000 kg hujjat, 995 kg fakt: farq 0,5% — me'yor bo'lsa chegara ichida
    return {"operation": "receipt_auto", "tank_id": tank_id, "ref_number": ttn,
            "cargo_status": "arrived", "auto_number": "01 M 100 YO", "driver": "Test Me'yor",
            "doc_mass_kg": 1000, "doc_density": 0.8, "fact_mass_kg": 995, "fact_density": 0.8}


admin = fixtures.admin_token()
dep = ensure_depot(admin, "TEST-Meyor")
dep_other = ensure_depot(admin, "TEST-MeyorB")
close_shift(admin, dep)
st, prod = call("POST", "/refs/products", admin, {
    "code_1c": f"TEST-MY-{SUF}", "name": f"TEST-Meyor mahsulot {SUF}", "density": 0.8, "depot_id": dep})
st, prod_b = call("POST", "/refs/products", admin, {
    "code_1c": f"TEST-MB-{SUF}", "name": f"TEST-MeyorB mahsulot {SUF}", "density": 0.8,
    "depot_id": dep_other})
st, tank = call("POST", "/refs/tanks", admin, {
    "code": f"TEST-MY1-{SUF}", "capacity_l": 200000, "depot_id": dep, "kind": "RVS",
    "product_id": prod["id"], "capacity_label": "V-200"})
fixtures.set_balance(admin, tank["id"], 10_000)
st, norm_b = call("PUT", "/refs/loss-norms", admin, {"product_id": prod_b["id"], "percent": 0.3,
                                                      "depot_id": dep_other})
st, u = call("POST", "/users", admin, {
    "full_name": "Me'yor Operator", "login": f"mey{SUF}", "role": "operator",
    "depot_ids": [dep, dep_other], "depot_id": dep,
    "password": PASSWORD, "shift_password": SHIFT_PASSWORD})
st, b = call("POST", "/auth/login", body={"login": f"mey{SUF}", "password": PASSWORD})
op = b["access_token"]
st, r = call("POST", "/shifts/open", op, {"depot_id": dep, "shift_password": SHIFT_PASSWORD})
if st != 201:
    raise RuntimeError(f"Smena ochilmadi: {r}")

print("\n1. Yaratish va tahrirlash")
st, n1 = call("PUT", "/refs/loss-norms", op, {"product_id": prod["id"], "percent": 0.5})
check("me'yor yaratildi", st == 200 and float(n1["percent"]) == 0.5, f"{st} {n1}")
st, n2 = call("PUT", "/refs/loss-norms", op, {"product_id": prod["id"], "percent": 0.65})
check("tahrirlandi (o'sha qator)", st == 200 and n2["id"] == n1["id"] and float(n2["percent"]) == 0.65,
      f"{st} {n2}")

st, old_doc = call("POST", "/documents", op, receipt(tank["id"], f"TTN-MY1-{SUF}"))
st, r = call("POST", f"/documents/{old_doc['document_id']}/post", op)
check("me'yor bilan hujjat o'tdi, ogohlantirishsiz",
      st == 200 and not any("belgilanmagan" in w for w in r.get("warnings", [])), f"{st} {r}")

print("\n2. O'chirish = arxivlash")
st, r = call("DELETE", f"/refs/loss-norms/{n1['id']}", op)
check("DELETE → 204", st == 204, f"{st} {r}")
check("faol ro'yxatda yo'q", all(n["id"] != n1["id"] for n in norms(op)))
arch = next((n for n in norms(admin, archived=True) if n["id"] == n1["id"]), {})
check("arxivda bor (is_active=false)", arch.get("is_active") is False, str(arch))
st, d = call("GET", f"/documents/{old_doc['document_id']}", op)
pct = (d.get("lines") or [{}])[0].get("norm_pct")
check("eski hujjat foizi o'zgarmadi (0.65)", pct is not None and float(pct) == 0.65, str(pct))

print("\n3. Me'yorsiz yangi hujjat — 0% va ogohlantirish (S8)")
st, new_doc = call("POST", "/documents", op, receipt(tank["id"], f"TTN-MY2-{SUF}"))
st, d = call("GET", f"/documents/{new_doc['document_id']}", op)
pct = (d.get("lines") or [{}])[0].get("norm_pct")
check("yangi hujjatda me'yor 0%", pct is not None and float(pct) == 0, str(pct))
st, r = call("POST", f"/documents/{new_doc['document_id']}/post", op)
warn = " ".join(r.get("warnings", [])) if isinstance(r, dict) else ""
check("o'tkazmada 'me'yor belgilanmagan' ogohlantirishi",
      "belgilanmagan" in warn, f"{st} {r}")

print("\n4. Qayta kiritish yangi qator yaratmaydi (S12)")
st, n3 = call("PUT", "/refs/loss-norms", op, {"product_id": prod["id"], "percent": 0.7})
check("o'sha id qayta faollashdi", st == 200 and n3["id"] == n1["id"] and n3.get("is_active") is True,
      f"{st} {n3}")
same = [n for n in norms(admin, archived=True) if n["product_id"] == prod["id"] and n["depot_id"] == dep]
check("bitta qator", len(same) == 1, str(same))

print("\n5. Huquq: boshqa baza me'yori")
st, r = call("DELETE", f"/refs/loss-norms/{norm_b['id']}", op)
check("operator B me'yorini o'chira olmaydi → 403", st == 403, f"{st} {r}")
check("B me'yori faol qoldi", any(n["id"] == norm_b["id"] for n in norms(admin)))


async def ui():
    """Interfeys: tahrirlash va o'chirish serverga yetib boradi."""
    async with async_playwright() as p:
        br = await p.chromium.launch(args=["--no-sandbox"])
        pg = await br.new_page(viewport={"width": 1500, "height": 1100})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await pg.goto(HOST + "/proto")
        await pg.wait_for_timeout(1200)
        if await pg.is_visible("button.auth-role-btn"):
            await pg.click("button.auth-role-btn:has-text('Foydalanuvchi')")
            await pg.wait_for_timeout(300)
        await pg.fill("#auth_username", f"mey{SUF}")
        await pg.fill("#auth_password", PASSWORD)
        await pg.click("button.btn.primary:has-text('Kirish')")
        await pg.wait_for_timeout(2500)
        await pg.evaluate("navigate('/malumotnomalar')")
        await pg.wait_for_timeout(600)
        await pg.evaluate("REF_TAB='normPotr'; REF_NORM_EDIT=null; renderRoute()")
        await pg.wait_for_timeout(500)
        name = prod["name"]
        row = pg.locator(f"tr:has-text('{name}')")
        check("me'yor qatori ko'rinadi", await row.count() == 1)
        check("operator B me'yorida tugma yo'q",
              await pg.locator(f"tr:has-text('{prod_b['name']}') button").count() == 0)

        await row.locator("button[title='Tahrirlash']").click()
        await pg.wait_for_timeout(400)
        dis = await pg.evaluate("document.getElementById('ref_new_nomenclature').disabled")
        check("tahrirda nomenklatura qulflangan", dis is True)
        await pg.fill("#ref_new_percent", "0.85")
        await pg.click("#ref_add_btn")
        await pg.wait_for_timeout(2000)
        cur = next((n for n in norms(admin) if n["product_id"] == prod["id"] and n["depot_id"] == dep), {})
        check("tahrir serverga yozildi (0.85)", float(cur.get("percent", 0)) == 0.85, str(cur))

        await pg.locator(f"tr:has-text('{name}') button[title=\"O'chirish\"]").click()
        await pg.wait_for_timeout(400)
        text = await pg.inner_text("#confirmOverlay") if await pg.locator("#confirmOverlay").count() else ""
        check("tasdiq oynasida oqibat yozilgan", "Eski hujjatlardagi foiz" in text, text[:200])
        await pg.click("#confirmOverlay .solid-danger")
        await pg.wait_for_timeout(2500)
        check("serverda arxivlandi", all(n["product_id"] != prod["id"] or n["depot_id"] != dep
                                         for n in norms(admin)))
        await pg.reload()
        await pg.wait_for_timeout(2500)
        await pg.evaluate("navigate('/malumotnomalar'); REF_TAB='normPotr'; renderRoute()")
        await pg.wait_for_timeout(600)
        check("qayta yuklashda qaytib chiqmadi", await pg.locator(f"tr:has-text('{name}')").count() == 0)
        check("JS xatosi yo'q", not errs, str(errs[:2]))
        await br.close()

print("\n6. Interfeys")
asyncio.run(ui())

print("\n7. Tozalash")
st, r = call("POST", f"/shifts/close?depot_id={dep}", op, {})
check("smena yopildi", st == 200, f"{st} {r}")
call("PATCH", f"/refs/tanks/{tank['id']}", admin, {"status": "decommissioned"})

print()
if fails:
    print(f"XATOLAR: {fails}")
    raise SystemExit(1)
print("HAMMASI O'TDI")
