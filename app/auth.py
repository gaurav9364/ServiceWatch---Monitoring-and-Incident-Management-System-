"""Local-development authentication: scrypt passwords and expiring opaque bearer tokens."""
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AuthSession, User

Role = Literal["ADMIN", "OPERATOR", "VIEWER"]
bearer = HTTPBearer(auto_error=False)
router = APIRouter(prefix="/api/v1", tags=["Authentication"])
SESSION_HOURS = 8


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, salt, stored = encoded.split("$")
        if algorithm != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(digest, bytes.fromhex(stored))
    except (ValueError, TypeError):
        return False


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# Do password work even for an unknown account to limit timing-based enumeration.
DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    name: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=12, max_length=128)
    role: Role = "VIEWER"


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    name: str
    role: Role
    active: bool
    created_at: datetime


class LoginRead(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserRead


def get_auth_db():
    # Separate session: business handlers use their own explicit transaction scopes.
    yield from get_db()


AuthDB = Annotated[Session, Depends(get_auth_db)]
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def unauthorized():
    return HTTPException(401, "Please sign in with a valid account", headers={"WWW-Authenticate": "Bearer"})


def current_user(credentials: Credentials, db: AuthDB) -> User:
    if not credentials or len(credentials.credentials) > 128:
        raise unauthorized()
    user = db.scalar(
        select(User).join(AuthSession, AuthSession.user_id == User.id)
        .where(AuthSession.token_hash == token_digest(credentials.credentials),
               AuthSession.expires_at > datetime.now(timezone.utc), User.active.is_(True))
    )
    if user is None:
        raise unauthorized()
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_roles(*roles):
    def check(user: CurrentUser):
        if user.role not in roles:
            raise HTTPException(403, "Your role does not permit this action")
        return user
    return check


admin_only = require_roles("ADMIN")
write_access = require_roles("ADMIN", "OPERATOR")


def create_user(db: Session, payload: UserCreate) -> User:
    user = User(email=payload.email.lower(), name=payload.name.strip(),
                password_hash=hash_password(payload.password.get_secret_value()), role=payload.role, active=True)
    if not user.name:
        raise HTTPException(422, "Name cannot be blank")
    try:
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Account already exists")


@router.post("/auth/login", response_model=LoginRead)
def login(payload: LoginInput, db: AuthDB, response: Response):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    valid = verify_password(payload.password.get_secret_value(), user.password_hash if user else DUMMY_PASSWORD_HASH)
    if not user or not valid or not user.active:
        raise unauthorized()
    now = datetime.now(timezone.utc)
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(user_id=user.id, token_hash=token_digest(token),
                       expires_at=now + timedelta(hours=SESSION_HOURS)))
    result = UserRead.model_validate(user)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return LoginRead(access_token=token, expires_in=SESSION_HOURS*3600, user=result)


@router.get("/auth/me", response_model=UserRead)
def me(user: CurrentUser):
    return user


@router.post("/auth/logout", status_code=204)
def logout(user: CurrentUser, credentials: Credentials, db: AuthDB):
    db.execute(delete(AuthSession).where(AuthSession.token_hash == token_digest(credentials.credentials)))
    db.commit()
    return Response(status_code=204)


@router.get("/users", response_model=list[UserRead], dependencies=[Depends(admin_only)], tags=["Team"])
def list_users(db: AuthDB):
    return db.scalars(select(User).order_by(User.id)).all()


@router.post("/users", response_model=UserRead, status_code=201, dependencies=[Depends(admin_only)], tags=["Team"])
def add_user(payload: UserCreate, db: Annotated[Session, Depends(get_db)]):
    return create_user(db, payload)
