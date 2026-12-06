import threading
import time
import unicodedata

from app.core.config import get_settings

ThrottleKey = tuple[str, str]
_MAX_TRACKED_KEYS = 5000


def _fold_identifier(raw: str) -> str:
    """Bỏ dấu tiếng Việt và chuyển chữ thường để khớp collation utf8mb4_vietnamese_ci."""
    nfkd = unicodedata.normalize("NFKD", raw.strip())
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return stripped.replace("đ", "d").replace("Đ", "d").casefold()


class LoginThrottle:
    """Đếm số lần đăng nhập sai theo:
    - (IP, định danh bỏ dấu + casefold)
    - (IP, account:<id>) để chống lách qua email/mã đăng nhập khác nhau
    - (IP, *) chống password spraying trên toàn hệ thống.

    Có giới hạn số khóa lưu trong RAM chống DoS OOM.
    """

    def __init__(self, max_failures: int, window_minutes: int) -> None:
        self.max_failures = max_failures
        self.max_ip_failures = max(max_failures * 5, 25)
        self.window_seconds = window_minutes * 60
        self._lock = threading.Lock()
        self._failures: dict[ThrottleKey, list[float]] = {}

    def _make_key(self, ip: str, dang_nhap: str) -> ThrottleKey:
        return (ip, _fold_identifier(dang_nhap))

    def _account_key(self, ip: str, account_id: int) -> ThrottleKey:
        return (ip, f"acct:{account_id}")

    def _ip_key(self, ip: str) -> ThrottleKey:
        return (ip, "__ip_total__")

    def _prune(self, key: ThrottleKey, now: float) -> list[float]:
        cutoff = now - self.window_seconds
        recent = [t for t in self._failures.get(key, []) if t >= cutoff]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent

    def _sweep_if_oversized(self, now: float) -> None:
        if len(self._failures) < _MAX_TRACKED_KEYS:
            return
        cutoff = now - self.window_seconds
        expired = [k for k, ts in self._failures.items() if not ts or ts[-1] < cutoff]
        for k in expired:
            self._failures.pop(k, None)
        if len(self._failures) >= _MAX_TRACKED_KEYS:
            # Xóa 25% khóa cũ nhất nếu vẫn quá ngưỡng
            oldest = sorted(self._failures.items(), key=lambda item: item[1][-1])[: _MAX_TRACKED_KEYS // 4]
            for k, _ in oldest:
                self._failures.pop(k, None)

    def is_blocked(self, ip: str, dang_nhap: str) -> bool:
        key = self._make_key(ip, dang_nhap)
        ip_key = self._ip_key(ip)
        now = time.time()
        with self._lock:
            if len(self._prune(ip_key, now)) >= self.max_ip_failures:
                return True
            return len(self._prune(key, now)) >= self.max_failures

    def is_account_blocked(self, ip: str, account_id: int) -> bool:
        key = self._account_key(ip, account_id)
        now = time.time()
        with self._lock:
            return len(self._prune(key, now)) >= self.max_failures

    def record_failure(self, ip: str, dang_nhap: str, account_id: int | None = None) -> None:
        key = self._make_key(ip, dang_nhap)
        ip_key = self._ip_key(ip)
        now = time.time()
        with self._lock:
            self._sweep_if_oversized(now)
            for k in (key, ip_key):
                recent = self._prune(k, now)
                recent.append(now)
                self._failures[k] = recent
            if account_id is not None:
                acct_key = self._account_key(ip, account_id)
                recent = self._prune(acct_key, now)
                recent.append(now)
                self._failures[acct_key] = recent

    def reset(self, ip: str, dang_nhap: str, account_id: int | None = None) -> None:
        key = self._make_key(ip, dang_nhap)
        with self._lock:
            self._failures.pop(key, None)
            if account_id is not None:
                self._failures.pop(self._account_key(ip, account_id), None)

    def reset_all(self) -> None:
        with self._lock:
            self._failures.clear()


_settings = get_settings()
login_throttle = LoginThrottle(
    max_failures=_settings.LOGIN_MAX_FAILURES,
    window_minutes=_settings.LOGIN_WINDOW_MINUTES,
)
