"""Bộ môn import đề tài hàng loạt cho một đợt: mỗi dòng
`ma_so_sinh_vien, ma_giang_vien, ten_de_tai[, ma_dinh_huong]`.

Mỗi dòng hợp lệ: phân công GVHD (nếu SV chưa có hoặc đang ở GV khác — như
import phân công), tạo đề tài Đã phân công do GVHD đó giao, lưu kết quả kiểm
tra trùng tên và báo SV. SV đã có đề tài đang hoạt động trong đợt thì bỏ qua.
Dòng lỗi được liệt kê, các dòng hợp lệ vẫn được lưu (giống import phân công)."""
import csv
import io

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.de_tai import DA_PHAN_CONG, GIANG_VIEN, DeTai
from app.models.dinh_huong import DinhHuong
from app.models.trung_lap import LOI
from app.models.tai_khoan import GiangVien, SinhVien, TaiKhoan
from app.schemas.assignments import AssignmentItem
from app.schemas.common import nfc
from app.schemas.topics import TopicImportResult
from app.services import assignments, title_check
from app.services.topics import (
    _SV_HAS_ACTIVE_TOPIC_DETAIL,
    _get_open_cohort_or_error,
    _lock_open_cohort_or_error,
    _notify_after_send,
)

# Mỗi dòng gọi AI kiểm tra trùng tên (~0,1–0,3 s); giữ cả lô dưới ProxyTimeout 120 s của Apache.
MAX_ROWS = 300


def _parse(noi_dung: str) -> tuple[list[tuple[int, list[str]]], list[str]]:
    text = noi_dung.lstrip("﻿")
    delimiter = max(("\t", ",", ";"), key=text.count)
    rows: list[tuple[int, list[str]]] = []
    errors: list[str] = []
    for lineno, row in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter), start=1):
        cells = [nfc(c.strip()) for c in row]
        while cells and not cells[-1]:
            cells.pop()
        if not cells:
            continue
        if len(cells) < 3 or len(cells) > 4:
            errors.append(
                f"Dòng {lineno}: cần 3–4 cột ma_so_sinh_vien, ma_giang_vien, ten_de_tai, ma_dinh_huong"
                " (tên có dấu phẩy thì dán từ Excel hoặc đặt trong ngoặc kép)"
            )
            continue
        rows.append((lineno, cells))
    return rows, errors


def import_topics(db: Session, dot_do_an_id: int, noi_dung: str) -> TopicImportResult:
    cohort = _get_open_cohort_or_error(db, dot_do_an_id)
    rows, errors = _parse(noi_dung)
    if len(rows) > MAX_ROWS:
        raise HTTPException(status_code=422, detail=f"Mỗi lần import tối đa {MAX_ROWS} dòng — chia nhỏ tệp")

    sv_by_ma = {
        sv.ma_so_sinh_vien: sv
        for sv in db.execute(
            select(SinhVien)
            .join(TaiKhoan, TaiKhoan.id == SinhVien.tai_khoan_id)
            .where(SinhVien.ma_so_sinh_vien.in_({c[0] for _, c in rows}))
            .where(TaiKhoan.bi_khoa.is_(False))
        ).scalars()
    }
    gv_by_ma = {
        gv.ma_giang_vien: gv
        for gv in db.execute(
            select(GiangVien)
            .join(TaiKhoan, TaiKhoan.id == GiangVien.tai_khoan_id)
            .where(GiangVien.ma_giang_vien.in_({c[1] for _, c in rows}))
            .where(TaiKhoan.bi_khoa.is_(False))
        ).scalars()
    }
    dh_by_ma = {dh.ma.casefold(): dh for dh in db.execute(select(DinhHuong).where(DinhHuong.hoat_dong.is_(True))).scalars()}
    active = assignments._active_topics(db, cohort.id, [sv.id for sv in sv_by_ma.values()])

    bo_qua: list[str] = []
    valid: list[tuple[SinhVien, GiangVien, str, int | None]] = []
    seen: set[int] = set()
    for lineno, cells in rows:
        ma_sv, ma_gv, ten = cells[0], cells[1], cells[2]
        ma_dh = cells[3] if len(cells) > 3 else ""
        sv = sv_by_ma.get(ma_sv)
        if sv is None:
            if lineno > 1:  # dòng 1 không khớp mã SV nào = dòng tiêu đề
                errors.append(f"Dòng {lineno}: không tìm thấy sinh viên '{ma_sv}' (hoặc tài khoản đã khóa)")
            continue
        gv = gv_by_ma.get(ma_gv)
        if gv is None:
            errors.append(f"Dòng {lineno}: không tìm thấy giảng viên '{ma_gv}' (hoặc tài khoản đã khóa)")
            continue
        if not 5 <= len(ten) <= 255:
            errors.append(f"Dòng {lineno}: tên đề tài phải dài 5–255 ký tự")
            continue
        dh = dh_by_ma.get(ma_dh.casefold()) if ma_dh else None
        if ma_dh and dh is None:
            errors.append(f"Dòng {lineno}: định hướng '{ma_dh}' không tồn tại hoặc đã ngừng sử dụng")
            continue
        if sv.id in seen:
            errors.append(f"Dòng {lineno}: sinh viên '{ma_sv}' lặp lại trong tệp")
            continue
        seen.add(sv.id)
        if sv.id in active:
            bo_qua.append(f"Dòng {lineno}: {ma_sv} đã có đề tài '{active[sv.id].ten_de_tai}' — bỏ qua")
            continue
        valid.append((sv, gv, ten, dh.id if dh is not None else None))

    if not valid:
        return TopicImportResult(tao=0, bo_qua=bo_qua, loi=errors)

    # Kiểm tra trùng tên trước khi mở transaction ghi (như create_topic); AI lỗi
    # một lần thì các dòng còn lại lưu "Chưa kiểm tra" thay vì chờ timeout từng dòng.
    checks = []
    ai_down = None
    for _sv, _gv, ten, _dh in valid:
        result = ai_down or title_check.kiem_tra_ten(db, ten)
        if result.trang_thai == LOI:
            ai_down = result
        checks.append(result)

    try:
        _lock_open_cohort_or_error(db, cohort.id)
        # SV tồn tại, GV chưa khóa, SV chưa có đề tài Đã phân công -> _apply không còn lý do báo lỗi.
        _changed, apply_errors = assignments._apply(
            db, cohort, [AssignmentItem(sinh_vien_id=sv.id, giang_vien_id=gv.id) for sv, gv, _, _ in valid]
        )
        if apply_errors:
            raise HTTPException(status_code=409, detail="; ".join(apply_errors))
        topics = []
        for (sv, gv, ten, dh_id), check in zip(valid, checks):
            topic = DeTai(
                dot_do_an_id=cohort.id,
                giang_vien_id=gv.id,
                sinh_vien_id=sv.id,
                ten_de_tai=ten,
                dinh_huong_id=dh_id,
                trang_thai=DA_PHAN_CONG,
                loai_nguoi_de_xuat=GIANG_VIEN,
            )
            db.add(topic)
            db.flush()
            title_check.luu_ket_qua(db, topic.id, ten, check)
            _notify_after_send(db, topic)
            topics.append(topic)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail=_SV_HAS_ACTIVE_TOPIC_DETAIL + " — thử import lại") from None
    except HTTPException:
        db.rollback()
        raise

    return TopicImportResult(
        tao=len(topics), bo_qua=bo_qua, loi=errors, de_tai_ids=[t.id for t in topics]
    )
