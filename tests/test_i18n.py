"""T5: interfeys o'zbek va rus tilida to'liq — aralash matn qolmasin.

Ikki qism:
  1. Interfeys. Admin va operator sifatida barcha sahifa, ma'lumotnoma
     tablari, hujjat formalari va oynalar ikkala tilda aylanib chiqiladi:
       * o'zbek rejimida kirill harfi topilsa — xato;
       * rus rejimida tarjimasiz lotin so'zi topilsa — xato.
     Ma'lumotlar (rezervuar, mahsulot, kontragent, odam nomlari, hujjat
     raqamlari, Excel varaq nomlari) API dan olinib tekshiruvdan chiqariladi:
     ular tarjima qilinmaydi.
  2. Server xabarlari. api/*.py dagi barcha xato, ogohlantirish va shubha
     sababi matnlari avtomatik yig'iladi (namuna qiymatlar bilan) va rus
     lug'ati (assets/js/i18n-ru.js) ularni to'liq tarjima qilishi tekshiriladi.
     Serverga yangi xabar qo'shilsa — shu test uni lug'atsiz qoldirmaydi.
"""
import ast
import asyncio
import os
import pathlib
import re
import sys
import time

from playwright.async_api import async_playwright

import fixtures
from fixtures import call

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")
API_DIR = pathlib.Path(__file__).resolve().parent.parent / "api"
SUF = str(int(time.time()))[-5:]
PASSWORD = "Til2026pass"
SHIFT_PASSWORD = "86420"
fails = []

CYRILLIC = re.compile(r"[Ѐ-ӿ]")
#: O'zbekcha interfeysda "Проводка" / "Provodka" / "Pravodka" emas — "O'tkazma" (T5)
PROVODKA = re.compile("\\b[Pp\u041f\u043f][r\u0440][oa\u043e\u0430][v\u0432][o\u043e][d\u0434][k\u043a]")
LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z'ʻ’]{2,}")
#: Rus rejimida lotin harfida qolishi to'g'ri bo'lgan so'zlar (brend, format, kod)
RU_ALLOW = {"Fluxo", "ENERGY", "OPERATIONS", "PLATFORM", "Energy", "Operations", "Platform", "Flow", "Track", "Control", "Ctrl",
            "Excel", "PDF", "CSV", "XML", "UTF", "Windows",
            # API parametr nomlari (dasturchi xabarlarida): level_mm, date_from ...
            "level", "volume", "date", "from", "depot", "kind", "status", "append", "only",
            "RVS", "RGS", "INN", "Admin"}
DOC_NUMBER = re.compile(r"\b[A-Z]{2,3}-[A-Z]{2,3}-\d{6}-\d{3,}\b")


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (f"  -> {detail}" if not cond else ""))
    if not cond:
        fails.append(name)


# ---------------------------------------------------------------------------
# Ma'lumotlar — tekshiruvdan chiqariladi
# ---------------------------------------------------------------------------
def data_strings(admin):
    out = set()
    for path, keys in (("/refs/products", ("name", "code_1c")),
                       ("/refs/counterparties", ("name", "code_1c", "inn")),
                       ("/refs/tanks", ("code", "product", "capacity_label", "kind")),
                       ("/refs/depots", ("name", "code")),
                       ("/refs/lookups", ("value",)),
                       ("/users?include_archived=true", ("full_name", "login"))):
        st, rows = call("GET", path, admin)
        for r in rows if isinstance(rows, list) else []:
            for k in keys:
                v = r.get(k)
                if isinstance(v, str) and v.strip():
                    out.add(v.strip())
    # Hujjatlardagi matnli maydonlar (haydovchi, avtomobil, TTN, sabab) — ham ma'lumot
    st, rows = call("GET", "/documents/journal", admin)
    for r in rows if isinstance(rows, list) else []:
        for k, v in (r.get("fields") or {}).items():
            if isinstance(v, str) and v.strip():
                out.add(v.strip())
        if r.get("rejection_reason"):
            out.add(r["rejection_reason"])
    return out


#: Kodlar (TTN-AR-123, TEST-OA1, V-1000, 01 A 777 RX ...) — ma'lumot
CODE = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b|\b\d{2} [A-Z] \d{3} [A-Z]{2}\b")


_DATA_RE = {}


def strip_data(text, data):
    """Ma'lumotlarni olib tashlaydi — faqat butun so'z sifatida.

    Uzunlari birinchi ("TEST-Meyor" "TEST-Meyor mahsulot 1" ichidan avval
    kesilmasin); so'z ichidan kesilmaydi ("Tr" qiymati "Track" ni buzmasin).
    """
    key = id(data), len(data)
    if key not in _DATA_RE:
        alts = "|".join(re.escape(d) for d in sorted(data, key=len, reverse=True))
        _DATA_RE[key] = re.compile(r"(?<![\wʻ'])(?:" + alts + r")(?![\wʻ'])") if alts else None
    t = DOC_NUMBER.sub(" ", text)
    if _DATA_RE[key] is not None:
        t = _DATA_RE[key].sub(" ", t)
    return CODE.sub(" ", t)


def problems(texts, lang, data):
    bad = []
    for raw in texts:
        t = strip_data(raw, data)
        if lang == "uz":
            if CYRILLIC.search(t) or PROVODKA.search(t):
                bad.append(raw)
        else:
            words = [w for w in LATIN_WORD.findall(t) if w not in RU_ALLOW]
            if words:
                bad.append(raw)
    return sorted(set(bad))


COLLECT = """() => {
  const out = [];
  const visible = el => { if(!el) return false;
    const cs = getComputedStyle(el);
    if(cs.display === 'none' || cs.visibility === 'hidden') return false;
    return !!(el.offsetParent || cs.position === 'fixed' || el === document.body); };
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT,
    { acceptNode: n => (n.nodeType === 1 && /^(SCRIPT|STYLE|TEXTAREA|svg)$/i.test(n.tagName))
        ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT });
  let n;
  while ((n = w.nextNode())) {
    if (n.nodeType === 3) {
      const t = n.nodeValue.trim();
      if (t && visible(n.parentElement)) out.push(t);
    } else {
      if (!visible(n)) continue;
      for (const a of ['placeholder', 'title']) { const v = n.getAttribute(a); if (v) out.push(v); }
      if (n.tagName === 'SELECT') for (const o of n.options) if (o.text.trim()) out.push(o.text.trim());
    }
  }
  return out;
}"""


async def collect(pg, lang):
    await pg.evaluate(f"setLang('{lang}')")
    await pg.wait_for_timeout(250)
    return await pg.evaluate(COLLECT)


async def scan_user(br, login, password, role, data, results, is_admin):
    pg = await br.new_page(viewport={"width": 1500, "height": 1100})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    await pg.goto(HOST + "/proto")
    await pg.wait_for_timeout(1200)
    for lang in ("uz", "ru"):                      # kirish oynasi ham tekshiriladi
        await pg.evaluate(f"setLang('{lang}')")
        await pg.wait_for_timeout(200)
        results.setdefault((lang, "kirish oynasi"), []).extend(await pg.evaluate(COLLECT))
    await pg.evaluate("setLang('uz')")
    if await pg.is_visible("button.auth-role-btn"):
        await pg.click(f"button.auth-role-btn:has-text('{role}')")
        await pg.wait_for_timeout(300)
    await pg.fill("#auth_username", login)
    await pg.fill("#auth_password", password)
    await pg.click("button.btn.primary:has-text('Kirish')")
    await pg.wait_for_timeout(2500)
    who = "admin" if is_admin else "operator"
    # Excel varaq nomlari tarjima qilinmaydi (qaror S10) — ma'lumot sifatida
    sheets = await pg.evaluate("Object.values(DOC_TYPES).map(d => d.sheetRef).filter(Boolean)")
    data.update(sheets)
    data.update({"Призодство расход", "Призодство приход"})

    routes = await pg.evaluate("Object.keys(ROUTES)")
    ref_tabs = await pg.evaluate("Object.keys(REF_DEFS)") + (["archive"] if is_admin else [])
    doc_types = await pg.evaluate("Object.keys(DOC_TYPES)")

    steps = []
    for r in routes:
        steps.append((f"sahifa {r}", f"navigate('{r}')"))
    for t in ref_tabs:
        steps.append((f"ma'lumotnoma {t}", f"navigate('/malumotnomalar'); REF_TAB='{t}'; renderRoute()"))
    for d in doc_types:
        steps.append((f"forma {d}", f"navigate('/{d}'); openDocForm('{d}')"))
    steps += [
        ("nomenklatura formasi", "navigate('/malumotnomalar'); REF_TAB='nomenclature'; renderRoute(); openNomForm()"),
        ("rezervuar formasi", "navigate('/malumotnomalar'); REF_TAB='reservoirs'; renderRoute(); openRescalForm('main')"),
        ("ishlab chiqarish formasi", "navigate('/proizvodstvo'); openProdForm()"),
        ("tasdiq oynasi", "askConfirm('x')"),
    ]
    if is_admin:
        steps.append(("foydalanuvchi formasi", "navigate('/sozlamalar'); openUserForm()"))
    for name, js in steps:
        try:
            await pg.evaluate(f"() => {{ try {{ closeConfirm(); }} catch(e) {{}} {js}; }}")
        except Exception as e:                    # sahifa bu rolda yo'q — o'tkazib yuboramiz
            results.setdefault(("xato", f"{who}: {name}"), []).append(str(e)[:120])
            continue
        await pg.wait_for_timeout(700)
        for lang in ("uz", "ru"):
            results.setdefault((lang, f"{who}: {name}"), []).extend(await collect(pg, lang))
        await pg.evaluate("setLang('uz')")
    await pg.evaluate("closeConfirm()")
    results.setdefault(("jsxato", who), []).extend(errs)
    await pg.close()


# ---------------------------------------------------------------------------
# Server xabarlari — api/*.py dan avtomatik yig'iladi
# ---------------------------------------------------------------------------
SAMPLE = "123"
MESSAGE_CALLS = {"HTTPException", "MeasurementError"}
#: Shu funksiyalarning qaytaradigan / ro'yxatga qo'shadigan matnlari ham xabar
TEXT_FUNCS = {"suspicion_reasons", "over_norm_warning", "capacity_error",
              "missing_norm_warning", "restore_conflict"}


def render(node):
    """Satr yoki f-satrni namuna qiymatlar bilan matnga aylantiradi."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.Constant):
                parts.append(str(v.value))
            else:
                parts.append(SAMPLE)
        return "".join(parts)
    return None


def server_messages():
    msgs = set()
    for f in sorted(API_DIR.glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                if name in MESSAGE_CALLS and node.args:
                    arg = node.args[-1] if name == "HTTPException" else node.args[0]
                    text = render(arg)
                    if text:
                        msgs.add(text)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in TEXT_FUNCS:
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call) and getattr(sub.func, "attr", None) == "append" and sub.args:
                        text = render(sub.args[0])
                        if text:
                            msgs.add(text)
                    if isinstance(sub, ast.Return) and sub.value is not None:
                        text = render(sub.value)
                        if text:
                            msgs.add(text)
        # Bazaning UNIQUE xatolari uchun xabarlar lug'ati (common.UNIQUE_MESSAGES)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "UNIQUE_MESSAGES"
                                                    for t in node.targets):
                for v in node.value.values:
                    text = render(v)
                    if text:
                        msgs.add(text)
    # Baza triggeri xabarlari (common.db_error_text "provodka" ni "o'tkazma" ga almashtiradi)
    msgs.add("Smena 123 yopilgan — o'tkazma taqiqlangan")
    msgs.add("Smena 123 yopilgan — o'tkazma taqiqlangan. Administrator smenani vaqtincha ochib berishi kerak")
    # Faqat foydalanuvchiga ko'rinadigan, lotin harfli matnlar
    return sorted(m for m in msgs if re.search(r"[A-Za-z]{3,}", m))


async def check_server_messages(br):
    msgs = server_messages()
    pg = await br.new_page()
    await pg.goto(HOST + "/proto")
    await pg.wait_for_timeout(1000)
    out = await pg.evaluate("msgs => msgs.map(m => [m, window.nbTr(m)])", msgs)
    await pg.close()
    bad = [f"{m}  =>  o'zbekchada \"provodka\"" for m in msgs if PROVODKA.search(m)]
    for src, ru in out:
        if ru is None:
            bad.append(src)
            continue
        words = [w for w in LATIN_WORD.findall(ru) if w not in RU_ALLOW]
        if words:
            bad.append(f"{src}  =>  {ru}")
    return msgs, bad


# ---------------------------------------------------------------------------
# Interfeys xabarlari — toast / tasdiq oynasi / eslatmalar (faqat amalda chiqadi,
# sahifani aylanib ko'rib bo'lmaydi), index.html va api-adapter.js dan yig'iladi
# ---------------------------------------------------------------------------
WEB_FILES = [API_DIR.parent / "index.html", API_DIR.parent / "assets" / "js" / "api-adapter.js"]
MESSAGE_FUNCS = ("toast(", "askConfirm(", "notes.push(", "tripletMessage(")


def _read_literal(src, i):
    """src[i] dan boshlanadigan JS satr literalini o'qiydi -> (matn, keyingi indeks)."""
    q = src[i]
    j, out = i + 1, []
    while j < len(src):
        c = src[j]
        if c == "\\":
            out.append(src[j + 1]); j += 2; continue
        if q == "`" and src.startswith("${", j):            # ${...} -> namuna qiymat
            depth, k = 1, j + 2
            while k < len(src) and depth:
                depth += {"{": 1, "}": -1}.get(src[k], 0); k += 1
            out.append(SAMPLE); j = k; continue
        if c == q:
            return "".join(out), j + 1
        out.append(c); j += 1
    return None, j


def web_messages():
    msgs = set()
    for f in WEB_FILES:
        src = f.read_text(encoding="utf-8")
        for fn in MESSAGE_FUNCS:
            start = 0
            while (i := src.find(fn, start)) >= 0:
                start = i + len(fn)
                j = start
                parts = []
                while j < len(src):
                    while j < len(src) and src[j] in " \n\t+":
                        j += 1
                    if j < len(src) and src[j] in "'\"`":
                        text, j = _read_literal(src, j)
                        if text is None:
                            break
                        parts.append(text)
                        continue
                    break
                text = "".join(parts).strip()
                if parts and re.search(r"[A-Za-z]{3,}", text) and "<" not in text:
                    msgs.add(text)
    return sorted(msgs)


#: Birikkan xabarlar: adapter "yorliq: xabar" va "... — va yana N ta xabar" ko'rinishida
#: ko'rsatadi — tarjima qismlab ishlashi kerak (yorliq ikki marta chiqmasin)
COMPOSITE = [
    ("\"R-1\" rezervuari: R-1 rezervuariga sig'maydi: hozir 10 l, kirim 5 l, jami 15 l — sig'im 12 l. Bo'sh joy: 2 l",
     "Резервуар \"R-1\": Резервуар R-1 не вмещает: сейчас 10 л, приход 5 л, итого 15 л — ёмкость 12 л. Свободно: 2 л"),
    ("Saqlashda xato: Smena 12 yopilgan — o'tkazma taqiqlangan",
     "Ошибка при сохранении: Смена 12 закрыта — проводка запрещена"),
    ("Me'yor \"D\": Sizda ochiq smena yo'q. Avval smenani oching — va yana 3 ta xabar",
     "Норма \"D\": У вас нет открытой смены. Сначала откройте смену — и ещё сообщений: 3"),
]


def html_fragments():
    """HTML shablonlardagi doimiy matn bo'laklari (>matn<) — faqat ma'lum holatda
    ko'rinadiganlari ham (parol oynasi, mahsulotsiz rezervuar, yuklanmoqda ...).
    Sahifani aylanib chiqish ularni har doim ham uchratmaydi."""
    out = set()
    for f in WEB_FILES:
        src = f.read_text(encoding="utf-8")
        for m in re.finditer(r">([^<>`$]{3,}?)<", src):
            t = re.sub(r"\s+", " ", m.group(1)).strip()
            if re.search(r"[A-Za-z]{3,}", t) and not re.search(r"[{}=;()\[\]&|]|function|return|const ", t):
                out.add(t)
    return sorted(out)


async def check_web_messages(br):
    msgs = web_messages() + html_fragments()
    pg = await br.new_page()
    await pg.goto(HOST + "/proto")
    await pg.wait_for_timeout(1000)
    out = await pg.evaluate("msgs => msgs.map(m => [m, window.nbTr(m)])", msgs)
    comp = await pg.evaluate("ps => ps.map(([m]) => window.nbTr(m))", COMPOSITE)
    await pg.close()
    bad = [f"{m}  =>  o'zbekchada \"provodka\"" for m in msgs if PROVODKA.search(m)]
    for src, ru in out:
        words = [w for w in LATIN_WORD.findall(ru or src) if w not in RU_ALLOW]
        if words:
            bad.append(f"{src}  =>  {ru}")
    for (src, want), got in zip(COMPOSITE, comp):
        if got != want:
            bad.append(f"{src}  =>  {got}  (kutilgan: {want})")
    return msgs, bad


# ---------------------------------------------------------------------------
async def main():
    admin = fixtures.admin_token()
    st, depots = call("GET", "/refs/depots", admin)
    dep = next((d["id"] for d in depots if d["name"] == "TEST-Til"), None)
    if dep is None:
        st, d = call("POST", "/refs/depots", admin, {"name": "TEST-Til"})
        dep = d["id"]
    fixtures.cleanup_depot(admin, dep)
    tank = fixtures.ensure_tank_in(admin, dep, "TEST-TL1")
    fixtures.set_balance(admin, tank, 100_000)
    login = f"til{SUF}"
    call("POST", "/users", admin, {
        "full_name": "Til Operatori", "login": login, "role": "operator",
        "depot_ids": [dep], "depot_id": dep, "password": PASSWORD, "shift_password": SHIFT_PASSWORD})
    st, b = call("POST", "/auth/login", body={"login": login, "password": PASSWORD})
    op = b["access_token"]
    st, r = call("POST", "/shifts/open", op, {"depot_id": dep, "shift_password": SHIFT_PASSWORD})
    if st != 201:
        raise RuntimeError(f"Smena ochilmadi: {r}")

    def receipt(ttn, fact):
        st, d = call("POST", "/documents", op, {
            "operation": "receipt_auto", "tank_id": tank, "ref_number": ttn, "cargo_status": "arrived",
            "auto_number": "01 T 100 IL", "driver": "Til Haydovchi", "doc_mass_kg": 1000,
            "doc_density": 0.8, "fact_mass_kg": fact, "fact_density": 0.8})
        return d["document_id"]

    # Kartochkada barcha holatlar bo'lsin: qoralama, tasdiq kutmoqda, rad etildi
    receipt(f"TTN-TQ-{SUF}", 1000)
    pend = receipt(f"TTN-TP-{SUF}", 700)
    call("POST", f"/documents/{pend}/post", op)
    rej = receipt(f"TTN-TR-{SUF}", 700)
    call("POST", f"/documents/{rej}/post", op)
    call("POST", f"/documents/{rej}/approval", admin, {"decision": "rejected", "reason": "Qayta o'lchang"})

    data = data_strings(admin)
    data.update({"Qayta o'lchang", "Til Haydovchi", "01 T 100 IL", f"TTN-TQ-{SUF}", f"TTN-TP-{SUF}",
                 f"TTN-TR-{SUF}", "admin1", login})
    results = {}
    async with async_playwright() as p:
        br = await p.chromium.launch(args=["--no-sandbox"])
        await scan_user(br, login, PASSWORD, "Foydalanuvchi", data, results, False)
        await scan_user(br, "admin1", "Admin12345", "Administrator", data, results, True)
        msgs, bad_msgs = await check_server_messages(br)
        web_msgs, bad_web = await check_web_messages(br)
        await br.close()

    print("\n1. Interfeys")
    total = {"uz": set(), "ru": set()}
    for (lang, where), texts in sorted(results.items()):
        if lang in ("uz", "ru"):
            bad = problems(texts, lang, data)
            total[lang].update(bad)
            if bad:
                print(f"  [{lang}] {where}: {len(bad)}")
                for b in bad[:40]:
                    print("        ", b[:160])
    js = results.get(("jsxato", "admin"), []) + results.get(("jsxato", "operator"), [])
    check("o'zbek rejimida kirill harfi yo'q", not total["uz"], f"{len(total['uz'])} ta matn")
    check("rus rejimida tarjimasiz matn yo'q", not total["ru"], f"{len(total['ru'])} ta matn")
    check("sahifalarda JS xatosi yo'q", not js, str(js[:2]))
    skipped = [k[1] for k in results if k[0] == "xato"]
    if skipped:
        print("     (ochilmagan qadamlar:", skipped, ")")

    print(f"\n2. Server xabarlari ({len(msgs)} ta)")
    for b in bad_msgs[:400]:
        print("        ", b[:220])
    check("barcha server xabarlari rus tiliga tarjima qilinadi", not bad_msgs, f"{len(bad_msgs)} ta tarjimasiz")

    print(f"\n3. Interfeys xabarlari — toast, tasdiq oynasi ({len(web_msgs)} ta)")
    for b in bad_web[:400]:
        print("        ", b[:220])
    check("barcha interfeys xabarlari rus tiliga tarjima qilinadi", not bad_web, f"{len(bad_web)} ta tarjimasiz")

    # Tozalash
    fixtures.cleanup_depot(admin, dep)
    print()
    if fails:
        print(f"XATOLAR: {fails}")
        raise SystemExit(1)
    print("HAMMASI O'TDI")


asyncio.run(main())
