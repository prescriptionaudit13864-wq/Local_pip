"""Slide helpers in the style of Progress_Update_December.pptx (white, orange accent, Arial, "Step X of N" header,
finding as the title, source line + page number at the bottom). Used by build_population_deck.py."""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_MARKER_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ORANGE = RGBColor(0xEE, 0x5F, 0x1D)
ORANGE_TXT = RGBColor(0xC4, 0x48, 0x0F)
TINT = RGBColor(0xFD, 0xEE, 0xE3)
INK = RGBColor(0x22, 0x22, 0x22)
GREY = RGBColor(0x5F, 0x5F, 0x5F)
LIGHT = RGBColor(0xED, 0xED, 0xED)
MID = RGBColor(0xCF, 0xCF, 0xCF)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BLUE = RGBColor(0x2A, 0x78, 0xD6)
GREEN = RGBColor(0x1B, 0x8F, 0x5A)
RED = RGBColor(0xC0, 0x39, 0x2B)


class Deck:
    def __init__(self, footer: str, logo: Path | None, total_steps: int) -> None:
        self.p = Presentation()
        self.p.slide_width, self.p.slide_height = Inches(13.333), Inches(7.5)
        self.blank = self.p.slide_layouts[6]
        self.footer, self.logo, self.total = footer, logo, total_steps
        self.n = 0

    # ---------------------------------------------------------------- text
    def text(self, s, x, y, w, h, txt, size=14, bold=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
             wrap=True):
        tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = wrap
        tf.vertical_anchor = anchor
        tf.margin_left = tf.margin_right = Inches(0.04)
        tf.margin_top = tf.margin_bottom = Inches(0.02)
        lines = txt if isinstance(txt, list) else [txt]
        for i, line in enumerate(lines):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = align
            runs = line if isinstance(line, list) else [(line, {})]
            for chunk, fmt in runs:
                r = para.add_run()
                r.text = chunk
                r.font.name = "Arial"
                r.font.size = Pt(fmt.get("size", size))
                r.font.bold = fmt.get("bold", bold)
                r.font.color.rgb = fmt.get("color", color)
        return tb

    def bullets(self, s, x, y, w, h, items, size=14):
        lines = [[("•  ", {"color": ORANGE_TXT, "bold": True}), (t, {})] if isinstance(t, str) else
                 [("•  ", {"color": ORANGE_TXT, "bold": True})] + t for t in items]
        tb = self.text(s, x, y, w, h, lines, size=size)
        for para in tb.text_frame.paragraphs:
            para.space_after = Pt(6)
        return tb

    def box(self, s, x, y, w, h, fill=TINT, line=None, shape=MSO_SHAPE.RECTANGLE):
        b = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
        b.fill.solid()
        b.fill.fore_color.rgb = fill
        if line is None:
            b.line.fill.background()
        else:
            b.line.color.rgb = line
            b.line.width = Pt(1)
        b.shadow.inherit = False
        return b

    def card(self, s, x, y, w, h, big, small, fill=TINT, big_color=ORANGE_TXT, big_size=28):
        self.box(s, x, y, w, h, fill)
        self.text(s, x + 0.12, y + 0.08, w - 0.24, h * 0.5, big, size=big_size, bold=True, color=big_color)
        self.text(s, x + 0.12, y + h * 0.52, w - 0.24, h * 0.46, small, size=12, color=INK)

    def arrow(self, s, x1, y1, x2, y2, color=GREY):
        c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
        c.line.color.rgb = color
        c.line.width = Pt(1.75)
        ln = c.line._get_or_add_ln()
        tail = ln.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd", {"type": "triangle"})
        ln.append(tail)
        return c

    # ---------------------------------------------------------------- slides
    def title_slide(self, kicker, title, question, sub, presenter):
        s = self.p.slides.add_slide(self.blank)
        self.box(s, 0, 0, 0.28, 7.5, ORANGE)
        if self.logo:
            s.shapes.add_picture(str(self.logo), Inches(0.8), Inches(0.8), Inches(1.1))
        self.text(s, 0.8, 2.15, 11, 0.4, kicker, 18, True, ORANGE_TXT)
        self.text(s, 0.8, 2.6, 11.5, 1.6, title, 44, True, INK)
        self.text(s, 0.8, 4.35, 11.5, 0.9, question, 22, False, ORANGE_TXT)
        self.text(s, 0.8, 5.35, 11.5, 0.4, sub, 16, False, GREY)
        self.text(s, 0.8, 5.85, 11.5, 0.4, presenter, 14, False, GREY)
        self.n += 1
        return s

    def slide(self, step_label, finding, source):
        """Content slide: 'Step k of N: label' + finding title + source footer. Returns the slide."""
        s = self.p.slides.add_slide(self.blank)
        self.n += 1
        self.text(s, 0.6, 0.32, 11.3, 0.3, step_label, 14, True, ORANGE_TXT)
        self.text(s, 0.6, 0.62, 11.2, 0.9, finding, 26, True, INK)
        if self.logo:
            s.shapes.add_picture(str(self.logo), Inches(12.0), Inches(0.22), Inches(0.72))
        self.text(s, 0.6, 6.98, 8.3, 0.3, source, 11, False, GREY)
        self.text(s, 9.0, 6.98, 3.0, 0.3, self.footer, 11, True, ORANGE_TXT, PP_ALIGN.RIGHT)
        self.text(s, 12.2, 6.98, 0.53, 0.3, str(self.n), 11, False, GREY, PP_ALIGN.RIGHT)
        return s

    # ---------------------------------------------------------------- tables and charts
    def table(self, s, x, y, w, rows, col_w=None, size=12, row_h=0.36, header_fill=ORANGE, highlight=None,
              bold_first_col=False):
        nr, nc = len(rows), len(rows[0])
        gt = s.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(w), Inches(row_h * nr)).table
        if col_w:
            for i, cw in enumerate(col_w):
                gt.columns[i].width = Inches(cw)
        for r in range(nr):
            gt.rows[r].height = Inches(row_h)
            for c in range(nc):
                cell = gt.cell(r, c)
                cell.margin_left = cell.margin_right = Inches(0.06)
                cell.margin_top = cell.margin_bottom = Inches(0.03)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                tf = cell.text_frame
                tf.word_wrap = True
                tf.paragraphs[0].text = ""
                run = tf.paragraphs[0].add_run()
                run.text = str(rows[r][c])
                run.font.name = "Arial"
                run.font.size = Pt(size)
                cell.fill.solid()
                if r == 0:
                    cell.fill.fore_color.rgb = header_fill
                    run.font.bold = True
                    run.font.color.rgb = WHITE
                else:
                    hl = highlight and r in highlight
                    cell.fill.fore_color.rgb = TINT if hl else (WHITE if r % 2 else RGBColor(0xF7, 0xF7, 0xF7))
                    run.font.color.rgb = INK
                    run.font.bold = bool(hl) or (bold_first_col and c == 0)
        return gt

    def line_chart(self, s, x, y, w, h, cats, series, y_title="", colors=None, legend=True, number_format='0.0',
                   labels=False, y_max=None):
        cd = CategoryChartData()
        cd.categories = cats
        for name, vals in series:
            cd.add_series(name, vals)
        gf = s.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, Inches(x), Inches(y), Inches(w), Inches(h), cd)
        ch = gf.chart
        self._style(ch, legend, y_title, number_format, y_max)
        for i, ser in enumerate(ch.series):
            col = (colors or [ORANGE, BLUE, GREY, GREEN])[i % 4]
            ser.format.line.color.rgb = col
            ser.format.line.width = Pt(2.5)
            ser.smooth = False
            ser.marker.style = XL_MARKER_STYLE.CIRCLE
            ser.marker.size = 7
            ser.marker.format.fill.solid()
            ser.marker.format.fill.fore_color.rgb = col
            ser.marker.format.line.color.rgb = col
            if labels:
                ser.data_labels.show_value = True
                ser.data_labels.font.size = Pt(10)
                ser.data_labels.font.color.rgb = col
                ser.data_labels.number_format = number_format
                ser.data_labels.number_format_is_linked = False
        return ch

    def bar_chart(self, s, x, y, w, h, cats, series, y_title="", colors=None, legend=True, number_format='0',
                  horizontal=False, y_max=None, gap=60):
        cd = CategoryChartData()
        cd.categories = cats
        for name, vals in series:
            cd.add_series(name, vals)
        kind = XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED
        ch = s.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), cd).chart
        self._style(ch, legend, y_title, number_format, y_max)
        ch.plots[0].gap_width = gap
        for i, ser in enumerate(ch.series):
            ser.format.fill.solid()
            ser.format.fill.fore_color.rgb = (colors or [ORANGE, BLUE, GREY, GREEN])[i % 4]
            ser.data_labels.show_value = True
            ser.data_labels.font.size = Pt(11)
            ser.data_labels.number_format = number_format
            ser.data_labels.number_format_is_linked = False
        return ch

    def _style(self, ch, legend, y_title, number_format, y_max):
        ch.font.name = "Arial"
        ch.font.size = Pt(12)
        ch.font.color.rgb = GREY
        ch.has_legend = legend
        if legend:
            ch.legend.position = XL_LEGEND_POSITION.TOP
            ch.legend.include_in_layout = False
            ch.legend.font.size = Pt(12)
        va = ch.value_axis
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.rgb = LIGHT
        va.format.line.fill.background()
        va.tick_labels.number_format = number_format
        va.tick_labels.number_format_is_linked = False
        if y_max:
            va.maximum_scale = y_max
        va.minimum_scale = 0
        if y_title:
            va.has_title = True
            va.axis_title.text_frame.text = y_title
            r = va.axis_title.text_frame.paragraphs[0].runs[0]
            r.font.size = Pt(12)
            r.font.bold = False
            r.font.color.rgb = GREY
        ch.category_axis.format.line.color.rgb = MID
        ch.category_axis.tick_labels.font.size = Pt(12)

    def save(self, path: Path) -> None:
        self.p.save(str(path))


__all__ = ["Deck", "ORANGE", "ORANGE_TXT", "TINT", "INK", "GREY", "LIGHT", "MID", "WHITE", "BLUE", "GREEN", "RED",
           "XyChartData", "PP_ALIGN", "MSO_ANCHOR", "MSO_SHAPE"]
