# Kiểm tra trước staging • chart 1.1.0

Kiểm tra cục bộ trên Cloud. Chưa triển khai lên cluster hay gửi thông báo thật.

| Kiểm tra | Kết quả |
|---|---|
| Python | 130 bài ứng dụng và 3 bài PostgreSQL đạt. Alembic check đạt |
| 500 và 1.000 cửa hàng | Lần lượt 50 và 100 sự cố mở sau hai vòng lỗi, đóng đủ khi phục hồi |
| Image | Đạt kiểm tra loopback, Dashboard, readiness và metrics khi bỏ mọi capability và dùng root filesystem chỉ đọc |
| Chart | Helm lint, render và schema Kubernetes 1.32 cho tài nguyên chuẩn đạt. Chưa thử CRD trên cụm thật |
| Quan sát | promtool kiểm tra 4 rule mặc định, 5 rule khi bật Blackbox, 10 truy vấn Grafana và kịch bản cảnh báo. Alloy validate đạt |
| CI | actionlint đạt. Chưa xác nhận kết quả workflow trên GitHub |

Bài kiểm thử quy mô dùng ping giả lập, không phản ánh tải mạng hoặc người dùng
đồng thời. Không dùng thời gian chạy các bài này để đặt SLA.

## Chặn phát hành

Image cục bộ có ID sha256:4c38509217caf02e2ca1acbf74f95da2ff999445518b2a25c9e623a6347fd1da.
Base python:3.12-slim-trixie có digest sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14.
Trivy 0.69.3 quét HIGH và CRITICAL. Sau nâng cấp thư viện Python còn
53 phát hiện HIGH trên Debian 13.8 và 0 CRITICAL. Báo cáo chưa chỉ ra
phiên bản đã sửa cho các gói dưới đây. Cần cập nhật image nền và quét lại
theo .github/workflows/ci.yaml trước khi phát hành.

| CVE | Gói Debian |
|---|---|
| CVE-2025-69720 | libncursesw6, libtinfo6, ncurses-base, ncurses-bin |
| CVE-2026-119373 | libsqlite3-0 |
| CVE-2026-119374 | libsqlite3-0 |
| CVE-2026-119379 | libsqlite3-0 |
| CVE-2026-119586 | libsqlite3-0 |
| CVE-2026-146838 | libc-bin, libc6 |
| CVE-2026-154739 | libsqlite3-0 |
| CVE-2026-154740 | libsqlite3-0 |
| CVE-2026-16742 | libsystemd0, libudev1 |
| CVE-2026-54369 | libacl1 |
| CVE-2026-76642 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux |
| CVE-2026-78408 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux |
| CVE-2026-78409 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux |
| CVE-2026-78410 | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux |
| CVE-2026-91094 | dpkg |
| CVE-2026-9538 | perl-base |
