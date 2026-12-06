"""Chuẩn hóa văn bản (AISV-02): mọi văn bản vào pipeline đều qua nfc()."""
import re
import unicodedata

# Lưu ý: KHÔNG gộp U+200B (Zero-Width Space) thành khoảng trắng để tránh tách
# đôi âm tiết; các ký tự định dạng vô hình (Cf) được xóa hẳn trước khi chuẩn hóa.
_SPACES_RE = re.compile(r"[ \t\u00a0\u2000-\u200a\u3000]+")
_INVISIBLE_RE = re.compile(
    r"[\u00ad\u034f\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]"
)
_WORD_RE = re.compile(r"\w+", flags=re.UNICODE)
# 1) Font TCVN3 trong PDF cũ ánh xạ ư/Ư thành ƣ/Ƣ (U+01A3/U+01A2).
# 2) Chống né đạo văn bằng ký tự đồng hình Cyrillic (homoglyph) thay chữ Latin.
_CHAR_MAP = str.maketrans(
    {
        "ƣ": "ư",
        "Ƣ": "Ư",
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "у": "y",
        "х": "x",
        "і": "i",
        "ј": "j",
        "ѕ": "s",
        "А": "A",
        "В": "B",
        "Е": "E",
        "К": "K",
        "М": "M",
        "Н": "H",
        "О": "O",
        "Р": "P",
        "С": "C",
        "Т": "T",
        "Х": "X",
        "І": "I",
        "Ј": "J",
        "Ѕ": "S",
    }
)

# Hai kiểu bỏ dấu (bộ gõ "òa, úy" / "oà, uý") của cùng một âm tiết không phụ âm cuối:
# quy về kiểu mới để vân tay không coi "hóa" và "hoá" là hai âm tiết khác nhau.
_OLD_TONE = {
    unicodedata.normalize("NFC", v1 + t) + v2: v1 + unicodedata.normalize("NFC", v2 + t)
    for v1, v2 in (("o", "a"), ("o", "e"), ("u", "y"))
    for t in "\u0300\u0301\u0309\u0303\u0323"
}
_OLD_TONE_RE = re.compile("(?:" + "|".join(_OLD_TONE) + r")(?!\w)")


def _strip_format_chars(text: str) -> str:
    text = _INVISIBLE_RE.sub("", text)
    if any(unicodedata.category(ch) == "Cf" for ch in text):
        text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return text


def nfc(text: str) -> str:
    """NFC, xóa ký tự định dạng vô hình (Cf) & NUL, ánh xạ ƣ→ư và Cyrillic homoglyph,
    CRLF/CR → LF, gộp khoảng trắng trong từng dòng, strip dòng."""
    text = _strip_format_chars(text.replace("\x00", ""))
    text = unicodedata.normalize("NFC", text).translate(_CHAR_MAP)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(_SPACES_RE.sub(" ", line).strip() for line in text.split("\n"))


def one_line(text: str) -> str:
    """nfc() rồi gộp toàn bộ thành một dòng (tiêu đề đề tài)."""
    return " ".join(part for part in nfc(text).split("\n") if part).strip()


def syllables(text: str) -> list[str]:
    """Các âm tiết (token \\w+) của văn bản đã chuẩn hóa (nfc) + casefold, dấu
    thanh đặt theo kiểu mới (oà, uý)."""
    text = nfc(text).casefold()
    return _WORD_RE.findall(_OLD_TONE_RE.sub(lambda m: _OLD_TONE[m.group(0)], text))
