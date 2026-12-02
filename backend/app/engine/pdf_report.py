"""
Pure-Python PDF 1.4 Report Generator for Text2Insight.
Generates multi-page A4 PDF reports with executive insights, embedded chart JPEG,
formatted data tables, and generated SQL/Pandas code — with zero external dependencies.
"""
import base64
import textwrap
from datetime import datetime
from typing import Any, Dict, List, Optional


PAGE_WIDTH = 595.0   # A4 width in pt
PAGE_HEIGHT = 842.0  # A4 height in pt
MARGIN_X = 40.0
MARGIN_TOP = 44.0
MARGIN_BOTTOM = 44.0
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN_X


def _pdf_escape(text: Any) -> str:
    """Escape text for PDF literal strings using Latin-1/ASCII safe characters."""
    s = str(text if text is not None else "")
    # Replace common Unicode punctuation with ASCII equivalents for Helvetica Type1
    replacements = {
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u2026": "...",
        "\u00a0": " ",
        "\u2265": ">=",
        "\u2264": "<=",
    }
    for k, v in replacements.items():
        s = s.replace(k, v)
    s = s.encode("latin-1", errors="replace").decode("latin-1")
    s = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return s


class _PDFBuilder:
    """Minimal multi-page PDF 1.4 builder with Helvetica, Helvetica-Bold, Courier, and JPEG XObjects."""

    def __init__(self):
        self.pages: List[List[str]] = [[]]
        self.y = PAGE_HEIGHT - MARGIN_TOP
        self.images: List[Dict[str, Any]] = []  # {"name": "Im1", "bytes": b"...", "w": int, "h": int}

    def new_page(self):
        self.pages.append([])
        self.y = PAGE_HEIGHT - MARGIN_TOP

    def ensure_space(self, needed_height: float):
        if self.y - needed_height < MARGIN_BOTTOM:
            self.new_page()

    def _emit(self, cmd: str):
        self.pages[-1].append(cmd)

    def draw_rect(self, x: float, y: float, w: float, h: float, fill_rgb=None, stroke_rgb=None, line_width: float = 0.5):
        parts = []
        if fill_rgb is not None:
            parts.append(f"{fill_rgb[0]:.3f} {fill_rgb[1]:.3f} {fill_rgb[2]:.3f} rg")
        if stroke_rgb is not None:
            parts.append(f"{line_width:.2f} w {stroke_rgb[0]:.3f} {stroke_rgb[1]:.3f} {stroke_rgb[2]:.3f} RG")
        parts.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re")
        if fill_rgb is not None and stroke_rgb is not None:
            parts.append("B")
        elif fill_rgb is not None:
            parts.append("f")
        else:
            parts.append("S")
        self._emit(" ".join(parts))

    def draw_line(self, x1: float, y1: float, x2: float, y2: float, rgb=(0.82, 0.89, 0.99), width: float = 0.75):
        self._emit(f"{width:.2f} w {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} RG {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S")

    def draw_text(self, x: float, y: float, text: str, font: str = "F1", size: float = 10.0, rgb=(0.118, 0.161, 0.231)):
        escaped = _pdf_escape(text)
        self._emit(
            f"BT /{font} {size:.1f} Tf {rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg "
            f"1 0 0 1 {x:.2f} {y:.2f} Tm ({escaped}) Tj ET"
        )

    def draw_wrapped(self, x: float, text: str, max_chars: int, font: str = "F1", size: float = 9.5, leading: float = 13.5, rgb=(0.278, 0.333, 0.412)):
        for paragraph in str(text or "").splitlines() or [""]:
            lines = textwrap.wrap(paragraph, width=max_chars, break_long_words=True, replace_whitespace=False) or [""]
            for line in lines:
                self.ensure_space(leading)
                self.draw_text(x, self.y, line, font=font, size=size, rgb=rgb)
                self.y -= leading

    def draw_section_title(self, title: str):
        self.ensure_space(28)
        self.y -= 6
        self.draw_text(MARGIN_X, self.y, title.upper(), font="F2", size=9.0, rgb=(0.102, 0.451, 0.910))
        self.y -= 5
        self.draw_line(MARGIN_X, self.y, PAGE_WIDTH - MARGIN_X, self.y, rgb=(0.824, 0.890, 0.988), width=1.0)
        self.y -= 14

    def add_jpeg(self, jpeg_bytes: bytes, img_w: int, img_h: int):
        if img_w <= 0 or img_h <= 0:
            return
        max_w = CONTENT_WIDTH
        max_h = 260.0
        scale = min(max_w / img_w, max_h / img_h)
        draw_w = img_w * scale
        draw_h = img_h * scale
        self.ensure_space(draw_h + 16)
        name = f"Im{len(self.images) + 1}"
        self.images.append({"name": name, "bytes": jpeg_bytes, "w": img_w, "h": img_h})
        x = MARGIN_X + (CONTENT_WIDTH - draw_w) / 2.0
        img_y = self.y - draw_h
        self.draw_rect(x - 2, img_y - 2, draw_w + 4, draw_h + 4, fill_rgb=(1.0, 1.0, 1.0), stroke_rgb=(0.886, 0.910, 0.941), line_width=0.6)
        self._emit(f"q {draw_w:.2f} 0 0 {draw_h:.2f} {x:.2f} {img_y:.2f} cm /{name} Do Q")
        self.y = img_y - 14

    def build(self) -> bytes:
        # Object numbering:
        # 1: Catalog, 2: Pages, 3: F1 (Helvetica), 4: F2 (Helvetica-Bold), 5: F3 (Courier)
        # 6..: Image XObjects, then Page + Content pairs
        objects: List[bytes] = []

        def add_obj(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        add_obj(b"<< /Type /Catalog /Pages 2 0 R >>")  # 1
        add_obj(b"")  # 2 placeholder for Pages
        add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")  # 3
        add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")  # 4
        add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")  # 5

        xobj_entries = []
        for img in self.images:
            header = (
                f"<< /Type /XObject /Subtype /Image /Width {img['w']} /Height {img['h']} "
                f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length {len(img['bytes'])} >>\nstream\n"
            ).encode("latin-1")
            obj_id = add_obj(header + img["bytes"] + b"\nendstream")
            xobj_entries.append(f"/{img['name']} {obj_id} 0 R")

        xobj_dict = f" /XObject << {' '.join(xobj_entries)} >>" if xobj_entries else ""
        resources = f"<< /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >>{xobj_dict} >>"

        page_ids = []
        for page_cmds in self.pages:
            stream_bytes = "\n".join(page_cmds).encode("latin-1", errors="replace")
            content_id = add_obj(
                f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1") + stream_bytes + b"\nendstream"
            )
            page_id = add_obj(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH:.0f} {PAGE_HEIGHT:.0f}] "
                f"/Resources {resources} /Contents {content_id} 0 R >>".encode("latin-1")
            )
            page_ids.append(page_id)

        kids = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("latin-1")

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for idx, obj in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{idx} 0 obj\n".encode("latin-1"))
            out.extend(obj)
            out.extend(b"\nendobj\n")

        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
        out.extend(
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
        )
        return bytes(out)


def generate_analysis_pdf(
    dataset_name: str = "",
    row_count: Optional[int] = None,
    question: str = "",
    insight: Optional[Dict[str, Any]] = None,
    columns: Optional[List[Dict[str, Any]]] = None,
    rows: Optional[List[Dict[str, Any]]] = None,
    total_rows: Optional[int] = None,
    code: str = "",
    code_type: str = "",
    chart_type: str = "none",
    chart_image: Optional[str] = None,
    chart_width: int = 0,
    chart_height: int = 0,
) -> bytes:
    """Builds a complete PDF analysis report and returns its raw bytes."""
    pdf = _PDFBuilder()

    # Header Banner
    banner_h = 66.0
    pdf.draw_rect(MARGIN_X, pdf.y - banner_h + 12, CONTENT_WIDTH, banner_h, fill_rgb=(0.102, 0.451, 0.910))
    pdf.draw_text(MARGIN_X + 14, pdf.y - 8, "Text2Insight - Analysis Report", font="F2", size=15.0, rgb=(1.0, 1.0, 1.0))
    meta_parts = []
    if dataset_name:
        ds_str = f"Dataset: {dataset_name}"
        if row_count is not None:
            ds_str += f" ({row_count} rows)"
        meta_parts.append(ds_str)
    meta_parts.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    pdf.draw_text(MARGIN_X + 14, pdf.y - 26, "  |  ".join(meta_parts), font="F1", size=8.5, rgb=(0.91, 0.94, 1.0))
    if question:
        q_short = question if len(question) <= 95 else question[:92] + "..."
        pdf.draw_text(MARGIN_X + 14, pdf.y - 42, f"Query: {q_short}", font="F2", size=9.0, rgb=(1.0, 1.0, 1.0))
    pdf.y -= (banner_h + 10)

    # 1. Executive Analytical Insight
    if insight:
        pdf.draw_section_title("Executive Analytical Insight")
        headline = insight.get("headline") or "Key Takeaways & Summary"
        pdf.draw_wrapped(MARGIN_X, headline, max_chars=78, font="F2", size=11.5, leading=15.0, rgb=(0.118, 0.161, 0.231))
        pdf.y -= 4

        summary = insight.get("summary")
        if summary:
            pdf.draw_wrapped(MARGIN_X, summary, max_chars=92, font="F1", size=9.5, leading=13.5, rgb=(0.278, 0.333, 0.412))
            pdf.y -= 6

        key_metrics = insight.get("key_metrics") or []
        if key_metrics:
            cols_per_row = min(3, len(key_metrics))
            box_gap = 8.0
            box_w = (CONTENT_WIDTH - box_gap * (cols_per_row - 1)) / cols_per_row
            box_h = 38.0
            for idx in range(0, len(key_metrics), cols_per_row):
                pdf.ensure_space(box_h + 8)
                row_metrics = key_metrics[idx:idx + cols_per_row]
                for c_idx, metric in enumerate(row_metrics):
                    bx = MARGIN_X + c_idx * (box_w + box_gap)
                    by = pdf.y - box_h
                    pdf.draw_rect(bx, by, box_w, box_h, fill_rgb=(0.973, 0.980, 0.992), stroke_rgb=(0.824, 0.890, 0.988), line_width=0.6)
                    label = str(metric.get("label") or "")[:28].upper()
                    val = str(metric.get("value") or "")[:22]
                    pdf.draw_text(bx + 8, by + box_h - 13, label, font="F2", size=7.0, rgb=(0.373, 0.388, 0.408))
                    pdf.draw_text(bx + 8, by + 10, val, font="F2", size=11.5, rgb=(0.102, 0.451, 0.910))
                pdf.y -= (box_h + 8)

        takeaways = insight.get("takeaways") or []
        if takeaways:
            for item in takeaways:
                pdf.draw_wrapped(MARGIN_X + 6, f"* {item}", max_chars=88, font="F1", size=9.0, leading=13.0, rgb=(0.20, 0.25, 0.33))
            pdf.y -= 4

    # 2. Chart Visualization (skip completely when chart_type is 'none')
    if chart_type != "none" and chart_image and chart_width > 0 and chart_height > 0:
        try:
            b64_data = chart_image.split(",", 1)[1] if "," in chart_image else chart_image
            jpeg_bytes = base64.b64decode(b64_data)
            if jpeg_bytes[:2] == b"\xff\xd8":
                pdf.draw_section_title("Visualization")
                pdf.add_jpeg(jpeg_bytes, chart_width, chart_height)
        except Exception:
            pass

    # 3. Data Table
    if columns and rows:
        pdf.draw_section_title(f"Query Results ({total_rows if total_rows is not None else len(rows)} rows)")
        max_cols = min(len(columns), 7)
        visible_cols = columns[:max_cols]
        col_w = CONTENT_WIDTH / max_cols
        max_cell_chars = max(8, int(col_w / 5.2))
        row_h = 16.0

        def draw_table_header():
            pdf.ensure_space(row_h + 4)
            hy = pdf.y - row_h
            pdf.draw_rect(MARGIN_X, hy, CONTENT_WIDTH, row_h, fill_rgb=(0.910, 0.941, 0.996), stroke_rgb=(0.824, 0.890, 0.988), line_width=0.5)
            for i, col in enumerate(visible_cols):
                cname = str(col.get("name") or "")[:max_cell_chars]
                pdf.draw_text(MARGIN_X + i * col_w + 4, hy + 5, cname, font="F2", size=7.5, rgb=(0.102, 0.451, 0.910))
            pdf.y = hy

        draw_table_header()
        max_rows = 80
        for r_idx, row in enumerate(rows[:max_rows]):
            if pdf.y - row_h < MARGIN_BOTTOM:
                pdf.new_page()
                draw_table_header()
            ry = pdf.y - row_h
            bg = (0.985, 0.990, 0.998) if r_idx % 2 == 1 else (1.0, 1.0, 1.0)
            pdf.draw_rect(MARGIN_X, ry, CONTENT_WIDTH, row_h, fill_rgb=bg, stroke_rgb=(0.886, 0.910, 0.941), line_width=0.3)
            for i, col in enumerate(visible_cols):
                val = row.get(col.get("name"))
                val_str = "" if val is None else str(val)
                if len(val_str) > max_cell_chars:
                    val_str = val_str[: max_cell_chars - 2] + ".."
                pdf.draw_text(MARGIN_X + i * col_w + 4, ry + 5, val_str, font="F1", size=7.5, rgb=(0.118, 0.161, 0.231))
            pdf.y = ry

        if len(rows) > max_rows or len(columns) > max_cols:
            pdf.y -= 10
            note = f"Note: Showing {min(len(rows), max_rows)} of {total_rows or len(rows)} rows and {max_cols} of {len(columns)} columns."
            pdf.draw_text(MARGIN_X, pdf.y, note, font="F1", size=7.5, rgb=(0.373, 0.388, 0.408))
            pdf.y -= 10
        else:
            pdf.y -= 8

    # 4. Generated Code
    if code:
        pdf.draw_section_title(f"Executed {(code_type or 'Query').upper()}")
        pdf.draw_wrapped(MARGIN_X + 4, code, max_chars=86, font="F3", size=8.0, leading=11.0, rgb=(0.118, 0.161, 0.231))

    return pdf.build()
