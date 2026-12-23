# Biên bản phiên làm việc TH Network Monitor — Phase 4

Nhánh làm việc là `feature/kubernetes-prometheus`. Khi kết thúc phiên, bộ kiểm thử Kubernetes đã đạt trên CI. Việc triển khai Docker Compose trên máy chủ riêng còn chờ kết nối SSH.

## Kiểm thử Kubernetes

GitHub Actions tạo cụm K3s một node để cài Helm chart, chạy thử, nâng cấp release và kiểm tra lại sau rolling update. Workflow xóa cụm sau khi hoàn tất.

| Hạng mục | Kết quả trên K3s |
| --- | --- |
| Web và worker | Cả hai deployment sẵn sàng sau nâng cấp. Worker ghi nhận chu kỳ giám sát thành công. |
| HPA, PDB và lưu trữ | HPA báo ScalingActive, PDB cho phép gián đoạn và hai web pod đọc được cùng tệp trên volume dùng chung. |
| Phân quyền mạng | NetworkPolicy chặn kết nối từ worker tới dịch vụ web. |
| Ingress | Trang đăng nhập phản hồi qua HTTPS. Các đường dẫn nội bộ, gồm /metrics, trả về 404 qua Ingress. |

Lần chạy trước gặp lỗi kết nối trong Helm smoke test sau nâng cấp. Commit `e957af8` bổ sung thử lại có giới hạn cho lỗi tạm thời. Hai job `verify` và `kubernetes` sau đó đều đạt. [Kết quả GitHub Actions](https://github.com/sangpham98/th-network-monitor/actions/runs/51238834805)

## Quyết định triển khai trên hạ tầng riêng

Chủ dự án chọn Docker Compose trên máy chủ nội bộ, độc lập với Kubernetes API. Stack dự kiến gồm web, worker, PostgreSQL và Prometheus. Cloud Environment đóng vai trò máy quản trị để kết nối SSH qua Tailscale.

## Trạng thái bàn giao

Chủ dự án đã cấu hình xác thực Tailscale cho môi trường. Phiên đang chạy dùng phiên bản cấu hình cũ hơn bản đã xuất bản. Khi kiểm tra, SSH trực tiếp dừng ở bước phân giải tên máy, còn kết nối qua proxy TCP dừng trước bước xác thực SSH. Máy chủ đích chưa được thay đổi trong phiên này.

Các bước còn lại:

1. Khởi tạo tác vụ từ phiên bản Cloud Environment đã xuất bản và xác nhận kết nối SSH qua tailnet.
2. Kiểm tra Docker Compose, cổng và volume hiện có trên máy đích trước khi khởi chạy stack.
3. Kiểm thử đăng nhập web, xác nhận worker hoàn thành một chu kỳ giám sát và kiểm tra target của ứng dụng báo UP trong Prometheus trên máy đích.

[Tài liệu kiến trúc và vận hành](./TH-Network-Monitor-Kien-truc-va-van-hanh.docx)
