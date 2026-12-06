# Bảng ca kiểm thử chức năng

Chạy ngày 06/12/2026 trên một stack Docker Compose riêng (project `ntmac4`, cổng 18080/18443) dựng từ nhánh `sua-theo-nhan-xet-1` đã gộp các sửa tay trên máy chủ, liệt kê trong [2026-12-06-gop-may-chu/README.md](2026-12-06-gop-may-chu/README.md) (lần chạy trước trong ngày: [2026-12-06/](2026-12-06/README.md)). Dữ liệu là dữ liệu hư cấu sinh bởi `seed-data/gen_seed.py`.

Mỗi ca dưới đây ứng với một kiểm tra tự động có thật trong mã nguồn. Cột **Nguồn** chỉ đúng nơi đặt kiểm tra đó:

- `tệp::hàm` là một test pytest, trong `backend/tests/` hoặc `ai-service/tests/`;
- `script:dòng` là dòng `ok "…"` của một script E2E trong `deploy/`.

Cột **Kết quả thực tế** lấy từ lần chạy `bash deploy/verify-all.sh --report` ngày 06/12/2026, lần chạy cuối bắt đầu 16:47:06Z, đạt 14/14 bước trong 260 giây, và từ danh sách pytest đầy đủ (103 ca Web API, 36 ca dịch vụ AI) trong [2026-12-06-gop-may-chu/pytest-backend.txt](2026-12-06-gop-may-chu/pytest-backend.txt) và [2026-12-06-gop-may-chu/pytest-ai.txt](2026-12-06-gop-may-chu/pytest-ai.txt).

| Mã ca | UC | Mô tả | Dữ liệu vào | Kết quả mong đợi | Kết quả thực tế | Nguồn |
|---|---|---|---|---|---|---|
| TC01 | UC0.1 | Đăng nhập bằng mã đăng nhập hoặc email | Mã `GV0xx`/email + mật khẩu đúng; sau đó mật khẩu sai | 200, có access token và cookie refresh; mật khẩu sai trả 401 | Đạt | `test_auth.py::test_login_by_code_and_email_sets_refresh_cookie` |
| TC02 | UC0.1 | Tài khoản bị khóa không đăng nhập được | Bộ môn khóa tài khoản rồi mở khóa | Khi khóa: login 401, refresh 401. Khi mở khóa: login 200 | Đạt | `test_auth.py::test_locked_account_cannot_login_or_refresh`, `test_accounts_rbac.py::test_bomon_lock_blocks_login_and_unlock_restores_it` |
| TC03 | UC0.2 | Độ dài mật khẩu khi tạo hoặc đổi (NFR-01) | Mật khẩu ASCII dài 7, 8, 72, 73, 128 và 129 ký tự | 7, 73, 128 và 129 trả 422 (NFR-01: 8 ký tự đến 72 byte). 8 và 72 trả 201 (tạo) hoặc 200 (đổi), và đăng nhập được bằng mật khẩu mới | Đạt | `test_password_length.py::test_create_account_password_length`, `::test_update_account_password_length`, `::test_create_account_password_over_72_bytes_nfr01` |
| TC04 | UC0.2 | Chỉ Bộ môn quản lý tài khoản | SV và GV gọi mọi endpoint `/api/accounts` | 403 trên mọi endpoint | Đạt | `test_accounts_rbac.py::test_non_bomon_gets_403_on_every_account_endpoint` |
| TC05 | UC0.2 | Import sinh viên | Dán danh sách SV, có cả SV đã tồn tại | SV mới được thêm, SV đã có được bỏ qua; SV hoặc GV gọi chức năng thì nhận 403 | Đạt | `test_student_import.py::test_import_adds_new_students_and_skips_existing`, `::test_import_students_requires_bomon_and_password` |
| TC06 | UC0.4 | Cấu hình ngưỡng trùng lặp | Ngưỡng ngoài khoảng 0–100; thiếu ngưỡng tổng; SV hoặc GV gọi chức năng | 422 và không dòng nào bị đổi; 403. Lần kiểm tra sau dùng ngưỡng mới, kết quả cũ giữ ngưỡng lúc kiểm tra | Đạt | `test_thresholds.py::test_thresholds_rbac_validation_and_next_check` |
| TC07 | UC0.6 | Kiểm tra trùng tên đề tài với kho thật (SC1, SC2) | Tên đề tài diễn đạt lại; tên cùng lĩnh vực nhưng khác ý; dạng NFC và NFD | Tên diễn đạt lại có top-1 là đúng đồ án trong kho; tên cùng lĩnh vực không có kết quả vượt ngưỡng; NFC và NFD cho cùng kết quả | Đạt | `deploy/e2e-ai.sh:319`, `:323` |
| TC08 | UC0.6 | Ngưỡng tên đề tài có hiệu lực ngay | Bộ môn đặt ngưỡng tên 99,99% rồi khôi phục | Khi 99,99% không còn cảnh báo; khôi phục thì cảnh báo trở lại | Đạt | `deploy/e2e-ai.sh:366`, `:376` |
| TC09 | UC0.7 | Kiểm tra trùng lặp tài liệu, bài chép nguyên văn (SC3) | Đề cương chép nguyên văn đồ án P0x trong kho | Kết quả Hoàn tất, nguồn đúng đồ án P0x, đoạn nộp hiển thị cạnh đoạn nguồn, không có đoạn khuôn mẫu | Đạt | `deploy/e2e-ai.sh:586`, `:606` |
| TC10 | UC0.7 | Tài liệu không liên quan và tổng của nhiều nguồn | Bài không liên quan; bài ghép từ nhiều đồ án, mỗi nguồn dưới ngưỡng | Bài không liên quan dưới ngưỡng, không cảnh báo. Bài ghép bị cảnh báo vì tỷ lệ tổng vượt ngưỡng tổng | Đạt | `deploy/e2e-ai.sh:615`, `:658`; `test_ai_document_flow.py::test_total_of_many_sources_exceeds_threshold` |
| TC11 | UC0.7 | Kiểm tra tệp tải lên (`/kiem-tra-dao-van`) | PDF có chữ, PDF không có chữ, nhiều lượt kiểm tra cùng lúc | Có kết quả kiểm tra; PDF không chữ báo lỗi ngay; vượt số lượt đang chạy trả 429; người khác không xem được kết quả | Đạt | `test_upload_checks.py::test_upload_check_flow`, `::test_upload_check_limits_running_checks` |
| TC12 | UC1.1 | GVHD giao đề tài, đề tài ở trạng thái Đã phân công ngay | GV030 giao đề tài cho SV trong lớp hướng dẫn | 201, trạng thái Đã phân công, có lưu kết quả kiểm tra tên, SV nhận thông báo | Đạt | `test_topic_assign.py::test_gv_assigns_topic_directly_and_student_is_notified`; `deploy/e2e-uc1.sh` bước (f) |
| TC13 | UC1.1 A2 | Lưu nháp rồi gửi | GVHD lưu nháp rồi gửi | SV không thấy bản nháp; sau khi gửi, đề tài Đã phân công và SV nhận thông báo | Đạt | `test_topic_assign.py::test_gv_draft_is_hidden_from_student_then_submit_assigns`; `deploy/e2e-uc1.sh` bước (g) |
| TC14 | UC1.1 E2 | SV không thuộc lớp hướng dẫn hoặc đã có đề tài; hai yêu cầu giao đồng thời | Giao cho SV lớp khác; giao lần hai; hai request song song | 409. Với hai request song song: đúng một request 201, request còn lại 409, CSDL chỉ có một đề tài đang hoạt động | Đạt | `test_topic_assign.py::test_sinh_vien_id_required_and_must_be_my_student`, `::test_concurrent_assign_one_active_topic_per_student` |
| TC15 | UC1.1 E3 | SV hoặc Bộ môn gọi chức năng tạo, sửa, giao đề tài | Các route ghi `/api/topics` | 403; các route đăng ký và duyệt đề tài cũ trả 404 | Đạt | `test_topic_assign.py::test_sv_and_bomon_cannot_create_edit_submit_or_check_title`, `::test_registration_and_approval_routes_are_gone` |
| TC16 | UC1.1 A4 | Bộ môn import đề tài | Các dòng gồm mã SV, mã GV, tên đề tài và mã định hướng; có dòng trùng | Dòng hợp lệ được giao, dòng đã có được bỏ qua; đợt đã đóng hoặc người gọi không phải Bộ môn thì bị từ chối | Đạt | `test_topic_import.py::test_import_assigns_advisor_and_topic_skips_existing`, `::test_import_requires_bomon_and_open_cohort` |
| TC17 | UC1.1 A5, E4 | Thu hồi đề tài | GVHD hoặc Bộ môn thu hồi đề tài; thu hồi sau khi SV đã nộp đề cương; đợt đã đóng | Đề tài trở về Nháp và SV được giao đề tài khác; 409 sau khi đã nộp đề cương hoặc khi đợt đóng | Đạt | `test_topic_withdraw.py::test_gvhd_withdraws_then_edits_and_reassigns`, `::test_cannot_withdraw_after_outline_or_when_cohort_closed` |
| TC18 | FR-DT-03 | Đổi GVHD của SV đã có đề tài Đã phân công | Gỡ GVHD (null); đổi GV030 sang GV024 | Gỡ GVHD trả 409; đổi trả 200 và đề tài chuyển theo GVHD mới | Đạt | `deploy/e2e-uc1.sh:246`; `test_assignments.py::test_reassign_detaches_draft_and_blocks_assigned` |
| TC19 | UC2.1 E1 | Tệp đề cương không hợp lệ | ZIP đổi đuôi thành .docx; GIF đổi đuôi thành .pdf; PDF 20 MB + 1 byte; tệp .txt | 422, không tạo phiên bản, không ghi tệp lên đĩa | Đạt | `test_outline_flow.py::test_upload_rejected_before_any_version`; `deploy/e2e-uc2-5.sh:436` |
| TC20 | UC2.1 E2, UC2.2 E1–E2 | Máy trạng thái đề cương | Nộp lại khi đang Chờ duyệt; yêu cầu sửa không kèm nhận xét; duyệt id của phiên bản cũ; duyệt lần hai | Lần lượt 409, 422, 409, 409; mỗi phiên bản giữ kết quả kiểm tra và lượt duyệt riêng | Đạt | `test_outline_flow.py::test_outline_state_machine_one_way` |
| TC21 | UC2.1 E3 | Dịch vụ AI lỗi hoặc không trích được văn bản | AI ném lỗi; DOCX hỏng; một kiểm tra bị treo quá 10 phút | Trạng thái kiểm tra là Lỗi, quy trình duyệt không bị chặn; kiểm tra lại tệp không trích được chữ trả 409 | Đạt | `test_outline_flow.py::test_background_check_always_terminates` |
| TC22 | UC2.2 E3 | Phạm vi truy cập đề cương | SV khác, GV không liên quan, Bộ môn | SV khác và GV không liên quan nhận 403; Bộ môn xem được nhưng không duyệt được (403) | Đạt | `test_outline_flow.py::test_outline_access_is_scoped`; `deploy/e2e-uc2-5.sh:443`, `:450` |
| TC23 | UC2.3 E1, E2 | Nộp lên Bộ môn khi định hướng trong tên tệp sai | Tên tệp ghi định hướng H99 trong khi đề tài là H01 | Nộp lên Bộ môn trả 409 "Định hướng"; đổi tên theo mẫu cũng trả 409 | Đạt | `test_outline_bo_mon.py::test_forward_blocked_by_dinh_huong_mismatch`; `deploy/e2e-uc2-5.sh:374` |
| TC24 | UC2.3 A1 | Tên tệp sai họ tên, GVHD đổi tên theo mẫu | Tên tệp viết không dấu | Nộp lên trả 409 "Tên file"; đổi tên trả 200 và tên mới đúng mẫu `H01.MSSV.Họ tên.Lớp.pdf`; sau đó nộp lên được | Đạt | `test_outline_bo_mon.py::test_forward_blocked_by_wrong_file_name`, `::test_gv_renames_file_to_template`; `deploy/e2e-uc2-5.sh:387`, `:391` |
| TC25 | UC2.2 A2 | GVHD trả lại đề cương đã duyệt nhưng chưa nộp Bộ môn | Đề cương đang ở trạng thái GVHD đã duyệt | Chuyển về Yêu cầu sửa | Đạt | `test_outline_bo_mon.py::test_gv_returns_approved_outline_with_wrong_name`; `deploy/e2e-uc2-5.sh:380` |
| TC26 | UC2.4 A1, E2 | Bộ môn trả lại đề cương | Nhận xét rỗng; nhận xét có nội dung | Nhận xét rỗng trả 422; có nhận xét thì chuyển Yêu cầu sửa và gửi thông báo `DE_CUONG_BO_MON_TRA_LAI`; SV nộp lại thì quay về chờ GVHD | Đạt | `test_outline_bo_mon.py::test_bo_mon_return_then_resubmit`; `deploy/e2e-uc2-5.sh:403` |
| TC27 | UC2.4, E1 | Bộ môn phê duyệt bằng bản đã ký | GVHD gọi chức năng phê duyệt; Bộ môn tải DOCX; Bộ môn tải PDF | GVHD nhận 403; DOCX trả 422; PDF thì Đã duyệt và có thông báo; ZIP thư mục đã ký chứa đúng tệp | Đạt | `test_outline_bo_mon.py::test_two_level_flow_and_signed_folder`; `deploy/e2e-uc2-5.sh:415`, `:424` |
| TC28 | UC3.1–3.3 | Mốc tiến độ, nộp báo cáo, nhận xét | Mốc có hạn hôm qua và tuần sau; hạn trước ngày mở đợt; nộp lại sau khi đã có nhận xét | Mốc hôm qua bị đánh dấu Trễ mốc; hạn sai trả 422; nộp lại trả 409; GV không phải GVHD nhận xét thì 403 | Đạt | `test_progress_flow.py::test_milestones_and_late_flags`, `::test_report_resubmit_and_review_scope`; `deploy/e2e-uc2-5.sh:507`, `:525`, `:539` |
| TC29 | UC4.1 | Điều kiện nộp báo cáo cuối | Đề cương chưa Đã duyệt; nộp lại sau khi đã xếp lịch | 409 trong cả hai trường hợp; GV hoặc Bộ môn nộp thì 403 | Đạt | `test_defense_flow.py::test_final_report_gate`; `deploy/e2e-uc2-5.sh:683` |
| TC30 | UC4.2 E1, E2 | Ràng buộc hội đồng | Hội đồng 2 thành viên; 2 chủ tịch; một GV xuất hiện hai lần; hội đồng chứa GVHD của SV | 422, 422, 422; xếp SV vào hội đồng chứa GVHD của mình trả 409 | Đạt | `test_defense_flow.py::test_committee_rules`; `deploy/e2e-uc2-5.sh:654` |
| TC31 | UC4.3 E1–E4 | Chấm điểm | GV ngoài hội đồng; điểm 10,5 và 8,25; hội đồng có ngày bảo vệ là ngày mai | GV ngoài hội đồng 403; điểm sai 422; chấm trước ngày bảo vệ 409 | Đạt | `test_defense_flow.py::test_scoring_is_committee_scoped_and_finalize_is_one_way`; `deploy/e2e-uc2-5.sh:699` |
| TC32 | UC4.4, UC5.2 | Chốt kết quả và lưu kho | Chốt khi mới 2/3 thành viên chấm; chốt khi đủ 3/3; chốt lại; sửa điểm sau khi chốt | 409 "2/3"; 200 với điểm TB 8,5 và bản ghi kho DA_INDEX; chốt lại và sửa điểm sau chốt trả 409 | Đạt | `deploy/e2e-uc2-5.sh:720`, `:734`, `:749`, `:759` |
| TC33 | UC5.1, UC5.3 | Tra cứu và quản lý kho | SV tra cứu; Bộ môn sửa từ khóa; AI lỗi khi index lại | SV không thấy điểm của SV khác; bản ghi được index lại; khi AI lỗi bản ghi là Chưa index, sau đó reindex trả 202 và chuyển Đã index | Đạt | `deploy/e2e-uc2-5.sh:771`; `test_archive.py::test_csv_import_partial_success_search_and_reindex` |
| TC34 | UC5.4 | Nhập đồ án khóa cũ từ CSV | CSV 3 dòng, có 1 dòng thiếu tên đề tài | 2 dòng thành công, dòng lỗi báo lý do; SV hoặc GV gọi chức năng thì 403 | Đạt | `test_archive.py::test_csv_import_partial_success_search_and_reindex`, `::test_archive_writes_are_bomon_only` |
| TC35 | UC0.5 | Thông báo là riêng tư | SV đánh dấu đã đọc thông báo của SV khác | 404, số thông báo chưa đọc không đổi | Đạt | `test_notifications.py::test_notifications_are_private_and_follow_state_changes` |
| TC36 | UC4.2, UC2.2 | Phiên bản mới nhất được tính theo từng loại tài liệu | Báo cáo cuối v1 và đề cương ký số v1 của cùng đề tài; đề cương v1 và bản ký số v1 cùng `de_cuong_id` | Trang hội đồng và danh sách SV đủ điều kiện trả báo cáo cuối, có kết quả kiểm tra; danh sách đề cương trả đề cương, có kết quả kiểm tra | Đạt. Cả hai test FAIL trên mã trước khi sửa | `test_latest_doc_by_type.py::test_committee_and_eligible_list_return_final_report_not_signed_outline`, `::test_outline_list_returns_outline_not_signed_copy` |

Ghi chú về TC03: NFR-01 trong báo cáo đã được sửa thành "8 ký tự đến 72 byte" cho khớp giới hạn đầu vào của bcrypt (`_check_mat_khau_byte_length` trong `backend/app/schemas/`); ca 128 ký tự nay kiểm tra việc từ chối (422) thay cho `xfail`. Chạy lại `test_password_length.py` trên `ntmac4` ngày 06/12/2026: 11 passed.

## Luồng ngoại lệ chưa có ca kiểm thử tự động

- **UC1.1 E1:** chưa có test chứng minh việc giao đề tài vẫn thành công khi dịch vụ AI không phản hồi. Hiện chỉ có:
  - test `AiClientHttp` ném `AiServiceError` khi timeout (`test_ai_client_http.py`);
  - mã `title_check.kiem_tra_ten` trả `LOI` khi gặp lỗi.

  Còn thiếu một test API giao đề tài với AI lỗi.
- **UC1.1 E2:**
  - Chưa có test GVHD giao đề tài trực tiếp khi đợt đã đóng. Chỉ luồng import có test đợt đóng (`test_topic_import.py`).
  - Chưa có test giao đề tài với định hướng đã ngừng sử dụng. Chỉ có test với id định hướng không tồn tại, trả 422.
- **UC2.1 E2:** chưa có test hai lần nộp đề cương đồng thời. Kiểm thử đồng thời hiện chỉ có cho việc giao đề tài.
- **UC2.3 E3:** chưa có test riêng cho việc nộp lên Bộ môn khi GVHD chưa duyệt hoặc khi đề cương đã được nộp rồi. Có test Bộ môn phê duyệt khi GVHD chưa nộp lên, trả lỗi (`test_two_level_flow_and_signed_folder`).
- **UC4.2 E1:** chưa có test cho các trường hợp sau. Có test hội đồng 2 thành viên, 2 chủ tịch và GV lặp lại.
  - hội đồng hơn 5 thành viên;
  - hội đồng có hơn một thư ký;
  - hội đồng có giảng viên bị khóa.
- **UC4.2 E3:** chưa có test xếp lịch cho SV chưa đủ điều kiện. Có test SV đã thuộc hội đồng khác, trả 409.
- **UC4.2 E4:** chưa có test xóa hội đồng còn SV. Có test sửa hội đồng đã có điểm, trả 409.
- **UC4.4 E3:** chưa có test cho trường hợp đề tài đã có trong kho thì không tạo bản ghi thứ hai.
- **UC4.4 E4:** chưa có test cho trường hợp AI lỗi đúng lúc chốt kết quả. Có test AI lỗi khi Bộ môn sửa bản ghi kho, khi đó bản ghi là Chưa index (`test_archive.py`).

## Danh sách pytest đầy đủ

- [2026-12-06/pytest-backend.txt](2026-12-06/pytest-backend.txt): `uv --directory backend run pytest -v -rA`.
- [2026-12-06/pytest-ai.txt](2026-12-06/pytest-ai.txt): `uv --directory ai-service run pytest -v -rA`.

## Đo lại hiệu năng ngày 06/12/2026 (cho Bảng 4.8 / NFR)

Số đo lấy từ lần chạy cuối (16:47:06Z), trên mã đã gộp các sửa tay từ máy chủ; stack được dựng mới và nạp kho lại từ đầu. Môi trường đo:

- stack `ntmac4` trên máy phát triển: AMD Ryzen 7 7735HS, 16 luồng, 25,9 GiB RAM, Ubuntu 26.04;
- kho gồm 300 vector tiêu đề và 2 208 đoạn tài liệu;
- mô hình `bkai-foundation-models/vietnamese-bi-encoder`, chạy trên CPU;
- thời gian đo bằng `curl time_total` từ chính máy chủ.

Trước mỗi lệnh cần nạp biến môi trường của stack:

```bash
source ntmac4-2026-12/stack-env.sh
cd $L
```

`stack-env.sh` đặt `COMPOSE_PROJECT_NAME=ntmac4` và `HTTPS_PORT=18443`.

Mã NFR dưới đây dùng theo chương 2 của báo cáo. Trong `verify-all.sh` cùng chỉ tiêu mang mã khác, ghi trong ngoặc.

| Chỉ tiêu | Lệnh | n | Kết quả | Ngưỡng |
|---|---|---:|---|---|
| NFR-09: kiểm tra tên đề tài, gọi thẳng dịch vụ AI trong mạng nội bộ (`verify-all` NFR-08) | `bash deploy/ai-nfr.sh` (bước 9 của `verify-all.sh`) | 20 | P50 0,049 s; P95 0,057 s; max 0,064 s | P95 ≤ 5 s |
| NFR-09: kiểm tra tên đề tài qua Apache HTTPS → Web API → AI (`verify-all` NFR-08) | `bash deploy/nfr-he-thong.sh` (bước 10) | 20 | P50 0,071 s; P95 0,082 s; max 0,083 s; 0 lỗi | P95 ≤ 5 s |
| NFR-09: như trên, đủ 80 truy vấn trong `seed-data/truy-van-ten-de-tai.csv`, đo hai lượt | vòng `curl` ở cuối mục này | 80 × 2 | Lượt 1: P50 0,066 s; P95 0,081 s; max 0,093 s. Lượt 2: P50 0,065 s; P95 0,077 s; max 0,084 s. 0 lỗi | P95 ≤ 5 s |
| NFR-10: nộp đề cương đến khi kiểm tra Hoàn tất, qua HTTPS (`verify-all` NFR-09) | `bash deploy/ai-nfr.sh` | 20 tệp | P50 1,70 s; P95 4,14 s; max 4,15 s; 20/20 Hoàn tất | P95 ≤ 30 s |
| NFR-10: báo cáo dài 350 000 ký tự (2 336 đoạn) | `bash deploy/ai-nfr.sh` | 1 | 57,91 s, trong timeout 111,5 s của Web API. Năm lần kiểm tra tên chen giữa mất 146–760 ms | hoàn tất trong timeout; kiểm tra tên < 4 s |
| NFR-11: API nộp trả 202 (`verify-all` NFR-10) | `bash deploy/ai-nfr.sh` | 20 | P95 0,078 s; max 0,078 s | ≤ 2 s |
| NFR-12: tra cứu kho / danh sách đề tài | `bash deploy/nfr-he-thong.sh` | 20 + 20 | Kho: P95 0,021 s, max 0,024 s. Đề tài: P95 0,018 s, max 0,018 s | P95 ≤ 1 s |
| NFR-13: thêm 1 bản ghi kho thì mã hóa đúng 1 lần (`verify-all` NFR-11) | `bash deploy/ai-nfr.sh` | 1 | `encode_calls` tăng 1 | +1 |
| Bộ nhớ đỉnh của container AI trong vòng đo NFR-10 | `bash deploy/ai-nfr.sh` | — | 766 MiB / giới hạn 2 048 MiB, không bị OOM | ≤ 2 048 MiB |

Vòng `curl` đo 80 truy vấn:

```bash
TOKEN="$(bash deploy/api-login.sh GV011)"
python3 -c 'import csv,json
for r in csv.DictReader(open("seed-data/truy-van-ten-de-tai.csv",encoding="utf-8-sig")): print(json.dumps({"ten_de_tai":r["ten_truy_van"]},ensure_ascii=False))' |
while IFS= read -r body; do
  curl -sk -o /dev/null -w '%{http_code} %{time_total}\n' -X POST "https://localhost:${HTTPS_PORT}/api/topics/check-title" \
    -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' --data-binary "$body"
done | python3 -c '
import math,sys
rows=[l.split() for l in sys.stdin if l.strip()]; xs=sorted(float(t) for _,t in rows)
bad=sum(1 for c,_ in rows if c!="200"); p=lambda q: xs[max(0,math.ceil(q*len(xs))-1)]
print(f"n={len(xs)} loi={bad} P50={p(.5):.3f} P95={p(.95):.3f} max={xs[-1]:.3f}")'
```

P95 lấy giá trị ở hạng ⌈0,95·n⌉, giống `p95_of` trong `deploy/nfr-he-thong.sh`. Các số này đo trên máy phát triển, không phải máy chủ triển khai.
