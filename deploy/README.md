# Vận hành Kubernetes

## Điều kiện trước khi triển khai

- Cụm Kubernetes Linux hỗ trợ sysctl an toàn net.ipv4.ping_group_range.
  Kiểm tra UID/GID 10001, DNS và ICMP từ cả web lẫn worker đến gateway
  ổn định trên tuyến giám sát và cửa hàng được phép. Không cấp privileged.
- Cài Prometheus Operator cùng Prometheus, Grafana và Alertmanager, ví dụ
  kube-prometheus-stack. Cho phép selector của Prometheus và rule selector
  đọc namespace ứng dụng. monitoring.release phải khớp nhãn release mà
  Prometheus chọn. Cấu hình kênh nhận Alertmanager trong hệ thống giám sát.
- Tạo namespace và PVC thnm-data ReadWriteMany trên storage mã hóa, ghi được
  bởi UID 10001. Provision PostgreSQL riêng với HA, TLS, snapshot và PITR.
  Dùng DB trống khi cài mới. Không nhập tệp SQLite vào PostgreSQL.
- Đồng bộ Secret thnm-runtime vào namespace từ kho bí mật của tổ chức trước
  khi chạy Helm. DATABASE_URL dạng postgresql+psycopg://user:password@host/db
  (URL-encode mật khẩu, xác thực TLS theo cấu hình CA của DB), ADMIN_PASSWORD
  tối thiểu 12 ký tự, SESSION_SECRET và METRICS_TOKEN là hai chuỗi ngẫu nhiên
  độc lập ít nhất 32 ký tự. TELEGRAM_BOT_TOKEN và TELEGRAM_CHAT_ID là tùy chọn.
  Chỉ cấp quyền trong database ứng dụng. Job cần quyền tạo và sửa schema.
  Sau khi thay Secret cần rollout lại Pod.
- Giới hạn ingress bằng firewall và NetworkPolicy của cụm cho ingress controller
  nội bộ và Prometheus. Chặn truy cập ngoài vào /metrics và /health. Giới hạn
  kích thước upload và tốc độ đăng nhập, bật chuyển hướng HTTPS. Cho phép
  egress cần thiết tới DB, DNS, ICMP và Telegram nếu dùng. Geocoding bên ngoài
  mặc định tắt trong chart nhằm tránh gửi địa chỉ thật ra ngoài.

## Triển khai

Build, quét lỗ hổng, đẩy image vào registry được phép và chọn digest đã duyệt.
Đặt biến IMAGE, SENTINEL, INGRESS_CLASS, HOST và TLS_SECRET theo cụm thật.
TLS_SECRET phải tồn tại trong namespace. Ví dụ chạy từ thư mục gốc bằng Bash.

```bash
args=(--set-string "image=$IMAGE" --set-string "sentinel=$SENTINEL"
      --set ingress.enabled=true --set-string "ingress.className=$INGRESS_CLASS"
      --set-string "ingress.host=$HOST" --set-string "ingress.tlsSecret=$TLS_SECRET")
helm lint deploy/helm "${args[@]}"
helm template thnm deploy/helm -n thnm "${args[@]}" | kubectl apply -n thnm --dry-run=server -f -
helm upgrade --install thnm deploy/helm -n thnm "${args[@]}" --atomic --timeout 10m
kubectl -n thnm get pods,svc,ingress,servicemonitor,prometheusrule
kubectl -n thnm logs deployment/thnm-worker --tail=20
```

Chart chạy Alembic bằng hook trước install và upgrade. Đảm bảo schema mới
tương thích với phiên bản ứng dụng cũ trong quá trình rolling update.
Khi dùng registry riêng, cấu hình imagePullSecrets cho ServiceAccount mặc định.

## Nghiệm thu và xử lý lỗi

1. Kiểm tra /health/ready, cookie Secure qua HTTPS, login và Excel preview.
   Xác nhận dữ liệu lưu được khi web chuyển Pod.
2. Chỉ thử một nhóm cửa hàng được phép. So sánh hai vòng kiểm tra, thử lỗi
   sentinel và phục hồi. Kiểm tra cảnh báo Telegram ở kênh thử. Đo thời gian
   thực tế trước khi mở rộng lên 500 cửa hàng và chỉnh ngưỡng 600s nếu cần.
3. Xác nhận targets trong Prometheus và truy vấn
   `up{namespace="thnm",service="thnm-web"}`. Import grafana.json vào
   Grafana, chọn Prometheus và đặt biến service theo tên release.
4. Nếu mất dữ liệu đo, xem THNMProbeError, THNMMonitorStalled, log worker,
   quyền ICMP và kết nối DB trước khi kết luận cửa hàng mất mạng.
5. Khi restore trong GUI, chặn thao tác ghi khác, tạm dừng GitOps nếu có,
   scale thnm-worker về 0, chờ Pod dừng, tạo snapshot, restore cùng revision,
   kiểm tra inventory và incidents rồi khôi phục số replica ban đầu.
6. Khi rollback, xem helm history và dùng helm rollback nếu schema tương thích.
   Helm không đảo migration. Nếu không tương thích, dừng ghi, khôi phục PITR
   sang DB riêng, kiểm tra dữ liệu, đổi Secret và triển khai lại image phù hợp.
   Kiểm thử khôi phục trước khi tiếp nhận dữ liệu thật.
