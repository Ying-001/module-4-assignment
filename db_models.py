"""SQLAlchemy ORM models for Orders and OrderLogs."""

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import relationship

from database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Order(Base):
    __tablename__ = "orders"

    order_id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    customer_name = Column(String(150), nullable=False, index=True)
    customer_email = Column(String(255), nullable=True)
    customer_phone = Column(String(30), nullable=True)
    product_description = Column(Text, nullable=False)
    quantity = Column(Integer, nullable=False, default=1)
    total_amount = Column(Numeric(12, 2), nullable=False, default=0)
    payment_status = Column(String(30), nullable=False, default="Pending", index=True)
    priority = Column(String(20), nullable=False, index=True)  # High, Medium, Low
    status = Column(String(30), nullable=False, default="Pending", index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    logs = relationship(
        "OrderLog",
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="desc(OrderLog.created_at)",
    )


class OrderLog(Base):
    __tablename__ = "order_logs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    order_id = Column(
        Integer,
        ForeignKey("orders.order_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action = Column(String(50), nullable=False, default="AUTO_EMAIL_DRAFT")
    priority_at_event = Column(String(20), nullable=False, default="High")
    email_subject = Column(String(255), nullable=True)
    email_content = Column(Text, nullable=True)
    model_used = Column(String(80), nullable=True)
    status = Column(String(30), nullable=False, default="pending")  # pending, completed, fallback, failed
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    order = relationship("Order", back_populates="logs")
