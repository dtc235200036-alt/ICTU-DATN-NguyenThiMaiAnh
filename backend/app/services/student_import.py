"""Bộ môn import tài khoản sinh viên từ Excel: mỗi dòng
`ma_so_sinh_vien, ho_ten, lop[, email]`. Mã đã có (tài khoản hoặc hồ sơ SV)
thì bỏ qua, không sửa; chưa có thì tạo với mật khẩu ban đầu Bộ môn nhập.
Email bỏ trống = `<mã viết thường>@ictu.edu.vn` (khớp dữ liệu đã nhập)."""
import csv
import io
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.roles import VaiTro
from app.core.security import hash_password
from app.models.tai_khoan import SinhVien, TaiKhoan
from app.schemas.accounts import _EMAIL_PATTERN, _MA_PATTERN, StudentImportResult
from app.schemas.common import nfc

EMAIL_DOMAIN = "ictu.edu.vn"
KHOA_MAC_DINH = "Công nghệ thông tin"
MAX_ROWS = 2000
_MA_RE = re.compile(_MA_PATTERN)


def import_students(db: Session, noi_dung: str, mat_khau: str) -> StudentImportResult:
    text = noi_dung.lstrip("﻿")
    delimiter = max(("\t", ",", ";"), key=text.count)
    rows: list[tuple[int, str, str, str | None, str]] = []
    errors: list[str] = []
    for lineno, row in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter), start=1):
        cells = [nfc(c.strip()) for c in row]
        while cells and not cells[-1]:
            cells.pop()
        if not cells:
            continue
        if len(cells) < 2 or len(cells) > 4:
            errors.append(f"Dòng {lineno}: cần 2–4 cột ma_so_sinh_vien, ho_ten, lop, email")
            continue
        ma, ho_ten = cells[0], cells[1]
        lop = cells[2] if len(cells) > 2 and cells[2] else None
        email = cells[3] if len(cells) > 3 else f"{ma.lower()}@{EMAIL_DOMAIN}"
        if not _MA_RE.match(ma):
            if lineno > 1:  # dòng 1 có mã sai dạng = dòng tiêu đề
                errors.append(f"Dòng {lineno}: mã sinh viên '{ma}' không hợp lệ (3–20 ký tự chữ, số, . _ -)")
            continue
        if not _EMAIL_PATTERN.match(email) or len(email) > 150:
            errors.append(f"Dòng {lineno}: email '{email}' không hợp lệ")
            continue
        if len(ho_ten) > 150 or (lop is not None and len(lop) > 50):
            errors.append(f"Dòng {lineno}: họ tên tối đa 150, lớp tối đa 50 ký tự")
            continue
        rows.append((lineno, ma, ho_ten, lop, email))
    if len(rows) > MAX_ROWS:
        return StudentImportResult(tao=0, loi=[f"Mỗi lần import tối đa {MAX_ROWS} dòng — chia nhỏ tệp"])

    # utf8mb4_vietnamese_ci không phân biệt hoa thường: so khớp casefold.
    ma_set = {r[1].casefold() for r in rows}
    email_set = {r[4].casefold() for r in rows}
    ma_da_co = {m.casefold() for m in db.scalars(select(TaiKhoan.ma_dang_nhap).where(func.lower(TaiKhoan.ma_dang_nhap).in_(ma_set)))}
    ma_da_co |= {m.casefold() for m in db.scalars(select(SinhVien.ma_so_sinh_vien).where(func.lower(SinhVien.ma_so_sinh_vien).in_(ma_set)))}
    email_da_co = {e.casefold() for e in db.scalars(select(TaiKhoan.email).where(func.lower(TaiKhoan.email).in_(email_set)))}

    # Một hash cho cả lô: cùng mật khẩu ban đầu, và bcrypt từng dòng (~0,25 s) sẽ vượt ProxyTimeout với lô lớn.
    mat_khau_bam = hash_password(mat_khau)
    bo_qua = 0
    tao = 0
    for lineno, ma, ho_ten, lop, email in rows:
        if ma.casefold() in ma_da_co:
            bo_qua += 1
            continue
        if email.casefold() in email_da_co:
            errors.append(f"Dòng {lineno}: email '{email}' đã thuộc tài khoản khác")
            continue
        account = TaiKhoan(ma_dang_nhap=ma, email=email, mat_khau_bam=mat_khau_bam, vai_tro=VaiTro.SINH_VIEN, bi_khoa=False)
        db.add(account)
        db.flush()
        db.add(SinhVien(tai_khoan_id=account.id, ma_so_sinh_vien=ma, ho_ten=ho_ten, email=email, lop=lop, khoa=KHOA_MAC_DINH))
        ma_da_co.add(ma.casefold())  # mã lặp lại trong tệp -> bỏ qua dòng sau
        email_da_co.add(email.casefold())
        tao += 1
    db.commit()
    return StudentImportResult(tao=tao, bo_qua=bo_qua, loi=errors)
