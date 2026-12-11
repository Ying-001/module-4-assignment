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

## 4. Triển khai lên Vercel và Supabase

Vercel tự nhận diện FastAPI từ `requirements.txt` và `main.py`. Không thêm cấu hình `builds` dùng builder `@vercel/python` kiểu cũ; `.python-version` chọn Python 3.12.

1. Tạo database trên **Supabase**. Trong mục **Connect**, chọn **Transaction pooler** và dùng connection string cổng `6543`. Thay password placeholder bằng database password; nếu password có ký tự đặc biệt, URL-encode chúng.
2. Đẩy mã nguồn lên GitHub. Repository cần có `main.py`, `requirements.txt`, `api/index.py` và `vercel.json` ở project root. Không commit `.env` hoặc bất kỳ secret nào.
3. Trên Vercel chọn **Add New → Project**, import repository. Nếu các file trên nằm ngay ở repository root, giữ **Root Directory** mặc định (`./`); chỉ chọn thư mục con nếu file nằm bên trong thư mục đó.
4. Vào **Project → Settings → Environment Variables** và thêm các biến sau cho môi trường **Production** (và Preview nếu cần):
   - `DATABASE_URL`: Supabase Transaction Pooler connection string cổng `6543`.
   - `OPENAI_API_KEY`: OpenAI API key. Nếu bỏ trống, ứng dụng dùng email fallback.
   - `OPENAI_MODEL`: tên model OpenAI, ví dụ `gpt-4o-mini`.
   - `API_KEY`: chuỗi bí mật dùng trong header `X-API-Key`.
   - `ADMIN_USERNAME` và `ADMIN_PASSWORD`: thông tin đăng nhập Admin Portal.
5. Bấm **Deploy**. Sau mỗi lần sửa Environment Variables, tạo deployment mới để chúng được áp dụng.
6. Kiểm tra `https://<project>.vercel.app/health`, `/` và `/docs`. Health endpoint cần trả về `"status": "ok"` và `"database": "connected"`.

### Triển khai từ Windows PowerShell bằng Vercel CLI

Cài Node.js trước, sau đó chạy từ thư mục project (thư mục chứa `vercel.json`):

```powershell
npm install --global vercel
vercel login
vercel link
vercel
vercel --prod
```

`vercel` tạo Preview Deployment; `vercel --prod` triển khai Production. Nhập các Environment Variables trên Vercel Dashboard trước khi deploy. Khi cần chạy mô phỏng local bằng cấu hình Vercel, dùng `vercel dev`.

Nếu cần build lại hoàn toàn sau khi thay cấu hình runtime, vào **Deployments → ... → Redeploy** và bỏ chọn dùng lại build cache. Xem **Build Logs** nếu lỗi lúc build, **Runtime Logs** nếu ứng dụng lỗi sau khi deploy.

> **Lưu ý khi nộp bài:** Theo quy định nộp bài, không gửi kèm file đề bài `ITA203-Assignment.pdf` trong file nén nộp lên hệ thống.
