"""What PDF, DOCX and XLSX files have in common: the child process, and XML made to harm it."""

import json
from pathlib import Path

import docx
import pytest

from lavian.core.config import Settings
from lavian.knowledge.parsing import child
from lavian.knowledge.parsing.reader import ParsedDocument, Rejected, read_document
from lavian.knowledge.types import DocumentFormat, Place, PlaceKind, RejectReason
from tests.conftest import LogCapture
from tests.knowledge.files import docx_file, part_of, pdf_file, with_parts, xlsx_file

TEXT = "Quy định nghỉ phép"
SECRET = "LEAK MARKER 7f3a"


def docx_with(*lines: str) -> bytes:
    document = docx.Document()
    for line in lines:
        document.add_paragraph(line)
    return docx_file(document)


# --- Through the child process ---


@pytest.mark.parametrize(
    ("file_format", "data", "place", "image_pages"),
    [
        ("pdf", pdf_file(TEXT, "1", "2", pictures={2, 3}), Place(PlaceKind.PAGE, "1"), (2, 3)),
        ("docx", docx_with(TEXT), Place(PlaceKind.QUOTE, TEXT), ()),
        ("xlsx", xlsx_file(S=[[TEXT]]), Place(PlaceKind.SHEET, "S"), ()),
    ],
    ids=["pdf", "docx", "xlsx"],
)
async def test_ac1_document_is_read_in_the_child(
    settings: Settings, file_format: str, data: bytes, place: Place, image_pages: tuple[int, ...]
) -> None:
    document = await read_document(data, DocumentFormat(file_format), settings)
    assert isinstance(document, ParsedDocument)
    assert document.sections[0] == (place, TEXT)
    assert document.unit_count == {"pdf": 3, "docx": None, "xlsx": 1}[file_format]
    assert document.image_pages == image_pages


@pytest.mark.parametrize(
    ("file_format", "data"),
    [("pdf", pdf_file("")), ("docx", docx_with("", " ")), ("xlsx", xlsx_file(S=[], T=[[" "]]))],
    ids=["pdf", "docx", "xlsx"],
)
async def test_ac3_empty_document_has_no_text(
    settings: Settings, log_capture: LogCapture, file_format: str, data: bytes
) -> None:
    with pytest.raises(Rejected) as caught:
        await read_document(data, DocumentFormat(file_format), settings)
    assert caught.value.reason is RejectReason.NO_TEXT
    assert log_capture.records == []


@pytest.mark.parametrize(
    ("file_format", "folder", "name"), [("docx", "word", "document"), ("xlsx", "xl", "workbook")]
)
def test_ac1_main_part_with_a_number_is_found(file_format: str, folder: str, name: str) -> None:
    """The names of the parts are only a habit; the relationships and the types decide."""
    data = docx_with(TEXT) if file_format == "docx" else xlsx_file(S=[[TEXT]])
    old, new = f"{folder}/{name}.xml", f"{folder}/{name}2.xml"
    moved = {
        new: part_of(data, old),
        f"{folder}/_rels/{name}2.xml.rels": part_of(data, f"{folder}/_rels/{name}.xml.rels"),
    }
    for index in ("[Content_Types].xml", "_rels/.rels"):
        moved[index] = part_of(data, index).replace(old.encode(), new.encode())
    data = with_parts(data, moved, without=old)
    assert json.loads(child._answer(data, file_format))["sections"][0][1] == TEXT


# --- Entities ---

LEVELS = "".join(f'<!ENTITY e{n} "{f"&e{n - 1};" * 10}">' for n in range(1, 12))
# 10 ** 11 times the first one.
NESTED = f'<!ENTITY e0 "{SECRET}">{LEVELS}<!ENTITY x "&e11;">'

# Each library reads some parts with a parser of its own, so the entity is put into every part, in
# its text or in the value of an attribute.
PLACES = {
    "docx": [
        ("word/document.xml", TEXT, f"{TEXT}&x;"),
        ("word/document.xml", "<w:p>", '<w:p w:rsidR="&x;">'),
        ("word/styles.xml", "<w:latentStyles ", '<w:latentStyles w:x="&x;" '),
        ("_rels/.rels", "<Relationship ", '<Relationship x="&x;" '),
        ("word/_rels/document.xml.rels", "<Relationship ", '<Relationship x="&x;" '),
        ("[Content_Types].xml", "<Default ", '<Default x="&x;" '),
    ],
    "xlsx": [
        ("xl/worksheets/sheet1.xml", "</t>", "&x;</t>"),
        ("xl/worksheets/sheet1.xml", "<sheetData>", '<sheetData x="&x;">'),
        ("xl/workbook.xml", "<sheets>", '<sheets x="&x;">'),
        ("xl/styles.xml", "<fonts ", '<fonts x="&x;" '),
        ("docProps/core.xml", "openpyxl", "&x;"),
        ("[Content_Types].xml", "<Default ", '<Default x="&x;" '),
    ],
}


@pytest.mark.parametrize(
    ("file_format", "part", "old", "new"),
    [(file_format, *place) for file_format, places in PLACES.items() for place in places],
)
def test_ac3_entities_are_neither_expanded_nor_fetched(
    tmp_path: Path, file_format: str, part: str, old: str, new: str
) -> None:
    data = docx_with(TEXT) if file_format == "docx" else xlsx_file(S=[[TEXT]])
    head, end, body = part_of(data, part).decode().rpartition("?>")
    assert old in body
    body = body.replace(old, new, 1)

    secret = tmp_path / "secret.txt"
    secret.write_text(SECRET, "utf-8")
    on_the_disk = f'<!ENTITY x SYSTEM "{secret.as_uri()}">'

    for entities in (NESTED, on_the_disk):
        changed = f"{head}{end}<!DOCTYPE x [{entities}]>{body}".encode()
        answer = json.loads(child._answer(with_parts(data, {part: changed}), file_format))
        if "sections" in answer:
            assert [text for _, text in answer["sections"]] == [TEXT]
        else:
            assert answer in ("corrupt", {"error_type": "ValueError"})
