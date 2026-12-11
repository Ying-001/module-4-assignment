# Assignment ITA203 - Hệ thống Hỗ trợ Phân loại và Đánh giá Đơn hàng Tự động

Ứng dụng web AI quản lý đơn hàng thông minh xây dựng bằng **FastAPI**, **SQLAlchemy**, **Scikit-learn** (`TfidfVectorizer` + `LogisticRegression` lưu dưới dạng `.pkl`), **OpenAI API** kết hợp **BackgroundTasks** và sẵn sàng triển khai lên **Vercel + Supabase (Supavisor cổng 6543)**.

## 1. Kiến trúc thư mục

- `main.py`: FastAPI app, SSR Web UI (`/`), REST API CRUD đơn hàng, middleware ghi access log.
- `database.py`: Kết nối SQLAlchemy hỗ trợ SQLite (local) và PostgreSQL/Supabase qua Supavisor cổng `6543` (`NullPool` + `sslmode=require`).
- `db_models.py`: Bảng `orders` (`order_id`, `customer_name`, `product_description`, `priority`, `status`, `created_at`, `updated_at`) và bảng `order_logs`.
- `schemas.py`: Pydantic schemas kiểm tra dữ liệu đầu vào/đầu ra.
- `security.py`: Xác thực `X-API-Key` bằng `APIKeyHeader`.
- `logging_config.py`: Ghi log mức `INFO` / `ERROR` ra console và `app.log` (tự chuyển sang `/tmp/app.log` khi chạy trên Vercel serverless).
- `data/orders_dataset.csv`: Tập dữ liệu mẫu đơn hàng (`High` / `Medium` / `Low`).
- `train_model.py`: Tiền xử lý bằng `TfidfVectorizer`, huấn luyện và đánh giá mô hình ML, xuất `models/order_priority_model.pkl`.
- `ml_service.py`: Nạp `models/order_priority_model.pkl` và suy luận độ ưu tiên.
- `llm_service.py`: Dùng OpenAI API soạn email phản hồi cho đơn `High` trong `BackgroundTasks` và lưu vào `order_logs`.
- `templates/index.html`: Giao diện quản lý đơn hàng, thử nghiệm ML và xem nhật ký email AI.
- `api/index.py` & `vercel.json`: Cấu hình triển khai serverless trên Vercel.

## 2. Chạy ứng dụng trên máy (Local)

```powershell
cd "Asingment"
pip install -r requirements.txt
python train_model.py
uvicorn main:app --reload
```

Truy cập:
- Giao diện Web: `http://127.0.0.1:8000`
- Swagger UI: `http://127.0.0.1:8000/docs`
- Health Check: `http://127.0.0.1:8000/health`

## 3. Các endpoint chính

### Giao diện Web (SSR) & Admin Portal
- `GET /`: Trang chủ quản lý đơn hàng, lọc theo priority/status, xem `OrderLogs`.
- `POST /ui/orders`: Tạo đơn hàng từ form (tự phân loại priority bằng ML nếu chọn chế độ tự động).
- `POST /ui/predict`: Kiểm tra nhanh dự đoán ML từ `product_description`.
- `GET /admin/login` & `GET /admin`: Trang đăng nhập & bảng điều khiển Quản trị viên (`ADMIN_USERNAME` / `ADMIN_PASSWORD` trong `.env`, mặc định `admin` / `admin123`) để quản lý đơn hàng, kích hoạt lại BackgroundTask soạn email AI, kiểm tra cấu hình và xem `app.log`.

### REST API (yêu cầu header `X-API-Key`)
Giá trị mặc định trong `.env`: `ita203-order-secret-key`.
- `POST /predict`: Phân loại `priority` cho `product_description`.
- `GET /orders`: Danh sách đơn hàng (hỗ trợ `?priority=...&status=...&skip=0&limit=50`).
- `GET /orders/{order_id}`: Chi tiết đơn hàng kèm `logs`.
- `POST /orders`: Tạo đơn hàng; nếu bỏ trống `priority`, AI ML tự phân loại; nếu `priority == "High"`, kích hoạt `BackgroundTasks` gọi OpenAI soạn email và lưu vào `OrderLogs`.
- `PUT /orders/{order_id}`: Cập nhật đơn hàng.
- `DELETE /orders/{order_id}`: Xóa đơn hàng.
- `GET /logs`: Xem danh sách `OrderLogs`.

## 4. Hướng dẫn triển khai lên Vercel & Supabase

1. Tạo database trên **Supabase** và lấy chuỗi kết nối **Transaction Pooler (Supavisor - cổng `6543`)**:
   ```
   postgresql://postgres.<project-ref>:<db-password>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require
   ```
2. Đưa thư mục `Asingment` lên GitHub repository (không commit file `.env`, đã cấu hình trong `.gitignore`).
3. Import project vào **Vercel** (hoặc chạy `vercel --prod` từ thư mục `Asingment`).
4. Cấu hình Environment Variables trên **Vercel Dashboard**:
   - `DATABASE_URL`: Chuỗi kết nối Supabase Supavisor cổng `6543`.
   - `OPENAI_API_KEY`: OpenAI API key thật (`sk-...`).
   - `OPENAI_MODEL`: `gpt-4o-mini`
   - `API_KEY`: Chuỗi bí mật bảo vệ REST API.
5. Deploy và kiểm tra bằng link `.vercel.app/health` và `.vercel.app/docs`.

> **Lưu ý khi nộp bài:** Theo quy định nộp bài, không gửi kèm file đề bài `ITA203-Assignment.pdf` trong file nén nộp lên hệ thống.
