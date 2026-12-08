"""Rezervuar va mahsulot bog'lanishini tekshirish (T9B). FAQAT O'QIYDI.

Yangi qoida: har bir rezervuarda bitta mahsulot va hujjat mahsuloti
rezervuarnikiga teng bo'lishi shart. Qoidani yoqishdan oldin mavjud
ma'lumotda unga zid holatlar bormi — shuni ko'rsatadi. Hech narsani
o'zgartirmaydi va o'chirmaydi: qaror sizda.

Ishga tushirish (api papkasida, server ishlashi shart emas):
    python check_tank_products.py
"""
import asyncio
import os
import pathlib
import sys

import asyncpg


def database_url() -> str:
    """Ulanish satri: muhit o'zgaruvchisi yoki api/.env fayli."""
    url = os.getenv("DATABASE_URL")
    env_file = pathlib.Path(__file__).with_name(".env")
    if not url and env_file.exists():
        # PowerShell 5 UTF-8 faylga BOM qo'yadi — utf-8-sig uni olib tashlaydi
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("DATABASE_URL="):
                url = line.split("=", 1)[1].strip()
    if not url:
        sys.exit("DATABASE_URL topilmadi: api/.env faylini tekshiring")
    return url.replace("postgresql+asyncpg://", "postgresql://")


QUERIES = [
    ("1. Mahsulot biriktirilmagan faol rezervuarlar",
     "Yangi qoidada bunday rezervuarga kirim va chiqim rad etiladi (S7). "
     "Ma'lumotnomalar - Rezervuarlar bo'limida mahsulot biriktiring.",
     """SELECT d.name AS baza, t.code AS rezervuar
          FROM neftbaza.tanks t JOIN neftbaza.depots d ON d.id = t.depot_id
         WHERE t.product_id IS NULL AND t.status = 'active'
         ORDER BY d.name, t.code"""),
    ("2. Harakatlar jurnalida bir nechta mahsulot uchragan rezervuarlar",
     "Tarixiy ma'lumot, o'zgartirilmaydi. Hozir rezervuarga biriktirilgan mahsulot to'g'riligini tekshiring.",
     """SELECT d.name AS baza, t.code AS rezervuar,
               coalesce(cur.name, '— biriktirilmagan —') AS hozirgi_mahsulot,
               string_agg(DISTINCT p.name, ', ') AS jurnaldagi_mahsulotlar
          FROM neftbaza.movement_ledger l
          JOIN neftbaza.tanks t ON t.id = l.tank_id
          JOIN neftbaza.depots d ON d.id = t.depot_id
          JOIN neftbaza.products p ON p.id = l.product_id
          LEFT JOIN neftbaza.products cur ON cur.id = t.product_id
         GROUP BY d.name, t.code, cur.name
        HAVING count(DISTINCT l.product_id) > 1
         ORDER BY d.name, t.code"""),
    ("3. Tugallanmagan hujjatlar: mahsuloti rezervuarnikiga zid",
     "Bunday qoralamani tahrirlab saqlasangiz, mahsulot avtomatik rezervuarnikiga almashadi. "
     "Yoki hujjatni bekor qiling.",
     """SELECT doc.number AS hujjat, doc.status AS holat, t.code AS rezervuar,
               p.name AS hujjatdagi_mahsulot, cur.name AS rezervuar_mahsuloti
          FROM neftbaza.document_lines l
          JOIN neftbaza.documents doc ON doc.id = l.document_id
          JOIN neftbaza.tanks t ON t.id = l.tank_id
          JOIN neftbaza.products p ON p.id = l.product_id
          JOIN neftbaza.products cur ON cur.id = t.product_id
         WHERE doc.status IN ('draft', 'pending_approval') AND l.product_id <> t.product_id
         ORDER BY doc.number"""),
]


async def main() -> None:
    # Windows konsoli yoki quvuri har qanday kodirovkada bo'lsa ham, sig'magan
    # belgi skriptni to'xtatmasin
    sys.stdout.reconfigure(errors="replace")
    conn = await asyncpg.connect(database_url())
    try:
        problems = 0
        for title, hint, sql in QUERIES:
            rows = await conn.fetch(sql)
            print(f"\n{title}: {len(rows)} ta")
            if rows:
                problems += len(rows)
                print(f"   {hint}")
                for r in rows:
                    print("   - " + " | ".join(f"{k}: {v}" for k, v in r.items()))
        print("\n" + ("Ziddiyat topilmadi — yangi qoida xavfsiz yoqiladi."
                      if not problems else
                      f"Jami {problems} ta holat. Ro'yxatni menga yuboring — birga hal qilamiz."))
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
