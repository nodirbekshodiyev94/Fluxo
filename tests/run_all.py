"""Barcha testlarni ketma-ket yuritadi va umumiy natijani chiqaradi.

Ishlatish:

    cd tests
    python run_all.py              # barchasi
    python run_all.py balance      # nomida "balance" bor testlar

Server ishlab turgan bo'lishi kerak. Boshqa portda bo'lsa:

    $env:FLUXO_URL = "http://127.0.0.1:8010"
"""
import os
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.request

HOST = os.environ.get("FLUXO_URL", "http://127.0.0.1:8000").rstrip("/")

#: Tartib muhim: ba'zi testlar oldingisi yaratgan ma'lumotdan foydalanadi
ORDER = [
    "test_proto.py",          # adapter yuklandimi, kirish ishlaydimi
    "test_refs.py",           # spravochniklarni serverga yozish
    "test_refs_ui.py",        # interfeys orqali qo'shish
    "test_fixes.py",          # ro'yxat shakllari, sessiya
    "test_tankproduct.py",    # rezervuar-mahsulot bog'lanishi
    "test_balance.py",        # qoldiq: o'lchov + harakatlar
    "test_user4.py",          # bazalararo ishlash
    "test_calc.py",           # kamomad hisobi
    "test_proto_save.py",     # prototip formasidan hujjat saqlash
    "test_users.py",          # foydalanuvchilar API
    "test_users_ui.py",       # foydalanuvchilar interfeysi
    "test_shifts.py",         # smena: baza, shaxsiy parol, vaqtincha ochish (API)
    "test_shifts_ui.py",      # smena: interfeys orqali
    "test_unfinished_ui.py",  # tugallanmagan hujjatlar, o'tkazma, admin qarori, o'chirish
    "test_two_tabs_ui.py",    # bitta brauzerda admin va operator oynalari
    "test_refs_save_ui.py",   # spravochnik saqlash faqat o'zgarganini yuboradi
    "test_tank_volume.py",    # T8: rezervuar hajmi litrda, panel vizuali
    "test_capacity.py",       # T9A: sig'imdan ortiq kirim mutlaq taqiqlanadi
    "test_tank_nomenclature.py",  # T9B + T3: nomenklatura rezervuardan, baza smenadan
    "test_workflow.py",       # T4: kim nimani ko'radi, o'tkazma, rad etish, parallel
    "test_ref_rights.py",     # T2: operator spravochnikka faqat smena bazasida yozadi
    "test_norms.py",          # T6: me'yorni tahrirlash va o'chirish (arxivlash)
    "test_tank_measure.py",   # T7: kg / litr / zichlik avtohisobi va mosligi
    "test_archive.py",        # T1: arxivni ko'rish va tiklash, konfliktlar, huquqlar
    "test_i18n.py",           # T5: ikkala tilda aralash matn yo'q, server xabarlari tarjimasi
]


def server_alive() -> bool:
    try:
        with urllib.request.urlopen(HOST + "/health", timeout=5) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False


def main() -> int:
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    here = pathlib.Path(__file__).parent

    if not server_alive():
        print(f"Server javob bermayapti: {HOST}")
        print("Avval serverni ishga tushiring:  cd api  →  .\\start.ps1")
        return 2

    files = [f for f in ORDER if (here / f).exists() and (not only or only in f)]
    extra = sorted(p.name for p in here.glob("test_*.py") if p.name not in ORDER)
    files += [f for f in extra if not only or only in f]
    if not files:
        print("Mos test topilmadi")
        return 2

    print(f"Server: {HOST}")
    print(f"Testlar: {len(files)} ta\n")

    passed, failed = [], []
    started = time.time()
    for name in files:
        print(f"{name:<30}", end="", flush=True)
        # UTF-8 majburiy: Windows'da chiqish quvuri (pipe) mahalliy kodirovkada
        # (cp1251) ochiladi va "→" kabi belgilar testni yiqitib yuboradi.
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        proc = subprocess.run([sys.executable, str(here / name)],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, timeout=600)
        tail = (proc.stdout or "").strip().split("\n")[-1] if proc.stdout else ""
        if "HAMMASI O'TDI" in tail:
            print("o'tdi")
            passed.append(name)
        else:
            print("XATO")
            failed.append((name, tail, proc.stdout, proc.stderr))

    print(f"\n{'-' * 52}")
    print(f"O'tdi: {len(passed)} ta, xato: {len(failed)} ta "
          f"({time.time() - started:.0f} soniya)")

    for name, tail, out, err in failed:
        print(f"\n=== {name} ===")
        print(tail or (err or "").strip().split("\n")[-1])
        # Xato satrlarini ko'rsatamiz
        for line in (out or "").split("\n"):
            if "FAIL" in line:
                print(" ", line.strip())
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
