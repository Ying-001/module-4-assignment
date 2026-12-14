"""FastAPI application for Intelligent Order Management & AI Priority Classification."""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote_plus

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
from sqlalchemy.orm import Session, selectinload

from database import IS_SQLITE, Base, engine, ensure_order_schema, get_db
from db_models import Order, OrderLog
from llm_service import PLACEHOLDER_KEYS, schedule_high_priority_email
from logging_config import logger, read_recent_logs
from ml_service import load_ml_model, predict_priority
from schemas import (
    OrderCreate,
    OrderDetailResponse,
    OrderLogResponse,
    OrderResponse,
    OrderUpdate,
    PredictRequest,
    PredictResponse,
)
from security import (
    ADMIN_COOKIE_NAME,
    create_admin_session_token,
    get_api_key,
    get_current_admin,
    get_expected_api_key,
    verify_admin_credentials,
)
from time_normalizer import normalize_time_to_days

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
templates.env.filters["normalize_time"] = normalize_time_to_days


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_order_schema()
    load_ml_model()
    logger.info("Ứng dụng khởi động thành công")
    yield


app = FastAPI(
    title="ITA203 - Intelligent Order Management & AI Classification",
    description=(
        "Hệ thống quản lý đơn hàng thông minh với FastAPI, SQLAlchemy, "
        "Scikit-learn (TF-IDF + Classifier), OpenAI BackgroundTasks và Vercel/Supabase."
    ),
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def access_log_middleware(request: Request, call_next):
    logger.info("Người dùng truy cập endpoint %s %s", request.method, request.url.path)
    return await call_next(request)


def _create_order_record(
    db: Session,
    background_tasks: BackgroundTasks,
    customer_name: str,
    product_description: str,
    priority: str | None = None,
    order_status: str = "Pending",
    customer_email: str | None = None,
    customer_phone: str | None = None,
    quantity: int = 1,
    total_amount: float = 0,
    payment_status: str = "Pending",
) -> tuple[Order, dict | None]:
    """Create an Order, auto-classify priority if omitted, and trigger email task for High priority."""
    ml_result = None
    resolved_priority = priority
    if not resolved_priority:
        ml_result = predict_priority(product_description)
        resolved_priority = ml_result["predicted_priority"]

    order = Order(
        customer_name=customer_name.strip(),
        customer_email=(customer_email or "").strip() or None,
        customer_phone=(customer_phone or "").strip() or None,
        product_description=product_description.strip(),
        quantity=quantity,
        total_amount=total_amount,
        payment_status=payment_status,
        priority=resolved_priority,
        status=order_status,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    if order.priority == "High":
        schedule_high_priority_email(db, background_tasks, order)
        db.refresh(order)

    logger.info(
        "Created order #%s for %s (priority=%s, status=%s)",
        order.order_id,
        order.customer_name,
        order.priority,
        order.status,
    )
    return order, ml_result


def _render_dashboard(
    request: Request,
    db: Session,
    priority_filter: str | None = None,
    status_filter: str | None = None,
    query_text: str | None = None,
    prediction_preview: dict | None = None,
    flash_message: str | None = None,
    error_message: str | None = None,
) -> HTMLResponse:
    orders_query = db.query(Order).options(selectinload(Order.logs))
    if priority_filter:
        orders_query = orders_query.filter(Order.priority == priority_filter)
    if status_filter:
        orders_query = orders_query.filter(Order.status == status_filter)
    if query_text:
        like_term = f"%{query_text.strip()}%"
        orders_query = orders_query.filter(
            Order.customer_name.ilike(like_term) | Order.product_description.ilike(like_term)
        )

    orders = orders_query.order_by(Order.order_id.desc()).all()
    logs = db.query(OrderLog).order_by(OrderLog.id.desc()).limit(20).all()
    stats = _compute_stats(db)

    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "orders": orders,
            "logs": logs,
            "stats": stats,
            "priority_filter": priority_filter or "",
            "status_filter": status_filter or "",
            "query_text": query_text or "",
            "prediction_preview": prediction_preview,
            "flash_message": flash_message,
            "error_message": error_message,
        },
    )


# ---------------------------------------------------------------------------
# Health & Server-Side Rendered Web UI Routes
# ---------------------------------------------------------------------------

@app.get("/health", tags=["System"])
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    model_info = load_ml_model()
    return {
        "status": "ok",
        "database": "connected",
        "ml_model": model_info.get("model_name"),
    }


@app.get("/", response_class=HTMLResponse, tags=["Web UI"])
def dashboard(
    request: Request,
    priority: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = None,
    msg: str | None = None,
    db: Session = Depends(get_db),
):
    return _render_dashboard(
        request=request,
        db=db,
        priority_filter=priority,
        status_filter=status_filter,
        query_text=q,
        flash_message=msg,
    )


@app.post("/ui/orders", response_class=HTMLResponse, tags=["Web UI"])
def ui_create_order(
    request: Request,
    background_tasks: BackgroundTasks,
    customer_name: str = Form(...),
    customer_email: str = Form(default=""),
    customer_phone: str = Form(default=""),
    product_description: str = Form(...),
    quantity: int = Form(default=1),
    total_amount: float = Form(default=0),
    payment_status: str = Form(default="Pending"),
    priority: str = Form(default="auto"),
    order_status: str = Form(default="Pending", alias="status"),
    db: Session = Depends(get_db),
):
    chosen_priority = None if priority == "auto" else priority
    if chosen_priority not in (None, "High", "Medium", "Low"):
        return _render_dashboard(
            request=request,
            db=db,
            error_message="Mức độ ưu tiên không hợp lệ.",
        )

    order, _ = _create_order_record(
        db=db,
        background_tasks=background_tasks,
        customer_name=customer_name,
        customer_email=customer_email,
        customer_phone=customer_phone,
        product_description=product_description,
        quantity=quantity,
        total_amount=total_amount,
        payment_status=payment_status,
        priority=chosen_priority,
        order_status=order_status,
    )
    note = (
        f"Đã tạo đơn #{order.order_id} (Priority: {order.priority})."
        + (" Đã kích hoạt BackgroundTask soạn email OpenAI!" if order.priority == "High" else "")
    )
    return RedirectResponse(url=f"/?msg={note}", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/ui/predict", response_class=HTMLResponse, tags=["Web UI"])
def ui_predict_preview(
    request: Request,
    product_description: str = Form(...),
    db: Session = Depends(get_db),
):
    try:
        prediction = predict_priority(product_description)
        return _render_dashboard(request=request, db=db, prediction_preview=prediction)
    except Exception as exc:
        logger.error("Lỗi dự đoán ML trên giao diện: %s", exc)
        return _render_dashboard(request=request, db=db, error_message=str(exc))


def _apply_order_form_update(
    db: Session,
    background_tasks: BackgroundTasks,
    order_id: int,
    priority: str,
    order_status: str,
    payment_status: str | None = None,
) -> Order | None:
    order = db.query(Order).filter(Order.order_id == order_id).first()
    if order is None:
        return None

    previous_priority = order.priority
    if priority in ("High", "Medium", "Low"):
        order.priority = priority
    if order_status in ("Pending", "Processing", "Completed", "Cancelled"):
        order.status = order_status
    if payment_status in ("Pending", "Paid", "Refunded", "Failed"):
        order.payment_status = payment_status
    db.commit()
    db.refresh(order)

    if order.priority == "High" and previous_priority != "High":
        schedule_high_priority_email(db, background_tasks, order)
    return order


def _delete_order_record(db: Session, order_id: int) -> bool:
    order = db.query(Order).filter(Order.order_id == order_id).first()
    if order is None:
        return False
    db.delete(order)
    db.commit()
    return True


def _compute_stats(db: Session) -> dict:
    all_orders = db.query(Order).all()
    return {
        "total": len(all_orders),
        "high": sum(1 for item in all_orders if item.priority == "High"),
        "medium": sum(1 for item in all_orders if item.priority == "Medium"),
        "low": sum(1 for item in all_orders if item.priority == "Low"),
        "logs_count": db.query(OrderLog).count(),
    }


@app.post("/ui/orders/{order_id}/update", tags=["Web UI"])
def ui_update_order(
    order_id: int,
    background_tasks: BackgroundTasks,
    priority: str = Form(...),
    order_status: str = Form(..., alias="status"),
    db: Session = Depends(get_db),
):
    order = _apply_order_form_update(db, background_tasks, order_id, priority, order_status)
    if order is None:
        return RedirectResponse(url="/?msg=Không+tìm+thấy+đơn+hàng", status_code=status.HTTP_303_SEE_OTHER)

    return RedirectResponse(
        url=f"/?msg=Đã+cập+nhật+đơn+%23{order.order_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@app.post("/ui/orders/{order_id}/delete", tags=["Web UI"])
def ui_delete_order(order_id: int, db: Session = Depends(get_db)):
    _delete_order_record(db, order_id)
    return RedirectResponse(
        url=f"/?msg=Đã+xóa+đơn+%23{order_id}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


# ---------------------------------------------------------------------------
# Admin Portal Routes (Session Cookie Protected)
# ---------------------------------------------------------------------------

@app.get("/admin/login", response_class=HTMLResponse, tags=["Admin Portal"])
def admin_login_page(request: Request):
    if get_current_admin(request):
        return RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(request, "admin_login.html", {"error": None})


@app.post("/admin/login", response_class=HTMLResponse, tags=["Admin Portal"])
def admin_login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    if not verify_admin_credentials(username, password):
        logger.warning("Failed admin login attempt for username=%s", username)
        return templates.TemplateResponse(
            request,
            "admin_login.html",
            {"error": "Sai tài khoản hoặc mật khẩu Admin."},
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    token = create_admin_session_token(username.strip())
    response = RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        key=ADMIN_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
    )
    logger.info("Admin '%s' logged in successfully", username.strip())
    return response


@app.post("/admin/logout", tags=["Admin Portal"])
def admin_logout():
    response = RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(ADMIN_COOKIE_NAME)
    return response


@app.get("/admin", response_class=HTMLResponse, tags=["Admin Portal"])
def admin_dashboard(
    request: Request,
    msg: str | None = None,
    db: Session = Depends(get_db),
):
    admin_user = get_current_admin(request)
    if not admin_user:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)

    orders = (
        db.query(Order)
        .options(selectinload(Order.logs))
        .order_by(Order.order_id.desc())
        .all()
    )
    logs = db.query(OrderLog).order_by(OrderLog.id.desc()).limit(30).all()
    ml_info = load_ml_model()
    openai_key = (os.getenv("OPENAI_API_KEY") or "").strip()
    api_key = get_expected_api_key()
    masked_key = f"{api_key[:4]}***{api_key[-4:]}" if len(api_key) >= 8 else "***"

    system_info = {
        "db_backend": "SQLite (local)" if IS_SQLITE else "PostgreSQL / Supabase",
        "ml_model": ml_info.get("model_name", "N/A"),
        "ml_accuracy": f"{float(ml_info.get('accuracy', 0)) * 100:.1f}%",
        "openai_status": (
            "Demo / Fallback (chưa cấu hình key thật)"
            if openai_key in PLACEHOLDER_KEYS
            else f"API key đã nhận ({os.getenv('OPENAI_MODEL', 'gpt-4o-mini')})"
        ),
        "api_key_masked": masked_key,
    }

    return templates.TemplateResponse(
        request,
        "admin.html",
        {
            "admin_user": admin_user,
            "orders": orders,
            "logs": logs,
            "stats": _compute_stats(db),
            "system_info": system_info,
            "recent_logs": read_recent_logs(40),
            "flash_message": msg,
        },
    )


@app.post("/admin/orders/{order_id}/update", tags=["Admin Portal"])
def admin_update_order(
    request: Request,
    order_id: int,
    background_tasks: BackgroundTasks,
    priority: str = Form(...),
    order_status: str = Form(..., alias="status"),
    payment_status: str = Form(default="Pending"),
    db: Session = Depends(get_db),
):
    if not get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    order = _apply_order_form_update(
        db,
        background_tasks,
        order_id,
        priority,
        order_status,
        payment_status,
    )
    msg = f"Admin đã cập nhật đơn #{order.order_id}" if order else "Không tìm thấy đơn hàng"
    return RedirectResponse(url=f"/admin?msg={quote_plus(msg)}", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/admin/orders/{order_id}/redraft", tags=["Admin Portal"])
def admin_redraft_email(
    request: Request,
    order_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    if not get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    order = db.query(Order).filter(Order.order_id == order_id).first()
    if order is None:
        return RedirectResponse(
            url=f"/admin?msg={quote_plus('Không tìm thấy đơn hàng')}",
            status_code=status.HTTP_303_SEE_OTHER,
        )
    schedule_high_priority_email(db, background_tasks, order)
    msg = f"Đã chạy BackgroundTask soạn email AI cho đơn #{order_id}"
    return RedirectResponse(url=f"/admin?msg={quote_plus(msg)}", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/admin/orders/{order_id}/delete", tags=["Admin Portal"])
def admin_delete_order(request: Request, order_id: int, db: Session = Depends(get_db)):
    if not get_current_admin(request):
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    deleted = _delete_order_record(db, order_id)
    msg = f"Admin đã xóa đơn #{order_id}" if deleted else "Không tìm thấy đơn hàng"
    return RedirectResponse(url=f"/admin?msg={quote_plus(msg)}", status_code=status.HTTP_303_SEE_OTHER)


# ---------------------------------------------------------------------------
# Protected JSON REST API Routes (X-API-Key Required)
# ---------------------------------------------------------------------------

@app.post(
    "/predict",
    response_model=PredictResponse,
    dependencies=[Depends(get_api_key)],
    tags=["AI ML"],
)
def api_predict_priority(payload: PredictRequest):
    try:
        return predict_priority(payload.product_description)
    except Exception as exc:
        logger.error("Lỗi gọi ML model: %s", exc)
        raise HTTPException(status_code=500, detail="ML prediction failed") from exc


@app.get(
    "/orders",
    response_model=list[OrderResponse],
    dependencies=[Depends(get_api_key)],
    tags=["Orders API"],
)
def list_orders(
    priority: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(Order)
    if priority:
        query = query.filter(Order.priority == priority)
    if status_filter:
        query = query.filter(Order.status == status_filter)
    return query.order_by(Order.order_id.desc()).offset(skip).limit(limit).all()


@app.get(
    "/orders/{order_id}",
    response_model=OrderDetailResponse,
    dependencies=[Depends(get_api_key)],
    tags=["Orders API"],
)
def get_order(order_id: int, db: Session = Depends(get_db)):
    order = (
        db.query(Order)
        .options(selectinload(Order.logs))
        .filter(Order.order_id == order_id)
        .first()
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@app.post(
    "/orders",
    response_model=OrderDetailResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(get_api_key)],
    tags=["Orders API"],
)
def create_order(
    payload: OrderCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    order, _ = _create_order_record(
        db=db,
        background_tasks=background_tasks,
        customer_name=payload.customer_name,
        customer_email=payload.customer_email,
        customer_phone=payload.customer_phone,
        product_description=payload.product_description,
        quantity=payload.quantity,
        total_amount=payload.total_amount,
        payment_status=payload.payment_status,
        priority=payload.priority,
        order_status=payload.status,
    )
    return (
        db.query(Order)
        .options(selectinload(Order.logs))
        .filter(Order.order_id == order.order_id)
        .first()
    )


@app.put(
    "/orders/{order_id}",
    response_model=OrderDetailResponse,
    dependencies=[Depends(get_api_key)],
    tags=["Orders API"],
)
def update_order(
    order_id: int,
    payload: OrderUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter(Order.order_id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    previous_priority = order.priority
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(order, field, value)

    db.commit()
    db.refresh(order)

    if order.priority == "High" and previous_priority != "High":
        schedule_high_priority_email(db, background_tasks, order)

    return (
        db.query(Order)
        .options(selectinload(Order.logs))
        .filter(Order.order_id == order.order_id)
        .first()
    )


@app.delete(
    "/orders/{order_id}",
    dependencies=[Depends(get_api_key)],
    tags=["Orders API"],
)
def delete_order(order_id: int, db: Session = Depends(get_db)):
    order = db.query(Order).filter(Order.order_id == order_id).first()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")

    db.delete(order)
    db.commit()
    logger.info("Deleted order #%s", order_id)
    return {"message": "Order deleted successfully", "order_id": order_id}


@app.get(
    "/logs",
    response_model=list[OrderLogResponse],
    dependencies=[Depends(get_api_key)],
    tags=["OrderLogs"],
)
def list_order_logs(
    order_id: int | None = Query(default=None),
    log_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(OrderLog)
    if order_id is not None:
        query = query.filter(OrderLog.order_id == order_id)
    if log_status:
        query = query.filter(OrderLog.status == log_status)
    return query.order_by(OrderLog.id.desc()).limit(limit).all()
