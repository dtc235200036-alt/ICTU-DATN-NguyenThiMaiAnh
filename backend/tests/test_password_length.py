import itertools

import pytest

from app.core.roles import VaiTro

# NFR-01: mật khẩu dài 8–128 ký tự. Schema AccountCreate/AccountUpdate đặt
# Field(min_length=8, max_length=128) và thêm giới hạn 72 byte UTF-8 của bcrypt.
_ma = (f"pw{i:04d}" for i in itertools.count(1))


def _create(client, headers, mat_khau: str):
    ma = next(_ma)
    return ma, client.post(
        "/api/accounts",
        json={
            "vai_tro": "SINH_VIEN",
            "ma": ma,
            "email": f"{ma}@ntma-demo.edu.vn",
            "ho_ten": "SV kiểm thử mật khẩu",
            "mat_khau": mat_khau,
        },
        headers=headers,
    )


@pytest.mark.parametrize(
    "do_dai,ma_http",
    [(7, 422), (8, 201), (72, 201), (73, 422), (129, 422)],
)
def test_create_account_password_length(client, make_account, auth_headers, do_dai, ma_http):
    bomon = make_account(VaiTro.BO_MON)
    mat_khau = "a" * do_dai
    ma, resp = _create(client, auth_headers(bomon), mat_khau)
    assert resp.status_code == ma_http, resp.text
    if ma_http == 201:
        login = client.post("/api/auth/login", json={"dang_nhap": ma, "mat_khau": mat_khau})
        assert login.status_code == 200


@pytest.mark.parametrize(
    "do_dai,ma_http",
    [(7, 422), (8, 200), (72, 200), (73, 422), (129, 422)],
)
def test_update_account_password_length(client, make_account, auth_headers, do_dai, ma_http):
    bomon = make_account(VaiTro.BO_MON)
    sv = make_account(VaiTro.SINH_VIEN)
    mat_khau = "b" * do_dai
    resp = client.put(
        f"/api/accounts/{sv.tai_khoan_id}", json={"mat_khau": mat_khau}, headers=auth_headers(bomon)
    )
    assert resp.status_code == ma_http, resp.text
    login = client.post("/api/auth/login", json={"dang_nhap": sv.ma_dang_nhap, "mat_khau": mat_khau})
    # Mật khẩu bị từ chối không được thay: đăng nhập bằng nó phải thất bại (401/422).
    assert (login.status_code == 200) == (ma_http == 200)


def test_create_account_password_over_72_bytes_nfr01(client, make_account, auth_headers):
    # NFR-01: 8 ký tự đến 72 byte (giới hạn đầu vào của bcrypt)
    bomon = make_account(VaiTro.BO_MON)
    _, resp = _create(client, auth_headers(bomon), "c" * 128)
    assert resp.status_code == 422, resp.text
