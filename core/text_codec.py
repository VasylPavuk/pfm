"""
Визначення типу вмісту файлу (текст / бінарний), кодування та стилю закінчення рядків.
Використовується переглядачем (F3), редактором (F4) та пошуком (Alt+F7).
"""
import codecs
from typing import Tuple

_BOMS = (codecs.BOM_UTF8, codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)

ENCODING_NAMES = {
    "utf-8": "UTF-8",
    "utf-8-sig": "UTF-8 BOM",
    "utf-16": "UTF-16",
    "cp1251": "Windows-1251",
    "latin-1": "Latin-1",
}

NEWLINE_NAMES = {"\r\n": "CRLF", "\n": "LF", "\r": "CR"}


def is_binary(raw: bytes) -> bool:
    """Бінарний файл: нульові байти в перших 8 КБ (крім текстів UTF-16 з BOM)."""
    if raw.startswith(_BOMS):
        return False
    return b"\x00" in raw[:8192]


def detect_encoding(raw: bytes) -> str:
    """Визначає кодування тексту: BOM → UTF-8 → Windows-1251."""
    if raw.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    try:
        raw.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError as e:
        # Фрагмент файлу обрізано посеред багатобайтового символу — це все одно UTF-8
        if e.reason == "unexpected end of data" and e.start >= len(raw) - 3:
            return "utf-8"
    return "cp1251"


def decode_text(raw: bytes, allow_replace: bool = False) -> Tuple[str, str]:
    """
    Декодує байти у текст. Повертає (текст, кодування).
    allow_replace=True — для фрагментів (перегляд), де допустимі замінені символи.
    """
    enc = detect_encoding(raw)
    if allow_replace:
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            return raw.decode(enc, errors="replace"), enc
    for candidate in [enc] + [c for c in ("utf-8", "cp1251") if c != enc]:
        try:
            return raw.decode(candidate), candidate
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1"), "latin-1"


def detect_newline(text: str, default: str = "\r\n") -> str:
    """Визначає стиль закінчення рядків у тексті."""
    if "\r\n" in text:
        return "\r\n"
    if "\n" in text:
        return "\n"
    if "\r" in text:
        return "\r"
    return default


def normalize_newlines(text: str) -> str:
    """Приводить усі закінчення рядків до \\n (формат віджета Text)."""
    return text.replace("\r\n", "\n").replace("\r", "\n")
