# Chạy lại `verify-all.sh --report` sau khi gộp mã từ máy chủ (2026-12-06)

Đây là lần chạy cuối của ngày 06/12, bắt đầu lúc 2026-12-06T16:47:06Z. Kết quả: 14/14 bước đạt trong 260 giây, gồm 103 ca pytest Web API và 36 ca pytest dịch vụ AI. Lần chạy trước trong ngày nằm ở `../2026-12-06/` và được giữ nguyên để so sánh.

## Mã nguồn được kiểm thử

Mã là nhánh `sua-theo-nhan-xet-1`, đã gộp thêm 18 tệp sửa tay trên máy chủ Minh ngày 27/11. Các sửa đó trước đây chưa có trong repo. Thư mục làm việc được đồng bộ vào bản sao `ntmac4`, và bản sao này không phải kho git, vì vậy trường `commit` trong `tong-hop.json` là `?`. Stack được dựng mới hoàn toàn: tải mô hình, chạy seed rồi `deploy/seed-ai.sh`. Kho gồm 300 vector tiêu đề và 2 208 đoạn tài liệu.

Phần gộp từ máy chủ gồm:

- **Đăng nhập và phiên:**
  - chặn đăng nhập sai theo tài khoản (không chỉ theo mã đăng nhập);
  - chặn theo IP sau 25 lần sai trong 15 phút;
  - so mã đăng nhập không phân biệt dấu;
  - endpoint `POST /api/auth/change-password`;
  - đăng xuất chỉ thu hồi phiên khi refresh token đúng phiên bản;
  - Bộ môn đặt lại mật khẩu hoặc khóa tài khoản thì token cũ mất hiệu lực.
- **Tài liệu API:** ẩn `/api/docs` và `/api/openapi.json` khi `APP_ENV=production`.
- **Tệp tải lên:**
  - chỉ trích xuất tối đa 300 trang PDF hoặc 900 000 ký tự;
  - tệp mô tả đề tài, tệp mô tả định hướng và bản đề cương ký số không cần trích xuất văn bản;
  - ZIP đề cương ký số ghi ra tệp tạm thay vì giữ trong RAM.
- **Dịch vụ AI:**
  - `normalize.py` bỏ mọi ký tự định dạng vô hình (Cf) và đổi chữ Cyrillic đồng hình về chữ Latin. Phần quy đổi kiểu dấu thanh (hóa/hoá) của nhánh vẫn được giữ.
  - `pipeline.py` gộp tỷ lệ, chuỗi câu ngữ nghĩa và đoạn trùng theo nhóm đề tài (mọi phiên bản của một đề tài).
  - `boilerplate.py` chỉ bỏ dòng "Đề tài:" ở phần đầu tài liệu.
- **Các sửa nhỏ khác:**
  - lọc đề tài chưa có sinh viên ở danh sách đề cương và trang tổng quan GV;
  - cột `noi_dung_trich_xuat` nạp trễ (`deferred`).
- **Compose:**
  - `SEED_ON_START` mặc định `false`;
  - healthcheck api thưa hơn;
  - giới hạn log;
  - Apache `mem_limit: 256m`.

  Mạng `proxy_edge` của máy chủ được tách ra `deploy/docker-compose.override.yml`. Tệp này chỉ có trên máy chủ và không đưa vào repo, nên `docker compose` trên máy khác không cần mạng ngoài.

## Kiểm thử mới

- `backend/tests/test_auth_hardening.py`: kiểm tra đổi mật khẩu (sai mật khẩu cũ, trùng mật khẩu cũ, quá 72 byte, token cũ mất hiệu lực) và bộ đếm đăng nhập sai (bỏ dấu, theo tài khoản, theo IP).
- `ai-service/tests/test_fingerprint.py::test_cyrillic_homoglyphs_do_not_break_fingerprint`.

## Tệp

| Tệp | Nội dung |
|---|---|
| `tong-hop.json` | kết quả từng bước và số đo NFR |
| `nhat-ky-verify-all.log` | nhật ký đầy đủ |
| `04-hieu-nang-va-bao-mat.md` | số đo hiệu năng và bảo mật dịch vụ AI |
| `pytest-backend.txt`, `pytest-ai.txt` | danh sách test (`pytest -v`) |
