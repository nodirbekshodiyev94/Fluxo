"""Avtorizatsiya: login (JWT berish), joriy foydalanuvchi va rol tekshiruvi."""
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from database import SessionLocal


async def auth_session():
    """Avtorizatsiya uchun alohida sessiya.

    Endpoint o'z sessiyasida `async with session.begin()` bilan tranzaksiya ochadi.
    Agar avtorizatsiya ham o'sha sessiyada o'qisa, sessiyada tranzaksiya allaqachon
    boshlangan bo'lib qoladi va endpoint 500 xatosi bilan tugaydi. Shuning uchun
    foydalanuvchini tekshirish alohida sessiyada bajariladi.
    """
    async with SessionLocal() as session:
        yield session

# Maxfiy kalit muhit o'zgaruvchisidan olinadi. Berilmasa, ilova ishga tushmaydi.
JWT_SECRET = os.environ.get("JWT_SECRET")
if not JWT_SECRET or len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET muhit o'zgaruvchisi (kamida 32 belgi) o'rnatilmagan")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))  # taxminan bitta smena

router = APIRouter(prefix="/auth", tags=["auth"])
bearer = HTTPBearer(auto_error=False)

# Foydalanuvchi topilmaganda ham parol tekshiruvi bajarilsin (vaqt bo'yicha farq sezilmasin)
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password", bcrypt.gensalt()).decode()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:  # masalan, 'vaqtincha-hash' kabi yaroqsiz hash
        return False


@dataclass
class CurrentUser:
    id: int
    login: str
    full_name: str
    role: str
    #: Asosiy neftbaza — yangi hujjat va smena shu bazada ochiladi
    depot_id: int | None
    #: Foydalanuvchi ishlay oladigan barcha neftbazalar
    depot_ids: tuple[int, ...] = ()


class LoginIn(BaseModel):
    login: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: dict


_USER_SQL = """
SELECT u.id, u.login, u.full_name, u.password_hash, u.is_active, u.depot_id,
       r.code AS role,
       COALESCE(
         (SELECT array_agg(ud.depot_id ORDER BY ud.depot_id)
            FROM neftbaza.user_depots ud WHERE ud.user_id = u.id),
         ARRAY[]::int[]
       ) AS depot_ids
FROM neftbaza.users u JOIN neftbaza.roles r ON r.id = u.role_id
"""


def _depot_ids(row) -> tuple[int, ...]:
    """Foydalanuvchining bazalari; ro'yxat bo'sh bo'lsa asosiy bazadan olinadi."""
    ids = tuple(row.depot_ids or ())
    if ids:
        return ids
    return (row.depot_id,) if row.depot_id is not None else ()


@router.post("/login", response_model=TokenOut)
async def login(data: LoginIn, session: AsyncSession = Depends(auth_session)):
    row = (await session.execute(
        text(_USER_SQL + " WHERE lower(u.login) = lower(:login)"),
        {"login": data.login.strip()},
    )).first()

    password_ok = verify_password(data.password, row.password_hash if row else _DUMMY_HASH)
    if row is None or not password_ok or not row.is_active:
        # Sababini oshkor qilmaymiz: login yoki parol noto'g'ri, yoki foydalanuvchi o'chirilgan
        raise HTTPException(401, "Login yoki parol noto'g'ri")

    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": str(row.id), "role": row.role, "iat": now,
         "exp": now + timedelta(minutes=JWT_EXPIRE_MINUTES)},
        JWT_SECRET, algorithm=JWT_ALGORITHM,
    )
    return TokenOut(
        access_token=token,
        expires_in=JWT_EXPIRE_MINUTES * 60,
        user={"id": row.id, "login": row.login, "full_name": row.full_name,
              "role": row.role, "depot_id": row.depot_id,
              "depot_ids": list(_depot_ids(row))},
    )


#: Mehmon ham bajara oladigan yozuv amallari (o'z parolini o'zgartirish)
GUEST_ALLOWED_WRITES = frozenset({"/users/change-password",
                                  "/users/me/change-password"})


async def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(auth_session),
) -> CurrentUser:
    unauthorized = HTTPException(401, "Avtorizatsiya talab qilinadi", headers={"WWW-Authenticate": "Bearer"})
    if creds is None:
        raise unauthorized
    try:
        payload = jwt.decode(creds.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized

    # Rol va faollik har safar bazadan olinadi: o'chirilgan foydalanuvchi tokeni darhol kuchini yo'qotadi
    row = (await session.execute(
        text(_USER_SQL + " WHERE u.id = :id"), {"id": user_id}
    )).first()
    if row is None or not row.is_active:
        raise unauthorized

    user = CurrentUser(row.id, row.login, row.full_name, row.role,
                       row.depot_id, _depot_ids(row))

    # Mehmon faqat ko'radi: o'zgartiruvchi so'rovlar rad etiladi.
    # Tekshiruv shu yerda, chunki bu nuqtadan deyarli barcha endpointlar o'tadi —
    # yangi endpoint qo'shilganda uni alohida himoyalash esdan chiqmaydi.
    if (user.role == "guest"
            and request.method not in ("GET", "HEAD", "OPTIONS")
            and request.url.path not in GUEST_ALLOWED_WRITES):
        raise HTTPException(403, "Mehmon rolida ma'lumot o'zgartirib bo'lmaydi")
    return user


async def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if user.role != "admin":
        raise HTTPException(403, "Bu amal faqat administrator uchun")
    return user


@router.get("/me")
async def me(user: CurrentUser = Depends(get_current_user)):
    return {"id": user.id, "login": user.login, "full_name": user.full_name,
            "role": user.role, "depot_id": user.depot_id,
            "depot_ids": list(user.depot_ids)}
