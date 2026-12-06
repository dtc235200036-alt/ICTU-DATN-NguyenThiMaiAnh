"""Tỷ lệ theo một đồ án nguồn cộng các tài liệu cùng đề tài (không cần CSDL)."""

from app.services.document_check import _max_share_by_topic


def test_outline_and_report_of_same_topic_are_summed():
    # tài liệu 1 (đề cương) và 2 (báo cáo cuối) cùng đề tài 7; tài liệu 3 của đề tài 8
    shares = {1: 6.0, 2: 6.0, 3: 9.0}
    assert _max_share_by_topic(shares, {1: 7, 2: 7, 3: 8}) == 12.0


def test_unknown_document_counts_alone_and_empty_is_zero():
    assert _max_share_by_topic({5: 4.5}, {}) == 4.5
    assert _max_share_by_topic({}, {}) == 0.0
    assert _max_share_by_topic({1: 70.0, 2: 60.0}, {1: 1, 2: 1}) == 100.0
