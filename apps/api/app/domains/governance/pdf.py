"""Bounded, local-only PDF rendering of already authorized report projections.

No HTML renderer, external resource fetching, disk output or monitoring collection.
ReportLab supplies the embedded Bitstream Vera fonts and their license.
"""

import io
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import BoundedSemaphore
from xml.sax.saxutils import escape

import reportlab
from fastapi import HTTPException
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle
from reportlab.platypus.doctemplate import LayoutError

MAX_ROWS = 1000
MAX_CHARACTERS = 600_000
MAX_CELL_CHARACTERS = 2000
MAX_PAGES = 100
MAX_SECONDS = 15
MAX_BYTES = 10 * 1024 * 1024
_slots = BoundedSemaphore(2)
_assets = Path(__file__).with_name("assets")
_fonts = Path(reportlab.__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("ReportVera", str(_fonts / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("ReportVeraBold", str(_fonts / "VeraBd.ttf")))
_glyphs = pdfmetrics.getFont("ReportVera").face.charToGlyph


@contextmanager
def export_slot():
    if not _slots.acquire(blocking=False):
        raise HTTPException(
            503, "PDF exports are busy. Try again shortly.", headers={"Retry-After": "5"}
        )
    try:
        yield
    finally:
        _slots.release()


def render_pdf(*, kind, rows, columns, filters, basis, generated_at):
    """Fail explicitly on limits; never silently omit rows or trim cell content."""
    if len(rows) > MAX_ROWS:
        raise HTTPException(422, f"Narrow filters to at most {MAX_ROWS} rows before exporting")
    started = time.monotonic()
    count = 0
    escaped_glyphs = False
    style = ParagraphStyle(
        "cell",
        fontName="ReportVera",
        fontSize=7,
        leading=10,
        alignment=TA_LEFT,
        splitLongWords=True,
    )
    heading = ParagraphStyle(
        "heading",
        parent=style,
        fontName="ReportVeraBold",
        fontSize=17,
        leading=23,
        textColor=colors.HexColor("#102c40"),
    )
    header = ParagraphStyle(
        "header", parent=style, fontName="ReportVeraBold", textColor=colors.white
    )

    def paragraph(value, selected=style):
        nonlocal count, escaped_glyphs
        if isinstance(value, datetime):
            value = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
            value = value.strftime("%Y-%m-%d %H:%M:%S UTC")
        text = "—" if value is None else str(value)
        count += len(text)
        if len(text) > MAX_CELL_CHARACTERS or count > MAX_CHARACTERS:
            raise HTTPException(422, "Report text exceeds PDF limits. Narrow filters or use CSV.")
        # Unsupported glyphs/control characters remain identifiable, never rendered as tofu.
        safe = []
        for char in text:
            if char in "\n\t":
                safe.append(" " if char == "\t" else "\n")
            elif ord(char) in _glyphs and ord(char) >= 32:
                safe.append(char)
            else:
                escaped_glyphs = True
                safe.append(f"[U+{ord(char):04X}]")
        return Paragraph(escape("".join(safe)).replace("\n", "<br/>"), selected)

    class BoundedDocument(SimpleDocTemplate):
        def afterFlowable(self, flowable):
            if self.page > MAX_PAGES or time.monotonic() - started > MAX_SECONDS:
                raise HTTPException(
                    422, "Report exceeds PDF layout limits. Narrow filters or use CSV."
                )

    output = io.BytesIO()
    document = BoundedDocument(
        output,
        pagesize=landscape(A4),
        leftMargin=28,
        rightMargin=28,
        topMargin=25,
        bottomMargin=32,
        title=f"LingaaSys360 {kind.title()} report",
        author="LingaaSys360",
    )
    story = [
        Image(str(_assets / "lingaasys360-logo.png"), width=230, height=230 * 682 / 2048),
        paragraph(f"{kind.title()} report", heading),
        paragraph(f"Generated: {generated_at.strftime('%Y-%m-%d %H:%M:%S UTC')}"),
        paragraph(
            f"Filters: search={filters.q or '(all)'}; from={filters.date_from or '(any)'}; through={filters.date_to or '(any)'}"
        ),
        paragraph(basis),
        paragraph(
            "Access: current authorized department scope. Persisted administration records only."
        ),
        paragraph(f"Records: {len(rows)}"),
        Spacer(1, 12),
    ]
    if rows:
        cells = [[paragraph(column.replace("_", " ").title(), header) for column in columns]]
        cells.extend([[paragraph(row[column]) for column in columns] for row in rows])
        table = LongTable(
            cells,
            colWidths=[document.width / len(columns)] * len(columns),
            repeatRows=1,
            hAlign="LEFT",
            splitByRow=1,
        )
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#102c40")),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#f0f4f8")],
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(table)
    else:
        story.append(paragraph("No records match the applied filters."))
    if escaped_glyphs:
        story.append(
            paragraph(
                "Characters outside the embedded font are shown as [U+XXXX] Unicode code points; CSV retains original text."
            )
        )

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("ReportVera", 8)
        canvas.drawString(28, 16, "LingaaSys360 | Authorized report export | UTC")
        canvas.drawRightString(doc.pagesize[0] - 28, 16, f"Page {doc.page}")
        canvas.restoreState()

    try:
        document.build(story, onFirstPage=footer, onLaterPages=footer)
    except LayoutError:
        raise HTTPException(
            422, "Report cells cannot fit a PDF page. Narrow filters or use CSV."
        ) from None
    result = output.getvalue()
    if len(result) > MAX_BYTES:
        raise HTTPException(422, "PDF exceeds the download limit. Narrow filters or use CSV.")
    return result
