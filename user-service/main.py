import logging
import os
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr
from sqlalchemy import Column, Integer, String, DateTime, text, inspect
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from passlib.context import CryptContext
from jose import jwt, JWTError
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from database import Base, engine, SessionLocal, check_database_connection, database_info

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("user-service")

JWT_SECRET = os.getenv("JWT_SECRET", "")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "60"))
JWT_ALGORITHM = "HS256"

if not JWT_SECRET or JWT_SECRET == "YOUR_LONG_RANDOM_SECRET":
    logger.warning("JWT_SECRET is not set to a production secret")

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class UserDB(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    email = Column(String(255), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=True)


app = FastAPI(title="User Service")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
        if origin.strip()
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class RegisterRequest(BaseModel):
    name: str
    email: EmailStr
    password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserUpdateRequest(BaseModel):
    name: str
    email: EmailStr


_schema_ready = False


def ensure_user_schema():
    """Make the users table compatible with both the old and new schema."""
    global _schema_ready
    if _schema_ready:
        return

    # Create a fresh users table if it does not exist.
    UserDB.__table__.create(bind=engine, checkfirst=True)

    inspector = inspect(engine)
    columns = {c["name"] for c in inspector.get_columns("users")}

    with engine.begin() as conn:
        if "password_hash" not in columns:
            conn.execute(text("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)"))

        if "created_at" not in columns:
            conn.execute(
                text(
                    "ALTER TABLE users ADD COLUMN created_at TIMESTAMPTZ "
                    "DEFAULT CURRENT_TIMESTAMP"
                )
            )

        # Old project versions used a `password` column. Make it nullable so
        # new rows can use password_hash only.
        if "password" in columns:
            conn.execute(text("ALTER TABLE users ALTER COLUMN password DROP NOT NULL"))

    _schema_ready = True
    logger.info("users schema is ready; columns=%s", sorted(columns | {"password_hash", "created_at"}))


def db():
    try:
        ensure_user_schema()
        session = SessionLocal()
    except Exception as exc:
        logger.exception("Could not prepare database schema")
        raise HTTPException(status_code=503, detail=f"Database initialization failed: {exc}")

    try:
        yield session
    finally:
        session.close()


def normalize_email(value: str) -> str:
    return value.strip().lower()


def create_token(user: UserDB) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=JWT_EXPIRE_MINUTES)
    payload = {"sub": str(user.id), "email": user.email, "exp": exp}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


security = HTTPBearer()


def current_user_from_token(
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> int:
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired token")


@app.get("/")
def root():
    return {"service": "user-service", "status": "running"}


@app.get("/health")
def health():
    try:
        check_database_connection()
        return {"status": "healthy", "database": "connected", "connection": database_info()}
    except Exception as exc:
        logger.exception("Database health check failed")
        return {
            "status": "unhealthy",
            "database": "disconnected",
            "error_type": type(exc).__name__,
            "error": str(exc),
        }


@app.post("/auth/register", status_code=201)
def register(payload: RegisterRequest, session: Session = Depends(db)):
    name = payload.name.strip()
    email = normalize_email(payload.email)

    if not name:
        raise HTTPException(400, "Name is required")
    if len(payload.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")

    try:
        existing = session.query(UserDB).filter(UserDB.email == email).first()
        if existing:
            raise HTTPException(409, "Email already exists")

        # Hash before opening the transaction's INSERT path.
        password_hash = pwd_context.hash(payload.password)
        user = UserDB(name=name, email=email, password_hash=password_hash)
        session.add(user)
        session.commit()
        session.refresh(user)

        return {
            "message": "Registration successful",
            "user": {"id": user.id, "name": user.name, "email": user.email},
        }
    except HTTPException:
        session.rollback()
        raise
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Email already exists")
    except Exception as exc:
        session.rollback()
        logger.exception("Registration failed for email=%s", email)
        raise HTTPException(500, f"Registration failed: {type(exc).__name__}")


@app.post("/auth/login")
def login(payload: LoginRequest, session: Session = Depends(db)):
    email = normalize_email(payload.email)

    try:
        user = session.query(UserDB).filter(UserDB.email == email).first()
        if not user:
            raise HTTPException(401, "Invalid email or password")

        valid = False
        if user.password_hash:
            try:
                valid = pwd_context.verify(payload.password, user.password_hash)
            except Exception:
                logger.exception("password_hash verification failed for user_id=%s", user.id)

        # Backward compatibility with the original database schema.
        if not valid:
            try:
                legacy = session.execute(
                    text("SELECT password FROM users WHERE id = :id"),
                    {"id": user.id},
                ).scalar_one_or_none()
            except SQLAlchemyError:
                legacy = None

            if legacy is not None and payload.password == str(legacy):
                user.password_hash = pwd_context.hash(payload.password)
                # If the old password column exists, clear only this user's value.
                try:
                    session.execute(
                        text("UPDATE users SET password = NULL WHERE id = :id"),
                        {"id": user.id},
                    )
                except SQLAlchemyError:
                    session.rollback()
                    user.password_hash = pwd_context.hash(payload.password)
                session.commit()
                valid = True

        if not valid:
            raise HTTPException(401, "Invalid email or password")

        return {
            "message": "Login successful",
            "access_token": create_token(user),
            "token_type": "bearer",
            "user": {"id": user.id, "name": user.name, "email": user.email},
        }
    except HTTPException:
        session.rollback()
        raise
    except Exception as exc:
        session.rollback()
        logger.exception("Login failed for email=%s", email)
        raise HTTPException(500, f"Login failed: {type(exc).__name__}")


@app.get("/me")
def me(user_id: int = Depends(current_user_from_token), session: Session = Depends(db)):
    user = session.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(404, "User not found")
    return {"id": user.id, "name": user.name, "email": user.email, "created_at": user.created_at}


@app.put("/me")
def update_me(payload: UserUpdateRequest, user_id: int = Depends(current_user_from_token), session: Session = Depends(db)):
    user = session.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(404, "User not found")

    email = normalize_email(payload.email)
    duplicate = session.query(UserDB).filter(UserDB.email == email, UserDB.id != user_id).first()
    if duplicate:
        raise HTTPException(409, "Email already exists")

    user.name = payload.name.strip()
    user.email = email
    try:
        session.commit()
        session.refresh(user)
    except Exception:
        session.rollback()
        raise HTTPException(500, "Could not update profile")

    return {"message": "Profile updated", "user": {"id": user.id, "name": user.name, "email": user.email}}


@app.get("/users")
def users(session: Session = Depends(db)):
    return [
        {"id": u.id, "name": u.name, "email": u.email}
        for u in session.query(UserDB).order_by(UserDB.id).all()
    ]
