"""Pydantic schemas for request validation and API responses."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PriorityLevel = Literal["High", "Medium", "Low"]
OrderStatus = Literal["Pending", "Processing", "Completed", "Cancelled"]


class OrderCreate(BaseModel):
    customer_name: str = Field(..., min_length=1, max_length=150, examples=["Nguyen Van A"])
    customer_email: str | None = Field(default=None, max_length=255)
    customer_phone: str | None = Field(default=None, max_length=30)
    product_description: str = Field(
        ...,
        min_length=3,
        max_length=2000,
        examples=["Khẩn cấp: Giao gấp thiết bị server bị hỏng trong 2 giờ cho khách VIP"],
    )
    quantity: int = Field(default=1, ge=1, le=100000)
    total_amount: float = Field(default=0, ge=0)
    payment_status: Literal["Pending", "Paid", "Refunded", "Failed"] = "Pending"
    priority: PriorityLevel | None = Field(
        default=None,
        description="Nếu bỏ trống, hệ thống AI ML sẽ tự động phân loại High / Medium / Low.",
    )
    status: OrderStatus = Field(default="Pending")


class OrderUpdate(BaseModel):
    customer_name: str | None = Field(default=None, min_length=1, max_length=150)
    customer_email: str | None = Field(default=None, max_length=255)
    customer_phone: str | None = Field(default=None, max_length=30)
    product_description: str | None = Field(default=None, min_length=3, max_length=2000)
    quantity: int | None = Field(default=None, ge=1, le=100000)
    total_amount: float | None = Field(default=None, ge=0)
    payment_status: Literal["Pending", "Paid", "Refunded", "Failed"] | None = None
    priority: PriorityLevel | None = None
    status: OrderStatus | None = None


class PredictRequest(BaseModel):
    product_description: str = Field(
        ...,
        min_length=3,
        max_length=2000,
        examples=["Urgent medical supplies express delivery today"],
    )


class PredictResponse(BaseModel):
    product_description: str
    predicted_priority: PriorityLevel
    probabilities: dict[str, float]
    model_name: str


class OrderLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    action: str
    priority_at_event: str
    email_subject: str | None = None
    email_content: str | None = None
    model_used: str | None = None
    status: str
    error_message: str | None = None
    created_at: datetime


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: int
    customer_name: str
    customer_email: str | None = None
    customer_phone: str | None = None
    product_description: str
    quantity: int
    total_amount: float
    payment_status: str
    priority: str
    status: str
    created_at: datetime
    updated_at: datetime


class OrderDetailResponse(OrderResponse):
    logs: list[OrderLogResponse] = []
