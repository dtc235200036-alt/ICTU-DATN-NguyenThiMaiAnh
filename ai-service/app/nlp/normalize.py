"""Chuẩn hóa văn bản (AISV-02): mọi văn bản vào pipeline đều qua nfc()."""
import re
import unicodedata

_SPACES_RE = re.compile(r"[ \t  -​　]+")
_WORD_RE = re.compile(r"\w+", flags=re.UNICODE)
# Font TCVN3 trong PDF cũ ánh xạ ư/Ư thành ƣ/Ƣ (U+01A3/U+01A2, không có trong tiếng Việt).
_OI_TO_U = str.maketrans("ƣƢ", "ưƯ")
# Ký tự định dạng vô hình (gạch nối mềm, zero-width, điều khiển hướng chữ, BOM):
# chèn vào giữa âm tiết sẽ cắt âm tiết thành hai token và vô hiệu vân tay mà
# người đọc không thấy — syllables() bỏ chúng. ZWSP cạnh dấu cách vẫn là khoảng
# trắng (_SPACES_RE); ZWSP kẹp giữa hai chữ bị nfc() bỏ.
_INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u180e\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2060\u2061\u2062\u2063\u2064\u2066\u2067\u2068\u2069\ufeff"))
# Hai kiểu bỏ dấu (bộ gõ "òa, úy" / "oà, uý") của cùng một âm tiết không phụ âm cuối:
# quy về kiểu mới để vân tay không coi "hóa" và "hoá" là hai âm tiết khác nhau.
_OLD_TONE = {
    unicodedata.normalize("NFC", v1 + t) + v2: v1 + unicodedata.normalize("NFC", v2 + t)
    for v1, v2 in (("o", "a"), ("o", "e"), ("u", "y"))
    for t in "\u0300\u0301\u0309\u0303\u0323"
}
_ZWSP_IN_WORD_RE = re.compile(r"(?<=\w)\u200b+(?=\w)")
_OLD_TONE_RE = re.compile("(?:" + "|".join(_OLD_TONE) + r")(?!\w)")


def nfc(text: str) -> str:
    """NFC, ƣ → ư, bỏ NUL, CRLF/CR → LF, bỏ ZWSP kẹp giữa hai chữ, gộp khoảng
    trắng trong từng dòng, strip dòng."""
    text = unicodedata.normalize("NFC", text).translate(_OI_TO_U).replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _ZWSP_IN_WORD_RE.sub("", text)
    return "\n".join(_SPACES_RE.sub(" ", line).strip() for line in text.split("\n"))


def one_line(text: str) -> str:
    """nfc() rồi gộp toàn bộ thành một dòng (tiêu đề đề tài)."""
    return " ".join(part for part in nfc(text).split("\n") if part).strip()


def syllables(text: str) -> list[str]:
    """Các âm tiết (token \\w+) của văn bản NFC đã casefold, bỏ ký tự vô hình,
    dấu thanh đặt theo kiểu mới (oà, uý)."""
    text = unicodedata.normalize("NFC", text.translate(_INVISIBLE)).casefold()
    return _WORD_RE.findall(_OLD_TONE_RE.sub(lambda m: _OLD_TONE[m.group(0)], text))
