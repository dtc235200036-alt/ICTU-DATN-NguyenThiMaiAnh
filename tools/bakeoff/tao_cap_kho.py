"""Bake-off lần 2 trên TẬP KHÓ dựng từ văn bản đồ án thật (trả lời phản biện về tập CAU bão hòa).

Chạy bằng Python của ai-service (cùng phiên bản sentence-transformers/transformers/torch/underthesea
với uv.lock của tools/bakeoff) vì cần các hàm tách câu/đoạn production của ai-service:

    PY=ai-service/.venv/bin/python
    $PY tools/bakeoff/tao_cap_kho.py tao                 # dựng cap-kho.jsonl (không nạp mô hình)
    $PY tools/bakeoff/tao_cap_kho.py cham --profile bkai # một mô hình mỗi tiến trình
    $PY tools/bakeoff/tao_cap_kho.py cham --profile e5
    $PY tools/bakeoff/tao_cap_kho.py tong-hop            # chỉ số, bootstrap CI, quy tắc đăng ký trước

Dữ liệu là đồ án thật của sinh viên: mọi tệp vào/ra nằm ở --dir (mặc định ../du-lieu-bao-cao/bakeoff-kho,
NGOÀI kho git). Script không chứa văn bản đồ án; tệp kết quả chỉ chứa mã cặp và cosine.

Nhãn theo CÁCH DỰNG, không gán tay:
- DIEN_DAT_LAI (1): (đoạn gốc của ca `llm` trong pan-eval v1/v2, bản LLM diễn đạt lại đoạn đó).
- CUNG_LINH_VUC (0): (đoạn gốc, đoạn của một đồ án KHÁC trong kho nguồn) xếp hạng cao nhất theo TF-IDF
  âm tiết (độ dài ±25 %), loại ứng viên có chung một 8-gram âm tiết với đoạn gốc (nghi chép nguyên văn).
- KHONG_LIEN_QUAN (0): (đoạn gốc, đoạn ngẫu nhiên của đồ án khác), seed cố định.
Mức câu: chỉ giữ các ca mà đoạn gốc và bản diễn đạt lại có CÙNG số câu và câu thứ i của hai bên là cặp
khớp tốt nhất LẪN NHAU theo TF-IDF với mọi i (căn chỉnh không mơ hồ); âm dựng như mức đoạn.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "ai-service"))
sys.path.insert(0, str(HERE))

import bakeoff  # noqa: E402  (PROFILES, metrics, wait_for_memory, ... — cùng harness)

DIR_MAC_DINH = REPO.parent / "du-lieu-bao-cao" / "bakeoff-kho"
BO = {"v1": REPO.parent / "du-lieu-bao-cao" / "pan-eval", "v2": REPO.parent / "du-lieu-bao-cao" / "pan-eval-v2"}
SEED = 20261206
N_GRAM_CHEP = 8          # chung một 8-gram âm tiết với đoạn gốc -> loại khỏi ứng viên âm
SO_AM_KHO = 2            # số âm cùng lĩnh vực mỗi đoạn/câu gốc (từ 2 đồ án khác nhau)
LECH_DO_DAI = {"DOAN": 0.25, "CAU": 0.5}
N_BOOT = 2000


def _ngoai_git(d: Path) -> Path:
    d = d.resolve()
    if d == REPO or REPO in d.parents:
        raise SystemExit(f"{d} nằm trong kho git: dữ liệu đồ án thật không được vào repo")
    return d


# ---------------------------------------------------------------- dựng tập
def cmd_tao(d: Path) -> None:
    from sklearn.feature_extraction.text import TfidfVectorizer

    from app.nlp.chunking import sentences
    from app.nlp.normalize import syllables
    from evaluation.tao_bo import doc_pdf, phan_tich

    rng = random.Random(SEED)
    # Kho nguồn = hợp kho nguồn v1 và v2 (cùng mã R = cùng đồ án; đã kiểm tên đề tài trùng khớp), trích lại
    # từ PDF bằng hàm trích xuất production HIỆN TẠI: nguon/ của v1 dùng bản trích cũ bị dính chữ ("hệthống").
    ma_do_an, ca, goi = set(), [], None
    for bo, root in BO.items():
        plan = json.loads((root / "ke-hoach.json").read_text(encoding="utf-8"))
        goi = Path(plan["goi"])
        llm = {x["id"]: x["text"] for x in map(json.loads, filter(str.strip, (root / "dien-dat-lai-llm.jsonl")
                                                                    .read_text(encoding="utf-8").splitlines()))}
        ma_do_an.update(n["id"] for n in plan["nguon"])
        for h in plan["nghi_van"]:
            for c in h["ca"]:
                if c["bien_doi"] == "llm":
                    ca.append({"id": f"{bo}-{c['id']}", "nguon": c["nguon"], "bat_dau": c["ng_bat_dau"],
                               "goc": c["van_ban"], "llm": llm[c["id"]]})
    # Bỏ ca trùng đoạn gốc giữa v1 và v2 (cùng đồ án, cùng vị trí).
    ca = list({(c["nguon"], c["bat_dau"]): c for c in reversed(ca)}.values())[::-1]
    pdf = {c["ma_cap"]: goi / c["A"]["tep"] for c in json.loads((goi / "manifest.json").read_text(encoding="utf-8"))["cap"]}
    text = {ma: doc_pdf(pdf[ma]) for ma in sorted(ma_do_an)}

    # Đoạn gốc lấy lại từ bản trích mới (khớp khi bỏ mọi khoảng trắng) để hai phía cùng chuẩn trích xuất.
    for c in ca:
        t = text[c["nguon"]]
        vi_tri = [i for i, ch in enumerate(t) if not ch.isspace()]
        k = "".join(t[i] for i in vi_tri).find("".join(c["goc"].split()))
        c["goc_sach"] = k >= 0
        if k >= 0:
            c["goc"] = " ".join(t[vi_tri[k]: vi_tri[k + len("".join(c["goc"].split())) - 1] + 1].split())

    # Ứng viên: đoạn 3–8 câu thân bài (đúng bộ lọc đã dùng để chọn đoạn gốc) và câu thân bài tốt.
    doan_uv, cau_uv = [], []  # (ma_do_an, text)
    for ma, t in text.items():
        cau, doan, _ = phan_tich(t)
        tot = set()
        for i, j in doan:
            doan_uv.append((ma, " ".join(c[0] for c in cau[i:j])))
            tot.update(range(i, j))
        cau_uv += [(ma, cau[k][0]) for k in sorted(tot)]
    print(f"[tao] {len(text)} đồ án, {len(doan_uv)} đoạn ứng viên, {len(cau_uv)} câu ứng viên; "
          f"{len(ca)} ca llm, {sum(c['goc_sach'] for c in ca)} đoạn gốc lấy lại được từ bản trích mới", file=sys.stderr)

    vec = TfidfVectorizer(analyzer=syllables, sublinear_tf=True).fit([t for _, t in doan_uv])

    def ngram(t: str) -> set:
        s = syllables(t)
        return {tuple(s[i:i + N_GRAM_CHEP]) for i in range(len(s) - N_GRAM_CHEP + 1)}

    thong_ke = {"loai_vi_chep": {"DOAN": 0, "CAU": 0}}
    rows: list[dict] = []

    def them(kieu, nhom, goc, ma_goc, uv, ma_uv=None, tfidf=None, cid=None):
        rows.append({"id": f"{kieu}-{len(rows) + 1:03d}", "kieu": kieu, "nhom": nhom,
                     "nhan": bakeoff.NHOM_NHAN[nhom], "a": goc, "b": uv,
                     "meta": {"ca": cid, "do_an_a": ma_goc, "do_an_b": ma_uv,
                              "tfidf": None if tfidf is None else round(float(tfidf), 4)}})

    def am(kieu, goc, ma_goc, cid, pool, M, dai, ngau_nhien):
        """SO_AM_KHO âm cùng lĩnh vực (TF-IDF cao nhất, đồ án khác nhau) + 1 âm ngẫu nhiên nếu được yêu cầu."""
        n_goc, ng = len(syllables(goc)), ngram(goc)
        sims = (M @ vec.transform([goc]).T).toarray().ravel()
        da_dung = {ma_goc}
        for k in sims.argsort()[::-1]:
            ma, t = pool[k]
            if ma in da_dung or abs(dai[k] - n_goc) > LECH_DO_DAI[kieu] * n_goc:
                continue
            if ngram(t) & ng:
                thong_ke["loai_vi_chep"][kieu] += 1
                continue
            them(kieu, "CUNG_LINH_VUC", goc, ma_goc, t, ma, sims[k], cid)
            da_dung.add(ma)
            if len(da_dung) > SO_AM_KHO:
                break
        if ngau_nhien:
            while True:
                k = rng.randrange(len(pool))
                if pool[k][0] != ma_goc:
                    them(kieu, "KHONG_LIEN_QUAN", goc, ma_goc, pool[k][1], pool[k][0], sims[k], cid)
                    return

    # Mức đoạn.
    M_doan = vec.transform([t for _, t in doan_uv])
    dai_doan = [len(syllables(t)) for _, t in doan_uv]
    for i, c in enumerate(ca):
        them("DOAN", "DIEN_DAT_LAI", c["goc"], c["nguon"], c["llm"], c["nguon"],
             (vec.transform([c["goc"]]) @ vec.transform([c["llm"]]).T).toarray()[0, 0], c["id"])
        am("DOAN", c["goc"], c["nguon"], c["id"], doan_uv, M_doan, dai_doan, ngau_nhien=i % 2 == 0)

    # Mức câu: chỉ ca căn chỉnh không mơ hồ.
    M_cau = vec.transform([t for _, t in cau_uv])
    dai_cau = [len(syllables(t)) for _, t in cau_uv]
    ca_cau, n_cau = [], 0
    for c in ca:
        sa, sb = sentences([c["goc"]]), sentences([c["llm"]])
        if len(sa) != len(sb) or len(sa) < 2:
            continue
        S = (vec.transform(sa) @ vec.transform(sb).T).toarray()
        if not all(S[i].argmax() == i and S[:, i].argmax() == i for i in range(len(sa))):
            continue
        ca_cau.append(c["id"])
        for i, (a, b) in enumerate(zip(sa, sb)):
            them("CAU", "DIEN_DAT_LAI", a, c["nguon"], b, c["nguon"], S[i, i], c["id"])
            am("CAU", a, c["nguon"], c["id"], cau_uv, M_cau, dai_cau, ngau_nhien=n_cau % 2 == 0)
            n_cau += 1

    # Tự kiểm: nhãn khớp nhóm, âm không cùng đồ án, không cặp rỗng/trùng.
    for r in rows:
        assert r["nhan"] == bakeoff.NHOM_NHAN[r["nhom"]] and r["a"].strip() and r["b"].strip() and r["a"] != r["b"]
        assert r["nhom"] == "DIEN_DAT_LAI" or r["meta"]["do_an_a"] != r["meta"]["do_an_b"]
    thong_ke.update({
        "so_do_an_kho_nguon": len(text), "so_ca_llm": len(ca), "doan_goc_trich_moi": sum(c["goc_sach"] for c in ca),
        "so_doan_ung_vien": len(doan_uv), "so_cau_ung_vien": len(cau_uv),
        "ca_can_chinh_cau_duoc": len(ca_cau), "seed": SEED,
        "phan_bo": {f"{k}/{n}": sum(r["kieu"] == k and r["nhom"] == n for r in rows)
                    for k in ("DOAN", "CAU") for n in bakeoff.NHOM_NHAN},
    })
    d.mkdir(parents=True, exist_ok=True)
    (d / "cap-kho.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    (d / "thong-ke-tap.json").write_text(json.dumps(thong_ke, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(thong_ke, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- chấm một mô hình
def cmd_cham(d: Path, name: str) -> None:
    prof = bakeoff.PROFILES[name]
    rows = [json.loads(x) for x in (d / "cap-kho.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    avail = bakeoff.wait_for_memory()
    t0 = time.perf_counter()
    import unicodedata

    import torch
    torch.set_num_threads(bakeoff.TORCH_THREADS)
    from sentence_transformers import SentenceTransformer
    word_tokenize = None
    if prof["phan_doan"]:
        from underthesea import word_tokenize
    model = SentenceTransformer(prof["model_id"], device="cpu")
    load_s = time.perf_counter() - t0

    def prep(text: str) -> str:  # đúng bakeoff.run_profile
        text = unicodedata.normalize("NFC", text)
        if word_tokenize is not None:
            text = word_tokenize(text, format="text")
        return prof["tien_to"] + text

    t1 = time.perf_counter()
    emb = model.encode([prep(r["a"]) for r in rows] + [prep(r["b"]) for r in rows], batch_size=bakeoff.BATCH_SIZE,
                       normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
    encode_s = time.perf_counter() - t1
    n = len(rows)
    cos = (emb[:n] * emb[n:]).sum(axis=1)
    # Số đoạn vượt max_seq_length (bị cắt) — để biết so sánh mức đoạn có công bằng không.
    tok = model.tokenizer
    cat = sum(len(tok(prep(r[s]))["input_ids"]) > model.max_seq_length for r in rows if r["kieu"] == "DOAN"
              for s in ("a", "b"))
    out = {"profile": name, "model_id": prof["model_id"], "max_seq_length": model.max_seq_length,
           "so_van_ban_doan_bi_cat": cat, "mem_available_gib": round(avail, 2),
           "chi_phi": {"load_s": round(load_s, 2), "encode_s": round(encode_s, 2), "so_van_ban": 2 * n,
                       "peak_rss_mb": round(bakeoff.peak_rss_mb(), 1)},
           "phien_ban": bakeoff.versions(),
           "cap": [{"id": r["id"], "kieu": r["kieu"], "nhom": r["nhom"], "nhan": r["nhan"], "cosine": round(float(c), 4)}
                   for r, c in zip(rows, cos)]}
    (d / f"ket-qua-kho-{name}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("profile", "max_seq_length", "so_van_ban_doan_bi_cat", "chi_phi")}))


# ---------------------------------------------------------------- tổng hợp
def _auc(y, s):
    from sklearn.metrics import roc_auc_score
    return float(roc_auc_score(y, s))


def cmd_tong_hop(d: Path) -> None:
    import numpy as np

    res = {n: json.loads((d / f"ket-qua-kho-{n}.json").read_text(encoding="utf-8")) for n in bakeoff.PROFILES}
    ids = [c["id"] for c in res["bkai"]["cap"]]
    assert ids == [c["id"] for c in res["e5"]["cap"]]
    rng = np.random.default_rng(SEED)
    out = {"theo_kieu": {}, "n_boot": N_BOOT}
    for kieu in ("DOAN", "CAU"):
        sub = [i for i, c in enumerate(res["bkai"]["cap"]) if c["kieu"] == kieu]
        if not sub:
            continue
        nhom = np.array([res["bkai"]["cap"][i]["nhom"] for i in sub])
        y = np.array([res["bkai"]["cap"][i]["nhan"] for i in sub])
        s = {n: np.array([res[n]["cap"][i]["cosine"] for i in sub]) for n in res}
        kho = nhom != "KHONG_LIEN_QUAN"
        m = {}
        for n in res:
            m[n] = bakeoff.metrics(y.tolist(), s[n].tolist())
            m[n]["auc_kho"] = round(_auc(y[kho], s[n][kho]), 4)
            m[n]["tb_theo_nhom"] = {g: round(float(s[n][nhom == g].mean()), 4) for g in bakeoff.NHOM_NHAN}
        # Bootstrap phân tầng theo nhãn, cùng chỉ số mẫu cho hai mô hình (cặp ghép).
        ci = {}
        for ten, mask in (("auc", np.ones(len(y), bool)), ("auc_kho", kho)):
            yy, b, e = y[mask], s["bkai"][mask], s["e5"][mask]
            pos, neg = np.flatnonzero(yy == 1), np.flatnonzero(yy == 0)
            diffs = []
            for _ in range(N_BOOT):
                idx = np.concatenate([rng.choice(pos, len(pos)), rng.choice(neg, len(neg))])
                diffs.append(_auc(yy[idx], e[idx]) - _auc(yy[idx], b[idx]))
            diffs = np.array(diffs)
            ci[ten] = {"chenh": round(_auc(yy, e) - _auc(yy, b), 4),
                       "ci95": [round(float(np.percentile(diffs, 2.5)), 4), round(float(np.percentile(diffs, 97.5)), 4)],
                       "ty_le_e5_hon_005": round(float((diffs >= bakeoff.NGUONG_AUC).mean()), 4)}
        out["theo_kieu"][kieu] = {"n": int(len(y)), "phan_bo": {g: int((nhom == g).sum()) for g in bakeoff.NHOM_NHAN},
                                  "bkai": m["bkai"], "e5": m["e5"], "chenh_e5_tru_bkai": ci}
    chenh = {k: v["chenh_e5_tru_bkai"]["auc"]["chenh"] for k, v in out["theo_kieu"].items()}
    dat = {k: v >= bakeoff.NGUONG_AUC for k, v in chenh.items()}
    du_kieu = set(chenh) == set(bakeoff.KIEU_QUYET_DINH)
    out["quy_tac"] = {
        "chenh_auc": chenh, "dat_nguong_005": dat, "du_ca_cau_va_doan": du_kieu,
        "chon": "e5" if du_kieu and all(dat.values()) else "bkai",
        "ghi_chu": "Chỉ áp dụng phần AUC của quy tắc; cổng độ trễ/bộ nhớ lấy từ lần đo 2026-09-28 (cả hai đều qua).",
    }
    out["chi_phi"] = {n: r["chi_phi"] for n, r in res.items()}
    out["bi_cat"] = {n: r["so_van_ban_doan_bi_cat"] for n, r in res.items()}
    (d / "ket-qua-kho.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lenh", choices=("tao", "cham", "tong-hop"))
    ap.add_argument("--profile", choices=sorted(bakeoff.PROFILES))
    ap.add_argument("--dir", type=Path, default=DIR_MAC_DINH)
    a = ap.parse_args()
    d = _ngoai_git(a.dir)
    if a.lenh == "tao":
        cmd_tao(d)
    elif a.lenh == "cham":
        if not a.profile:
            ap.error("cham cần --profile")
        cmd_cham(d, a.profile)
    else:
        cmd_tong_hop(d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
