"""Fictional company files and the one-shot questions for REQ-002."""

import re
from datetime import date
from pathlib import Path

import docx
from pydantic import BaseModel, TypeAdapter

from lavian.i18n.types import Lang
from lavian.identity.types import Role
from lavian.knowledge.types import DocumentFormat
from tests.knowledge.files import docx_file, pdf_file, xlsx_file

DATA = Path(__file__).parent / "data"
FILES = DATA / "documents"


class Sample(BaseModel):
    key: str
    title: str
    format: DocumentFormat
    lang: Lang
    uploaded: date
    departments: tuple[str, ...] = ()
    roles: tuple[Role, ...] = ()
    planted: bool = False

    def render(self) -> bytes:
        text = (FILES / f"{self.key}.txt").read_text("utf8")
        if self.format == DocumentFormat.PDF:
            return pdf_file(*text.split("=== page\n"))
        if self.format == DocumentFormat.XLSX:
            sheets: dict[str, list[list[object]]] = {}
            for line in text.splitlines():
                if line.startswith("# "):
                    rows: list[list[object]] = []
                    sheets[line[2:]] = rows
                elif line.strip():
                    rows.append([cell.strip() for cell in line.strip("|").split("|")])
            return xlsx_file(**sheets)
        if self.format == DocumentFormat.DOCX:
            document = docx.Document()
            for line in text.splitlines():
                if line.startswith("# ") or re.match(r"Điều [0-9]+\.", line):
                    document.add_heading(line.removeprefix("# "), 1)
                elif line.startswith("|"):
                    cells = line.strip("|").split("|")
                    table = document.add_table(rows=1, cols=len(cells))
                    for cell, value in zip(table.rows[0].cells, cells, strict=True):
                        cell.text = value.strip()
                else:
                    document.add_paragraph(line)
            return docx_file(document)
        return text.encode()


class Question(BaseModel):
    id: int
    group: str
    lang: Lang
    previous: str
    question: str
    source: str
    answer: str

    @property
    def sources(self) -> list[tuple[str, str]]:
        return [
            (part.partition(":")[0], part.partition(":")[2])
            for part in self.source.split(";")
            if part
        ]


SAMPLES = {
    s.key: s for s in TypeAdapter(list[Sample]).validate_json((FILES / "index.json").read_bytes())
}
QUESTIONS = TypeAdapter(list[Question]).validate_json(
    (DATA / "document_questions.json").read_bytes()
)
