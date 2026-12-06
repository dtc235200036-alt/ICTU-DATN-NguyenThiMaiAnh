"""Các lớp bảo vệ đăng nhập/phiên bổ sung (sửa trên máy chủ 27/11, đưa vào repo 06/12)."""
from app.core.roles import VaiTro
from app.core.throttle import LoginThrottle


def test_change_password_revokes_old_tokens(client, make_account, auth_headers):
    acc = make_account(VaiTro.SINH_VIEN)
    old = auth_headers(acc)
    url = "/api/auth/change-password"

    assert client.post(url, json={"mat_khau_cu": "sai-mat-khau", "mat_khau_moi": "MatKhauMoi@1"}, headers=old).status_code == 400
    assert client.post(url, json={"mat_khau_cu": acc.password, "mat_khau_moi": acc.password}, headers=old).status_code == 400
    assert client.post(url, json={"mat_khau_cu": acc.password, "mat_khau_moi": "x" * 73}, headers=old).status_code == 422

    resp = client.post(url, json={"mat_khau_cu": acc.password, "mat_khau_moi": "MatKhauMoi@1"}, headers=old)
    assert resp.status_code == 200 and resp.json()["access_token"]
    assert client.get("/api/auth/me", headers=old).status_code == 401
    login = client.post("/api/auth/login", json={"dang_nhap": acc.ma_dang_nhap, "mat_khau": "MatKhauMoi@1"})
    assert login.status_code == 200


def test_throttle_folds_identifier_and_counts_per_account_and_ip():
    t = LoginThrottle(max_failures=5, window_minutes=15)
    for _ in range(5):
        t.record_failure("10.0.0.1", "Đức", account_id=7)
    assert t.is_blocked("10.0.0.1", "duc")  # bỏ dấu + hoa thường
    assert t.is_account_blocked("10.0.0.1", 7)  # đổi sang email vẫn bị chặn theo tài khoản
    assert not t.is_blocked("10.0.0.2", "duc")

    t2 = LoginThrottle(max_failures=5, window_minutes=15)
    for i in range(25):
        t2.record_failure("10.0.0.3", f"tai-khoan-{i}")
    assert t2.is_blocked("10.0.0.3", "tai-khoan-moi")  # chống dò mật khẩu trên nhiều tài khoản
