"""Bir nechta modulda ishlatiladigan yordamchi funksiyalar."""
from fastapi import HTTPException
from sqlalchemy import false as sa_false, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser
from models import Depot


# UNIQUE buzilganda jadvalga mos tushunarli xabar (asl SQL xatosi o'rniga)
UNIQUE_MESSAGES = {
    "documents": "Bunday raqamli hujjat shu neftbazada allaqachon mavjud",
    "products": "Bunday 1C kodli mahsulot allaqachon mavjud",
    "counterparties": "Bunday 1C kodli kontragent allaqachon mavjud",
    "tanks": "Bunday raqamli rezervuar shu neftbazada allaqachon mavjud",
    "tank_calibration": "Bu sath jadvalning shu versiyasida allaqachon bor",
    "users": "Bunday login allaqachon mavjud",
    "depots": "Bunday kodli neftbaza allaqachon mavjud",
    "shifts": "Neftbazada ochiq smena allaqachon bor",
    "loss_norms": "Bu mahsulot uchun me'yor allaqachon belgilangan",
    "lookup_values": "Bunday qiymat ro'yxatda allaqachon bor",
}


def db_error_text(error: DBAPIError) -> str:
    """Baza qaytargan xatoning asl matnini olish (masalan, trigger xabari)."""
    original = error.orig.__cause__ if error.orig is not None else None
    if getattr(original, "sqlstate", None) == "23505":          # UNIQUE buzildi
        table = getattr(original, "table_name", None)
        return UNIQUE_MESSAGES.get(table, "Bunday yozuv allaqachon mavjud")
    text = getattr(original, "message", None) or str(error.orig)
    # Baza triggeri "provodka" deydi; interfeys atamasi — "o'tkazma" (T5).
    # Trigger matnini o'zgartirish migratsiya talab qilardi — shu yerda almashtiramiz.
    return text.replace("provodka", "o'tkazma")


def depot_scope(user) -> tuple[int, ...] | None:
    """Foydalanuvchi qaysi neftbazalarni ko'radi.

    Administrator barcha bazalar bilan ishlaydi — bu rolning vazifasi:
    u spravochniklarni yuritadi va bir nechta bazani nazorat qiladi.
    Operator va mehmon esa faqat o'ziga biriktirilgan bazalarda; bitta
    foydalanuvchi bir nechta bazaga biriktirilgan bo'lishi mumkin.

    None qaytsa — cheklov yo'q (barcha bazalar).
    """
    if getattr(user, "role", None) == "admin":
        return None
    ids = tuple(getattr(user, "depot_ids", ()) or ())
    if ids:
        return ids
    return (user.depot_id,) if user.depot_id is not None else ()


def apply_depot_filter(stmt, column, user, depot_id: int | None):
    """Ro'yxat so'roviga neftbaza cheklovini qo'yadi.

    Administrator uchun cheklov yo'q — u barcha bazalarni ko'radi.
    Operator uchun faqat o'z bazasi. depot_id berilsa — o'sha baza,
    lekin u foydalanuvchiga ruxsat etilgan doirada bo'lishi kerak.
    """
    scope = depot_scope(user)
    if depot_id is not None:
        if scope is not None and depot_id not in scope:
            raise HTTPException(403, "Siz boshqa neftbaza bilan ishlay olmaysiz")
        return stmt.where(column == depot_id)
    if scope is not None:
        return stmt.where(column.in_(scope)) if scope else stmt.where(sa_false())
    return stmt


async def resolve_depot(session: AsyncSession, user: CurrentUser,
                        depot_id: int | None) -> int:
    """Amal qaysi neftbazada bajarilishini aniqlaydi.

    Administrator har qanday neftbazada ishlay oladi. Operator esa faqat
    o'ziga biriktirilgan bazada; boshqasini so'rasa — rad etiladi.
    Neftbaza ko'rsatilmasa va bazada bittasi bo'lsa, o'sha olinadi.
    """
    scope = depot_scope(user)
    if scope is not None:
        if depot_id is not None:
            if depot_id not in scope:
                raise HTTPException(403, "Siz boshqa neftbaza bilan ishlay olmaysiz")
            return depot_id
        # Baza ko'rsatilmagan: asosiy bazani olamiz, bo'lmasa yagona bazasini
        if user.depot_id is not None and user.depot_id in scope:
            return user.depot_id
        if len(scope) == 1:
            return scope[0]
        raise HTTPException(
            422, "Siz bir nechta neftbazada ishlaysiz — qaysi biri ekanini ko'rsating")

    if depot_id is None and user.depot_id is not None:
        return user.depot_id

    if depot_id is not None:
        exists = await session.scalar(select(Depot.id).where(Depot.id == depot_id))
        if exists is None:
            raise HTTPException(404, f"{depot_id} raqamli neftbaza topilmadi")
        return depot_id

    ids = (await session.scalars(select(Depot.id).where(Depot.is_active))).all()
    if len(ids) == 1:
        return ids[0]
    raise HTTPException(422, "depot_id ko'rsating: bazada bir nechta neftbaza bor")


#: Holat va rezervuar holati nomlari foydalanuvchi xabarlari uchun (T5): xabarda
#: 'posted' kabi ichki kod emas, o'zbekcha nom chiqadi (rus tiliga lug'at o'giradi)
STATUS_TEXT = {"draft": "qoralama", "pending_approval": "tasdiq kutmoqda",
               "posted": "o'tkazma qilingan", "cancelled": "bekor qilingan",
               "active": "faol", "maintenance": "ta'mirda", "decommissioned": "hisobdan chiqarilgan"}


def status_text(code: str) -> str:
    return STATUS_TEXT.get(code, code)
