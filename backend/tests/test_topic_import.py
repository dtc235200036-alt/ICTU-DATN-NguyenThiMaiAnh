"""Bộ môn import đề tài hàng loạt: phân công GVHD + giao đề tài trong một lần."""
from datetime import date

from sqlalchemy import select

from app.core.roles import VaiTro
from app.models.de_tai import DeTai
from app.models.dinh_huong import DinhHuong
from app.models.dot_do_an import DA_DONG, DANG_MO, DotDoAn
from app.models.phan_cong import PhanCongHuongDan
from app.models.tai_khoan import GiangVien, SinhVien
from app.models.thong_bao import ThongBao
from app.models.trung_lap import KetQuaKiemTraTrungLap


def _cohort(db, trang_thai: str = DANG_MO) -> DotDoAn:
    cohort = DotDoAn(ten_dot="Đợt test import đề tài", khoa="K22", nam_hoc="2026-2027",
                     ngay_bat_dau=date(2026, 1, 1), trang_thai=trang_thai)
    db.add(cohort)
    db.commit()
    db.refresh(cohort)
    return cohort


def _ma_sv(db, acc) -> str:
    return db.get(SinhVien, acc.sinh_vien_id).ma_so_sinh_vien


def _ma_gv(db, acc) -> str:
    return db.get(GiangVien, acc.giang_vien_id).ma_giang_vien


def test_import_assigns_advisor_and_topic_skips_existing(client, make_account, auth_headers, assign_gvhd, db):
    cohort = _cohort(db)
    db.add(DinhHuong(ma="HIMP1", ten="Định hướng test import", hoat_dong=True))
    db.commit()
    bomon = make_account(VaiTro.BO_MON)
    gv1, gv2 = make_account(VaiTro.GIANG_VIEN, ma="GVIMPT1"), make_account(VaiTro.GIANG_VIEN, ma="GVIMPT2")
    sv_new, sv_other_gv, sv_has_topic = (make_account(VaiTro.SINH_VIEN) for _ in range(3))
    assign_gvhd(sv_other_gv, gv1, cohort.id)  # đang ở GV1, tệp chuyển sang GV2
    assign_gvhd(sv_has_topic, gv1, cohort.id)
    res = client.post("/api/topics", headers=auth_headers(gv1), json={
        "dot_do_an_id": cohort.id, "ten_de_tai": "Đề tài có sẵn từ trước", "sinh_vien_id": sv_has_topic.sinh_vien_id, "gui": True})
    assert res.status_code == 201, res.text

    pasted = (
        "ma_so_sinh_vien\tma_giang_vien\tten_de_tai\tma_dinh_huong\r\n"
        f"{_ma_sv(db, sv_new)}\t{_ma_gv(db, gv1)}\tWebsite tìm phòng trọ, tích hợp AI\thimp1\r\n"
        f"{_ma_sv(db, sv_other_gv)}\t{_ma_gv(db, gv2)}\tỨng dụng điểm danh bằng mã QR\r\n"
        f"{_ma_sv(db, sv_has_topic)}\t{_ma_gv(db, gv1)}\tĐề tài mới không được tạo\r\n"
        f"SVKHONGCO\t{_ma_gv(db, gv1)}\tĐề tài của sinh viên không tồn tại\r\n"
        f"{_ma_sv(db, sv_new)}\t{_ma_gv(db, gv2)}\tDòng lặp sinh viên\r\n"
        f"{_ma_sv(db, sv_new)}\t{_ma_gv(db, gv1)}\r\n"
    )
    res = client.post("/api/topics/import", json={"dot_do_an_id": cohort.id, "noi_dung": pasted},
                      headers=auth_headers(bomon))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["tao"] == 2
    assert len(body["bo_qua"]) == 1 and "đã có đề tài 'Đề tài có sẵn từ trước'" in body["bo_qua"][0]
    assert len(body["loi"]) == 3, body["loi"]

    db.rollback()
    new_topic = db.scalar(select(DeTai).where(DeTai.sinh_vien_id == sv_new.sinh_vien_id))
    assert (new_topic.trang_thai, new_topic.giang_vien_id, new_topic.ten_de_tai) == (
        "DA_PHAN_CONG", gv1.giang_vien_id, "Website tìm phòng trọ, tích hợp AI")
    assert new_topic.dinh_huong.ma == "HIMP1"
    moved = db.scalar(select(DeTai).where(DeTai.sinh_vien_id == sv_other_gv.sinh_vien_id))
    assert moved.giang_vien_id == gv2.giang_vien_id and moved.dinh_huong_id is None
    pcs = {pc.sinh_vien_id: pc.giang_vien_id for pc in db.scalars(
        select(PhanCongHuongDan).where(PhanCongHuongDan.dot_do_an_id == cohort.id))}
    assert pcs[sv_new.sinh_vien_id] == gv1.giang_vien_id
    assert pcs[sv_other_gv.sinh_vien_id] == gv2.giang_vien_id
    assert db.scalar(select(KetQuaKiemTraTrungLap).where(KetQuaKiemTraTrungLap.de_tai_id == new_topic.id)) is not None
    notes = list(db.scalars(select(ThongBao.noi_dung).where(ThongBao.tai_khoan_id == sv_new.tai_khoan_id)))
    assert any("đã giao cho bạn đề tài 'Website tìm phòng trọ, tích hợp AI'" in n for n in notes)

    # SV thấy đề tài ngay; import lại cùng tệp -> mọi SV đều đã có đề tài, không tạo thêm.
    assert client.get(f"/api/topics/{new_topic.id}", headers=auth_headers(sv_new)).status_code == 200
    again = client.post("/api/topics/import", json={"dot_do_an_id": cohort.id, "noi_dung": pasted},
                        headers=auth_headers(bomon)).json()
    assert again["tao"] == 0 and len(again["bo_qua"]) == 3


def test_import_requires_bomon_and_open_cohort(client, make_account, auth_headers, db):
    closed = _cohort(db, DA_DONG)
    gv = make_account(VaiTro.GIANG_VIEN)
    body = {"dot_do_an_id": closed.id, "noi_dung": "a\tb\tc"}
    assert client.post("/api/topics/import", json=body, headers=auth_headers(gv)).status_code == 403
    bomon = make_account(VaiTro.BO_MON)
    assert client.post("/api/topics/import", json=body, headers=auth_headers(bomon)).status_code == 409
