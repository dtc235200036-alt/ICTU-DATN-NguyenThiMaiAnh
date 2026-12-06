"""Kiểm tra trùng lặp tài liệu bất đồng bộ (D-04, UC0.7, §3.3.7) — Pattern 4
(03-RESEARCH.md): hàm `run` chạy trong FastAPI BackgroundTasks, PHẢI mở
SessionLocal RIÊNG (không bao giờ dùng session của request) và PHẢI luôn kết
thúc ở HOAN_TAT hoặc LOI — không bao giờ để lại DANG_KIEM_TRA
(trang-thai-kiem-tra-trung-lap.puml)."""
import logging
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import NoResultFound
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.deps import CurrentUser
from app.core.roles import VaiTro
from app.core.timeutil import now_utc
from app.models.cau_hinh_nguong import (
    NGUONG_DOAN_TRUNG,
    NGUONG_TAI_LIEU,
    NGUONG_TONG_TAI_LIEU,
    CauHinhNguong,
)
from app.models.de_cuong import LOAI_BAO_CAO_CUOI, LOAI_DE_CUONG, TaiLieuDoAn
from app.models.de_tai import DeTai
from app.models.kho import DoAnKho
from app.models.trung_lap import (
    DANG_KIEM_TRA,
    HOAN_TAT,
    LOI,
    NGUON_ARCHIVE,
    NGUON_DOCUMENT,
    TAI_LIEU,
    ChiTietTrungLap,
    KetQuaKiemTraTrungLap,
)
from app.schemas.documents import (
    CheckDetail,
    CheckMatch,
    CheckSegment,
    CheckSummary,
    UploadCheckDetail,
    UploadCheckSummary,
)
from app.schemas.topics import PersonRef
from app.services import ai_index
from app.services.ai_client import get_ai_client
from app.services.documents import to_document_out, too_long_detail, too_long_for_check

_logger = logging.getLogger(__name__)

# WR-02-tương tự: chỉ dùng để LƯU VẾT khi cau_hinh_nguong thiếu dòng
# NGUONG_TAI_LIEU — khớp giá trị seed ở migration 0004.
_FALLBACK_NGUONG_TAI_LIEU = 30.00
_RECHECK_NOT_LOI_DETAIL = "Chỉ kiểm tra lại được khi kết quả đang ở trạng thái Lỗi"
_RECHECK_NO_TEXT_DETAIL = "Không trích xuất được nội dung file — hãy nộp lại file khác"

# D-03 (04-06): tín hiệu của từng đoạn trùng (dịch vụ AI trả `tin_hieu`) được
# ghi kèm vào vi_tri (VARCHAR(50)) — không cần cột mới.
_TIN_HIEU_NHAN = {
    "NGUYEN_VAN": "trùng nguyên văn",
    "SUA_NHE": "trùng sửa nhẹ",
    "NGU_NGHIA": "trùng ngữ nghĩa",
}
_VI_TRI_MAX = 50
# Số đồ án nguồn tối đa trong do_an_trung (trần top_k của /check-document):
# CR-01 lưu tỷ lệ theo nguồn cho từng đoạn nên lấy đủ rộng để mọi nguồn có
# đoạn trùng đều có tỷ lệ theo nguồn của AI.
_TOP_K = 20


def _pct(value) -> float:
    return round(min(max(float(value), 0.0), 100.0), 2)


def _source_shares(raw: dict) -> dict[int, float]:
    """CR-01: do_an_trung của AI = {ref_id: tỷ lệ tài liệu nộp khớp với
    riêng nguồn đó} — thống kê NGUONG_TAI_LIEU được hiệu chỉnh (plan 04-04)."""
    shares: dict[int, float] = {}
    for item in raw.get("do_an_trung") or []:
        ref_id = int(item["ref_id"])
        shares[ref_id] = max(shares.get(ref_id, 0.0), _pct(item["ty_le"]))
    return shares


def _max_share_by_topic(shares: dict[int, float], topic_of: dict[int, int]) -> float:
    """Tỷ lệ cao nhất theo một đồ án nguồn: cộng các tài liệu (đề cương, báo
    cáo cuối...) cùng đề tài, vì mỗi câu chỉ gắn với một nguồn nên các phần
    rời nhau. Khớp với cách MH-14 cộng theo nhãn đồ án (_per_source_share)."""
    grouped: dict[object, float] = {}
    for ref_id, share in shares.items():
        key = topic_of.get(ref_id, ("doc", ref_id))
        grouped[key] = grouped.get(key, 0.0) + share
    return round(min(max(grouped.values(), default=0.0), 100.0), 2)


# CR-04: hơn một nửa văn bản bị loại như phần mẫu chung -> báo GVHD. Tài
# liệu tổng hợp ngắn của seed (04-02) bị loại tới 45 % (phần đầu dài so với
# thân); tài liệu thật dài hơn nhiều nên tỷ lệ thấp hơn.
LOAI_TRU_NHIEU = 50.0


def _optional_int(value) -> int | None:
    return int(value) if value is not None else None


def _optional_float(value) -> float | None:
    return float(value) if value is not None else None


def _scope(ket_qua: KetQuaKiemTraTrungLap) -> dict:
    """CR-04: phạm vi được kiểm tra cho CheckSummary/CheckDetail."""
    ty_le = float(ket_qua.ty_le_loai_tru) if ket_qua.ty_le_loai_tru is not None else None
    return {
        "so_doan": ket_qua.so_doan,
        "so_doan_loai_tru": ket_qua.so_doan_loai_tru,
        "ty_le_loai_tru": ty_le,
        "loai_tru_nhieu": ty_le is not None and ty_le > LOAI_TRU_NHIEU,
    }


LY_DO_MOT_NGUON = "MOT_NGUON"
LY_DO_TONG_NGUON = "TONG_NGUON"


def ly_do_vuot_nguong(ket_qua: KetQuaKiemTraTrungLap) -> str | None:
    """CR-01 + 0017: quyết định "Vượt ngưỡng cảnh báo" DUY NHẤT của Web API
    (định nghĩa "từ giá trị này trở lên", cùng phép so sánh với hiệu chỉnh):
    MOT_NGUON khi tỷ lệ trùng với một đồ án nguồn cao nhất >= nguong_ap_dung;
    TONG_NGUON khi tỷ lệ tổng mọi nguồn >= nguong_tong_ap_dung (bài ghép từ
    nhiều đồ án, mỗi đồ án dưới ngưỡng). None khi không vượt hoặc chưa có kết
    quả; kết quả cũ (nguong_tong_ap_dung NULL) chỉ xét một nguồn."""
    if ket_qua.trang_thai != HOAN_TAT or ket_qua.ty_le_nguon_cao_nhat is None:
        return None
    if float(ket_qua.ty_le_nguon_cao_nhat) >= float(ket_qua.nguong_ap_dung):
        return LY_DO_MOT_NGUON
    if (
        ket_qua.nguong_tong_ap_dung is not None
        and ket_qua.ty_le_tong is not None
        and float(ket_qua.ty_le_tong) >= float(ket_qua.nguong_tong_ap_dung)
    ):
        return LY_DO_TONG_NGUON
    return None


def vuot_nguong(ket_qua: KetQuaKiemTraTrungLap) -> bool | None:
    """None khi chưa có kết quả, ngược lại ly_do_vuot_nguong có giá trị."""
    if ket_qua.trang_thai != HOAN_TAT or ket_qua.ty_le_nguon_cao_nhat is None:
        return None
    return ly_do_vuot_nguong(ket_qua) is not None


def _get_threshold(db: Session) -> float:
    try:
        gia_tri = db.execute(
            select(CauHinhNguong.gia_tri).where(CauHinhNguong.loai == NGUONG_TAI_LIEU)
        ).scalar_one()
        return float(gia_tri)
    except NoResultFound:
        return _FALLBACK_NGUONG_TAI_LIEU


def _get_total_threshold(db: Session) -> float | None:
    """0017: NGUONG_TONG_TAI_LIEU hiện hành; thiếu dòng -> None (chỉ xét ngưỡng
    theo một đồ án)."""
    gia_tri = db.execute(
        select(CauHinhNguong.gia_tri).where(CauHinhNguong.loai == NGUONG_TONG_TAI_LIEU)
    ).scalar_one_or_none()
    return float(gia_tri) if gia_tri is not None else None


def _get_passage_threshold(db: Session) -> float | None:
    """D-04: ngưỡng đoạn (NGUONG_DOAN_TRUNG) hiện hành gửi theo từng request;
    thiếu dòng -> None (dịch vụ AI dùng giá trị hiệu chỉnh mặc định)."""
    gia_tri = db.execute(
        select(CauHinhNguong.gia_tri).where(CauHinhNguong.loai == NGUONG_DOAN_TRUNG)
    ).scalar_one_or_none()
    return float(gia_tri) if gia_tri is not None else None


def _same_topic_versions(db: Session, de_tai_id: int) -> list[int]:
    """T-04-24: mọi phiên bản đề cương/báo cáo cuối của CÙNG đề tài (kể cả
    phiên bản đang kiểm tra) — không bao giờ tính là "trùng" với chính mình.
    Dịch vụ AI không biết đề tài, nên Web API gửi tường minh (loai_tru)."""
    return list(
        db.execute(
            select(TaiLieuDoAn.id)
            .where(TaiLieuDoAn.de_tai_id == de_tai_id)
            .where(TaiLieuDoAn.loai.in_([LOAI_DE_CUONG, LOAI_BAO_CAO_CUOI]))
        ).scalars()
    )


def _vi_tri_with_signal(vi_tri: str | None, tin_hieu: str | None) -> str | None:
    """"Câu a–b" + " · trùng nguyên văn|sửa nhẹ|ngữ nghĩa"; không có tín hiệu (bộ giả
    lập) -> giữ nguyên."""
    nhan = _TIN_HIEU_NHAN.get(tin_hieu or "")
    if nhan is None:
        return vi_tri[:_VI_TRI_MAX] if vi_tri else vi_tri
    base = vi_tri or ""
    suffix = f" · {nhan}"
    if len(base) + len(suffix) > _VI_TRI_MAX:
        base = base[: max(0, _VI_TRI_MAX - len(suffix))]
    return f"{base}{suffix}".strip()


def _new_pending(db: Session, doi_tuong: str, **owner: int) -> KetQuaKiemTraTrungLap:
    ket_qua = KetQuaKiemTraTrungLap(
        **owner,
        loai_kiem_tra=TAI_LIEU,
        trang_thai=DANG_KIEM_TRA,
        nguong_ap_dung=_get_threshold(db),
        nguong_tong_ap_dung=_get_total_threshold(db),
        doi_tuong_duoc_kiem_tra=doi_tuong[:255],
        thoi_diem=now_utc(),
    )
    db.add(ket_qua)
    db.flush()
    return ket_qua


def create_pending(db: Session, doc: TaiLieuDoAn) -> KetQuaKiemTraTrungLap:
    """D-04: một dòng ket_qua_kiem_tra_trung_lap (DANG_KIEM_TRA) trong CÙNG
    transaction với submit — caller commit, KHÔNG commit ở đây."""
    return _new_pending(
        db,
        f"{doc.loai} v{doc.so_phien_ban} - {doc.ten_goc}",
        de_tai_id=doc.de_tai_id,
        tai_lieu_do_an_id=doc.id,
    )


def create_upload_pending(db: Session, tai_khoan_id: int, ten_goc: str) -> KetQuaKiemTraTrungLap:
    """0020: kiểm tra một tệp tải lên, không gắn đề tài — caller commit."""
    return _new_pending(db, ten_goc, tai_khoan_id=tai_khoan_id)


def _label_for(db: Session, loai: str, ref_id: int) -> str:
    """WR-06: tra nhãn THEO KHÔNG GIAN id — ARCHIVE là do_an_kho.id, DOCUMENT
    là tai_lieu_do_an.id; không bao giờ đọc một id kho như id tài liệu."""
    if loai == NGUON_ARCHIVE:
        kho = db.get(DoAnKho, ref_id)
        if kho is None:
            return f"Đồ án kho #{ref_id}"
        label = f"{kho.ten_de_tai} ({kho.khoa})" if kho.khoa else kho.ten_de_tai
        return label[:255]
    doc = db.get(TaiLieuDoAn, ref_id)
    if doc is None:
        return f"Tài liệu #{ref_id}"
    topic = db.get(DeTai, doc.de_tai_id)
    if topic is None:
        return f"Tài liệu #{ref_id}"
    khoa = topic.dot_do_an.khoa if topic.dot_do_an is not None else ""
    label = f"{topic.ten_de_tai} ({khoa})" if khoa else topic.ten_de_tai
    return label[:255]


def _mark_loi(task_db: Session, ket_qua_id: int, stamp: datetime | None = None) -> None:
    """`stamp` (WR-05): chỉ lật LOI nếu bản ghi vẫn thuộc về lần chạy này —
    một lần chạy cũ thất bại muộn không được đè lên lần kiểm tra lại mới."""
    stmt = (
        update(KetQuaKiemTraTrungLap)
        .where(KetQuaKiemTraTrungLap.id == ket_qua_id)
        .where(KetQuaKiemTraTrungLap.trang_thai == DANG_KIEM_TRA)
    )
    if stamp is not None:
        stmt = stmt.where(KetQuaKiemTraTrungLap.thoi_diem == stamp)
    task_db.execute(stmt.values(trang_thai=LOI))
    task_db.commit()


def run(ket_qua_id: int, upload_text: str | None = None) -> None:
    """Chạy nền sau response 202 — mở SessionLocal riêng, broad except cố ý:
    BẤT KỲ lỗi gì cũng phải chuyển bản ghi sang LOI, không bao giờ để lại
    DANG_KIEM_TRA (Pitfall 1, 03-RESEARCH.md).

    WR-05 — dấu sở hữu: `thoi_diem` đọc từ DB lúc bắt đầu là dấu của lần chạy
    (create_pending/request_recheck đặt mới mỗi lần). Kết quả chỉ được ghi
    khi UPDATE có điều kiện (DANG_KIEM_TRA + đúng dấu) khớp đúng 1 dòng; nếu
    không (lần chạy đã hết hạn -> LOI, hoặc đã bị một lần kiểm tra lại thay
    thế) thì rollback — xóa/chèn chi tiết nằm CÙNG transaction ngắn đó, nên
    không bao giờ còn chi tiết trên bản ghi LOI hay chi tiết đan xen giữa hai
    lần chạy. Lời gọi AI nằm ngoài transaction ghi.

    0020: kết quả không gắn tài liệu (tệp tải lên) nhận văn bản qua
    `upload_text` — router đã kiểm tra trích xuất và độ dài; ref_id 0 = không
    thuộc kho, không loại trừ gì và không đưa vào chỉ mục."""
    task_db = SessionLocal()
    stamp: datetime | None = None
    completed_doc_id: int | None = None
    try:
        ket_qua = task_db.get(KetQuaKiemTraTrungLap, ket_qua_id)
        if ket_qua is None or ket_qua.trang_thai != DANG_KIEM_TRA:
            return
        stamp = ket_qua.thoi_diem
        if ket_qua.tai_lieu_do_an_id is None:
            if not upload_text:
                _mark_loi(task_db, ket_qua_id, stamp)
                return
            doc_id, text, loai_tru = 0, upload_text, []
        else:
            doc = task_db.get(TaiLieuDoAn, ket_qua.tai_lieu_do_an_id)
            if doc is None or doc.trich_xuat_loi or not doc.noi_dung_trich_xuat:
                _mark_loi(task_db, ket_qua_id, stamp)
                return
            if too_long_for_check(doc.noi_dung_trich_xuat):
                # WR-05: vượt trần của dịch vụ AI — không gọi (chắc chắn lỗi), LOI
                # không thử lại được; MH-09 hiện lý do từ DocumentOut.qua_dai_kiem_tra.
                _logger.warning(
                    "document_check.run: tài liệu %s quá dài (%s ký tự) — không gửi AI",
                    doc.id,
                    len(doc.noi_dung_trich_xuat),
                )
                _mark_loi(task_db, ket_qua_id, stamp)
                return
            doc_id, text = doc.id, doc.noi_dung_trich_xuat
            loai_tru = _same_topic_versions(task_db, doc.de_tai_id)
        nguong_doan = _get_passage_threshold(task_db)
        # Kết thúc transaction đọc trước lời gọi AI (có thể tới hàng chục giây).
        task_db.commit()

        # D-03/D-04: ngưỡng đoạn hiện hành + mọi phiên bản cùng đề tài. Tài
        # liệu CHƯA nằm trong chỉ mục (ingest chỉ sau HOAN_TAT) nên không bao
        # giờ khớp với chính nó.
        raw = get_ai_client(task_db).check_document(
            doc_id,
            text,
            _TOP_K,
            nguong_doan=nguong_doan,
            loai_tru=loai_tru,
        )

        # Xóa chi tiết cũ rồi chèn lại trong CÙNG transaction với UPDATE có
        # điều kiện bên dưới (WR-05).
        task_db.execute(
            ChiTietTrungLap.__table__.delete().where(
                ChiTietTrungLap.ket_qua_id == ket_qua_id
            )
        )
        shares = _source_shares(raw)
        topic_of = (
            dict(
                task_db.execute(
                    select(TaiLieuDoAn.id, TaiLieuDoAn.de_tai_id).where(
                        TaiLieuDoAn.id.in_(list(shares))
                    )
                ).all()
            )
            if shares
            else {}
        )
        for item in raw.get("chi_tiet", []):
            # /check-document so khớp trong không gian DOCUMENT (§3.3.5); một
            # item mang "loai" tường minh (ARCHIVE) được tôn trọng (WR-06).
            loai = item.get("loai") or NGUON_DOCUMENT
            if loai not in (NGUON_DOCUMENT, NGUON_ARCHIVE):
                loai = NGUON_DOCUMENT
            ref_id = int(item["ref_id"])
            task_db.add(
                ChiTietTrungLap(
                    ket_qua_id=ket_qua_id,
                    doi_tuong_trung=_label_for(task_db, loai, ref_id),
                    ty_le=item["ty_le"],
                    doan_nguon=item.get("doan_nguon"),
                    doan_trung=item.get("doan_trung"),
                    vi_tri=_vi_tri_with_signal(item.get("vi_tri"), item.get("tin_hieu")),
                    loai_nguon=loai,
                    nguon_id=ref_id,
                    # do_an_trung của AI nằm trong không gian DOCUMENT.
                    ty_le_nguon=shares.get(ref_id) if loai == NGUON_DOCUMENT else None,
                )
            )

        stmt = (
            update(KetQuaKiemTraTrungLap)
            .where(KetQuaKiemTraTrungLap.id == ket_qua_id)
            .where(KetQuaKiemTraTrungLap.trang_thai == DANG_KIEM_TRA)
            .where(KetQuaKiemTraTrungLap.thoi_diem == stamp)
            .values(
                trang_thai=HOAN_TAT,
                ty_le_tong=_pct(raw.get("ty_le_tong", 0.0)),
                ty_le_nguon_cao_nhat=_max_share_by_topic(shares, topic_of),
                # CR-04: phạm vi thực sự được so sánh (AI thật; bộ giả lập
                # không lọc mẫu chung nên để trống).
                so_doan=_optional_int(raw.get("so_doan")),
                so_doan_loai_tru=_optional_int(raw.get("so_doan_loai_tru")),
                ty_le_loai_tru=(
                    _pct(raw["ty_le_loai_tru"]) if raw.get("ty_le_loai_tru") is not None else None
                ),
            )
        )
        if task_db.execute(stmt).rowcount != 1:
            # Lần chạy đã hết hạn (LOI) hoặc bị kiểm tra lại thay thế — bỏ kết quả.
            task_db.rollback()
            _logger.warning(
                "document_check.run bỏ kết quả cũ cho ket_qua_id=%s (đã hết hạn/bị thay thế)",
                ket_qua_id,
            )
            return
        task_db.commit()
        completed_doc_id = doc_id or None  # 0 = tệp tải lên: không vào chỉ mục
    except Exception:
        task_db.rollback()
        try:
            _mark_loi(task_db, ket_qua_id, stamp)
        except Exception:
            task_db.rollback()
        _logger.exception("document_check.run thất bại cho ket_qua_id=%s", ket_qua_id)
    finally:
        task_db.close()

    # AISV-06 (push-on-write): chỉ SAU khi kết quả đã commit HOAN_TAT mới đưa
    # tài liệu vào chỉ mục AI để các lần nộp sau so khớp được với nó. Lỗi ở
    # đây chỉ ghi log — không bao giờ đổi kết quả kiểm tra (T-04-23).
    if completed_doc_id is not None:
        ai_index.ingest_document(completed_doc_id)


def expire_if_stale(db: Session, ket_qua: KetQuaKiemTraTrungLap) -> None:
    """Bất biến bắt buộc (trang-thai-kiem-tra-trung-lap.puml): một bản ghi
    không bao giờ ở mãi DANG_KIEM_TRA — kể cả khi tiến trình api bị khởi động
    lại giữa lúc chạy nền. Gọi trước mọi lần đọc kết quả kiểm tra."""
    if ket_qua.trang_thai != DANG_KIEM_TRA:
        return
    settings = get_settings()
    if now_utc() - ket_qua.thoi_diem < timedelta(
        seconds=settings.DOCUMENT_CHECK_TIMEOUT_SECONDS
    ):
        return
    stmt = (
        update(KetQuaKiemTraTrungLap)
        .where(KetQuaKiemTraTrungLap.id == ket_qua.id)
        .where(KetQuaKiemTraTrungLap.trang_thai == DANG_KIEM_TRA)
        .values(trang_thai=LOI)
    )
    db.execute(stmt)
    db.commit()
    db.refresh(ket_qua)


def get_check_for_doc(db: Session, doc: TaiLieuDoAn) -> KetQuaKiemTraTrungLap | None:
    return db.execute(
        select(KetQuaKiemTraTrungLap)
        .where(KetQuaKiemTraTrungLap.tai_lieu_do_an_id == doc.id)
        .options(selectinload(KetQuaKiemTraTrungLap.chi_tiet))
    ).scalar_one_or_none()


def summary(ket_qua: KetQuaKiemTraTrungLap) -> CheckSummary:
    return CheckSummary(
        id=ket_qua.id,
        trang_thai=ket_qua.trang_thai,
        ty_le_tong=float(ket_qua.ty_le_tong) if ket_qua.ty_le_tong is not None else None,
        ty_le_nguon_cao_nhat=(
            float(ket_qua.ty_le_nguon_cao_nhat)
            if ket_qua.ty_le_nguon_cao_nhat is not None
            else None
        ),
        vuot_nguong=vuot_nguong(ket_qua),
        nguong_ap_dung=float(ket_qua.nguong_ap_dung),
        nguong_tong_ap_dung=_optional_float(ket_qua.nguong_tong_ap_dung),
        ly_do_vuot_nguong=ly_do_vuot_nguong(ket_qua),
        thoi_diem=ket_qua.thoi_diem,
        **_scope(ket_qua),
    )


def _published_sources(db: Session, rows: list[ChiTietTrungLap]) -> set[tuple[str, int]]:
    """WR-07: nguồn nào là đồ án ĐÃ CÔNG BỐ trong kho — một bản ghi ARCHIVE,
    hoặc một tài liệu (DOCUMENT) của đề tài đã có dòng do_an_kho (đồ án khóa
    trước được nạp vào hệ thống, hoặc đồ án đã chốt bảo vệ)."""
    visible = {
        (NGUON_ARCHIVE, row.nguon_id)
        for row in rows
        if row.loai_nguon == NGUON_ARCHIVE and row.nguon_id is not None
    }
    doc_ids = {
        row.nguon_id
        for row in rows
        if row.loai_nguon == NGUON_DOCUMENT and row.nguon_id is not None
    }
    if doc_ids:
        archived = db.execute(
            select(TaiLieuDoAn.id)
            .join(DoAnKho, DoAnKho.de_tai_id == TaiLieuDoAn.de_tai_id)
            .where(TaiLieuDoAn.id.in_(doc_ids))
        ).scalars()
        visible |= {(NGUON_DOCUMENT, doc_id) for doc_id in archived}
    return visible


def _per_source_share(
    ket_qua: KetQuaKiemTraTrungLap | None, rows: list[ChiTietTrungLap]
) -> list[CheckMatch]:
    """MH-14/MH-09 "Đồ án trùng": tỷ lệ theo từng đồ án nguồn.

    CR-01 (04-REVIEW): đọc thẳng tỷ lệ theo nguồn của AI đã lưu ở
    chi_tiet_trung_lap.ty_le_nguon (0012) — cùng thống kê với quyết định vượt
    ngưỡng, không ước lượng lại. Hai nguồn trùng nhãn thì cộng. Dòng cũ không
    có ty_le_nguon: ước lượng của 04-07 (ty_le_tong × ký tự đoạn của nguồn / ký
    tự mọi đoạn), rồi tới điểm đoạn cao nhất khi thiếu cả ty_le_tong."""
    stored: dict[str, dict[tuple[str | None, int | None], float]] = {}
    chars: dict[str, int] = {}
    best: dict[str, float] = {}
    for row in rows:
        label = row.doi_tuong_trung
        chars[label] = chars.get(label, 0) + len(row.doan_nguon or "")
        best[label] = max(best.get(label, 0.0), float(row.ty_le))
        if row.ty_le_nguon is not None:
            stored.setdefault(label, {})[(row.loai_nguon, row.nguon_id)] = float(
                row.ty_le_nguon
            )
    total_chars = sum(chars.values())
    ty_le_tong = (
        float(ket_qua.ty_le_tong)
        if ket_qua is not None and ket_qua.ty_le_tong is not None
        else None
    )
    shares: dict[str, float] = {}
    for label in chars:
        if label in stored:
            shares[label] = round(min(sum(stored[label].values()), 100.0), 2)
        elif ty_le_tong is not None and total_chars > 0:
            shares[label] = round(ty_le_tong * chars[label] / total_chars, 1)
        else:
            shares[label] = best[label]
    return sorted(
        (CheckMatch(doi_tuong_trung=k, ty_le=v) for k, v in shares.items()),
        key=lambda m: (-m.ty_le, m.doi_tuong_trung),
    )


def detail(db: Session, doc: TaiLieuDoAn, user: CurrentUser) -> CheckDetail:
    """Router đã gọi expire_if_stale + kiểm tra tồn tại (404) trước khi gọi
    hàm này — vẫn phòng thủ khi ket_qua vắng mặt để hàm luôn trả được kết quả.

    WR-07: với SINH_VIEN, `doan_trung` (văn bản của tài liệu nguồn) chỉ được
    trả khi nguồn là đồ án đã vào kho; nguồn là đề cương/báo cáo chưa công bố
    của sinh viên khác chỉ lộ tên đề tài, khóa và tỷ lệ. GV/Bộ môn thấy đủ."""
    ket_qua = get_check_for_doc(db, doc)
    topic = db.get(DeTai, doc.de_tai_id)
    ten_de_tai = topic.ten_de_tai if topic is not None else ""
    sinh_vien = None
    if topic is not None and topic.sinh_vien is not None:
        sinh_vien = PersonRef(
            id=topic.sinh_vien.id,
            ho_ten=topic.sinh_vien.ho_ten or "",
            ma=topic.sinh_vien.ma_so_sinh_vien,
        )

    chi_tiet_rows = list(ket_qua.chi_tiet) if ket_qua is not None else []
    redact = user.vai_tro == VaiTro.SINH_VIEN
    published = _published_sources(db, chi_tiet_rows) if redact else set()

    def _hidden(row: ChiTietTrungLap) -> bool:
        if not redact or row.doan_trung is None:
            return False
        return (row.loai_nguon, row.nguon_id) not in published

    chi_tiet = [
        CheckSegment(
            doi_tuong_trung=row.doi_tuong_trung,
            doan_nguon=row.doan_nguon,
            doan_trung=None if hidden else row.doan_trung,
            vi_tri=row.vi_tri,
            ty_le=float(row.ty_le),
            doan_trung_an=hidden,
        )
        for row in chi_tiet_rows
        for hidden in [_hidden(row)]
    ]

    do_an_trung = _per_source_share(ket_qua, chi_tiet_rows)

    return CheckDetail(
        id=ket_qua.id if ket_qua is not None else 0,
        trang_thai=ket_qua.trang_thai if ket_qua is not None else DANG_KIEM_TRA,
        ty_le_tong=(
            float(ket_qua.ty_le_tong)
            if ket_qua is not None and ket_qua.ty_le_tong is not None
            else None
        ),
        ty_le_nguon_cao_nhat=(
            float(ket_qua.ty_le_nguon_cao_nhat)
            if ket_qua is not None and ket_qua.ty_le_nguon_cao_nhat is not None
            else None
        ),
        vuot_nguong=vuot_nguong(ket_qua) if ket_qua is not None else None,
        nguong_ap_dung=float(ket_qua.nguong_ap_dung) if ket_qua is not None else 0.0,
        nguong_tong_ap_dung=_optional_float(ket_qua.nguong_tong_ap_dung) if ket_qua is not None else None,
        ly_do_vuot_nguong=ly_do_vuot_nguong(ket_qua) if ket_qua is not None else None,
        thoi_diem=ket_qua.thoi_diem if ket_qua is not None else now_utc(),
        **(_scope(ket_qua) if ket_qua is not None else {}),
        tai_lieu=to_document_out(doc),
        de_tai_id=doc.de_tai_id,
        ten_de_tai=ten_de_tai,
        sinh_vien=sinh_vien,
        do_an_trung=do_an_trung,
        chi_tiet=chi_tiet,
    )


_UPLOAD_NOT_FOUND_DETAIL = "Không tìm thấy kết quả kiểm tra"
# shortcut: chỉ trả 50 lần kiểm tra gần nhất, chưa phân trang — thêm phân trang khi cần xem cũ hơn.
_UPLOAD_HISTORY_LIMIT = 50
_UPLOAD_MAX_RUNNING = 2
_UPLOAD_BUSY_DETAIL = (
    f"Bạn đang có {_UPLOAD_MAX_RUNNING} lần kiểm tra chưa xong — chờ có kết quả rồi kiểm tra tiếp"
)


def upload_summary(ket_qua: KetQuaKiemTraTrungLap) -> UploadCheckSummary:
    return UploadCheckSummary(
        **summary(ket_qua).model_dump(), ten_tep=ket_qua.doi_tuong_duoc_kiem_tra or ""
    )


def upload_detail(ket_qua: KetQuaKiemTraTrungLap) -> UploadCheckDetail:
    """0020: chỉ GV/Bộ môn dùng được nên không cần ẩn đoạn nguồn như với SV (WR-07)."""
    rows = list(ket_qua.chi_tiet)
    return UploadCheckDetail(
        **upload_summary(ket_qua).model_dump(),
        do_an_trung=_per_source_share(ket_qua, rows),
        chi_tiet=[
            CheckSegment(
                doi_tuong_trung=row.doi_tuong_trung,
                doan_nguon=row.doan_nguon,
                doan_trung=row.doan_trung,
                vi_tri=row.vi_tri,
                ty_le=float(row.ty_le),
            )
            for row in rows
        ],
    )


def list_uploads(db: Session, tai_khoan_id: int) -> list[KetQuaKiemTraTrungLap]:
    rows = db.execute(
        select(KetQuaKiemTraTrungLap)
        .where(KetQuaKiemTraTrungLap.tai_khoan_id == tai_khoan_id)
        .order_by(KetQuaKiemTraTrungLap.thoi_diem.desc(), KetQuaKiemTraTrungLap.id.desc())
        .limit(_UPLOAD_HISTORY_LIMIT)
    ).scalars().all()
    for row in rows:
        expire_if_stale(db, row)
    return list(rows)


def ensure_upload_quota(db: Session, tai_khoan_id: int) -> None:
    """Mỗi người tối đa _UPLOAD_MAX_RUNNING lần kiểm tra đang chạy, để một
    người không làm dịch vụ AI quá tải; hai request đồng thời có thể vượt 1."""
    running = db.execute(
        select(KetQuaKiemTraTrungLap)
        .where(KetQuaKiemTraTrungLap.tai_khoan_id == tai_khoan_id)
        .where(KetQuaKiemTraTrungLap.trang_thai == DANG_KIEM_TRA)
    ).scalars().all()
    for row in running:
        expire_if_stale(db, row)
    if sum(row.trang_thai == DANG_KIEM_TRA for row in running) >= _UPLOAD_MAX_RUNNING:
        raise HTTPException(status_code=429, detail=_UPLOAD_BUSY_DETAIL)


def get_upload_or_404(db: Session, user: CurrentUser, ket_qua_id: int) -> KetQuaKiemTraTrungLap:
    """Chỉ người tải tệp lên xem được; kết quả của người khác trả 404, không lộ là có tồn tại."""
    ket_qua = db.get(KetQuaKiemTraTrungLap, ket_qua_id)
    if ket_qua is None or ket_qua.tai_khoan_id != user.tai_khoan_id:
        raise HTTPException(status_code=404, detail=_UPLOAD_NOT_FOUND_DETAIL)
    expire_if_stale(db, ket_qua)
    return ket_qua


def request_recheck(
    db: Session, ket_qua: KetQuaKiemTraTrungLap, doc: TaiLieuDoAn | None = None
) -> None:
    """Task 2 (POST /recheck): chỉ cho phép khi đang LOI — conditional UPDATE
    (rowcount 0 -> 409); xóa chi tiết cũ, commit, router mới schedule `run`.
    IN-11: tài liệu không trích xuất được văn bản -> 409 (chạy lại chắc chắn
    lại LOI; cần nộp file khác)."""
    if doc is not None and (doc.trich_xuat_loi or not doc.noi_dung_trich_xuat):
        raise HTTPException(status_code=409, detail=_RECHECK_NO_TEXT_DETAIL)
    if doc is not None and too_long_for_check(doc.noi_dung_trich_xuat):
        # WR-05: chạy lại chắc chắn lại LOI — cần nộp bản ngắn hơn.
        raise HTTPException(status_code=409, detail=too_long_detail(doc.noi_dung_trich_xuat))
    stmt = (
        update(KetQuaKiemTraTrungLap)
        .where(KetQuaKiemTraTrungLap.id == ket_qua.id)
        .where(KetQuaKiemTraTrungLap.trang_thai == LOI)
        .values(trang_thai=DANG_KIEM_TRA, thoi_diem=now_utc())
    )
    result = db.execute(stmt)
    if result.rowcount == 0:
        db.rollback()
        raise HTTPException(status_code=409, detail=_RECHECK_NOT_LOI_DETAIL)
    db.execute(
        ChiTietTrungLap.__table__.delete().where(ChiTietTrungLap.ket_qua_id == ket_qua.id)
    )
    db.commit()
    db.refresh(ket_qua)
