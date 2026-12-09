# Hệ thống quản lý đồ án sinh viên Khoa Công nghệ thông tin – ICTU

Hệ thống web hỗ trợ Khoa Công nghệ thông tin, Trường Đại học Công nghệ Thông tin và Truyền thông, quản lý toàn bộ một đợt đồ án/khóa luận tốt nghiệp. Quy trình được quản lý từ khâu phân công giảng viên hướng dẫn, giao đề tài, duyệt đề cương, theo dõi tiến độ đến bảo vệ và lưu kho.

Hệ thống có dịch vụ AI kiểm tra trùng lặp chạy ngay trên máy chủ của Khoa. Khi giảng viên giao đề tài hoặc sinh viên nộp đề cương, báo cáo, dịch vụ này so sánh với kho đồ án đã có và cảnh báo nếu trùng. Việc kiểm tra này chỉ bổ sung, không thay thế bước kiểm tra Turnitin theo quy định của trường.

Đây là sản phẩm của khóa luận tốt nghiệp *"Phát triển hệ thống quản lý đồ án sinh viên Khoa Công nghệ thông tin – Trường Đại học Công nghệ Thông tin và Truyền thông"*. Sinh viên thực hiện: Nguyễn Thị Mai Anh. Giảng viên hướng dẫn: TS. Hà Thị Thanh.

## Chức năng chính

Hệ thống có ba vai trò: **Sinh viên**, **Giảng viên** (hướng dẫn và thành viên hội đồng) và **Bộ môn**.

- **Quản trị đợt đồ án:** Bộ môn quản lý những việc sau.
  - Tài khoản, gồm cả nhập danh sách từ tệp.
  - Đợt đồ án và định hướng đề tài.
  - Phân công giảng viên hướng dẫn.
  - Ngưỡng cảnh báo trùng lặp.
- **Đề tài:** giảng viên tạo và giao đề tài cho sinh viên mình hướng dẫn. Tên đề tài được kiểm tra trùng ngay lúc giao.
- **Đề cương:** sinh viên nộp đề cương (DOCX/PDF), hệ thống kiểm tra tên tệp theo quy tắc của Khoa. Đề cương được duyệt hai cấp:
  1. Giảng viên hướng dẫn duyệt nội dung.
  2. Bộ môn phê duyệt bằng bản PDF đã ký.
- **Tiến độ:** sinh viên báo cáo theo mốc, giảng viên nhận xét.
- **Bảo vệ:**
  - Sinh viên nộp báo cáo cuối.
  - Bộ môn lập hội đồng và lịch bảo vệ.
  - Thành viên hội đồng chấm điểm.
  - Bộ môn chốt kết quả.
- **Kho đồ án:** đồ án đã bảo vệ được tự động đưa vào kho. Có thể nhập đồ án các khóa trước, tra cứu, và dùng kho làm nguồn so sánh trùng lặp.
- **Kiểm tra trùng lặp bằng AI:**
  - Tên đề tài được so theo ngữ nghĩa, nên tên diễn đạt lại bằng câu chữ khác vẫn bị nhận ra.
  - Với đề cương và báo cáo, kết quả cho biết:
    - tỷ lệ trùng;
    - đồ án nguồn;
    - từng đoạn trùng, đặt cạnh đoạn nguồn và gắn nhãn *nguyên văn*, *sửa nhẹ* hoặc *ngữ nghĩa*.
  - Giảng viên và Bộ môn có thể tải lên một tệp bất kỳ để kiểm tra. Tệp này không được lưu lại.
- **Thông báo** cho từng người dùng khi trạng thái đề tài, đề cương hoặc kết quả thay đổi.

## Kiến trúc và công nghệ

| Thành phần | Công nghệ |
|---|---|
| Client Web | React 18, TypeScript, Vite, Ant Design |
| Web API | Python 3.12, FastAPI, SQLAlchemy, Alembic, JWT |
| Dịch vụ AI | FastAPI, sentence-transformers (`vietnamese-bi-encoder`), underthesea, FAISS, vân tay văn bản winnowing |
| Cơ sở dữ liệu | MySQL 8.4, hai schema riêng cho Web API và dịch vụ AI |
| Triển khai | Docker Compose, Apache (HTTPS) là cửa vào duy nhất |

Trình duyệt chỉ giao tiếp với Apache qua HTTPS. Dịch vụ AI nằm trong mạng nội bộ, không mở cổng ra ngoài và không gọi dịch vụ nào bên ngoài khi chạy. Mô hình AI được tải sẵn lúc cài đặt.

## Cài đặt

### Yêu cầu

- Máy Linux có Docker Engine và Docker Compose v2, cùng các công cụ `openssl`, `curl`, `python3`.
- Ổ đĩa còn trống ít nhất 10 GB. Cổng 80 và 443 chưa bị dùng.
- Internet chỉ cần trong lúc cài đặt, để tải image và mô hình AI.

### Cài đặt môi trường

Trên Ubuntu 22.04 hoặc 24.04 mới cài, chạy:

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-v2 git openssl curl python3
sudo usermod -aG docker $USER    # cho phép dùng docker không cần sudo
newgrp docker                    # hoặc đăng xuất rồi đăng nhập lại
docker compose version           # kiểm tra: phải in ra Docker Compose version v2.x
```

Nếu muốn dùng bản Docker mới nhất của hãng, có thể thay dòng `apt install docker.io docker-compose-v2` bằng `curl -fsSL https://get.docker.com | sudo sh`.

Trên Windows 10/11, mở PowerShell bằng quyền Administrator và chạy `wsl --install -d Ubuntu-24.04` để cài WSL2. Sau đó mở Ubuntu và làm như trên. Hệ thống mới được kiểm thử trên Ubuntu, chưa kiểm thử trên WSL2.

Node.js 20 và `uv` (Python) chỉ cần khi phát triển hoặc chạy kiểm thử trên máy host. Chỉ để chạy hệ thống thì không cần hai công cụ này.

### Cài đặt nhanh

```bash
git clone https://github.com/dtc235200036-alt/ICTU-DATN-NguyenThiMaiAnh.git ntma
cd ntma
bash deploy/install.sh              # cài mới hoặc nâng cấp; chạy lại an toàn, không xóa dữ liệu
bash deploy/verify-all.sh --quick   # kiểm tra nhanh sau khi cài
```

`install.sh` làm lần lượt các bước sau:
1. Sinh tệp cấu hình `deploy/.env`, trong đó có các khóa bí mật ngẫu nhiên.
2. Tạo chứng chỉ TLS tự ký.
3. Tải mô hình AI.
4. Dựng và khởi động các container.
5. Kiểm tra migration CSDL.
6. Nạp dữ liệu mẫu.

Khi chạy xong, script in ra địa chỉ truy cập và tài khoản đăng nhập.

Mở `https://localhost` và chấp nhận cảnh báo chứng chỉ tự ký của trình duyệt. Đăng nhập bằng mã hoặc email:
- Bộ môn dùng tài khoản `bomon`.
- Giảng viên và sinh viên dùng tài khoản được tạo từ danh sách mẫu.
- Mật khẩu là giá trị `SEED_DEFAULT_PASSWORD` trong `deploy/.env`.

### Cài trên máy chủ thật

```bash
bash deploy/install.sh --server-name <tên-miền-hoặc-IP> --random-seed-password
```

- Tùy chọn `--random-seed-password` sinh mật khẩu khởi tạo ngẫu nhiên thay cho mật khẩu mặc định khi phát triển.
- Nếu có chứng chỉ do CA cấp, đặt vào `deploy/certs/server.crt` và `deploy/certs/server.key`, rồi chạy `docker compose -f deploy/docker-compose.yml restart apache`. Script không bao giờ ghi đè chứng chỉ CA.
- Tường lửa chỉ mở cổng 80 và 443. Giữ `deploy/.env` ở quyền `600`.
- Sau lần cài đầu tiên, đặt `SEED_ON_START=false` trong `deploy/.env` để Web API không nạp lại dữ liệu mẫu mỗi khi khởi động.

### Nâng cấp

```bash
git pull
bash deploy/install.sh
```

Dữ liệu và tệp đã nộp được giữ nguyên. Migration CSDL tự chạy khi container khởi động.

### Cài lại từ đầu

```bash
bash deploy/install.sh --fresh --yes
```

**Lệnh này xóa toàn bộ CSDL, tệp đã nộp và mô hình đã tải.** Chỉ dùng trên máy thử nghiệm.

### Kiểm thử

```bash
bash deploy/verify-all.sh          # kiểm thử đầy đủ toàn hệ thống qua HTTPS (khoảng 5 phút)
```

Muốn chạy riêng kiểm thử của từng dịch vụ trên máy phát triển thì cần thêm `uv`:

```bash
docker compose -f deploy/docker-compose.yml up -d --wait mysql
uv --directory backend run pytest -q
uv --directory ai-service run pytest -q
```

Hướng dẫn chi tiết hơn nằm trong `deploy/README.md`: biến môi trường, bảo trì chỉ mục AI, định dạng tệp nhập kho, kịch bản demo.

## Cấu trúc thư mục

```
backend/      Web API (FastAPI)
frontend/     Client Web (React)
ai-service/   Dịch vụ AI kiểm tra trùng lặp
deploy/       Docker Compose, Apache, script cài đặt và kiểm thử
docs/         Tài liệu phân tích, thiết kế, kết quả kiểm thử
bao-cao/      Quyển báo cáo khóa luận (LaTeX)
tools/        Công cụ sinh dữ liệu, chụp màn hình, demo
```
