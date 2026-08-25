import os
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker


DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set")

SSL_MODE = os.getenv("DATABASE_SSLMODE", "verify-full").strip() or "verify-full"
CERT = os.getenv("DATABASE_SSLROOTCERT", "/app/certs/global-bundle.pem").strip()

if SSL_MODE == "verify-full":
    if not Path(CERT).is_file():
        raise RuntimeError(f"RDS CA certificate not found: {CERT}")

connect_args = {
    "sslmode": SSL_MODE,
    "connect_timeout": int(os.getenv("DB_CONNECT_TIMEOUT", "10")),
    "application_name": os.getenv("DB_APPLICATION_NAME", "microstore"),
}

if SSL_MODE != "disable":
    connect_args["sslrootcert"] = CERT

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
    pool_recycle=int(os.getenv("DB_POOL_RECYCLE", "1800")),
    pool_size=int(os.getenv("DB_POOL_SIZE", "2")),
    max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "0")),
    pool_timeout=int(os.getenv("DB_POOL_TIMEOUT", "30")),
    future=True,
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)

Base = declarative_base()


def check_database_connection():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def database_info():
    return {
        "host": engine.url.host,
        "port": engine.url.port or 5432,
        "database": engine.url.database,
        "user": engine.url.username,
        "sslmode": SSL_MODE,
        "sslrootcert": CERT if SSL_MODE != "disable" else None,
    }
