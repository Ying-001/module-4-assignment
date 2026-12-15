"""End-to-end verification tests for the Assignment FastAPI application."""

import os
import sys
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# Isolate test database before importing app/database
TEST_DB_PATH = ROOT_DIR / "test_orders.db"
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["API_KEY"] = "test-secret-key"
os.environ["OPENAI_API_KEY"] = "your_openai_api_key"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "admin123"

from fastapi.testclient import TestClient  # noqa: E402

from api.index import app as vercel_app  # noqa: E402
from database import engine  # noqa: E402
from main import app  # noqa: E402
from time_normalizer import normalize_time_to_days, priority_from_delivery_days  # noqa: E402

HEADERS = {"X-API-Key": "test-secret-key"}


def run_all_tests() -> None:
    assert normalize_time_to_days("Giao trong 2 năm") == "Giao trong 730 ngày"
    assert normalize_time_to_days("Giao trong 12 tháng") == "Giao trong 360 ngày"
    assert normalize_time_to_days("Cần nhận trong 24 giờ") == "Cần nhận trong 1 ngày"
    assert normalize_time_to_days("Cần nhận trong 48 giờ") == "Cần nhận trong 2 ngày"
    assert normalize_time_to_days("Giao trong 7 ngày") == "Giao trong 1 tuần"
    assert normalize_time_to_days("Giao trong 1 tuần") == "Giao trong 1 tuần"
    assert priority_from_delivery_days("Giao trong 2 ngày") == "High"
    assert priority_from_delivery_days("Giao trong 24 giờ") == "High"
    assert priority_from_delivery_days("Giao trong 3-7 ngày") == "Medium"
    assert priority_from_delivery_days("Giao trong 5 ngày") == "Medium"
    assert priority_from_delivery_days("Giao trong 1 tuần") == "Medium"
    assert priority_from_delivery_days("Giao trong 10 ngày") == "Low"

    assert vercel_app is app, "Vercel entrypoint must expose the FastAPI app"

    with TestClient(app) as client:
        # 1. Health & Web UI
        res = client.get("/health")
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "ok"
        assert res.json()["database"] == "connected"

        res = client.get("/")
        assert res.status_code == 200
        assert "Hệ thống Quản lý & Phân loại Đơn hàng Tự động" in res.text

        # 2. API Key enforcement (403 on missing or wrong key)
        assert client.get("/orders").status_code == 403
        assert client.get("/orders", headers={"X-API-Key": "wrong-key"}).status_code == 403
        assert client.post("/predict", json={"product_description": "urgent"}).status_code == 403

        # 3. ML Prediction endpoint
        pred_high = client.post(
            "/predict",
            headers=HEADERS,
            json={"product_description": "Khẩn cấp: Giao hỏa tốc thiết bị server bị hỏng hôm nay"},
        )
        assert pred_high.status_code == 200, pred_high.text
        assert pred_high.json()["predicted_priority"] == "High"

        pred_low = client.post(
            "/predict",
            headers=HEADERS,
            json={"product_description": "Không gấp: đặt trước móc khóa giao tiết kiệm tháng sau"},
        )
        assert pred_low.status_code == 200, pred_low.text
        assert pred_low.json()["predicted_priority"] == "Low"

        # 4. Create High-priority order (auto-classified) + mocked OpenAI check
        with patch(
            "llm_service.generate_high_priority_email",
            return_value=(
                "[Ưu tiên cao] Xác nhận đơn hỏa tốc",
                "Kính gửi Quý khách, đơn hàng đang được xử lý hỏa tốc.",
                "gpt-4o-mini",
                "completed",
                None,
            ),
        ):
            create_high = client.post(
                "/orders",
                headers=HEADERS,
                json={
                    "customer_name": "Tran Thi B",
                    "product_description": "Urgent medical equipment express delivery today before 5 PM",
                    "status": "Pending",
                },
            )
            assert create_high.status_code == 201, create_high.text
            high_order = create_high.json()
            assert high_order["priority"] == "High"
            high_id = high_order["order_id"]

        # Verify BackgroundTask updated OrderLogs
        detail_res = client.get(f"/orders/{high_id}", headers=HEADERS)
        assert detail_res.status_code == 200
        logs = detail_res.json()["logs"]
        assert len(logs) == 1
        assert logs[0]["status"] == "completed"
        assert logs[0]["email_subject"] == "[Ưu tiên cao] Xác nhận đơn hỏa tốc"

        # 5. Create Low-priority order (no email log expected)
        create_low = client.post(
            "/orders",
            headers=HEADERS,
            json={
                "customer_name": "Le Van C",
                "product_description": "Không vội: kẹp giấy và sticker giao chậm tiết kiệm",
                "status": "Pending",
            },
        )
        assert create_low.status_code == 201
        low_order = create_low.json()
        assert low_order["priority"] == "Low"
        assert low_order["logs"] == []
        low_id = low_order["order_id"]

        # 6. List & Filter Orders
        list_high = client.get("/orders?priority=High", headers=HEADERS)
        assert list_high.status_code == 200
        assert all(item["priority"] == "High" for item in list_high.json())

        # 7. Update Low -> High triggers BackgroundTask (with fallback since key is placeholder)
        update_res = client.put(
            f"/orders/{low_id}",
            headers=HEADERS,
            json={"priority": "High", "status": "Processing"},
        )
        assert update_res.status_code == 200
        assert update_res.json()["priority"] == "High"
        assert update_res.json()["status"] == "Processing"

        logs_res = client.get(f"/logs?order_id={low_id}", headers=HEADERS)
        assert logs_res.status_code == 200
        assert len(logs_res.json()) == 1
        assert logs_res.json()[0]["status"] == "fallback"

        # 8. Web UI form flows
        ui_predict = client.post(
            "/ui/predict",
            data={"product_description": "Giao hàng tiêu chuẩn nồi cơm điện 1.8L"},
        )
        assert ui_predict.status_code == 200
        assert "Kết quả dự đoán" in ui_predict.text

        ui_create = client.post(
            "/ui/orders",
            data={
                "customer_name": "Pham Van D",
                "product_description": "Standard shipping wireless mouse and mousepad",
                "priority": "auto",
                "status": "Pending",
            },
            follow_redirects=True,
        )
        assert ui_create.status_code == 200
        assert "Pham Van D" in ui_create.text

        # 9. Admin Portal login, dashboard, update, redraft, delete & logout
        unauth_admin = client.get("/admin", follow_redirects=False)
        assert unauth_admin.status_code == 303
        assert unauth_admin.headers["location"] == "/admin/login"

        bad_login = client.post(
            "/admin/login",
            data={"username": "admin", "password": "wrong"},
        )
        assert bad_login.status_code == 401

        good_login = client.post(
            "/admin/login",
            data={"username": "admin", "password": "admin123"},
            follow_redirects=True,
        )
        assert good_login.status_code == 200
        assert "Admin Portal" in good_login.text
        assert "System Runtime Logs" in good_login.text

        redraft_res = client.post(
            f"/admin/orders/{high_id}/redraft",
            follow_redirects=True,
        )
        assert redraft_res.status_code == 200
        assert "BackgroundTask" in redraft_res.text

        logout_res = client.post("/admin/logout", follow_redirects=False)
        assert logout_res.status_code == 303
        assert client.get("/admin", follow_redirects=False).status_code == 303

        # 10. Delete Order
        del_res = client.delete(f"/orders/{low_id}", headers=HEADERS)
        assert del_res.status_code == 200
        assert client.get(f"/orders/{low_id}", headers=HEADERS).status_code == 404

    engine.dispose()
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()

    print("ALL ASSIGNMENT TESTS PASSED!")


if __name__ == "__main__":
    run_all_tests()
