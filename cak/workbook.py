"""Small dependency-free tabular XLSX writer for offline CaK reports."""

import io
import math
import re
import unicodedata
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from .project import encode

XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
SS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/"
T = "application/vnd.openxmlformats-officedocument.spreadsheetml."


def display(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return " · ".join(value)
    if isinstance(value, (list, dict)):
        return encode(value)
    return str(value)


def width(value):
    return sum(2 if unicodedata.east_asian_width(c) in "WFA" else 1 for c in value)


def workbook(title, header, rows):
    """One filterable sheet. Protect identifier strings, dates and formula-like text."""
    out = io.BytesIO()
    cells = [header.split("|")] + list(rows)
    assert all(len(row) == len(cells[0]) for row in cells) and 1 < len(cells[0]) <= 26
    sizes = [
        min(54, max(15, max(width(line) for c in col for line in display(c).split("\n")) + 5))
        for col in zip(*cells)  # noqa: B905 - rows validated above, support Python 3.9
    ]
    last = chr(64 + len(sizes)) + str(len(cells))
    sheet = [
        f'<worksheet xmlns="{SS}"><dimension ref="A1:{last}"/><sheetViews><sheetView workbookViewId="0" showGridLines="0"><pane xSplit="1" ySplit="1" topLeftCell="B2" activePane="bottomRight" state="frozen"/></sheetView></sheetViews><cols>'
    ]
    for j, w in enumerate(sizes, 1):
        sheet.append(f'<col min="{j}" max="{j}" width="{w}" customWidth="1"/>')
    sheet.append("</cols><sheetData>")
    for i, row in enumerate(cells, 1):
        lines = 1
        parts = []
        for j, v in enumerate(row):
            ref = chr(65 + j) + str(i)
            style = 1 if i == 1 else 2 + i % 2
            if type(v) in (int, float) and len(str(v)) <= 15:
                parts.append(f'<c r="{ref}" s="{style}"><v>{v}</v></c>')
            else:
                text = re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", display(v))
                if len(text) > 32000:
                    text = text[:31960] + "…（完整内容见 JSON）"
                lines = max(
                    lines,
                    sum(max(1, math.ceil(width(s) / (sizes[j] - 4))) for s in text.split("\n")),
                )
                text = re.sub(r"_(?=x[0-9a-fA-F]{4}_)", "_x005F_", text)
                parts.append(
                    f'<c r="{ref}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{escape(text)}</t></is></c>'
                )
        sheet.append(
            f'<row r="{i}" ht="{min(405, 14 + 17 * lines)}" customHeight="1">'
            + "".join(parts)
            + "</row>"
        )
    sheet.append(f'</sheetData><autoFilter ref="A1:{last}"/></worksheet>')
    with ZipFile(out, "w", ZIP_DEFLATED) as z:

        def add(path, body):
            z.writestr(path, XML + body)

        def links(path, items):
            add(
                path,
                f'<Relationships xmlns="{PKG}relationships">'
                + "".join(
                    f'<Relationship Id="rId{j}" Type="{REL}/{t}" Target="{p}"/>'
                    for j, (t, p) in enumerate(items, 1)
                )
                + "</Relationships>",
            )

        add(
            "[Content_Types].xml",
            f'<Types xmlns="{PKG}content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
            + "".join(
                f'<Override PartName="/xl/{p}.xml" ContentType="{T}{t}+xml"/>'
                for p, t in [
                    ("workbook", "sheet.main"),
                    ("worksheets/sheet1", "worksheet"),
                    ("styles", "styles"),
                ]
            )
            + "</Types>",
        )
        links("_rels/.rels", [("officeDocument", "xl/workbook.xml")])
        links(
            "xl/_rels/workbook.xml.rels",
            [("worksheet", "worksheets/sheet1.xml"), ("styles", "styles.xml")],
        )
        add(
            "xl/workbook.xml",
            f'<workbook xmlns="{SS}" xmlns:r="{REL}"><sheets><sheet name="{title}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        fonts = "".join(
            f'<font>{bold}<sz val="10"/><color rgb="FF{col}"/><name val="Helvetica Neue"/></font>'
            for bold, col in [("", "1C3149"), ("<b/>", "FFFFFF")]
        )
        fills = (
            '<fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
            + "".join(
                f'<fill><patternFill patternType="solid"><fgColor rgb="FF{col}"/><bgColor indexed="64"/></patternFill></fill>'
                for col in ["323475", "F0F4FC"]
            )
        )
        xf = '<xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
        formats = xf + "".join(
            f'<xf numFmtId="0" fontId="{f}" fillId="{b}" borderId="0" xfId="0" applyAlignment="1" applyFill="1" applyFont="1"><alignment vertical="center" wrapText="1" indent="1"/></xf>'
            for f, b in [(1, 2), (0, 0), (0, 3)]
        )
        add(
            "xl/styles.xml",
            f'<styleSheet xmlns="{SS}"><fonts count="2">{fonts}</fonts><fills count="4">{fills}</fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1">{xf}</cellStyleXfs><cellXfs count="4">{formats}</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>',
        )
        add("xl/worksheets/sheet1.xml", "".join(sheet))
    return out.getvalue()
