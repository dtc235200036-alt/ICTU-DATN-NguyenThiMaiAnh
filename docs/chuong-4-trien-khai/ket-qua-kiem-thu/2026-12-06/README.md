# Chạy lại `verify-all.sh --report` ngày 2026-12-06

Đây là lần chạy lại toàn bộ kiểm thử tự động theo nhận xét lần 1. Các lần chạy trước vẫn được giữ nguyên để so sánh:

- `../2026-10-21/` là lần chạy ngày 21/10;
- thư mục cha là lần chạy ngày 14/10.

Các tệp trong thư mục này là của **lần chạy cuối**, bắt đầu lúc 2026-12-06T15:48:23Z. Lần chạy đó dùng toàn bộ sửa đổi trong ngày.

## Mã nguồn được kiểm thử

Mã nguồn là bản `git archive` của commit `5ab731c`. Trước lần chạy cuối, thư mục làm việc của repo chính (gồm mọi sửa đổi chưa commit) được đồng bộ vào bản sao. Bản sao không phải kho git, vì vậy trường `commit` trong `tong-hop.json` là `?`.

Các sửa đổi chưa commit có trong lần chạy cuối:

- **Sửa lỗi sản phẩm:**
  - `backend/app/services/defense.py`: trang chi tiết hội đồng và danh sách SV đủ điều kiện lọc `loai == BAO_CAO_CUOI` khi lấy phiên bản mới nhất. Trước đây, đề cương ký số cùng số phiên bản lọt vào chỗ báo cáo cuối.
  - `backend/app/services/outlines.py`: lọc tương tự với `LOAI_DE_CUONG` ở danh sách đề cương.
  - `backend/app/services/document_check.py`: tỷ lệ cao nhất theo một nguồn được cộng theo đề tài (`_max_share_by_topic`).
  - `ai-service/app/nlp/normalize.py`, `ai-service/app/nlp/boilerplate.py`: chặn hai kiểu né kiểm tra. Kiểu thứ nhất chèn ký tự vô hình hoặc dùng kiểu bỏ dấu cũ. Kiểu thứ hai giấu cả một đoạn chép sau "Lớp:" hoặc "Đề tài:".
- **Kiểm thử mới:**
  - `backend/tests/test_latest_doc_by_type.py`: hồi quy cho hai lỗi phiên bản ở trên. Cả hai test FAIL trên mã cũ và PASS trên mã đã sửa.
  - `backend/tests/test_share_by_topic.py`
  - `backend/tests/test_password_length.py`
  - ba test mới trong `ai-service/tests/`.
- **Kịch bản kiểm thử:**
  - `deploy/verify-all.sh`: đọc cổng HTTPS từ `HTTPS_PORT` hoặc `BASE_URL`.
  - `tools/check-erd-db.py`: đối chiếu cả `erd.puml` lẫn bộ ERD của chương 3.
  - `deploy/e2e-uc2-5.sh`: luồng duyệt hai cấp.
  - `deploy/e2e-uc1.sh`: bước (i) theo commit `9919a6e`.
  - `tools/demo/kich-ban-anh.json`, `tools/demo/cdp.py`, `tools/demo/chay-kich-ban.py`.
- **Câu chữ giao diện:** `backend/app/services/thresholds.py`, `frontend/src/features/outlines/OutlineReviewPage.tsx`.

Image `api` và `ai` được build lại. Sau đó chạy `deploy/seed-ai.sh` để đánh chỉ mục lại kho theo chuẩn hóa mới (ARCHIVE 301, DOCUMENT 35, TOPIC 7; 2 991 đoạn).

## Môi trường

- Máy phát triển AMD Ryzen 7 7735HS, 16 luồng, 25,9 GiB RAM, Ubuntu 26.04 LTS.
- Stack cô lập: project Compose `ntmac4`, cổng HTTP 18080 và HTTPS 18443 (chỉ bind 127.0.0.1), MySQL 3317. Stack `ntma` chạy song song và không bị đụng tới.
- Dữ liệu hư cấu: 580 SV và 70 GV sinh bằng `gen_seed.py`, kho 300 đề tài, 50 tệp tài liệu. Trạng thái demo dựng bằng `deploy/demo-state.sh`.
- Lệnh: `bash deploy/verify-all.sh --report`. Lần chạy cuối bắt đầu lúc 2026-12-06T15:48:23Z, chạy hết **349 s**, mã thoát 0, **14/14 bước đạt**.

Các lần chạy khác trong ngày:

- **Lần 1:** 13/14. Bước `e2e-uc1` lỗi vì kịch bản cũ, không theo commit `9919a6e`.
- **Lần 2:** bắt đầu 15:10:10Z, 387 s, 14/14. Chưa có các sửa đổi sản phẩm ở trên.
- **Lần 3:** 13/14. Bước NFR-16 lỗi vì lúc chụp ảnh báo cáo, bước `c4-gv-cham-diem` đã lưu thêm điểm, làm hội đồng demo chuyển sang 3/3. Đã xóa điểm đó để trả về trạng thái demo 2/3 rồi chạy lại. Lỗi do dữ liệu, không phải lỗi sản phẩm.

| Tệp | Nội dung |
|---|---|
| `tong-hop.json` | Kết quả từng bước và NFR do `verify-all.sh` sinh |
| `nhat-ky-verify-all.log` | Nhật ký đầy đủ; đường dẫn tạm thay bằng `<ban-sao>`, `<scratch>`, `$TMP` |
| `04-hieu-nang-va-bao-mat.md` | Báo cáo `ai-nfr.sh` (NFR-07..11 theo mã của `verify-all`) |
| `pytest-backend.txt`, `pytest-ai.txt` | Danh sách đầy đủ từng test kèm kết quả (`pytest -v -rA`) |

## Kết quả từng bước

| # | Bước | 21/10 | 06/12 lần 2 (15:10Z) | 06/12 lần cuối (15:48Z) |
|---:|---|---|---|---|
| 1 | Tình trạng stack | FAIL (8/9) | OK (9) | OK (9), 0,4 s |
| 2 | Dữ liệu thử nghiệm | OK (3) | OK (3) | OK (3), 0,8 s |
| 3 | Smoke test HTTPS | OK (26) | OK (26) | OK (26), 4,8 s |
| 4 | Pytest Web API | 67 passed | 96 passed, 1 xfailed | **100 passed, 1 xfailed**, 36,9 s |
| 5 | Pytest dịch vụ AI | 8 passed | 32 passed | **35 passed**, 4,9 s |
| 6 | E2E UC1 | OK (15) | OK (15) | OK (15), 6,9 s |
| 7 | E2E UC2–UC5 | FAIL (11) | OK (79) | OK (79), 20,6 s |
| 8 | E2E dịch vụ AI | OK (31) | OK (34) | OK (34), 39,2 s |
| 9 | NFR dịch vụ AI | OK (5) | OK (5) | OK (5), 126,7 s |
| 10 | NFR hệ thống | OK (14) | OK (14) | OK (14), 11,6 s |
| 11 | Đối chiếu ERD | FAIL | OK (2) | OK (2), 0,2 s |
| 12 | Không còn dữ liệu kiểm thử | OK (3) | OK (3) | OK (3), 0,4 s |
| 13 | NFR-16 (Chrome 1440 px) | FAIL | OK (27; 25/25 màn hình) | OK (27; 25/25 màn hình), 92,9 s |
| 14 | Trạng thái demo không đổi | OK (1) | OK (1) | OK (1), 0,8 s |
| | **Tổng** | 10/14, 430 s | 14/14, 387 s | **14/14, 349 s** |

Test bị đánh dấu xfail là `test_password_length.py::test_create_account_password_128_chars_nfr01`. NFR-01 ghi mật khẩu dài 8–128 ký tự, còn Web API từ chối mật khẩu dài hơn 72 byte vì giới hạn của bcrypt.

Sau khi sửa chuẩn hóa, kết quả nghiệp vụ của dịch vụ AI không đổi so với lần 2 (e2e-ai):

- P01-B chép nguyên văn: 50,3 %, 7 đoạn;
- P21-B không liên quan: 5,43 % / 1,51 %, dưới ngưỡng;
- NFC và NFD cho cùng kết quả: 81,92 %.

## Số đo NFR

Mã NFR trong `verify-all.sh` lệch với chương 2 của báo cáo. Bảng dưới ghi theo mã của báo cáo, mã của `verify-all` ở cột thứ hai.

| Báo cáo | `verify-all` | 21/10 | 06/12 lần 2 | 06/12 lần cuối |
|---|---|---|---|---|
| NFR-09: kiểm tra tên ≤ 5 s | NFR-08 | Trực tiếp: P95 0,063 s. HTTPS: P50 0,090 / P95 0,113 / max 0,139 s | Trực tiếp: P95 0,074 s. HTTPS: P50 0,074 / P95 0,082 / max 0,083 s | Trực tiếp: P95 0,062 s. HTTPS (n = 20): P50 0,068 / P95 0,082 / max 0,096 s |
| NFR-10: 20 đề cương, P95 ≤ 30 s | NFR-09 | P50 1,98 / P95 4,94 / max 6,01 s | P50 1,69 / P95 4,13 / max 4,14 s | P50 1,69 / P95 4,15 / max 4,15 s; 20/20 Hoàn tất |
| NFR-10: báo cáo dài 350 000 ký tự | `tai_lieu_dai` | 65,57 s | 60,71 s | 58,38 s (2 333 đoạn), timeout 111,5 s; kiểm tra tên chen giữa 564–1 021 ms |
| NFR-11: API nộp ≤ 2 s | NFR-10 | max 0,091 s | P95 0,082 / max 0,181 s | P95 0,072 / max 0,090 s |
| NFR-12: tra cứu ≤ 1 s | NFR-12 | Kho P95 0,025 s; đề tài P95 0,018 s | Kho P95 0,016 s; đề tài P95 0,018 s | Kho P95 0,015 s; đề tài P95 0,017 s |
| NFR-13: ingest = 1 lần encode | NFR-11 | +1 | +1 | +1 |
| NFR-14: utf8mb4 và NFC | NFR-13, NFR-14 | 73 cột / 27 bảng | 74 cột / 27 bảng; NFC = NFD | 74 cột / 27 bảng, 0 sai collation; NFC = NFD (81,92 %) |
| NFR-16: 1440 px | NFR-16 | Lấy lại số của 14/10 vì bước đo lỗi | 25/25 | 25/25 màn hình, `scrollWidth` lớn nhất 1440 px |
| Bộ nhớ đỉnh container AI | `ai_mem_mb` | 1 364 MiB | 1 196 MiB | 896 MiB / 2 048 MiB, không OOM |

Mọi chỉ tiêu đều đạt. Chênh lệch giữa các lần chạy nằm trong dao động đo, và các chỉ tiêu còn rất xa ngưỡng. Bộ nhớ đỉnh thấp hơn ở lần cuối, có thể vì container AI vừa được tạo lại ngay trước lần chạy.

Phép đo bổ sung với 80 truy vấn tên đề tài qua HTTPS nằm ở mục *Đo lại hiệu năng* của `../bang-ca-kiem-thu.md`, kèm câu lệnh.
