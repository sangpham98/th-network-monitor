# Kiến trúc TH Network Monitor

Một image, hai tiến trình độc lập và một Job migration. PostgreSQL là nguồn
dữ liệu chính của phiên bản Kubernetes. SQLite dành cho phát triển và hồi quy.

```mermaid
flowchart LR
    NOC --> TLS[Ingress nội bộ] --> Web[FastAPI x2]
    Web --> Files[RWX upload và snapshot]
    Web --> PG[(PostgreSQL)]
    Job[Alembic Job] --> PG
    Worker --> PG
    Worker --> ICMP[WAN rồi Tunnel]
    Web -->|chạy thủ công| ICMP
    Worker --> Telegram
    Web -->|test và tổng hợp thủ công| Telegram
    Prometheus -->|ServiceMonitor| Web
    Grafana --> Prometheus
    Prometheus --> Alertmanager
```

## Thành phần

- app/main.py ghép router và vòng đời. app/routes tách dashboard, stores,
  imports, incidents, operations và backups. app/views.py dùng chung bộ lọc Jinja2.
- importers xử lý Excel theo bước preview, confirm hoặc cancel. Hai replica
  cần cùng volume để đọc được token và bản sao lưu. Dọn file preview hết hạn
  theo chính sách lưu trữ của đơn vị.
- monitor/worker.py đọc cửa hàng đang bật, mỗi lô 50 cửa hàng kiểm tra song song.
  Mỗi đích dùng 10 gói. Kiểm tra WAN trước Tunnel. Commit sau từng lô.
  Chờ MONITOR_INTERVAL_SECONDS sau vòng chạy, kể cả khi lỗi hoặc không có dữ liệu.
- monitor/status_engine.py cập nhật trạng thái ngay, xác nhận sự cố sau hai
  vòng tương ứng và đóng khi kết nối phục hồi. Giữ lịch tổng hợp Telegram
  09:00 và 14:00 giờ Việt Nam. Không gửi thêm cảnh báo cửa hàng qua Prometheus.
- monitor/coordination.py dùng khóa advisory theo transaction trên PostgreSQL.
  Worker và nút chạy thủ công tranh cùng khóa. Tiến trình khác trả skipped.
  Trạng thái lô và lịch gửi nằm ở monitor_state. Đặt timeout cho transaction
  nhàn rỗi dài hơn vòng đo tối đa. Mất phiên DB trong vòng đo có thể giải phóng
  khóa sớm. Nếu Telegram nhận tin rồi tiến trình chết trước khi ghi nhận, tin
  có thể gửi lại. Không có bảo đảm exactly-once.
- Ping exit 1 nghĩa là không nhận phản hồi. Lỗi thực thi bỏ qua cửa hàng đó,
  báo vòng lỗi và hoãn tổng hợp. Nếu sentinel không phản hồi thì dừng trước
  khi ghi lô hiện tại. Các lô trước đã commit vẫn giữ nguyên. Một sentinel
  không thể phát hiện mọi lỗi định tuyến cục bộ.
- app/observability.py xuất số liệu tổng hợp từ DB, không gắn nhãn IP hay
  địa chỉ. Dùng max theo replica để tránh cộng trùng. Worker không cần mở HTTP.
- app/pg_backup.py sao lưu stores, store_status, incidents bằng COPY trong
  snapshot nhất quán. Restore khóa bảng, tạo bản dự phòng và khôi phục trong
  transaction, chỉ nhận cùng revision. Không hoàn tác lịch Telegram, cấu hình,
  tệp upload hay schema. Cần backup PostgreSQL độc lập để phục hồi toàn hệ thống.

## Quy tắc phát triển

Thay đổi schema bằng revision Alembic mới. Giữ route và nghiệp vụ có kiểm thử.
Không commit thông tin xác thực, DB, báo cáo hay inventory. Chỉ thử ICMP trên
đích được phép. Tài liệu [cũ](docs/legacy-architecture.md) chỉ để đối chiếu.
