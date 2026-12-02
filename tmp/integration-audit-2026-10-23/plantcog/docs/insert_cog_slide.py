#!/usr/bin/env python3
"""Insert '认知如何评估 / 长期价值' before the last Gantt slide."""

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

PATH = "/Users/vera/Desktop/plantcog/docs/PlantCog_阶段汇报.pptx"

INK = RGBColor(0x24, 0x31, 0x2B)
MUTED = RGBColor(0x6B, 0x74, 0x6E)
SAGE = RGBColor(0x3D, 0x6B, 0x4F)
GOLD = RGBColor(0xB8, 0x95, 0x6A)
CARD = RGBColor(0xFF, 0xFD, 0xF8)
LINE = RGBColor(0xDD, 0xD4, 0xC6)
ROSE = RGBColor(0xC4, 0x7A, 0x6A)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PAPER = RGBColor(0xF3, 0xEF, 0xE6)
FONT = "PingFang SC"


def set_run(run, size, color, bold=False, name=FONT):
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.font.bold = bold
    run.font.name = name
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {})
        rPr.append(ea)
    ea.set("typeface", name)


def add_text(tf, text, size, color, bold=False, align=PP_ALIGN.LEFT):
    tf.clear()
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    set_run(run, size, color, bold)


def add_lines(tf, lines, sizes, colors, bolds, align=PP_ALIGN.LEFT, space=6):
    tf.clear()
    tf.word_wrap = True
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space)
        run = p.add_run()
        run.text = line
        set_run(run, sizes[i], colors[i], bolds[i])


def box(slide, l, t, w, h, fill, line=LINE, radius=0.08):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, l, t, w, h)
    s.adjustments[0] = radius
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1)
    return s


def replace_text(shape, new):
    tf = shape.text_frame
    if not tf.paragraphs or not tf.paragraphs[0].runs:
        add_text(tf, new, 12, MUTED)
        return
    # keep first run style, wipe extras
    first = True
    for p in tf.paragraphs:
        for r in p.runs:
            if first:
                r.text = new
                first = False
            else:
                r.text = ""


def move_slide(prs, old_index, new_index):
    sld_id_lst = prs.slides._sldIdLst
    els = list(sld_id_lst)
    el = els[old_index]
    sld_id_lst.remove(el)
    sld_id_lst.insert(new_index, el)


def update_footers(prs, total):
    for i, sl in enumerate(prs.slides, 1):
        for sh in sl.shapes:
            if not sh.has_text_frame:
                continue
            t = sh.text_frame.text.strip()
            if " / " in t and t.replace(" ", "").replace("/", "").isdigit() is False:
                # match "01 / 07" style
                parts = t.split("/")
                if len(parts) == 2 and parts[0].strip().isdigit():
                    add_text(sh.text_frame, f"{i:02d} / {total:02d}", 11, MUTED, align=PP_ALIGN.RIGHT)


def add_cog_slide(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    fill = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    fill.fill.solid()
    fill.fill.fore_color.rgb = PAPER
    fill.line.fill.background()
    bar = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.1), prs.slide_height)
    bar.fill.solid()
    bar.fill.fore_color.rgb = SAGE
    bar.line.fill.background()

    k = sl.shapes.add_textbox(Inches(0.7), Inches(0.36), Inches(10), Inches(0.28))
    add_text(k.text_frame, "LONG-TERM VALUE", 12, SAGE, True)

    t = sl.shapes.add_textbox(Inches(0.7), Inches(0.62), Inches(12), Inches(0.5))
    add_text(t.text_frame, "认知相关行为如何评估", 28, INK, True)

    s = sl.shapes.add_textbox(Inches(0.7), Inches(1.16), Inches(12), Inches(0.38))
    add_text(s.text_frame, "评估的是这次活动需要多少支持、下次能否接上；不是量表分数，也不是诊断。", 15, MUTED)

    # 4-step method
    steps = [
        ("1", "看现场", "回忆、观察、表达、\n决策、是否投入"),
        ("2", "记支持程度", "独立 / 轻提示 /\n中提示 / 需代劳"),
        ("3", "沿植物链对照", "同一盆植物、\n至少 4 次以后"),
        ("4", "只写情境", "相对这个人自己，\n不写病名或总分"),
    ]
    x0, w, gap = Inches(0.55), Inches(2.7), Inches(0.18)
    for i, (n, h, d) in enumerate(steps):
        sh = box(sl, x0 + i * (w + gap), Inches(1.68), w, Inches(1.72), CARD)
        tf = sh.text_frame
        tf.clear()
        tf.word_wrap = True
        p = tf.paragraphs[0]
        r = p.add_run()
        r.text = n
        set_run(r, 16, GOLD, True)
        p2 = tf.add_paragraph()
        r2 = p2.add_run()
        r2.text = h
        set_run(r2, 16, INK, True)
        p3 = tf.add_paragraph()
        r3 = p3.add_run()
        r3.text = d.replace("\n", "")
        set_run(r3, 12, MUTED)
        if i < 3:
            arr = sl.shapes.add_textbox(x0 + (i + 1) * (w + gap) - Inches(0.28), Inches(2.3), Inches(0.3), Inches(0.35))
            add_text(arr.text_frame, "→", 16, SAGE, align=PP_ALIGN.CENTER)

    dims = [
        ("回忆", "上次植物状态能否接上"),
        ("观察", "叶子、土壤有没有被看见"),
        ("表达", "触摸、气味能否说出来"),
        ("决策", "下一步养护谁提出来"),
        ("持续参与", "能不能保持并愿意再来"),
    ]
    fw = Inches(2.3)
    for i, (h, d) in enumerate(dims):
        sh = box(sl, Inches(0.55) + i * (fw + Inches(0.14)), Inches(3.6), fw, Inches(1.35), CARD)
        add_lines(
            sh.text_frame,
            [h, d],
            [16, 12],
            [INK, MUTED],
            [True, False],
            space=4,
        )

    yes = box(sl, Inches(0.55), Inches(5.15), Inches(6.05), Inches(1.15), CARD)
    add_lines(
        yes.text_frame,
        ["这样写  ·  长期价值", "这四周里，回忆上次新叶从「需要提醒」变成「自己先说」。"],
        [12, 15],
        [SAGE, INK],
        [True, True],
        space=4,
    )
    acc = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.55), Inches(5.15), Inches(0.08), Inches(1.15))
    acc.fill.solid()
    acc.fill.fore_color.rgb = SAGE
    acc.line.fill.background()

    no = box(sl, Inches(6.8), Inches(5.15), Inches(5.9), Inches(1.15), CARD)
    add_lines(
        no.text_frame,
        ["不这样写", "认知下降。  MoCA 22 分。  疑似痴呆。"],
        [12, 15],
        [ROSE, INK],
        [True, True],
        space=4,
    )
    acc2 = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(6.8), Inches(5.15), Inches(0.08), Inches(1.15))
    acc2.fill.solid()
    acc2.fill.fore_color.rgb = ROSE
    acc2.line.fill.background()

    foot_l = sl.shapes.add_textbox(Inches(0.7), Inches(6.55), Inches(8), Inches(0.28))
    add_text(foot_l.text_frame, "多次确认后的活动，才构成可回看的长期价值", 11, MUTED)
    foot_r = sl.shapes.add_textbox(Inches(11.2), Inches(6.55), Inches(1.5), Inches(0.28))
    add_text(foot_r.text_frame, "05 / 06", 11, MUTED, align=PP_ALIGN.RIGHT)
    return sl


def retitle_gantt_value_bar(prs):
    for sl in prs.slides:
        for sh in sl.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip() == "观察链 · 时间线 · 参与模式":
                add_text(sh.text_frame, "观察链 · 参与模式 · 认知相关行为", 11, WHITE, align=PP_ALIGN.CENTER)
                return


def main():
    prs = Presentation(PATH)
    add_cog_slide(prs)
    # new slide is last; gantt is currently second last. move new before gantt.
    last = len(prs.slides) - 1
    move_slide(prs, last, last - 1)
    retitle_gantt_value_bar(prs)
    update_footers(prs, len(prs.slides))
    prs.save(PATH)
    print(f"saved {len(prs.slides)} slides → {PATH}")


if __name__ == "__main__":
    main()
