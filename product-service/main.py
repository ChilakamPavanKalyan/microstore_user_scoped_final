import os

from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, Float, Text, select
from sqlalchemy.orm import Session

from database import Base, engine, SessionLocal, check_database_connection, database_info


class ProductDB(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    price = Column(Float, nullable=False)
    description = Column(Text, nullable=True)
    stock = Column(Integer, nullable=False, default=10)




class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    price: float = Field(gt=0)
    description: str = ""
    stock: int = Field(default=10, ge=0)


app = FastAPI(title="Product Service")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
        if origin.strip()
    ],
    allow_methods=["*"],
    allow_headers=["*"]
)


def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def seed_products(session: Session):
    if session.query(ProductDB).count() > 0:
        return

    defaults = [
        ProductDB(name="Laptop", price=75000, description="Business laptop", stock=20),
        ProductDB(name="Mobile", price=30000, description="Android smartphone", stock=50),
        ProductDB(name="Headphones", price=5000, description="Wireless headphones", stock=100),
    ]
    session.add_all(defaults)
    session.commit()


@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        seed_products(session)
    finally:
        session.close()


@app.get("/")
def root():
    return {"service": "product-service", "status": "running"}


@app.get("/health")
def health():
    try:
        check_database_connection()
        return {"status": "healthy", "database": "connected", "connection": database_info()}
    except Exception as exc:
        return {"status": "unhealthy", "database": "disconnected", "error_type": type(exc).__name__, "error": str(exc)}


@app.get("/products")
def get_products(session: Session = Depends(db)):
    seed_products(session)
    return session.query(ProductDB).order_by(ProductDB.id).limit(3).all()


@app.get("/products/{product_id}")
def get_product(product_id: int, session: Session = Depends(db)):
    product = session.query(ProductDB).filter(ProductDB.id == product_id).first()
    if not product:
        raise HTTPException(404, "Product not found")
    return product


@app.post("/products", status_code=201)
def create_product(payload: ProductIn, session: Session = Depends(db)):
    product = ProductDB(**payload.model_dump())
    session.add(product)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(500, "Could not create product")
    session.refresh(product)
    return product


@app.put("/products/{product_id}")
def update_product(product_id: int, payload: ProductIn, session: Session = Depends(db)):
    product = session.query(ProductDB).filter(ProductDB.id == product_id).first()
    if not product:
        raise HTTPException(404, "Product not found")

    for key, value in payload.model_dump().items():
        setattr(product, key, value)

    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(500, "Could not update product")
    session.refresh(product)
    return product


@app.delete("/products/{product_id}")
def delete_product(product_id: int, session: Session = Depends(db)):
    product = session.query(ProductDB).filter(ProductDB.id == product_id).first()
    if not product:
        raise HTTPException(404, "Product not found")

    session.delete(product)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(409, "Product cannot be deleted while it is referenced by orders")
    return {"message": "Product deleted"}
