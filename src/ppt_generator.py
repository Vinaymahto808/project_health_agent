from pathlib import Path
from typing import Optional
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
import matplotlib
matplotlib.use("Agg")

from config.settings import OUTPUT_DIR
from src import strip_markdown


SLIDE_WIDTH = Inches(13.333)
SLIDE_HEIGHT = Inches(7.5)


def _add_background(slide, color: RGBColor):
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def _add_textbox(slide, left, top, width, height, text, font_size=18,
                 bold=False, color=RGBColor(0x33, 0x33, 0x33), alignment=PP_ALIGN.LEFT):
    txBox = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = txBox.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = strip_markdown(text)
    p.font.size = Pt(font_size)
    p.font.bold = bold
    p.font.color.rgb = color
    p.alignment = alignment
    return tf


def _add_bullets(tf, lines: list[str], font_size=14, color=RGBColor(0x33, 0x33, 0x33)):
    for i, line in enumerate(lines):
        if i == 0:
            p = tf.paragraphs[0]
        else:
            p = tf.add_paragraph()
        p.text = strip_markdown(line.strip())
        p.font.size = Pt(font_size)
        p.font.color.rgb = color
        p.level = 0
        p.space_after = Pt(6)


def create_title_slide(prs: Presentation, title: str, subtitle: str = ""):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_background(slide, RGBColor(0x1a, 0x1a, 0x2e))
    _add_textbox(slide, 1.5, 2.0, 10, 2, title, font_size=40, bold=True,
                 color=RGBColor(0xFF, 0xFF, 0xFF), alignment=PP_ALIGN.CENTER)
    if subtitle:
        _add_textbox(slide, 1.5, 4.2, 10, 1, subtitle, font_size=20,
                     color=RGBColor(0xBB, 0xBB, 0xBB), alignment=PP_ALIGN.CENTER)


def create_content_slide(prs: Presentation, slide_data: dict, chart_paths: Optional[dict] = None):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _add_background(slide, RGBColor(0xFF, 0xFF, 0xFF))

    title_box = slide.shapes.add_shape(
        1, Inches(0.5), Inches(0.3), Inches(12), Inches(0.8)
    )
    title_box.fill.solid()
    title_box.fill.fore_color.rgb = RGBColor(0x1a, 0x1a, 0x2e)
    title_box.line.fill.background()
    tf = title_box.text_frame
    p = tf.paragraphs[0]
    p.text = strip_markdown(slide_data.get("title", "Slide"))
    p.font.size = Pt(28)
    p.font.bold = True
    p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    p.alignment = PP_ALIGN.LEFT
    p.space_before = Pt(6)

    left_margin = 0.7
    text_top = 1.5
    text_width = 11.5

    content = slide_data.get("content", "")
    lines = [l.strip() for l in content.split("\\n") if l.strip()]
    tf = _add_textbox(slide, left_margin, text_top, text_width, 5, "", font_size=16)
    _add_bullets(tf, lines, font_size=16)

    vis = slide_data.get("visual_suggestion", "").lower()
    slide_number = slide_data.get("slide_number", 0)

    if chart_paths and slide_number in chart_paths:
        img_path = chart_paths[slide_number]
        if Path(img_path).exists():
            slide.shapes.add_picture(
                img_path,
                Inches(6.5), Inches(3.0),
                width=Inches(5.5),
            )


def build_presentation(
    slides_data: list[dict],
    output_path: str | Path = "",
    title: str = "Project Health Dashboard",
    month: str = "",
    chart_paths: Optional[dict] = None,
) -> str:
    prs = Presentation()
    prs.slide_width = SLIDE_WIDTH
    prs.slide_height = SLIDE_HEIGHT

    if chart_paths is None:
        chart_paths = {}

    for i, slide_data in enumerate(slides_data):
        if i == 0:
            create_title_slide(prs, title, month)
        else:
            create_content_slide(prs, slide_data, chart_paths)

    if not output_path:
        output_path = str(OUTPUT_DIR / "executive_summary.pptx")
    fp = Path(output_path)
    fp.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(fp))
    return str(fp)
