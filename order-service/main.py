import os
from decimal import Decimal

from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, Float, String, select, update
from sqlalchemy.orm import Session

from database import Base, engine, SessionLocal, check_database_connection, database_info
from auth import get_current_user


class ProductDB(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    price = Column(Float, nullable=False)
    description = Column(String, nullable=True)
    stock = Column(Integer, nullable=False, default=10)


class OrderDB(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    product_id = Column(Integer, nullable=False, index=True)
    quantity = Column(Integer, nullable=False)
    total_amount = Column(Float, nullable=False)
    status = Column(String(50), nullable=False, default="CREATED", index=True)




class OrderCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=1000)


class OrderUpdate(BaseModel):
    quantity: int = Field(gt=0, le=1000)
    status: str | None = None


app = FastAPI(title="Order Service")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
        if origin.strip()
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@app.on_event("startup")
def startup():
    # Order service owns only the orders table.
    OrderDB.__table__.create(bind=engine, checkfirst=True)

@app.get("/")
def root():
    return {"service": "order-service", "status": "running"}


@app.get("/health")
def health():
    try:
        check_database_connection()
        return {"status": "healthy", "database": "connected", "connection": database_info()}
    except Exception as exc:
        return {"status": "unhealthy", "database": "disconnected", "error_type": type(exc).__name__, "error": str(exc)}


@app.get("/orders")
def get_my_orders(user=Depends(get_current_user), session: Session = Depends(db)):
    return (
        session.query(OrderDB)
        .filter(OrderDB.user_id == user["id"])
        .order_by(OrderDB.id.desc())
        .all()
    )


@app.get("/orders/{order_id}")
def get_my_order(
    order_id: int,
    user=Depends(get_current_user),
    session: Session = Depends(db),
):
    order = (
        session.query(OrderDB)
        .filter(OrderDB.id == order_id, OrderDB.user_id == user["id"])
        .first()
    )
    if not order:
        raise HTTPException(404, "Order not found")
    return order


@app.post("/orders", status_code=201)
def create_order(
    payload: OrderCreate,
    user=Depends(get_current_user),
    session: Session = Depends(db),
):
    # Never trust price/total values supplied by the browser. The product table
    # in RDS is the source of truth.
    product = (
        session.query(ProductDB)
        .filter(ProductDB.id == payload.product_id)
        .with_for_update()
        .first()
    )
    if not product:
        raise HTTPException(404, "Product not found")

    if product.stock < payload.quantity:
        raise HTTPException(
            409,
            f"Insufficient stock. Available stock: {product.stock}",
        )

    total_amount = float(Decimal(str(product.price)) * payload.quantity)

    product.stock -= payload.quantity

    order = OrderDB(
        user_id=user["id"],
        product_id=product.id,
        quantity=payload.quantity,
        total_amount=total_amount,
        status="CREATED",
    )

    session.add(order)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(500, "Could not create order")

    session.refresh(order)
    return order


@app.put("/orders/{order_id}")
def update_order(
    order_id: int,
    payload: OrderUpdate,
    user=Depends(get_current_user),
    session: Session = Depends(db),
):
    order = (
        session.query(OrderDB)
        .filter(OrderDB.id == order_id, OrderDB.user_id == user["id"])
        .with_for_update()
        .first()
    )

    if not order:
        raise HTTPException(404, "Order not found")

    # Paid orders should not be modified through this demo endpoint.
    if order.status == "PAID":
        raise HTTPException(409, "Paid orders cannot be modified")

    product = (
        session.query(ProductDB)
        .filter(ProductDB.id == order.product_id)
        .with_for_update()
        .first()
    )
    if not product:
        raise HTTPException(409, "The product for this order no longer exists")

    difference = payload.quantity - order.quantity
    if difference > 0:
        if product.stock < difference:
            raise HTTPException(
                409,
                f"Insufficient stock. Available stock: {product.stock}",
            )
        product.stock -= difference
    elif difference < 0:
        product.stock += abs(difference)

    order.quantity = payload.quantity
    order.total_amount = float(Decimal(str(product.price)) * payload.quantity)
    if payload.status:
        order.status = payload.status.upper()

    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(500, "Could not update order")

    session.refresh(order)
    return order


@app.delete("/orders/{order_id}")
def delete_order(
    order_id: int,
    user=Depends(get_current_user),
    session: Session = Depends(db),
):
    order = (
        session.query(OrderDB)
        .filter(OrderDB.id == order_id, OrderDB.user_id == user["id"])
        .with_for_update()
        .first()
    )

    if not order:
        raise HTTPException(404, "Order not found")

    if order.status == "PAID":
        raise HTTPException(409, "Paid orders cannot be deleted")

    product = (
        session.query(ProductDB)
        .filter(ProductDB.id == order.product_id)
        .with_for_update()
        .first()
    )
    if product:
        product.stock += order.quantity

    session.delete(order)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(500, "Could not delete order")

    return {"message": "Order deleted"}
