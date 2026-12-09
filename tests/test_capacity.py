"""T9A: rezervuar sig'imidan ortiq kirim mutlaq taqiqlanadi.

Qoidalar:
  * yangi hajm = joriy hajm + kirim hajmi (LITRDA, sig'im ham litrda);
  * sig'imdan oshsa — 409, administratorga yuborilmaydi;
  * 98–100% oralig'i shubhali bo'lib qoladi (administrator tasdig'i);
  * administrator tasdig'i sig'im cheklovini chetlab o'tolmaydi;
  * bir vaqtda kelgan ikki kirim birgalikda sig'imdan oshib keta olmaydi.

Har yugurishda yangi, bo'sh rezervuar yaratiladi (sig'imi 10 000 l) va
oxirida arxivga olinadi — boshqa testlarning qoldig'iga tegmaydi.
"""
import time
from concurrent.futures import ThreadPoolExecutor

import fixtures
from fixtures import call

SUF = str(int(time.time()))[-6:]
CAPACITY = 10_000          # litr
DENSITY = 0.8              # kg/l
fails = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


def receipt(tank_id, litres, ttn):
    kg = round(litres * DENSITY, 3)
    return {"operation": "receipt_auto", "tank_id": tank_id, "ref_number": ttn,
            "cargo_status": "arrived", "auto_number": "01 S 100 IG", "driver": "Test Sig'im",
            "doc_mass_kg": kg, "doc_density": DENSITY, "fact_mass_kg": kg, "fact_density": DENSITY}


def create(token, tank_id, litres, ttn):
    st, d = call("POST", "/documents", token, receipt(tank_id, litres, ttn))
    if st != 201:
        raise RuntimeError(f"Hujjat yaratilmadi: {d}")
    return d["document_id"]


def post(token, doc_id):
    return call("POST", f"/documents/{doc_id}/post", token)


def tank_state(token, tank_id):
    st, tanks = call("GET", "/refs/tanks", token)
    return next(t for t in tanks if t["id"] == tank_id)


ctx = fixtures.setup()
admin = ctx["token"]
st, tank = call("POST", "/refs/tanks", admin, {
    "code": f"TEST-SIG{SUF}", "capacity_l": CAPACITY, "depot_id": ctx["depot_id"],
    "kind": "RGS", "product_id": ctx["product_id"], "capacity_label": str(CAPACITY)})
if st != 201:
    raise RuntimeError(f"Rezervuar yaratilmadi: {tank}")
tid = tank["id"]

print("\n1. Sig'im ichidagi kirim o'tadi")
d1 = create(admin, tid, 7000, f"TTN-S1-{SUF}")
st, r = post(admin, d1)
check("7000 l (70%) provodka qilindi", st == 200, f"{st} {r}")
t = tank_state(admin, tid)
check("hajm 7000 l", abs(float(t["balance_l"]) - 7000) < 0.01, str(t["balance_l"]))

print("\n2. Sig'imdan oshadigan kirim — mutlaq rad")
d2 = create(admin, tid, 3500, f"TTN-S2-{SUF}")
st, r = post(admin, d2)
check("7000 + 3500 > 10000 → 409", st == 409, f"{st} {r}")
check("administratorga yuborilmadi", st != 202)
check("xabarda bo'sh joy litrda", "Bo'sh joy: 3000" in str(r.get("detail")), str(r))
st, detail = call("GET", f"/documents/{d2}", admin)
check("hujjat qoralama bo'lib qoldi", detail.get("status") == "draft", detail.get("status"))
call("POST", f"/documents/{d2}/cancel", admin, {"reason": "Test: sig'maydi"})

print("\n3. 98–100% oralig'i — shubhali (administrator tasdig'i)")
d3 = create(admin, tid, 2000, f"TTN-S3-{SUF}")           # 9000 l = 90% — oddiy
st, r = post(admin, d3)
check("9000 l (90%) provodka qilindi", st == 200, f"{st} {r}")
d4 = create(admin, tid, 900, f"TTN-S4-{SUF}")            # 9900 l = 99% — shubhali
st, r = post(admin, d4)
check("99% → tasdiqqa yuborildi (202)", st == 202, f"{st} {r}")
check("sababi to'lish foizi", "99" in str(r.get("reasons")), str(r))

print("\n4. Administrator tasdig'i sig'imni chetlab o'tolmaydi")
d5 = create(admin, tid, 500, f"TTN-S5-{SUF}")            # 9500 l = 95% — oddiy
st, r = post(admin, d5)
check("boshqa kirim (9500 l) o'tdi", st == 200, f"{st} {r}")
st, r = call("POST", f"/documents/{d4}/approval", admin,
             {"decision": "approved", "reason": "Test: tasdiqlashga urinish"})
check("tasdiqlashda ham 409 (9500 + 900 > 10000)", st == 409, f"{st} {r}")
st, detail = call("GET", f"/documents/{d4}", admin)
check("hujjat tasdiq kutishda qoldi", detail.get("status") == "pending_approval", detail.get("status"))
st, r = call("POST", f"/documents/{d4}/approval", admin, {"decision": "rejected", "reason": "Test: sig'maydi"})
check("rad etilgan hujjat qoralamaga qaytdi (S4)", st == 200 and r.get("status") == "draft", f"{st} {r}")
call("POST", f"/documents/{d4}/cancel", admin, {"reason": "Test: tozalash"})

print("\n5. Roppa-rosa 100% — sig'adi (shubhali)")
d6 = create(admin, tid, 500, f"TTN-S6-{SUF}")            # 10000 l = 100%
st, r = post(admin, d6)
check("100% → 409 emas (202)", st == 202, f"{st} {r}")
st, r = call("POST", f"/documents/{d6}/approval", admin,
             {"decision": "approved", "reason": "Test: roppa-rosa sig'adi"})
check("administrator tasdiqladi — o'tdi", st == 200, f"{st} {r}")
t = tank_state(admin, tid)
check("hajm 10000 l", abs(float(t["balance_l"]) - 10000) < 0.01, str(t["balance_l"]))
d7 = create(admin, tid, 1, f"TTN-S7-{SUF}")
st, r = post(admin, d7)
check("to'la rezervuarga 1 l ham kirmaydi", st == 409, f"{st} {r}")
call("POST", f"/documents/{d7}/cancel", admin, {"reason": "Test tugadi"})

print("\n6. Bir vaqtda ikki kirim")
st, tank2 = call("POST", "/refs/tanks", admin, {
    "code": f"TEST-SIP{SUF}", "capacity_l": CAPACITY, "depot_id": ctx["depot_id"],
    "kind": "RGS", "product_id": ctx["product_id"], "capacity_label": str(CAPACITY)})
tid2 = tank2["id"]
st, r = post(admin, create(admin, tid2, 5000, f"TTN-P0-{SUF}"))
a = create(admin, tid2, 3000, f"TTN-PA-{SUF}")           # har biri alohida sig'adi (80%),
b = create(admin, tid2, 3000, f"TTN-PB-{SUF}")           # birgalikda 11000 l — sig'maydi
with ThreadPoolExecutor(max_workers=2) as pool:
    results = list(pool.map(lambda d: post(admin, d), [a, b]))
codes = sorted(st for st, _ in results)
check("bittasi o'tdi, bittasi rad etildi", codes == [200, 409], str(codes))
t = tank_state(admin, tid2)
check("qoldiq 8000 l — sig'imdan oshmadi", abs(float(t["balance_l"]) - 8000) < 0.01, str(t["balance_l"]))
for d, (st, _) in zip([a, b], results):
    if st == 409:
        call("POST", f"/documents/{d}/cancel", admin, {"reason": "Test tugadi"})

print("\n7. Chiqimga sig'im tekshiruvi qo'llanmaydi")
st, d = call("POST", "/documents", admin, {
    "operation": "shipment_auto", "tank_id": tid, "ref_number": f"TTN-CH-{SUF}",
    "auto_number": "01 C 200 HQ", "driver": "Test", "doc_mass_kg": 800, "doc_density": DENSITY})
st, r = post(admin, d.get("document_id")) if st == 201 else (st, d)
check("to'la rezervuardan chiqim o'tadi", st == 200, f"{st} {r}")

# Sinov rezervuarlari arxivga olinadi
for x in (tid, tid2):
    call("PATCH", f"/refs/tanks/{x}", admin, {"status": "decommissioned"})

print("\n" + ("HAMMASI O'TDI" if not fails else f"XATOLAR: {fails}"))
raise SystemExit(1 if fails else 0)
