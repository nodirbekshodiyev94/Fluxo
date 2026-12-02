"""Bir nechta modulda ishlatiladigan yordamchi funksiyalar."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from auth import CurrentUser
from models import Depot


def db_error_text(error: DBAPIError) -> str:
    """Baza qaytargan xatoning asl matnini olish (masalan, trigger xabari)."""
    original = error.orig.__cause__ if error.orig is not None else None
    if getattr(original, "sqlstate", None) == "23505":          # UNIQUE buzildi
        return "Bunday raqamli hujjat shu neftbazada allaqachon mavjud"
    return getattr(original, "message", None) or str(error.orig)


async def resolve_depot(session: AsyncSession, user: CurrentUser,
                        depot_id: int | None) -> int:
    """Amal qaysi neftbazada bajarilishini aniqlaydi.

    Foydalanuvchiga neftbaza biriktirilgan bo'lsa — faqat o'sha neftbaza.
    Biriktirilmagan bo'lsa (masalan, administrator) — so'rovdagi depot_id,
    yoki bazada bitta faol neftbaza bo'lsa, o'sha.
    """
    if user.depot_id is not None:
        if depot_id is not None and depot_id != user.depot_id:
            raise HTTPException(403, "Siz boshqa neftbaza bilan ishlay olmaysiz")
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
