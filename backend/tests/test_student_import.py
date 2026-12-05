"""Bộ môn import tài khoản SV từ Excel: thêm người chưa có, bỏ qua người đã có."""
from sqlalchemy import select

from app.core.roles import VaiTro
from app.models.tai_khoan import SinhVien, TaiKhoan


def test_import_adds_new_students_and_skips_existing(client, make_account, auth_headers, db):
    bomon = make_account(VaiTro.BO_MON)
    old = make_account(VaiTro.SINH_VIEN, ma="DTCOLD0001")
    old_name = db.get(SinhVien, old.sinh_vien_id).ho_ten
    make_account(VaiTro.SINH_VIEN, ma="DTCMAIL0001", email="trungmail@ictu.edu.vn")
    pasted = (
        "Mã SV\tHọ tên\tLớp\r\n"
        "DTCNEW0001\tNguyễn Văn An\tCNTT K22A\r\n"
        "DTCNEW0002\tTrần Thị Bình\tKTPM K22B\tbinh.tran@ictu.edu.vn\r\n"
        "dtcold0001\tTên mới không được ghi đè\tCNTT K22A\r\n"
        "DTCNEW0001\tDòng lặp trong tệp\tCNTT K22A\r\n"
        "DTCNEW0003\tTrùng email người khác\tCNTT K22A\ttrungmail@ictu.edu.vn\r\n"
        "DTC NEW 4\tMã có dấu cách\tCNTT K22A\r\n"
        "DTCNEW0005\r\n"
    )
    res = client.post("/api/accounts/import-sinh-vien", json={"noi_dung": pasted, "mat_khau": "KhoiTao@2026"},
                      headers=auth_headers(bomon))
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["tao"], body["bo_qua"]) == (2, 2)
    assert len(body["loi"]) == 3, body["loi"]

    db.rollback()
    an = db.scalar(select(SinhVien).where(SinhVien.ma_so_sinh_vien == "DTCNEW0001"))
    assert (an.ho_ten, an.lop, an.email, an.khoa) == ("Nguyễn Văn An", "CNTT K22A", "dtcnew0001@ictu.edu.vn", "Công nghệ thông tin")
    binh = db.scalar(select(SinhVien).where(SinhVien.ma_so_sinh_vien == "DTCNEW0002"))
    assert binh.email == "binh.tran@ictu.edu.vn"
    assert db.get(SinhVien, old.sinh_vien_id).ho_ten == old_name
    assert db.scalar(select(TaiKhoan.vai_tro).where(TaiKhoan.ma_dang_nhap == "DTCNEW0002")) == VaiTro.SINH_VIEN

    # SV mới đăng nhập được bằng mật khẩu ban đầu.
    login = client.post("/api/auth/login", json={"dang_nhap": "DTCNEW0002", "mat_khau": "KhoiTao@2026"})
    assert login.status_code == 200, login.text


def test_import_students_requires_bomon_and_password(client, make_account, auth_headers):
    gv = make_account(VaiTro.GIANG_VIEN)
    body = {"noi_dung": "DTCX0001\tTên", "mat_khau": "KhoiTao@2026"}
    assert client.post("/api/accounts/import-sinh-vien", json=body, headers=auth_headers(gv)).status_code == 403
    bomon = make_account(VaiTro.BO_MON)
    short = {"noi_dung": "DTCX0001\tTên", "mat_khau": "123"}
    assert client.post("/api/accounts/import-sinh-vien", json=short, headers=auth_headers(bomon)).status_code == 422
