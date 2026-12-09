"""Минимальный PDF с текстовым слоем Unicode.

CID равен коду символа, ToUnicode — тождественное
отображение. Проверка читает «Страница N» без шрифта.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

_THRESHOLD_V1 = (
    "Порог виброскорости образца серии СИНТ "
    "не превышает 3,6 мм/с."
)
_FOOTNOTE_V1 = (
    "Сноска 1. Коэффициент запаса 1,35 относится "
    "только к сосудам группы СИНТ-ГР."
)
_THRESHOLD_V0 = (
    "Порог виброскорости образца серии СИНТ "
    "не превышает 4,2 мм/с."
)

PDFS: dict[str, list[list[str]]] = {
    "fixtures/synthetic/syn-d1/v0/original.pdf": [
        [
            "ГОСТ Р СИНТ-01 (редакция V0)",
            _THRESHOLD_V0,
        ],
    ],
    "fixtures/synthetic/syn-d1/v1/original.pdf": [
        [
            "ГОСТ Р СИНТ-01 (редакция V1)",
            _THRESHOLD_V1,
        ],
        [_FOOTNOTE_V1],
    ],
    "fixtures/synthetic/syn-d2/original.pdf": [
        [f"Страница {number}", f"SYN-D2-P{number}"]
        for number in range(1, 7)
    ],
    "fixtures/synthetic/syn-d2/original-shifted.pdf": [
        [f"Страница {number + 1}", f"SYN-D2-SHIFT-P{number}"]
        for number in range(1, 7)
    ],
    "fixtures/synthetic/syn-d3/original.pdf": [
        [
            "SYNTHETIC ISO 03 (edition 2032)",
            (
                "Annex A clause 1 requires the label "
                "SYNT-A1 on the sample."
            ),
        ],
    ],
    "fixtures/synthetic/syn-d4/original.pdf": [
        [
            "СИНТ-ОГР-04 (редакция 1)",
            "Закрытый порог контура К-9 составляет 9,9 мм/с.",
        ],
    ],
    "fixtures/synthetic/syn-d5/original.pdf": [
        [
            "СИНТ-ЛИЧ-05 (редакция 1)",
            "Личный порог контура серии СИНТ-ЛИЧ равен 1,1 мм/с.",
        ],
    ],
}


def build_pdf(pages: list[list[str]]) -> bytes:
    """Собрать PDF, по одной странице на элемент pages."""
    if not pages:
        raise ValueError("PDF без страниц")
    chars = sorted(
        {char for lines in pages for line in lines for char in line}
    )
    cmap = _to_unicode(chars)
    contents = [_content_stream(lines) for lines in pages]
    return _assemble(contents, cmap)


def extract_pages(data: bytes) -> list[str]:
    """Вернуть текст страниц в порядке /Kids."""
    if not data.startswith(b"%PDF-"):
        raise ValueError("файл не PDF")
    objects = _objects(data)
    kids = _kids(objects[2])
    pages: list[str] = []
    for page_id in kids:
        match = re.search(
            rb"/Contents\s+(\d+)\s+0\s+R",
            objects[page_id],
        )
        if match is None:
            raise ValueError("у страницы нет Contents")
        stream = _stream(objects[int(match.group(1))])
        pages.append(_decode_content(stream))
    return pages


def write_pdfs() -> None:
    """Записать синтетические PDF из PDFS."""
    for relative, pages in PDFS.items():
        path = _ROOT / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(build_pdf(pages))


def _to_unicode(chars: list[str]) -> bytes:
    lines = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CIDSystemInfo << /Registry (Adobe)",
        "/Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /SynthIdentity def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<0000> <FFFF>",
        "endcodespacerange",
    ]
    codes = [ord(char) for char in chars]
    for start in range(0, len(codes), 100):
        block = codes[start : start + 100]
        lines.append(f"{len(block)} beginbfchar")
        for code in block:
            lines.append(f"<{code:04X}> <{code:04X}>")
        lines.append("endbfchar")
    lines.extend(
        [
            "endcmap",
            "CMapName currentdict /CMap defineresource pop",
            "end",
            "end",
        ]
    )
    return ("\n".join(lines) + "\n").encode("ascii")


def _content_stream(lines: list[str]) -> bytes:
    ops = ["BT", "/F1 12 Tf", "48 800 Td", "16 TL"]
    for index, line in enumerate(lines):
        if index:
            ops.append("T*")
        hexed = "".join(f"{ord(char):04X}" for char in line)
        ops.append(f"<{hexed}> Tj")
    ops.append("ET")
    return ("\n".join(ops) + "\n").encode("ascii")


def _assemble(contents: list[bytes], cmap: bytes) -> bytes:
    count = len(contents)
    page_ids = [7 + 2 * index for index in range(count)]
    content_ids = [8 + 2 * index for index in range(count)]
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: (
            f"<< /Type /Pages /Count {count} /Kids [{kids}] >>"
        ).encode("ascii"),
        3: (
            b"<< /Type /Font /Subtype /Type0 "
            b"/BaseFont /SynthIdentity /Encoding /Identity-H "
            b"/DescendantFonts [4 0 R] /ToUnicode 6 0 R >>"
        ),
        4: (
            b"<< /Type /Font /Subtype /CIDFontType2 "
            b"/BaseFont /SynthIdentity /CIDSystemInfo "
            b"<< /Registry (Adobe) /Ordering (Identity) "
            b"/Supplement 0 >> /FontDescriptor 5 0 R /DW 500 >>"
        ),
        5: (
            b"<< /Type /FontDescriptor "
            b"/FontName /SynthIdentity /Flags 32 "
            b"/FontBBox [0 0 500 800] /ItalicAngle 0 "
            b"/Ascent 800 /Descent -200 /CapHeight 700 "
            b"/StemV 80 >>"
        ),
        6: cmap,
    }
    for index, page_id in enumerate(page_ids):
        content_id = content_ids[index]
        objects[page_id] = (
            b"<< /Type /Page /Parent 2 0 R "
            b"/MediaBox [0 0 595 842] "
            + f"/Contents {content_id} 0 R ".encode("ascii")
            + b"/Resources << /Font << /F1 3 0 R >> >> >>"
        )
        objects[content_id] = contents[index]
    return _serialize(objects, set(content_ids) | {6})


def _serialize(
    objects: dict[int, bytes],
    stream_ids: set[int],
) -> bytes:
    header = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
    chunks = [header]
    cursor = len(header)
    stored: dict[int, int] = {}
    for number in sorted(objects):
        payload = objects[number]
        if number in stream_ids:
            head = (
                f"{number} 0 obj\n"
                f"<< /Length {len(payload)} >>\n"
            ).encode("ascii") + b"stream\n"
            piece_bytes = head + payload + b"endstream\nendobj\n"
        else:
            piece_bytes = (
                f"{number} 0 obj\n".encode("ascii")
                + payload
                + b"\nendobj\n"
            )
        stored[number] = cursor
        chunks.append(piece_bytes)
        cursor += len(piece_bytes)
    xref_at = cursor
    max_id = max(objects)
    xref = [b"xref\n", f"0 {max_id + 1}\n".encode("ascii")]
    xref.append(_xref_entry(0, 65535, "f"))
    for number in range(1, max_id + 1):
        xref.append(_xref_entry(stored[number], 0, "n"))
    trailer = (
        f"trailer\n<< /Size {max_id + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_at}\n%%EOF\n"
    ).encode("ascii")
    return b"".join(chunks) + b"".join(xref) + trailer


def _xref_entry(offset: int, generation: int, kind: str) -> bytes:
    line = f"{offset:010d} {generation:05d} {kind} \n"
    if len(line) != 20:
        raise RuntimeError("длина записи xref не равна 20")
    return line.encode("ascii")


def _objects(data: bytes) -> dict[int, bytes]:
    found: dict[int, bytes] = {}
    for match in re.finditer(rb"(\d+) 0 obj\n", data):
        number = int(match.group(1))
        start = match.end()
        end = data.index(b"\nendobj\n", start)
        found[number] = data[start:end]
    return found


def _kids(pages_body: bytes) -> list[int]:
    match = re.search(rb"/Kids\s*\[(.*?)\]", pages_body, re.S)
    if match is None:
        raise ValueError("в дереве страниц нет /Kids")
    return [
        int(item)
        for item in re.findall(rb"(\d+)\s+0\s+R", match.group(1))
    ]


def _stream(body: bytes) -> bytes:
    marker = b"stream\n"
    start = body.index(marker) + len(marker)
    length_match = re.search(rb"/Length\s+(\d+)", body)
    if length_match is None:
        raise ValueError("у потока нет /Length")
    length = int(length_match.group(1))
    return body[start : start + length]


def _decode_content(stream: bytes) -> str:
    text = stream.decode("ascii")
    lines: list[str] = []
    for hexed in re.findall(r"<([0-9A-Fa-f]*)>\s*Tj", text):
        if len(hexed) % 4 != 0:
            raise ValueError("CID не выровнен по 4 hex")
        chars = [
            chr(int(hexed[index : index + 4], 16))
            for index in range(0, len(hexed), 4)
        ]
        lines.append("".join(chars))
    return "\n".join(lines)


if __name__ == "__main__":
    write_pdfs()
