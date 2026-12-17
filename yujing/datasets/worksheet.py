"""Read column A of the pinned PiLab workbook, without installing a spreadsheet engine."""

from xml.etree import ElementTree as ET
from zipfile import ZipFile

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def comments(path):
    """The published sheet uses shared strings and an initial header row."""
    with ZipFile(path) as book:
        strings = ET.fromstring(book.read("xl/sharedStrings.xml"))
        values = ["".join(t.text or "" for t in node.iter(NS + "t")) for node in strings]
        with book.open("xl/worksheets/sheet1.xml") as sheet:
            for _, row in ET.iterparse(sheet, events=("end",)):
                if row.tag != NS + "row":
                    continue
                n = int(row.attrib["r"]) - 1
                if n > 0:
                    cell = row.find(f"{NS}c[@r='A{n + 1}']")
                    if cell is not None and cell.attrib.get("t") == "s":
                        index = cell.findtext(NS + "v")
                        if index is not None:
                            yield n, values[int(index)]
                row.clear()
