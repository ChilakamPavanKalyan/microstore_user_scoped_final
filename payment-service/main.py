import os
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, Float, String, select
from sqlalchemy.orm import Session

from database import Base, engine, SessionLocal, check_database_connection, database_info
from auth import get_current_user


class OrderDB(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    product_id = Column(Integer, nullable=False)
    quantity = Column(Integer, nullable=False)
    total_amount = Column(Float, nullable=False)
    status = Column(String(50), nullable=False, default="CREATED")


class PaymentDB(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    order_id = Column(Integer, nullable=False, index=True)
    amount = Column(Float, nullable=False)
    method = Column(String(50), nullable=False, default="CARD")
    status = Column(String(50), nullable=False, default="SUCCESS", index=True)
    transaction_reference = Column(String(100), nullable=False, unique=True)




class PaymentCreate(BaseModel):
    # Amount is deliberately NOT accepted from the browser.
    order_id: int = Field(gt=0)
    method: str = Field(default="CARD", min_length=2, max_length=50)


class PaymentUpdate(BaseModel):
    status: str = Field(min_length=2, max_length=50)


app = FastAPI(title="Payment Service")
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
    # Payment service owns only the payments table.
    PaymentDB.__table__.create(bind=engine, checkfirst=True)

@app.get("/")
def root():
    return {"service": "payment-service", "status": "running"}


@app.get("/health")
def health():
    try:
        check_database_connection()
        return {"status": "healthy", "database": "connected", "connection": database_info()}
    except Exception as exc:
        return {"status": "unhealthy", "database": "disconnected", "error_type": type(exc).__name__, "error": str(exc)}


@app.get("/payments")
def get_my_payments(user=Depends(get_current_user), session: Session = Depends(db)):
    return (
        session.query(PaymentDB)
        .filter(PaymentDB.user_id == user["id"])
        .order_by(PaymentDB.id.desc())
        .all()
    )


@app.post("/payments", status_code=201)
def create_payment(
    payload: PaymentCreate,
    user=Depends(get_current_user),
    session: Session = Depends(db),
):
    # Critical security check: only the owner can pay the order.
    order = (
        session.query(OrderDB)
        .filter(OrderDB.id == payload.order_id, OrderDB.user_id == user["id"])
        .with_for_update()
        .first()
    )

    if not order:
        raise HTTPException(404, "Order not found")

    if order.status == "PAID":
        raise HTTPException(409, "This order has already been paid")

    if order.status == "CANCELLED":
        raise HTTPException(409, "Cancelled orders cannot be paid")

    # Amount is always read from RDS orders.total_amount.
    amount = float(order.total_amount)

    existing = (
        session.query(PaymentDB)
        .filter(
            PaymentDB.order_id == order.id,
            PaymentDB.user_id == user["id"],
            PaymentDB.status.in_(["SUCCESS", "PAID"]),
        )
        .first()
    )
    if existing:
        raise HTTPException(409, "A successful payment already exists for this order")

    payment = PaymentDB(
        user_id=user["id"],
        order_id=order.id,
        amount=amount,
        method=payload.method.strip().upper(),
        status="SUCCESS",
        transaction_reference="TXN-" + uuid4().hex[:12].upper(),
    )

    order.status = "PAID"
    session.add(payment)

    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(500, "Could not create payment")

    session.refresh(payment)
    return payment


@app.put("/payments/{payment_id}")
def update_payment(
    payment_id: int,
    payload: PaymentUpdate,
    user=Depends(get_current_user),
    session: Session = Depends(db),
):
    payment = (
        session.query(PaymentDB)
        .filter(PaymentDB.id == payment_id, PaymentDB.user_id == user["id"])
        .first()
    )

    if not payment:
        raise HTTPException(404, "Payment not found")

    payment.status = payload.status.strip().upper()
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(500, "Could not update payment")
    session.refresh(payment)
    return payment


@app.delete("/payments/{payment_id}")
def delete_payment(
    payment_id: int,
    user=Depends(get_current_user),
    session: Session = Depends(db),
):
    payment = (
        session.query(PaymentDB)
        .filter(PaymentDB.id == payment_id, PaymentDB.user_id == user["id"])
        .first()
    )

    if not payment:
        raise HTTPException(404, "Payment not found")

    raise HTTPException(409, "Payments cannot be deleted from this application")
