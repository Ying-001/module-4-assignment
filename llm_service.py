"""OpenAI LLM email drafting service executed via FastAPI BackgroundTasks."""

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import BackgroundTasks
from openai import OpenAI
from sqlalchemy.orm import Session

from database import SessionLocal
from db_models import Order, OrderLog
from logging_config import logger

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

PLACEHOLDER_KEYS = {"", "your_openai_api_key", "sk-your-key-here"}


def _get_openai_client() -> OpenAI | None:
    api_key = (os.getenv("OPENAI_API_KEY") or "").strip()
    if api_key in PLACEHOLDER_KEYS:
        return None
    return OpenAI(api_key=api_key, timeout=15.0)


def _build_fallback_email(order: Order) -> tuple[str, str]:
    subject = f"[Ưu tiên cao #{order.order_id}] Xác nhận tiếp nhận & xử lý hỏa tốc đơn hàng"
    body = (
        f"Kính gửi Quý khách {order.customer_name},\n\n"
        f"Chúng tôi đã tiếp nhận đơn hàng #{order.order_id} với mức độ ưu tiên CAO.\n"
        f"Nội dung đơn hàng: {order.product_description}\n\n"
        "Đội ngũ vận hành đang ưu tiên kiểm tra kho, đóng gói và điều phối giao hàng nhanh nhất đến Quý khách.\n"
        "Trân trọng,\nBộ phận Chăm sóc Khách hàng"
    )
    return subject, body


def generate_high_priority_email(order: Order) -> tuple[str, str, str, str, str | None]:
    """Return (subject, body, model_used, status, error_message)."""
    model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    client = _get_openai_client()

    if client is None:
        logger.warning(
            "OPENAI_API_KEY chưa được cấu hình; dùng mẫu email fallback cho đơn #%s",
            order.order_id,
        )
        subject, body = _build_fallback_email(order)
        return subject, body, "fallback-template", "fallback", "OPENAI_API_KEY is not configured"

    prompt = (
        "Hãy soạn một email phản hồi chuyên nghiệp, lịch sự bằng tiếng Việt cho đơn hàng có mức độ ưu tiên CAO (High).\n"
        f"- Mã đơn hàng: #{order.order_id}\n"
        f"- Tên khách hàng: {order.customer_name}\n"
        f"- Email khách hàng: {order.customer_email or 'Chưa cung cấp'}\n"
        f"- Mô tả đơn hàng: {order.product_description}\n"
        f"- Trạng thái hiện tại: {order.status}\n\n"
        "Định dạng phản hồi:\n"
        "Dòng đầu tiên bắt đầu bằng 'Subject: ' chứa tiêu đề email.\n"
        "Các dòng tiếp theo là nội dung email hoàn chỉnh."
    )

    try:
        response = client.chat.completions.create(
            model=model_name,
            messages=[
                {
                    "role": "system",
                    "content": "Bạn là chuyên viên chăm sóc khách hàng cao cấp, chuyên xử lý đơn hàng hỏa tốc và VIP.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.5,
            max_tokens=450,
        )
        raw_text = (response.choices[0].message.content or "").strip()
        if not raw_text:
            raise ValueError("Empty response from OpenAI API")

        lines = raw_text.splitlines()
        if lines[0].lower().startswith("subject:"):
            subject = lines[0].split(":", 1)[1].strip()
            body = "\n".join(lines[1:]).strip() or raw_text
        else:
            subject = f"[Ưu tiên cao #{order.order_id}] Xác nhận xử lý đơn hàng"
            body = raw_text

        return subject, body, model_name, "completed", None
    except Exception as exc:
        logger.error("Lỗi gọi AI API cho đơn hàng #%s: %s", order.order_id, exc)
        subject, body = _build_fallback_email(order)
        return subject, body, model_name, "fallback", str(exc)


def process_high_priority_email_task(log_id: int) -> None:
    """Background worker that drafts email via OpenAI and updates OrderLogs."""
    db = SessionLocal()
    try:
        log_entry = db.query(OrderLog).filter(OrderLog.id == log_id).first()
        if log_entry is None:
            logger.error("OrderLog #%s not found in background task", log_id)
            return

        order = db.query(Order).filter(Order.order_id == log_entry.order_id).first()
        if order is None:
            log_entry.status = "failed"
            log_entry.error_message = f"Order #{log_entry.order_id} no longer exists"
            db.commit()
            return

        subject, body, model_used, task_status, error_msg = generate_high_priority_email(order)
        log_entry.email_subject = subject
        log_entry.email_content = body
        log_entry.model_used = model_used
        log_entry.status = task_status
        log_entry.error_message = error_msg
        db.commit()
        logger.info(
            "Background email task finished for order #%s (log_id=%s, status=%s)",
            order.order_id,
            log_id,
            task_status,
        )
    except Exception as exc:
        logger.error("Unexpected error in background email task (log_id=%s): %s", log_id, exc)
        db.rollback()
    finally:
        db.close()


def schedule_high_priority_email(
    db: Session,
    background_tasks: BackgroundTasks,
    order: Order,
) -> OrderLog:
    """Create a pending OrderLog and enqueue background OpenAI email drafting."""
    log_entry = OrderLog(
        order_id=order.order_id,
        action="AUTO_EMAIL_DRAFT",
        priority_at_event=order.priority,
        status="pending",
    )
    db.add(log_entry)
    db.commit()
    db.refresh(log_entry)

    background_tasks.add_task(process_high_priority_email_task, log_entry.id)
    logger.info(
        "Scheduled BackgroundTask email draft for High-priority order #%s (log_id=%s)",
        order.order_id,
        log_entry.id,
    )
    return log_entry
