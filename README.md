# TH Network Monitor

Ứng dụng giám sát WAN và IP Tunnel cho các cửa hàng, quản lý inventory Excel,
sự cố, báo cáo, bản đồ và tổng hợp Telegram. Xem [kiến trúc](ARCHITECTURE.md)
và [quy trình Kubernetes](deploy/README.md).

## Phát triển với Docker Compose

Tạo file .env cục bộ chưa tồn tại, giữ bí mật và dùng giá trị hex cho mật khẩu DB.

```bash
(umask 077; set -C; for key in THNM_DB_PASSWORD ADMIN_PASSWORD SESSION_SECRET METRICS_TOKEN; do
  printf '%s=%s\n' "$key" "$(openssl rand -hex 32)"
done > .env)
docker compose up -d --build
docker compose ps
curl -fsS http://127.0.0.1:8088/health/ready
```

Nếu đã có .env, bổ sung các khóa còn thiếu thay vì tạo lại file. Đăng nhập tại
cổng 8088 bằng admin và ADMIN_PASSWORD. Compose tạo PostgreSQL 16, chạy
Alembic rồi khởi động web và worker. Chỉ dùng dữ liệu thử nghiệm. Địa chỉ
loopback trong Compose chỉ xác minh quyền ICMP. Mật khẩu DB phải khớp volume
đã khởi tạo. Dừng bằng `docker compose down` để giữ các volume.

Nếu mạng nội bộ yêu cầu CA riêng, truyền bundle tin cậy bằng
`docker build --secret id=ca,src=/etc/ssl/certs/ca-certificates.crt -t thnm:dev .`
rồi chạy `docker compose up -d --no-build`.

## Kiểm thử

Dùng Python 3.12 tại thư mục gốc. Không trỏ test đến dữ liệu vận hành.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
mkdir -p data
THNM_ENV_FILE=/dev/null DATABASE_URL=sqlite:///./data/tests.db python -m pytest tests
```

Đối với kiểm thử PostgreSQL, tạo database trống dùng một lần tên thnm_test,
đặt DATABASE_URL theo dạng postgresql+psycopg và chạy trong shell riêng.

```bash
alembic upgrade head
alembic check
python -m pytest integration
```

Bài tích hợp ghi dữ liệu và thử restore. Mỗi lần chạy cần database thử nghiệm mới.
CI kiểm tra Python, PostgreSQL, Docker, Helm và cú pháp PrometheusRule.
Không tự động phát hành image hoặc triển khai khi push.

Tài liệu của phiên bản cũ nằm trong [hướng dẫn systemd](docs/legacy-systemd.md).
Các script cũ chỉ dành cho môi trường tương thích SQLite. Không chạy đồng thời
worker cũ và mới với cùng inventory và Telegram.
