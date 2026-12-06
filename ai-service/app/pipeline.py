"""Pipeline kiểm tra trùng lặp (AISV-02..05) — các hàm plan 04-04 gọi trực tiếp.

- ingest / ingest_many : REPLACE theo (loai, ma_nguon), một lần encode cho cả lô
- check_title          : tìm tiêu đề gần nghĩa trong phân vùng tieu_de
- score_document       : điểm ngữ nghĩa + nguyên văn (độ phủ vân tay) tốt nhất của từng câu
- check_document       : áp ngưỡng (theo request, D-04) → tỷ lệ, đồ án, đoạn trùng
- reembed_missing      : encode (một lần) các chunk thiếu embedding cho mô hình hiện tại
- rebuild              : dựng lại chỉ mục bộ nhớ từ thesis_ai, KHÔNG encode
"""
import difflib
import hashlib
import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.embedding import Encoder
from app.fingerprint import sentence_kgrams
from app.index import TAI_LIEU, TIEU_DE, ChunkRow, CorpusIndex, group_key, partition_of
from app.models import (
    LOAI_ARCHIVE,
    LOAI_DOCUMENT,
    LOAI_TOPIC,
    Chunk,
    Embedding,
    IndexMetadata,
)
from app.nlp.boilerplate import strip_boilerplate
from app.nlp.chunking import sentences
from app.nlp.normalize import nfc, one_line, syllables

logger = logging.getLogger("ai_service.pipeline")

# Các thao tác ghi (ingest/reindex) được tuần tự hóa: tránh hai lần thay thế
# cùng một nguồn chen nhau giữa DB và bộ nhớ. Tìm kiếm không cần khóa này.
_WRITE_LOCK = threading.Lock()


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class RecentVectors:
    """CR-02: vector câu của các lần /check-document gần đây, theo ref_id
    (tai_lieu_do_an.id) + băm câu. Web API ingest DOCUMENT ngay sau khi kiểm
    tra xong cùng văn bản đó → ingest dùng lại vector, không mã hóa lần hai
    (~30 s CPU với một báo cáo ~100 trang). Bị chặn theo tổng số vector và
    thời gian sống; lấy ra là xóa (mỗi lần kiểm tra dùng cho đúng một ingest)."""

    def __init__(self, max_vectors: int = 20_000, ttl_seconds: float = 900.0) -> None:
        self.max_vectors = max_vectors
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._items: OrderedDict[int, tuple[float, dict[str, np.ndarray]]] = OrderedDict()
        self._size = 0

    def put(self, ref_id: int, texts: list[str], vectors: np.ndarray) -> None:
        if ref_id <= 0 or not texts or len(texts) > self.max_vectors:
            return
        entry = {_sha256(t): v for t, v in zip(texts, vectors)}
        with self._lock:
            self._drop(ref_id)
            self._items[ref_id] = (time.monotonic(), entry)
            self._size += len(entry)
            while self._size > self.max_vectors and self._items:
                self._drop(next(iter(self._items)))

    def take(self, ref_id: int) -> dict[str, np.ndarray]:
        with self._lock:
            item = self._items.get(ref_id)
            self._drop(ref_id)
        if item is None or time.monotonic() - item[0] > self.ttl_seconds:
            return {}
        return item[1]

    def _drop(self, ref_id: int) -> None:
        old = self._items.pop(ref_id, None)
        if old is not None:
            self._size -= len(old[1])


RECENT = RecentVectors()


def chunk_texts(loai: str, text: str) -> list[str]:
    """Văn bản → danh sách chunk (đã NFC)."""
    if loai in (LOAI_TOPIC, LOAI_ARCHIVE):
        title = one_line(text)
        return [title] if title else []
    if loai == LOAI_DOCUMENT:
        return sentences(strip_boilerplate(text).lines)
    raise ValueError(f"loai_nguon không hỗ trợ: {loai}")


@dataclass(frozen=True)
class IngestItem:
    loai: str
    ma_nguon: int
    text: str
    # Chỉ DOCUMENT: de_tai.id — các phiên bản của một đề tài là một nhóm khi
    # đếm cụm phổ biến (fingerprint.py). None → nguồn là nhóm riêng.
    nhom: int | None = None


def _is_unchanged(
    session: Session, encoder: Encoder, loai: str, ma_nguon: int, hashes: list[str]
) -> tuple[bool, int | None]:
    """(văn bản không đổi và đủ embedding của mô hình hiện tại, nhóm đang lưu)."""
    stored = session.execute(
        select(Chunk.id, Chunk.bam_noi_dung, Chunk.nhom)
        .where(Chunk.loai_nguon == loai, Chunk.ma_nguon == ma_nguon)
        .order_by(Chunk.thu_tu)
    ).all()
    nhom = stored[0][2] if stored else None
    if [h for _, h, _ in stored] != hashes:
        return False, nhom
    if not stored:
        return True, nhom
    with_embedding = session.scalar(
        select(func.count(Embedding.id)).where(
            Embedding.chunk_id.in_([cid for cid, _, _ in stored]),
            Embedding.ten_model == encoder.name,
            Embedding.so_chieu == encoder.dim,  # IN-05: cùng tiêu chí với rebuild
        )
    )
    return with_embedding == len(stored), nhom


def _upsert_index_metadata(session: Session, ten_model: str) -> None:
    so_vector = session.scalar(
        select(func.count(Embedding.id)).where(Embedding.ten_model == ten_model)
    )
    meta = session.scalar(select(IndexMetadata).where(IndexMetadata.ten_model == ten_model))
    if meta is None:
        session.add(IndexMetadata(ten_model=ten_model, so_vector=so_vector, cap_nhat_luc=_utcnow()))
    else:
        meta.so_vector = so_vector
        meta.cap_nhat_luc = _utcnow()


def ingest_many(
    session: Session, index: CorpusIndex, encoder: Encoder, items: list[IngestItem]
) -> list[int]:
    """Ingest cả lô với MỘT lần encode; trả số chunk của từng mục.

    Ngữ nghĩa REPLACE theo (loai, ma_nguon): mọi chunk cũ của nguồn bị thay;
    văn bản không sinh chunk nào để lại nguồn rỗng. Nguồn không đổi (cùng
    chuỗi băm + đã có embedding của mô hình hiện tại) → không encode; nếu chỉ
    nhóm (nhom) đổi thì cập nhật nhóm, không nạp lại.
    """
    with _WRITE_LOCK:
        planned: list[tuple[IngestItem, list[str]]] = []
        regrouped: list[IngestItem] = []
        counts: list[int] = []
        # Mục cuối cùng thắng khi một lô lặp lại cùng nguồn.
        last_of: dict[tuple[str, int], int] = {}
        for pos, item in enumerate(items):
            last_of[(item.loai, item.ma_nguon)] = pos
        for pos, item in enumerate(items):
            texts = chunk_texts(item.loai, item.text)
            counts.append(len(texts))
            if last_of[(item.loai, item.ma_nguon)] != pos:
                continue
            hashes = [_sha256(t) for t in texts]
            unchanged, stored_nhom = _is_unchanged(session, encoder, item.loai, item.ma_nguon, hashes)
            if unchanged:
                if texts and stored_nhom != item.nhom:
                    regrouped.append(item)
                continue
            planned.append((item, texts))

        if regrouped:
            try:
                for item in regrouped:
                    session.execute(
                        update(Chunk)
                        .where(Chunk.loai_nguon == item.loai, Chunk.ma_nguon == item.ma_nguon)
                        .values(nhom=item.nhom)
                    )
                session.commit()
            except Exception:
                session.rollback()
                raise
            for item in regrouped:
                if item.loai == LOAI_DOCUMENT:
                    index.set_group(item.ma_nguon, item.nhom)

        if not planned:
            return counts

        # CR-02: câu của tài liệu vừa /check-document dùng lại vector đã mã
        # hóa lúc kiểm tra; chỉ câu chưa có mới được mã hóa (một lần cho lô).
        all_texts = [t for _, texts in planned for t in texts]
        reuse: dict[str, np.ndarray] = {}
        for item, _ in planned:
            if item.loai == LOAI_DOCUMENT:
                reuse.update(RECENT.take(item.ma_nguon))
        hashes = [_sha256(t) for t in all_texts]
        missing = [i for i, h in enumerate(hashes) if h not in reuse]
        vectors = np.empty((len(all_texts), encoder.dim), dtype=np.float32)
        if missing:
            vectors[missing] = encoder.encode([all_texts[i] for i in missing])
        for i, h in enumerate(hashes):
            if h in reuse:
                vectors[i] = reuse[h]

        new_rows: list[tuple[IngestItem, list[ChunkRow], np.ndarray]] = []
        offset = 0
        try:
            for item, texts in planned:
                old_ids = select(Chunk.id).where(
                    Chunk.loai_nguon == item.loai, Chunk.ma_nguon == item.ma_nguon
                )
                # Xóa tường minh embedding trước (không phụ thuộc PRAGMA
                # foreign_keys của SQLite); MySQL còn có ON DELETE CASCADE.
                session.execute(delete(Embedding).where(Embedding.chunk_id.in_(old_ids)))
                session.execute(
                    delete(Chunk).where(
                        Chunk.loai_nguon == item.loai, Chunk.ma_nguon == item.ma_nguon
                    )
                )
                chunks = [
                    Chunk(
                        loai_nguon=item.loai,
                        ma_nguon=item.ma_nguon,
                        thu_tu=i,
                        noi_dung=t,
                        bam_noi_dung=_sha256(t),
                        nhom=item.nhom,
                    )
                    for i, t in enumerate(texts, start=1)
                ]
                session.add_all(chunks)
                session.flush()
                item_vectors = vectors[offset : offset + len(texts)]
                offset += len(texts)
                session.add_all(
                    Embedding(
                        chunk_id=c.id,
                        ten_model=encoder.name,
                        so_chieu=encoder.dim,
                        vector=v.astype("<f4").tobytes(),
                    )
                    for c, v in zip(chunks, item_vectors)
                )
                rows = [ChunkRow(c.id, c.loai_nguon, c.ma_nguon, c.thu_tu, c.noi_dung, c.nhom) for c in chunks]
                new_rows.append((item, rows, item_vectors))
            session.flush()
            _upsert_index_metadata(session, encoder.name)
            session.commit()
        except Exception:
            session.rollback()
            raise

        with index.lock:
            for item, rows, item_vectors in new_rows:
                index.remove_source(item.loai, item.ma_nguon)
                index.add(partition_of(item.loai), rows, item_vectors)
        return counts


def ingest(
    session: Session,
    index: CorpusIndex,
    encoder: Encoder,
    loai: str,
    ma_nguon: int,
    text: str,
    nhom: int | None = None,
) -> int:
    """Ingest một nguồn (REPLACE); trả số chunk. Đúng một encode khi có thay đổi."""
    return ingest_many(session, index, encoder, [IngestItem(loai, ma_nguon, text, nhom)])[0]


def _ty_le(score: float) -> float:
    return round(min(max(float(score), 0.0), 1.0) * 100, 2)


def check_title(
    index: CorpusIndex, encoder: Encoder, text: str, top_k: int, nguong: float | None
) -> list[dict]:
    """Top-k đề tài/đồ án gần nghĩa: [{ref_id, loai, ty_le}] với ty_le = cosine×100."""
    query = one_line(text)
    if not query or index.size(TIEU_DE) == 0:
        return []
    vector = encoder.encode([query])
    scores, ids = index.search(TIEU_DE, vector, top_k * 3)
    best: dict[tuple[str, int], float] = {}
    for score, chunk_id in zip(scores[0], ids[0]):
        if chunk_id < 0:
            continue
        row = index.row(TIEU_DE, int(chunk_id))
        if row is None:
            continue
        key = (row.loai, row.ma_nguon)
        ty_le = _ty_le(score)
        if ty_le > best.get(key, -1.0):
            best[key] = ty_le
    matches = [
        {"ref_id": ma_nguon, "loai": loai, "ty_le": ty_le}
        for (loai, ma_nguon), ty_le in best.items()
        if nguong is None or ty_le >= nguong
    ]
    matches.sort(key=lambda m: (-m["ty_le"], m["ref_id"], m["loai"]))
    return matches[:top_k]


@dataclass(frozen=True)
class RebuildStats:
    loaded: int
    thieu_embedding: int


def rebuild(session: Session, index: CorpusIndex, encoder: Encoder) -> RebuildStats:
    """Dựng lại chỉ mục bộ nhớ từ thesis_ai — KHÔNG gọi encode (D-02).

    Chunk chưa có embedding cho mô hình hiện tại được đếm (thieu_embedding) để
    /reindex bù; index_metadata lệch với số vector nạp được → ghi cảnh báo.
    """
    rows = session.execute(
        select(
            Chunk.id,
            Chunk.loai_nguon,
            Chunk.ma_nguon,
            Chunk.thu_tu,
            Chunk.noi_dung,
            Chunk.nhom,
            Embedding.so_chieu,
            Embedding.vector,
        )
        .join(Embedding, Embedding.chunk_id == Chunk.id)
        .where(Embedding.ten_model == encoder.name)
        .order_by(Chunk.id)
    ).all()
    total_chunks = session.scalar(select(func.count(Chunk.id))) or 0

    grouped: dict[str, tuple[list[ChunkRow], list[np.ndarray]]] = {}
    loaded = 0
    for cid, loai, ma_nguon, thu_tu, noi_dung, nhom, so_chieu, blob in rows:
        if so_chieu != encoder.dim:
            continue
        part_rows, part_vecs = grouped.setdefault(partition_of(loai), ([], []))
        part_rows.append(ChunkRow(cid, loai, ma_nguon, thu_tu, noi_dung, nhom))
        part_vecs.append(np.frombuffer(blob, dtype="<f4"))
        loaded += 1

    with index.lock:
        index.clear()
        for part, (part_rows, part_vecs) in grouped.items():
            index.add(part, part_rows, np.vstack(part_vecs))

    meta = session.scalar(select(IndexMetadata).where(IndexMetadata.ten_model == encoder.name))
    if meta is not None and meta.so_vector != loaded:
        logger.warning(
            "index_metadata lệch: so_vector=%s nhưng nạp được %s vector cho %s",
            meta.so_vector,
            loaded,
            encoder.name,
        )
    thieu = int(total_chunks) - loaded
    if thieu:
        logger.warning("%s chunk chưa có embedding cho %s (dùng /reindex)", thieu, encoder.name)
    return RebuildStats(loaded=loaded, thieu_embedding=thieu)


# ---------------------------------------------------------------------------
# Kiểm tra tài liệu (AISV-04, AISV-05, D-03)
# ---------------------------------------------------------------------------

NGUYEN_VAN = "NGUYEN_VAN"
SUA_NHE = "SUA_NHE"  # chỉ là nhãn đoạn: đoạn đa số ký tự do vân tay nhưng chữ không khớp y hệt nguồn
NGU_NGHIA = "NGU_NGHIA"
# Tỷ lệ khớp chữ (_ty_le_khop_chu) dưới mức này → SUA_NHE. Bản chép y hệt = 1;
# 400 đoạn sửa nhẹ mô phỏng (evaluation/obfuscate.sua_nhe) có trung vị 0,958,
# lớn nhất 0,99. Không dùng diem_nguyen_van: vân tay winnowing hụt tới w−1 âm
# tiết ở mỗi mép câu nên đoạn chép y hệt chỉ đạt 72–96 % (kiểm thử 24/11/2026).
NGUONG_SUA_NHE = 0.99
MAX_PASSAGE_SENTENCES = 6
# Cờ NGU_NGHIA cần chỗ dựa đoạn văn: câu phải nằm trong chuỗi ≥ 2 câu liên
# tiếp gắn cờ cùng một nguồn (plan 04-04). Trên tập hiệu chỉnh, câu tự viết
# theo khuôn câu chung của lĩnh vực đạt cosine cao với MỘT câu lẻ của đồ án
# khác (bách phân vị 90 = 80,1 %) và làm tỷ lệ tổng của cặp không liên quan
# lên 32–35 %; câu diễn đạt lại thì đi thành đoạn liền nhau cùng nguồn.
# Cờ NGUYEN_VAN (vân tay) là bằng chứng mạnh nên đứng một mình vẫn giữ.
MIN_RUN_NGU_NGHIA = 2


@dataclass(frozen=True)
class ChunkScore:
    vi_tri: int  # thứ tự câu trong tài liệu được kiểm tra (từ 1)
    text: str
    n_chars: int
    sem_ref: int | None
    sem_text: str | None
    sem_thu_tu: int | None
    sem_score: float
    verb_ref: int | None
    verb_text: str | None
    verb_thu_tu: int | None
    verb_score: float
    sem_group: int | None = None
    verb_group: int | None = None


@dataclass(frozen=True)
class DocumentScores:
    chunks: list[ChunkScore]
    removed: int
    # CR-04: % ký tự bị loại như phần mẫu chung (không được kiểm tra).
    ty_le_loai_tru: float = 0.0


def score_document(
    index: CorpusIndex,
    encoder: Encoder,
    text: str,
    exclude_refs: set[int] | frozenset[int],
    strip: bool = True,
    pho_bien: int = 4,
    cache_ref: int | None = None,
) -> DocumentScores:
    """Điểm tốt nhất của từng câu so với kho DOCUMENT (không phụ thuộc ngưỡng).

    strip=False chỉ dành cho ablation của plan 04-04. Một lần encode cho mọi
    câu; nguồn thuộc exclude_refs không bao giờ được so khớp. Điểm nguyên văn
    = độ phủ vân tay (fingerprint.py) với k, w của chỉ mục; k-gram có trong ≥
    pho_bien nhóm đề tài khác (không kể nhóm bị loại trừ) bị bỏ qua.
    """
    ty_le_loai_tru = 0.0
    if strip:
        stripped = strip_boilerplate(text)
        lines, removed = stripped.lines, stripped.removed
        if stripped.total_chars:
            ty_le_loai_tru = round(100 * stripped.removed_chars / stripped.total_chars, 2)
    else:
        lines, removed = [line for line in nfc(text).split("\n") if line], 0
    sents = sentences(lines)
    if not sents:
        return DocumentScores([], removed, ty_le_loai_tru)

    vectors = encoder.encode(sents)
    if strip and cache_ref:
        # CR-02: ingest DOCUMENT kế tiếp của cùng tài liệu dùng lại các vector này.
        RECENT.put(int(cache_ref), sents, vectors)
    excluded = frozenset(int(r) for r in exclude_refs)

    # WR-02 (04-REVIEW): dưới index.lock chỉ tìm FAISS và lấy ẢNH CHỤP bất
    # biến của chỉ mục vân tay (biên dịch lại một lần sau mỗi ingest); phần
    # so nguyên văn chạy ngoài khóa để /check-title không phải chờ.
    sem_rows: list[ChunkRow | None] = []
    sem_scores: list[float] = []
    with index.lock:
        part = index.partition(TAI_LIEU)
        n_excluded = sum(len(part.by_source.get((LOAI_DOCUMENT, r), [])) for r in excluded)
        k = min(index.size(TAI_LIEU), n_excluded + 10)
        scores, ids = index.search(TAI_LIEU, vectors, k)
        for pos in range(len(sents)):
            sem_row, sem_score = None, 0.0
            for score, cid in zip(scores[pos], ids[pos]):
                if cid < 0:
                    continue
                row = part.rows.get(int(cid))
                if row is not None and row.ma_nguon not in excluded:
                    sem_row, sem_score = row, float(score)
                    break
            sem_rows.append(sem_row)
            sem_scores.append(sem_score)
        snapshot = part.van_tay.snapshot() if part.van_tay is not None else None

    best_ids: list[int | None] = [None] * len(sents)
    best_scores = [0.0] * len(sents)
    if snapshot is not None:
        queries = [sentence_kgrams(s, snapshot.k) for s in sents]
        for pos, (cid, score) in enumerate(snapshot.match(queries, excluded, pho_bien)):
            best_ids[pos], best_scores[pos] = cid, score

    with index.lock:
        verb_rows = [part.rows.get(cid) if cid is not None else None for cid in best_ids]

    out: list[ChunkScore] = []
    for pos, sent in enumerate(sents):
        sem_row, sem_score = sem_rows[pos], sem_scores[pos]
        verb_row = verb_rows[pos]
        verb_score = best_scores[pos] if verb_row is not None else 0.0
        out.append(
            ChunkScore(
                vi_tri=pos + 1,
                text=sent,
                n_chars=len(sent),
                sem_ref=sem_row.ma_nguon if sem_row else None,
                sem_text=sem_row.noi_dung if sem_row else None,
                sem_thu_tu=sem_row.thu_tu if sem_row else None,
                sem_score=sem_score,
                verb_ref=verb_row.ma_nguon if verb_row else None,
                verb_text=verb_row.noi_dung if verb_row else None,
                verb_thu_tu=verb_row.thu_tu if verb_row else None,
                verb_score=verb_score,
                sem_group=group_key(sem_row.ma_nguon, sem_row.nhom) if sem_row else None,
                verb_group=group_key(verb_row.ma_nguon, verb_row.nhom) if verb_row else None,
            )
        )
    return DocumentScores(out, removed, ty_le_loai_tru)


def _weighted(values: list[tuple[float, int]]) -> float:
    total = sum(w for _, w in values)
    if total == 0:
        return 0.0
    return round(100 * sum(v * w for v, w in values) / total, 2)


def _flag_group(flag: tuple[ChunkScore, str, int, tuple[int, str], float]) -> int:
    """Khóa nhóm đề tài của một câu bị gắn cờ (nhom nếu có, fallback -ref_id)
    để chép xen kẽ giữa nhiều phiên bản / đề cương + báo cáo cùng 1 đồ án không
    bị đứt chuỗi min_run hoặc bị chia nhỏ tỷ lệ trùng."""
    c, sig, ref, _, _ = flag
    grp = c.verb_group if sig == NGUYEN_VAN else c.sem_group
    return grp if grp is not None else -int(ref)


def flag_chunks(
    chunks: list[ChunkScore],
    nguong_doan: float,
    nguong_nguyen_van: float,
    min_run_ngu_nghia: int = MIN_RUN_NGU_NGHIA,
) -> list[tuple[ChunkScore, str, int, tuple[int, str], float] | None]:
    """Cờ của từng câu (thẳng hàng với chunks, None = không gắn cờ) theo quy
    tắc của check_document, đã bỏ cờ NGU_NGHIA đứng lẻ."""
    # (chunk, tín hiệu, ref, (thu_tu, câu nguồn), điểm kích hoạt)
    flags: list[tuple[ChunkScore, str, int, tuple[int, str], float] | None] = []
    for c in chunks:
        if c.verb_ref is not None and c.verb_score * 100 >= nguong_nguyen_van:
            flags.append((c, NGUYEN_VAN, c.verb_ref, (c.verb_thu_tu, c.verb_text), c.verb_score))
        elif c.sem_ref is not None and c.sem_score * 100 >= nguong_doan:
            flags.append((c, NGU_NGHIA, c.sem_ref, (c.sem_thu_tu, c.sem_text), c.sem_score))
        else:
            flags.append(None)

    # Bỏ cờ NGU_NGHIA đứng lẻ (chuỗi cùng nhóm đề tài ngắn hơn min_run_ngu_nghia).
    i = 0
    while i < len(flags):
        if flags[i] is None:
            i += 1
            continue
        grp_i = _flag_group(flags[i])
        j = i
        while j + 1 < len(flags) and flags[j + 1] is not None and _flag_group(flags[j + 1]) == grp_i:
            j += 1
        if j - i + 1 < min_run_ngu_nghia:
            for k in range(i, j + 1):
                if flags[k][1] == NGU_NGHIA:
                    flags[k] = None
        i = j + 1
    return flags


def _ty_le_khop_chu(doan: str, nguon: str) -> float:
    """Phần âm tiết của đoạn nộp nằm trong các khối trùng liên tục với đoạn
    nguồn, chia cho độ dài lớn hơn giữa đoạn nộp và phần nguồn được căn khớp —
    nên cả thay từ lẫn bỏ từ đều làm giảm tỷ lệ; câu nguồn thừa ngoài phần căn
    khớp thì không."""
    q, s = syllables(doan), syllables(nguon)
    blocks = [b for b in difflib.SequenceMatcher(None, q, s, autojunk=False).get_matching_blocks() if b.size]
    if not blocks:
        return 0.0
    span = blocks[-1].b + blocks[-1].size - blocks[0].b
    return sum(b.size for b in blocks) / max(len(q), span)


def check_document(
    scores: DocumentScores,
    nguong_doan: float,
    nguong_nguyen_van: float,
    top_k: int,
    chi_tiet_toi_da: int,
    min_run_ngu_nghia: int = MIN_RUN_NGU_NGHIA,
) -> dict:
    """Áp ngưỡng lên điểm từng câu → phản hồi /check-document.

    Câu bị gắn cờ NGUYEN_VAN khi độ phủ vân tay×100 ≥ nguong_nguyen_van (bằng
    chứng mạnh hơn nên thắng), ngược lại NGU_NGHIA khi cosine×100 ≥ nguong_doan.
    Cờ NGU_NGHIA chỉ được giữ khi câu thuộc chuỗi ≥ min_run_ngu_nghia câu liên
    tiếp gắn cờ cùng một nguồn (bất kể tín hiệu). ty_le_tong = tỷ lệ ký tự bị
    gắn cờ; đoạn trùng = chuỗi câu liên tiếp gắn cờ cùng một nguồn (tối đa 6 câu).
    Đoạn có ≥ nửa ký tự gắn cờ nguyên văn mang nhãn SUA_NHE khi tỷ lệ khớp chữ
    với đoạn nguồn < NGUONG_SUA_NHE, ngược lại NGUYEN_VAN; còn lại NGU_NGHIA.
    """
    chunks = scores.chunks
    total_chars = sum(c.n_chars for c in chunks)
    flags = flag_chunks(chunks, nguong_doan, nguong_nguyen_van, min_run_ngu_nghia)

    flagged_chars = sum(f[0].n_chars for f in flags if f)
    # Gom tỷ lệ theo nhóm đề tài (nhom) để tránh tách vụn khi trùng nhiều phiên bản
    # cùng một đồ án; chọn ref_id đóng góp nhiều ký tự nhất trong nhóm làm đại diện.
    per_group_chars: dict[int, int] = {}
    per_group_refs: dict[int, dict[int, int]] = {}
    for f in flags:
        if f:
            grp = _flag_group(f)
            per_group_chars[grp] = per_group_chars.get(grp, 0) + f[0].n_chars
            ref_counts = per_group_refs.setdefault(grp, {})
            ref_counts[f[2]] = ref_counts.get(f[2], 0) + f[0].n_chars

    grouped_matches: list[dict] = []
    for grp, total_n in per_group_chars.items():
        best_ref = min(
            per_group_refs[grp].items(),
            key=lambda kv: (-kv[1], kv[0]),
        )[0]
        grouped_matches.append({"ref_id": best_ref, "ty_le": round(100 * total_n / total_chars, 2)})

    do_an_trung = sorted(
        grouped_matches,
        key=lambda d: (-d["ty_le"], d["ref_id"]),
    )[:top_k]

    runs: list[list[tuple]] = []
    prev = None
    for f in flags:
        if f is None:
            prev = None
            continue
        if prev is not None and _flag_group(prev) == _flag_group(f) and len(runs[-1]) < MAX_PASSAGE_SENTENCES:
            runs[-1].append(f)
        else:
            runs.append([f])
        prev = f

    chi_tiet = []
    for run in runs:
        first, last = run[0][0].vi_tri, run[-1][0].vi_tri
        sources = sorted({(ref, src[0], src[1]) for _, _, ref, src, _ in run}, key=lambda s: (s[0], s[1]))
        run_ref_chars: dict[int, int] = {}
        for c, _, ref, _, _ in run:
            run_ref_chars[ref] = run_ref_chars.get(ref, 0) + c.n_chars
        primary_ref = min(run_ref_chars.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        run_chars = sum(c.n_chars for c, *_ in run)
        verbatim_chars = sum(c.n_chars for c, sig, *_ in run if sig == NGUYEN_VAN)
        diem_nguyen_van = _weighted([(c.verb_score, c.n_chars) for c, *_ in run])
        doan_nguon = " ".join(c.text for c, *_ in run)
        doan_trung = " ".join(text for _, _, text in sources)
        if 2 * verbatim_chars < run_chars:
            tin_hieu = NGU_NGHIA
        elif _ty_le_khop_chu(doan_nguon, doan_trung) < NGUONG_SUA_NHE:
            tin_hieu = SUA_NHE
        else:
            tin_hieu = NGUYEN_VAN
        chi_tiet.append(
            {
                "ref_id": primary_ref,
                "doan_nguon": doan_nguon,
                "doan_trung": doan_trung,
                "vi_tri": f"Câu {first}" if first == last else f"Câu {first}–{last}",
                "ty_le": _weighted([(trig, c.n_chars) for c, _, _, _, trig in run]),
                "tin_hieu": tin_hieu,
                "diem_ngu_nghia": _weighted([(max(c.sem_score, 0.0), c.n_chars) for c, *_ in run]),
                "diem_nguyen_van": diem_nguyen_van,
                "_first": first,
            }
        )
    chi_tiet.sort(key=lambda d: (-d["ty_le"], d["_first"]))
    for d in chi_tiet:
        del d["_first"]

    return {
        "ty_le_tong": round(100 * flagged_chars / total_chars, 2) if total_chars else 0.0,
        "do_an_trung": do_an_trung,
        "chi_tiet": chi_tiet[:chi_tiet_toi_da],
        "so_doan": len(chunks),
        "so_doan_loai_tru": scores.removed,
        "ty_le_loai_tru": scores.ty_le_loai_tru,
    }


def _usable_embeddings(encoder: Encoder):
    """IN-05 (04-REVIEW): embedding dùng được = đúng mô hình VÀ đúng số chiều
    (cùng tiêu chí rebuild dùng để nạp) — dòng sai số chiều tính là thiếu."""
    return select(Embedding.chunk_id).where(
        Embedding.ten_model == encoder.name, Embedding.so_chieu == encoder.dim
    )


def count_missing(session: Session, encoder: Encoder) -> int:
    """Số chunk chưa có embedding dùng được cho mô hình hiện tại."""
    has = _usable_embeddings(encoder)
    return int(session.scalar(select(func.count(Chunk.id)).where(Chunk.id.not_in(has))) or 0)


def reembed_missing(session: Session, index: CorpusIndex, encoder: Encoder) -> RebuildStats:
    """/reindex không kèm items: encode (MỘT lần) các chunk thiếu embedding
    cho mô hình hiện tại, rồi dựng lại bộ nhớ từ thesis_ai."""
    with _WRITE_LOCK:
        has = _usable_embeddings(encoder)
        missing = session.execute(
            select(Chunk.id, Chunk.noi_dung).where(Chunk.id.not_in(has)).order_by(Chunk.id)
        ).all()
        if missing:
            vectors = encoder.encode([t for _, t in missing])
            try:
                # IN-05: dòng cùng mô hình nhưng sai số chiều bị thay (UNIQUE
                # chunk_id + ten_model không cho chèn dòng thứ hai).
                session.execute(
                    delete(Embedding).where(
                        Embedding.ten_model == encoder.name,
                        Embedding.so_chieu != encoder.dim,
                        Embedding.chunk_id.in_([cid for cid, _ in missing]),
                    )
                )
                session.add_all(
                    Embedding(
                        chunk_id=cid,
                        ten_model=encoder.name,
                        so_chieu=encoder.dim,
                        vector=v.astype("<f4").tobytes(),
                    )
                    for (cid, _), v in zip(missing, vectors)
                )
                session.flush()
                _upsert_index_metadata(session, encoder.name)
                session.commit()
            except Exception:
                session.rollback()
                raise
        return rebuild(session, index, encoder)
