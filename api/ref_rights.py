"""Spravochnikka kim, qaysi bazada yoza oladi (T2).

Qoidalar bitta joyda — har bir endpoint shu funksiyalarni chaqiradi:

  * Administrator — barcha bazalarda, barcha amallar (tiklash ham).
  * Operator — faqat OCHIQ SMENASI turgan bazada (qaror S1, S11). Smena
    yopiq bo'lsa, spravochnikka umuman yoza olmaydi. Yuborgan depot_id
    hisobga olinmaydi: o'z bazasi qo'yiladi, boshqa baza yuborilsa — 403.
  * Bazasiz (umumiy) yozuvlar — kontragentlar, ro'yxat qiymatlari, bazaga
    biriktirilmagan nomenklatura: operator yaratadi, tahrirlaydi va
    arxivlaydi (qaror S2).
  * Arxivdan tiklash va neftbazalarning o'zi — faqat administrator (S2).
  * Mehmon hech narsa yoza olmaydi (auth.get_current_user ichida).
"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser
from common import resolve_depot
from models import Depot, Product, Shift


async def depot_name(session: AsyncSession, depot_id: int | None) -> str:
    if depot_id is None:
        return "umumiy"
    return await session.scalar(select(Depot.name).where(Depot.id == depot_id)) or str(depot_id)


async def writer_depot(session: AsyncSession, user: CurrentUser) -> int | None:
    """Foydalanuvchi qaysi bazaning spravochnigiga yozadi.

    None — administrator (cheklov yo'q). Operator uchun — ochiq smenasi bazasi.
    """
    if user.role == "admin":
        return None
    if user.role != "operator":
        raise HTTPException(403, "Spravochnikni o'zgartirish huquqingiz yo'q")
    shift = await session.scalar(
        select(Shift).where(Shift.opened_by == user.id, Shift.status == "open"))
    if shift is None:
        raise HTTPException(
            409, "Sizda ochiq smena yo'q. Spravochnikka yozish uchun avval smenani oching")
    return shift.depot_id


async def target_depot(session: AsyncSession, user: CurrentUser,
                       requested: int | None) -> int:
    """Bazaga bog'langan YANGI yozuv qaysi bazaga yoziladi."""
    own = await writer_depot(session, user)
    if own is None:
        return await resolve_depot(session, user, requested)
    if requested is not None and requested != own:
        raise HTTPException(
            403, f"Siz faqat \"{await depot_name(session, own)}\" bazasi "
                 f"spravochnigiga yoza olasiz (ochiq smenangiz shu bazada)")
    return own


async def check_record_depot(session: AsyncSession, user: CurrentUser,
                             record_depot_id: int | None, what: str) -> None:
    """MAVJUD yozuvni o'zgartirish huquqi: operator faqat o'z bazasi yoki umumiy yozuv."""
    own = await writer_depot(session, user)
    if own is None or record_depot_id is None or record_depot_id == own:
        return
    raise HTTPException(
        403, f"{what} \"{await depot_name(session, record_depot_id)}\" bazasiga tegishli. "
             f"Siz faqat \"{await depot_name(session, own)}\" bazasida ishlaysiz")


def check_restore(user: CurrentUser, was_active: bool, becomes_active: bool) -> None:
    """Arxivdan qaytarish — faqat administrator (qaror S2)."""
    if not was_active and becomes_active and user.role != "admin":
        raise HTTPException(403, "Arxivdagi yozuvni faqat administrator tiklaydi")


async def product_for_depot(session: AsyncSession, product_id: int,
                            depot_id: int) -> Product:
    """Mahsulot shu bazaniki yoki umumiy bo'lishi kerak (qaror S14).

    Rezervuarga yoki me'yorga boshqa bazaning nomenklaturasini biriktirib
    bo'lmaydi — aks holda bazalar ma'lumoti aralashib ketadi.
    """
    product = await session.scalar(select(Product).where(Product.id == product_id))
    if product is None:
        raise HTTPException(404, f"{product_id} raqamli mahsulot topilmadi")
    if product.depot_id is not None and product.depot_id != depot_id:
        raise HTTPException(
            422, f"\"{product.name}\" mahsuloti \"{await depot_name(session, product.depot_id)}\" "
                 f"bazasining nomenklaturasida. Bu bazaga faqat o'z yoki umumiy "
                 f"nomenklatura biriktiriladi")
    return product
