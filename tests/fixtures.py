"""Testlar uchun ma'lumot tayyorlash.

Testlar bazada aniq rezervuar yoki mahsulot borligiga tayanmasligi kerak —
har bir muhitda ular boshqacha bo'ladi. Shuning uchun har bir test o'ziga
kerakli ma'lumotni shu yerdagi funksiyalar orqali yaratadi.

Yaratiladigan yozuvlar "TEST-" bilan boshlanadi, shuning uchun ularni
haqiqiy ma'lumotdan ajratish oson.
"""
import json
import os
import urllib.error
import urllib.request

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")

#: Testlar ishlatadigan yozuvlar — nomi bo'yicha ajralib tursin
BASE_NAME = "TEST-Baza"
PRODUCT_NAME = "TEST-Mahsulot"
TANK_CODE = "TEST-R1"
#: Rezervuar sig'imi, litr. Sinovlar bemalol sig'ishi uchun katta olingan.
TANK_CAPACITY_L = 1_000_000
#: Sinov zichligi, kg/l
DENSITY = 0.800


def call(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(HOST + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b"{}")
        except Exception:
            return e.code, {"raw": raw.decode(errors="replace")[:300]}


def admin_token(login="admin1", password="Admin12345"):
    st, b = call("POST", "/auth/login", body={"login": login, "password": password})
    if st != 200:
        raise RuntimeError(f"Administrator sifatida kirib bo'lmadi: {b}")
    return b["access_token"]


def ensure_base(token):
    """TEST-Baza mavjudligini ta'minlaydi, id sini qaytaradi."""
    st, depots = call("GET", "/refs/depots", token)
    found = next((d for d in depots if d["name"] == BASE_NAME), None)
    if found and found["is_active"]:
        return found["id"]
    if found:                                   # arxivda — qaytaramiz
        call("PATCH", f"/refs/depots/{found['id']}", token, {"is_active": True})
        return found["id"]
    st, created = call("POST", "/refs/depots", token, {"name": BASE_NAME})
    if st != 201:
        raise RuntimeError(f"Neftbaza yaratilmadi: {created}")
    return created["id"]


def ensure_product(token, depot_id):
    """Shu bazaning TEST-Mahsulot yozuvini ta'minlaydi, id sini qaytaradi.

    Rezervuarga faqat o'z bazasining yoki umumiy mahsuloti biriktiriladi
    (qaror S14), shuning uchun har bir test bazasida o'z nusxasi bo'ladi.
    """
    st, products = call("GET", "/refs/products", token)
    found = next((p for p in products if p["name"] == PRODUCT_NAME
                  and p.get("depot_id") in (depot_id, None)), None)
    if found:
        if not found.get("is_active", True):
            call("PATCH", f"/refs/products/{found['id']}", token, {"is_active": True})
        return found["id"]
    codes = {p["code_1c"] for p in products}
    code = "TEST-MAHSULOT" if "TEST-MAHSULOT" not in codes else f"TEST-MAHSULOT-{depot_id}"
    st, created = call("POST", "/refs/products", token, {
        "code_1c": code, "name": PRODUCT_NAME,
        "density": DENSITY, "depot_id": depot_id,
    })
    if st != 201:
        raise RuntimeError(f"Mahsulot yaratilmadi: {created}")
    return created["id"]


def ensure_tank(token, depot_id, product_id):
    """TEST-R1 rezervuarini ta'minlaydi va uni ma'lum holatga keltiradi."""
    st, tanks = call("GET", "/refs/tanks", token)
    found = next((t for t in tanks if t["code"] == TANK_CODE), None)
    if found is None:
        st, found = call("POST", "/refs/tanks", token, {
            "code": TANK_CODE, "capacity_l": TANK_CAPACITY_L, "depot_id": depot_id,
            "kind": "RVS", "product_id": product_id, "capacity_label": str(TANK_CAPACITY_L),
        })
        if st != 201:
            raise RuntimeError(f"Rezervuar yaratilmadi: {found}")
    else:
        # Rezervuar avvalgi yugurishdan qolgan bo'lishi mumkin — sig'imi va
        # mahsuloti boshqacha bo'lsa testlar noto'g'ri natija beradi, shuning
        # uchun uni har safar kerakli holatga qaytaramiz
        call("PATCH", f"/refs/tanks/{found['id']}", token, {
            "status": "active", "capacity_l": TANK_CAPACITY_L,
            "capacity_label": str(TANK_CAPACITY_L), "kind": "RVS",
            "product_id": product_id,
        })
    return found["id"]


def set_balance(token, tank_id, net_kg):
    """Rezervuar qoldig'ini aniq qiymatga o'rnatadi (qo'lda o'lchov sifatida)."""
    st, r = call("PATCH", f"/refs/tanks/{tank_id}", token, {
        "measurement": {
            "level_cm": 100, "volume_l": round(net_kg / DENSITY, 3),
            "net_l": round(net_kg / DENSITY, 3), "net_kg": net_kg, "density": DENSITY,
        },
    })
    if st != 200:
        raise RuntimeError(f"O'lchov o'rnatilmadi: {r}")
    return r


def set_norm(token, depot_id, product_id, percent):
    """Me'yoriy yo'qotish foizini o'rnatadi."""
    st, r = call("PUT", "/refs/loss-norms", token, {
        "product_id": product_id, "percent": percent, "depot_id": depot_id,
    })
    if st not in (200, 201):
        raise RuntimeError(f"Me'yor o'rnatilmadi: {r}")


def ensure_open_shift(token, depot_id):
    """Shu bazada ochiq smena bo'lishini ta'minlaydi."""
    st, cur = call("GET", f"/shifts/current?depot_id={depot_id}", token)
    if st == 200 and cur.get("status") == "open":
        return cur["shift_id"]
    st, opened = call("POST", "/shifts/open", token, {"depot_id": depot_id})
    if st not in (200, 201):
        raise RuntimeError(f"Smena ochilmadi: {opened}")
    return opened["shift_id"]


def setup(balance_kg=100_000, norm_percent=None):
    """Testga kerakli to'liq muhitni tayyorlaydi.

    Qaytaradi: token, baza id, mahsulot id, rezervuar id va nomlari.
    """
    token = admin_token()
    depot_id = ensure_base(token)
    product_id = ensure_product(token, depot_id)
    tank_id = ensure_tank(token, depot_id, product_id)
    if balance_kg is not None:
        set_balance(token, tank_id, balance_kg)
    if norm_percent is not None:
        set_norm(token, depot_id, product_id, norm_percent)
    ensure_open_shift(token, depot_id)
    return {
        "token": token, "depot_id": depot_id, "product_id": product_id,
        "tank_id": tank_id, "base": BASE_NAME, "product": PRODUCT_NAME,
        "tank": TANK_CODE, "density": DENSITY, "capacity_l": TANK_CAPACITY_L,
    }


def ensure_tank_in(token, depot_id, code=None):
    """Berilgan bazada rezervuar borligini ta'minlaydi.

    Bir nechta bazani tekshiradigan testlar uchun: har bir bazaga o'z
    rezervuari kerak, aks holda test bazada avvaldan rezervuar borligiga
    tayanib qoladi va boshqa muhitda yiqiladi.
    """
    code = code or f"TEST-R{depot_id}"
    product_id = ensure_product(token, depot_id)
    st, tanks = call("GET", "/refs/tanks", token)
    found = next((t for t in tanks if t["code"] == code), None)
    if found is None:
        st, found = call("POST", "/refs/tanks", token, {
            "code": code, "capacity_l": TANK_CAPACITY_L, "depot_id": depot_id,
            "kind": "RVS", "product_id": product_id,
            "capacity_label": str(TANK_CAPACITY_L),
        })
        if st != 201:
            raise RuntimeError(f"Rezervuar yaratilmadi ({code}): {found}")
    elif found["status"] != "active":
        call("PATCH", f"/refs/tanks/{found['id']}", token, {"status": "active"})
    return found["id"]


def cleanup_depot(token, depot_id):
    """Test bazasida oldingi (yiqilgan) yugurishdan qolgan ochiq smenani yopadi.

    FAQAT shu bazaning ochiq smenasidagi hujjatlarga tegadi: ro'yxat smena id
    si bo'yicha olinadi va har bir qator yana tekshiriladi. Boshqa bazalardagi
    (shu jumladan haqiqiy ish bazalaridagi) qoralama va tasdiq kutayotgan
    hujjatlarga tegilmaydi. Tasdiq kutayotgan hujjat avval rad etiladi
    (u qoralamaga qaytadi, S4), keyin bekor qilinadi.
    """
    st, shift = call("GET", f"/shifts/current?depot_id={depot_id}", token)
    if st != 200 or not isinstance(shift, dict) or not shift.get("shift_id"):
        return
    sid = shift["shift_id"]
    for status in ("pending_approval", "draft"):
        st, docs = call("GET", f"/documents?status={status}&shift_id={sid}&limit=200", token)
        for d in docs if isinstance(docs, list) else []:
            if d.get("shift_id") != sid:
                continue
            if status == "pending_approval":
                call("POST", f"/documents/{d['document_id']}/approval", token,
                     {"decision": "rejected", "reason": "Test tozalash"})
            call("POST", f"/documents/{d['document_id']}/cancel", token, {"reason": "Test tozalash"})
    call("POST", f"/shifts/close?depot_id={depot_id}", token, {})
