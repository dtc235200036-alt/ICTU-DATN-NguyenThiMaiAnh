"""Hồi quy: số phiên bản đếm riêng theo loại tài liệu. Bản đề cương ký số
(DE_CUONG_KY_SO) có cùng so_phien_ban với báo cáo cuối/đề cương không được thay
chỗ "phiên bản mới nhất" ở trang hội đồng, danh sách SV đủ điều kiện và danh
sách đề cương."""
import uuid

from sqlalchemy import select

from app.core.roles import VaiTro
from app.core.timeutil import now_utc
from app.models.de_cuong import (
    DC_DA_DUYET,
    LOAI_BAO_CAO_CUOI,
    LOAI_DE_CUONG,
    LOAI_DE_CUONG_KY_SO,
    DeCuong,
    TaiLieuDoAn,
)

_PDF_CT = "application/pdf"
_DOCX_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _signed_outline(db, de_tai_id: int, de_cuong_id: int) -> int:
    doc = TaiLieuDoAn(
        de_tai_id=de_tai_id, de_cuong_id=de_cuong_id, loai=LOAI_DE_CUONG_KY_SO, so_phien_ban=1,
        ten_goc="da-ky.pdf", ten_luu_tru=f"{uuid.uuid4().hex}.pdf", kich_thuoc=10,
        dinh_dang="pdf", thoi_diem_nop=now_utc(),
    )
    db.add(doc)
    db.commit()
    return doc.id


def test_committee_and_eligible_list_return_final_report_not_signed_outline(
    client, make_account, auth_headers, make_assigned_topic, pdf_bytes, db
):
    bomon = make_account(VaiTro.BO_MON)
    sv = make_account(VaiTro.SINH_VIEN)
    topic = make_assigned_topic(sv, make_account(VaiTro.GIANG_VIEN))
    de_cuong = DeCuong(de_tai_id=topic.id, trang_thai=DC_DA_DUYET)
    db.add(de_cuong)
    db.commit()
    resp = client.post(
        f"/api/defense/final-reports/{topic.id}",
        headers=auth_headers(sv),
        files={"file": ("bao-cao.pdf", pdf_bytes(["Báo cáo cuối kiểm thử phiên bản theo loại"]), _PDF_CT)},
    )
    assert resp.status_code == 202, resp.text
    db.rollback()  # đọc lại ngoài snapshot REPEATABLE READ của phiên test
    final_id = db.execute(
        select(TaiLieuDoAn.id).where(TaiLieuDoAn.de_tai_id == topic.id, TaiLieuDoAn.loai == LOAI_BAO_CAO_CUOI)
    ).scalar_one()
    signed_id = _signed_outline(db, topic.id, de_cuong.id)  # cùng so_phien_ban = 1

    eligible = client.get("/api/defense/eligible-students", headers=auth_headers(bomon)).json()
    item = next(i for i in eligible if i["de_tai_id"] == topic.id)
    assert item["bao_cao_cuoi"]["id"] == final_id != signed_id
    assert item["kiem_tra"] is not None

    gv = [make_account(VaiTro.GIANG_VIEN) for _ in range(3)]
    resp = client.post(
        "/api/defense/committees",
        headers=auth_headers(bomon),
        json={
            "ten_hoi_dong": "HD phiên bản theo loại", "ngay_bao_ve": "2026-10-01", "gio_bao_ve": "09:00",
            "phong": "P303",
            "thanh_vien": [
                {"giang_vien_id": gv[0].giang_vien_id, "vai_tro": "CHU_TICH"},
                {"giang_vien_id": gv[1].giang_vien_id, "vai_tro": "THU_KY"},
                {"giang_vien_id": gv[2].giang_vien_id, "vai_tro": "UY_VIEN"},
            ],
        },
    )
    assert resp.status_code == 201, resp.text
    hd_id = resp.json()["id"]
    resp = client.post(
        f"/api/defense/committees/{hd_id}/schedules", headers=auth_headers(bomon), json={"de_tai_id": topic.id}
    )
    assert resp.status_code == 201, resp.text

    lich = client.get(f"/api/defense/committees/{hd_id}", headers=auth_headers(bomon)).json()["lich"]
    assert lich[0]["bao_cao_cuoi"]["id"] == final_id
    assert lich[0]["kiem_tra"] is not None


def test_outline_list_returns_outline_not_signed_copy(
    client, make_account, auth_headers, make_assigned_topic, docx_bytes, db
):
    sv = make_account(VaiTro.SINH_VIEN)
    gv = make_account(VaiTro.GIANG_VIEN)
    topic = make_assigned_topic(sv, gv)
    resp = client.post(
        f"/api/outlines/{topic.id}/submit",
        headers=auth_headers(sv),
        files={"file": ("de-cuong.docx", docx_bytes(["Đề cương kiểm thử phiên bản theo loại"]), _DOCX_CT)},
    )
    assert resp.status_code == 202, resp.text
    db.rollback()  # đọc lại ngoài snapshot REPEATABLE READ của phiên test
    outline = db.execute(
        select(TaiLieuDoAn).where(TaiLieuDoAn.de_tai_id == topic.id, TaiLieuDoAn.loai == LOAI_DE_CUONG)
    ).scalar_one()
    _signed_outline(db, topic.id, outline.de_cuong_id)

    items = client.get("/api/outlines", headers=auth_headers(gv)).json()["items"]
    item = next(i for i in items if i["de_tai_id"] == topic.id)
    assert item["phien_ban_moi_nhat"]["id"] == outline.id
    assert item["kiem_tra"] is not None
