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

## Chart 1.1 • triển khai có kiểm soát

- PDB mặc định yêu cầu ít nhất một web Pod sẵn sàng khi thực hiện eviction.
  Nếu chỉ dùng một replica để phát triển, đặt disruptionBudget.enabled=false.
  Quy tắc phân tán theo hostname là ưu tiên mềm, cần kiểm tra node thực tế.
- Bật autoscaling.enabled sau khi kiểm tra Metrics Server bằng kubectl top pods.
  HPA điều khiển riêng web ở mức 2–6 Pod, đích CPU 70% của request, giảm tải
  sau cửa sổ 300 giây. Khi bật, Helm bỏ trường replicas của web. Kiểm tra
  số kết nối PostgreSQL tối đa trước khi tăng maxReplicas. Worker vẫn chạy
  tuần tự theo khóa chung. Tránh thay đổi cấu hình HPA giữa giờ cao điểm.
- networkPolicy.enabled mặc định tắt. Kiểm tra CNI có thực thi NetworkPolicy.
  Đặt ingressNamespace và monitoringNamespace trong networkPolicy theo cụm
  trước khi bật. Chỉ hai namespace này được phép đến web TCP 8080 theo
  policy của chart. Worker không nhận kết nối vào. Kiểm tra thêm các policy
  cho phép khác vì chúng có hiệu lực cộng dồn. Job migration đứng ngoài
  selector này. Trong namespace có default deny, cấp riêng DNS và DB cho Job.
- networkPolicy.egress mặc định null giữ nguyên chính sách đi ra. Giá trị []
  cô lập egress theo policy này, có thể làm mất kết nối DB. Dùng danh sách
  NetworkPolicyEgressRule theo hạ tầng thực. Kiểm thử DNS, DB, Telegram,
  gateway và ICMP trước khi áp dụng. Hành vi ICMP tùy CNI.

## Giám sát tùy chọn

Chart tham chiếu các dịch vụ đã có. Mẫu dưới dùng địa chỉ tài liệu, phải thay
bằng đích nội bộ được phép. Chỉ đo đường tham chiếu để tránh tạo sự cố trùng.

```yaml
blackbox:
  enabled: true
  prober: blackbox-exporter.monitoring.svc:9115
  module: icmp
  targets: ["192.0.2.1"]
alertmanager:
  enabled: true
  webhookSecret: thnm-alert-webhook
```

1. Cấp quyền ping cho Blackbox Exporter và giới hạn truy cập prober. Kiểm tra
   CRD Probe, probeSelector và probeNamespaceSelector. Xác minh mỗi target có
   probe_success với instance bằng địa chỉ cấu hình. Thiếu kết quả hoặc lỗi
   liên tục ba phút sẽ kích hoạt THNMReferenceProbeFailed.
2. Tạo Secret webhook trong namespace ứng dụng với khóa url chứa HTTPS URL
   của dịch vụ nhận webhook chuẩn Alertmanager. Cần CRD AlertmanagerConfig
   v1alpha1 và selector đọc được cấu hình. Kiểm tra nhãn release, namespace,
   thnm_release. Diễn tập cả firing và resolved trong kênh thử. Không dùng URL
   Telegram Bot API trực tiếp cho webhook này.
3. Nạp deploy/observability/thnm.alloy vào một Alloy collector. Truyền
   THNM_NAMESPACE, THNM_RELEASE và LOKI_PUSH_URL của gateway Loki tin cậy.
   Cấp quyền list/watch/get pods và get pods/log trong namespace này. Kiểm tra
   LogQL `{namespace="thnm",release="thnm",component="worker"}`. Kiểm soát
   truy cập, lưu giữ và che dữ liệu nhạy cảm trước khi mở cho NOC.
4. Nhập lại deploy/grafana.json. Bốn panel bổ sung hiển thị tốc độ yêu cầu
   theo mã HTTP, p95 đến lúc có response headers và số kết nối PostgreSQL
   đang dùng/chờ theo từng web Pod. SQLite không có hai chỉ số pool.
   Bộ đếm HTTP dùng mẫu route, không dùng mã cửa hàng hoặc query string.
   Các panel rate cần nhiều lần scrape và có lưu lượng.

## CI và đưa phiên bản lên staging

- Push và PR chỉ xác minh. Sau khi rà soát và merge vào main, thiết lập
  environment staging-release có required reviewers, cấp quyền packages:write
  cho release và chỉ cho phép main. Dùng Run workflow trên main. Job tạo
  image theo SHA, quét Trivy và dừng khi có HIGH/CRITICAL hoặc quét lỗi.
  GHCR chỉ nhận image sau khi vượt qua bước quét. Ghi lại digest ở Job Summary.
- Chuẩn bị AppProject thnm giới hạn repo và namespace thnm-staging. Cấu hình
  quyền đọc repo/registry riêng nếu cần. Sao chép deploy/argocd/staging.example.yaml,
  thay commit, digest, gateway, namespace và các selector theo cụm. Dùng cùng
  tên Application và Helm release. Kiểm tra diff và chạy Sync thủ công.
  Xác minh hook Alembic chạy trước web/worker, sau đó nghiệm thu như trên.
  Mẫu không tự đồng bộ, không tự xóa tài nguyên và chưa bật Ingress.
- integration/test_scale.py dùng schema ngẫu nhiên tạm trên thnm_test và
  xóa đúng schema đó khi kết thúc. Hai cỡ 500 và 1.000 cửa hàng được mô phỏng
  qua ba vòng, 10% mất WAN rồi phục hồi. Kết quả chỉ đo xử lý ứng dụng và DB,
  không đại diện cho ICMP thật, người dùng đồng thời hay năng lực cụm.

## Phase 4 • nghiệm thu chart 1.2

Workflow THNM validation có job kubernetes chạy song song với verify. Cả hai
phải đạt trước bước phát hành thủ công. Mỗi runner tạo cụm K3s 1.32.9 một node
bằng K3d, nạp image thnm:ci trực tiếp vào node và dọn cụm khi kết thúc.
Nhánh feature không phát hành image hay cập nhật cụm của công ty.

### Phạm vi bài kiểm tra

- Namespace thnm-ci áp dụng Pod Security restricted. PostgreSQL và Secret
  tạm thời, không nhập danh sách thật và không cấu hình Telegram.
- Helm chạy hook Alembic, cài ứng dụng, chạy helm test, đổi interval để kiểm tra
  rolling update, chạy lại hook và kiểm tra Service lần nữa. Web giữ
  maxUnavailable=0 và maxSurge=1. Cần dự phòng tài nguyên cho Pod mới.
- Kiểm tra HPA lấy được metrics, PDB cho phép gián đoạn có kiểm soát, hai
  web Pod đọc cùng một tệp, worker hoàn tất vòng đo trống, ping loopback
  hoạt động và NetworkPolicy chặn worker kết nối đến Service web.
- Kiểm tra HTTPS qua Traefik với chứng chỉ tạm có SAN thnm.test. Ingress
  chỉ định tuyến chính xác / và các tiền tố chức năng trong templates/http.yaml.
  /health, /metrics, /docs và /openapi.json không được công bố qua Ingress.
  Khi thêm một nhóm URL, cập nhật cả danh sách tuyến và bài kiểm tra HTTPS.

Có thể chạy lại bằng các lệnh tạo cụm trong .github/workflows/ci.yaml, sau đó
chạy `bash scripts/k3s_smoke.sh`. Script chỉ chấp nhận context k3d-thnm-ci và
tạo namespace mới. Dọn cụm thử bằng `k3d cluster delete thnm-ci`. Không dùng
deploy/ci/values.yaml và deploy/ci/dependencies.yaml làm cấu hình staging thật.
PVC local-path ReadWriteOnce chỉ chia sẻ trên cùng node. Cụm thật cần RWX,
DB bền vững, DNS, TLS và kiểm thử liên node. Bài CI không lắp Prometheus
Operator, không mô phỏng mất node và không đo tải HPA thực tế.

### Sau khi triển khai trên cụm của đơn vị

Chạy từ đúng context, thay namespace và release theo cấu hình đã phê duyệt.

```bash
kubectl config current-context
helm status thnm -n thnm
helm test thnm -n thnm --timeout 2m
kubectl -n thnm get pods -o wide
kubectl -n thnm get endpointslices,pvc,hpa,pdb,networkpolicies
kubectl -n thnm get events --sort-by=.lastTimestamp
```

Pod helm test không nhận Secret. Nó kiểm tra live, ready, trang đăng nhập,
chuyển hướng khi chưa đăng nhập và phản hồi 401 của metrics khi thiếu token.
Nếu namespace chặn egress mặc định, cho phép Pod có nhãn component smoke của
release truy cập DNS và web TCP 8080. Giới hạn quyền tạo Pod trong namespace
vì policy tin cậy nhãn của Pod thử. Nếu test thất bại, đọc log Pod thnm-smoke
trước khi chạy lại. Argo CD bỏ qua Pod kiểm thử, cần nghiệm thu riêng sau Sync.
