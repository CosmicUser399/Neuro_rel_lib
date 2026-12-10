"""Объявленная кодировка и подсказка оператору.

Порядок utf-8-sig, utf-8, cp1251 только подсказывает.
Импорт декодирует кодировку манифеста и не подбирает её.
"""

from __future__ import annotations


class EncodingError(ValueError):
    """Файл не совпал с объявленной кодировкой."""


def decode_declared(raw: bytes, encoding: str) -> str:
    """Декодировать байты ровно объявленной кодировкой."""
    if encoding == "utf-8-sig":
        if not raw.startswith(b"\xef\xbb\xbf"):
            raise EncodingError("utf-8-sig без BOM")
        return raw.decode("utf-8-sig")
    if encoding == "utf-8":
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise EncodingError("utf-8 не декодируется") from exc
    if encoding == "windows-1251":
        try:
            return raw.decode("cp1251")
        except UnicodeDecodeError as exc:
            raise EncodingError("windows-1251 не декодируется") from exc
    raise EncodingError(f"кодировка не из манифеста: {encoding}")


def suggest_encoding(raw: bytes) -> str | None:
    """Подсказать кодировку. Вызов не выбирает её для импорта.

    utf-8-sig предлагается только при BOM: объявление
    без BOM импорт отклоняет.
    """
    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return None
        return "utf-8-sig"
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    else:
        return "utf-8"
    try:
        raw.decode("cp1251")
    except UnicodeDecodeError:
        return None
    return "windows-1251"
