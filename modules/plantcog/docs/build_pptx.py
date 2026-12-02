#!/usr/bin/env python3
"""Build PlantCog 7-slide stage report PPTX."""

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import nsmap
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

W, H = Inches(13.333), Inches(7.5)
PAPER = RGBColor(0xF3, 0xEF, 0xE6)
INK = RGBColor(0x24, 0x31, 0x2B)
MUTED = RGBColor(0x6B, 0x74, 0x6E)
SAGE = RGBColor(0x3D, 0x6B, 0x4F)
SAGE2 = RGBColor(0x5C, 0x8A, 0x6A)
GOLD = RGBColor(0xB8, 0x95, 0x6A)
CARD = RGBColor(0xFF, 0xFD, 0xF8)
LINE = RGBColor(0xDD, 0xD4, 0xC6)
TEAL = RGBColor(0x4A, 0x6D, 0x7A)
ROSE = RGBColor(0xC4, 0x7A, 0x6A)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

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
    return p


def add_lines(tf, lines, size, color, bold=False, align=PP_ALIGN.LEFT, space=8):
    tf.clear()
    tf.word_wrap = True
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space)
        run = p.add_run()
        run.text = line
        set_run(run, size, color, bold)


def rect(slide, l, t, w, h, fill, line=None):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, l, t, w, h)
    s.adjustments[0] = 0.08
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1)
    return s


def box(slide, l, t, w, h, fill, line=LINE):
    return rect(slide, l, t, w, h, fill, line)


def footer(slide, left, num):
    s = slide.shapes.add_textbox(Inches(0.7), Inches(7.08), Inches(8), Inches(0.28))
    add_text(s.text_frame, left, 11, MUTED)
    s = slide.shapes.add_textbox(Inches(11.4), Inches(7.08), Inches(1.3), Inches(0.28))
    add_text(s.text_frame, f"{num} / 07", 11, MUTED, align=PP_ALIGN.RIGHT)


def kicker(slide, text):
    s = slide.shapes.add_textbox(Inches(0.7), Inches(0.38), Inches(10), Inches(0.28))
    add_text(s.text_frame, text, 12, SAGE, bold=True)


def title(slide, text, top=0.62):
    s = slide.shapes.add_textbox(Inches(0.7), Inches(top), Inches(12), Inches(0.6))
    add_text(s.text_frame, text, 28, INK, bold=True)


def bg(slide):
    fill = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, W, H)
    fill.fill.solid()
    fill.fill.fore_color.rgb = PAPER
    fill.line.fill.background()
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.1), H)
    bar.fill.solid()
    bar.fill.fore_color.rgb = SAGE
    bar.line.fill.background()


def slide1(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    bg(sl)
    mark = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.7), Inches(0.85), Inches(0.7), Inches(0.7))
    mark.adjustments[0] = 0.18
    mark.fill.solid()
    mark.fill.fore_color.rgb = SAGE
    mark.line.fill.background()
    add_text(mark.text_frame, "叶", 22, WHITE, bold=True, align=PP_ALIGN.CENTER)
    kicker(sl, "CAREBRIDGE  ·  PLANTCG")
    t = sl.shapes.add_textbox(Inches(0.7), Inches(2.15), Inches(7.4), Inches(2.2))
    add_lines(t.text_frame, ["从活动闭环", "到系统协同"], 44, INK, bold=True, space=4)
    s = sl.shapes.add_textbox(Inches(0.7), Inches(4.5), Inches(7.2), Inches(1.1))
    add_text(s.text_frame, "AI 辅助园艺共护模块已完成核心能力，下一阶段走向养老系统联调与结项展示。", 16, MUTED)
    meta = sl.shapes.add_textbox(Inches(0.7), Inches(6.35), Inches(10), Inches(0.35))
    add_text(meta.text_frame, "护桥 CareBridge     阶段汇报 2026.09     收尾至 2026.11", 13, MUTED)
    # orbit chips
    ring = sl.shapes.add_shape(MSO_SHAPE.OVAL, Inches(8.55), Inches(1.5), Inches(3.9), Inches(3.9))
    ring.fill.background()
    ring.line.color.rgb = LINE
    ring.line.width = Pt(1.25)
    ring2 = sl.shapes.add_shape(MSO_SHAPE.OVAL, Inches(9.1), Inches(2.05), Inches(2.8), Inches(2.8))
    ring2.fill.background()
    ring2.line.color.rgb = LINE
    for (x, y, w, label) in [
        (9.85, 1.35, 1.15, "观察"),
        (11.55, 2.45, 1.15, "表达"),
        (11.35, 4.55, 1.15, "记录"),
        (9.55, 5.35, 1.55, "照护支持"),
        (8.35, 3.35, 1.15, "确认"),
    ]:
        c = box(sl, Inches(x), Inches(y), Inches(w), Inches(0.38), CARD)
        add_text(c.text_frame, label, 12, INK, align=PP_ALIGN.CENTER)
    footer(sl, "PlantCog 园艺共护", "01")


def slide2(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    bg(sl)
    kicker(sl, "CURRENT STATE")
    title(sl, "核心活动闭环已经跑通")
    s = sl.shapes.add_textbox(Inches(0.7), Inches(1.2), Inches(12), Inches(0.4))
    add_text(s.text_frame, "护工可以带着老人走完一次园艺共护：从看到植物，到说出判断，再到订下一次。", 15, MUTED)
    labels = [
        ("选植物", "进入活动", False),
        ("拍近照", "记录此刻", False),
        ("AI 引导", "生成互动提示", True),
        ("老人说", "自然表达", False),
        ("护工确认", "成为正式记录", False),
        ("养护计划", "简短可执行", False),
        ("复看日期", "接下一次", False),
    ]
    x0, w, gap = Inches(0.55), Inches(1.62), Inches(0.1)
    for i, (a, b, hi) in enumerate(labels):
        sh = box(sl, x0 + i * (w + gap), Inches(1.75), w, Inches(1.15), SAGE if hi else CARD, SAGE if hi else LINE)
        tf = sh.text_frame
        tf.clear()
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = a
        set_run(r, 14, WHITE if hi else INK, True)
        p2 = tf.add_paragraph()
        p2.alignment = PP_ALIGN.CENTER
        r2 = p2.add_run()
        r2.text = b
        set_run(r2, 11, WHITE if hi else MUTED)
    five = [
        ("OBSERVE", "观察", "看见植物现在的变化"),
        ("RECALL", "回忆", "接上一次的状态与做过的事"),
        ("SENSE", "感知", "触摸、闻香，说出感受"),
        ("DECIDE", "决定", "老人参与制定养护行动"),
        ("PREDICT", "预测", "用自己的话想象下次"),
    ]
    fw = Inches(2.3)
    for i, (en, zh, desc) in enumerate(five):
        sh = box(sl, Inches(0.55) + i * (fw + Inches(0.14)), Inches(3.2), fw, Inches(2.15), CARD)
        tf = sh.text_frame
        tf.clear()
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT
        r = p.add_run()
        r.text = en
        set_run(r, 10, GOLD, True)
        p2 = tf.add_paragraph()
        r2 = p2.add_run()
        r2.text = zh
        set_run(r2, 20, INK, True)
        p3 = tf.add_paragraph()
        r3 = p3.add_run()
        r3.text = desc
        set_run(r3, 12, MUTED)
    s = sl.shapes.add_textbox(Inches(0.7), Inches(5.55), Inches(12), Inches(0.45))
    add_text(s.text_frame, "一次活动被收成四层：过程  →  表达  →  结构化记录  →  后续照护支持", 15, SAGE, bold=True)
    footer(sl, "已完成核心能力建设", "02")


def slide3(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    bg(sl)
    kicker(sl, "DESIGN PRINCIPLE")
    title(sl, "AI 提供辅助，人不让出决定权")
    cards = [
        ("01", "提示 · 整理 · 候选", "视觉对比和语音转写只帮助看见、帮助记下，不单独成为事实。"),
        ("02", "老人与护工做决定", "养什么、何时复看，由现场的人选择。AI 不代选、不代说。"),
        ("03", "确认后才入库", "转写可改，观察可改。没点确认的内容不进入任务、交接和计划。"),
    ]
    for i, (n, h, d) in enumerate(cards):
        sh = box(sl, Inches(0.55) + i * Inches(4.15), Inches(1.45), Inches(3.98), Inches(2.35), CARD)
        tf = sh.text_frame
        tf.clear()
        tf.word_wrap = True
        p = tf.paragraphs[0]
        r = p.add_run()
        r.text = n
        set_run(r, 22, GOLD, True)
        p2 = tf.add_paragraph()
        r2 = p2.add_run()
        r2.text = h
        set_run(r2, 18, INK, True)
        p3 = tf.add_paragraph()
        r3 = p3.add_run()
        r3.text = d
        set_run(r3, 13, MUTED)
    gates = [
        (SAGE, WHITE, "AI 生成候选", "变化描述 / 引导语 / 转写", False),
        (CARD, INK, "护工确认", "可编辑，可退回", False),
        (SAGE, WHITE, "正式数据", "活动 · 计划 · 复看", True),
    ]
    xs = [Inches(0.7), Inches(5.05), Inches(9.4)]
    for i, ((fill, col, h, d, last), x) in enumerate(zip(gates, xs)):
        sh = box(sl, x, Inches(4.15), Inches(3.2), Inches(1.7), fill, fill if fill == SAGE else LINE)
        tf = sh.text_frame
        tf.clear()
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = h
        set_run(r, 18, col, True)
        p2 = tf.add_paragraph()
        p2.alignment = PP_ALIGN.CENTER
        r2 = p2.add_run()
        r2.text = d
        set_run(r2, 12, WHITE if fill == SAGE else MUTED)
        if i < 2:
            arr = sl.shapes.add_textbox(x + Inches(3.15), Inches(4.7), Inches(0.4), Inches(0.4))
            add_text(arr.text_frame, "→", 22, SAGE, align=PP_ALIGN.CENTER)
    footer(sl, "治理原则贯穿产品", "03")


def slide4(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    bg(sl)
    kicker(sl, "ROADMAP")
    title(sl, "从单模块 Demo 到 11 月结项")
    s = sl.shapes.add_textbox(Inches(0.7), Inches(1.2), Inches(12), Inches(0.4))
    add_text(s.text_frame, "核心闭环已完成。后面三步只做一件事：让确认后的园艺记录，被系统其他部分用起来。", 15, MUTED)
    months = sl.shapes.add_textbox(Inches(3.1), Inches(1.75), Inches(9.5), Inches(0.3))
    add_text(months.text_frame, "9 月底                              10 月                              11 月底", 12, MUTED)
    rows = [
        ("系统协同", "9月底 — 10月中", SAGE, 0.08, 0.40, "任务 · 交接 · 健康计划"),
        ("长期价值", "10月中 — 11月初", GOLD, 0.32, 0.36, "观察链 · 时间线 · 参与模式"),
        ("结项展示", "11 月", TEAL, 0.62, 0.36, "联调 · 部署 · Demo"),
    ]
    track_l, track_w = Inches(3.1), Inches(9.4)
    for i, (name, when, color, leftp, wp, label) in enumerate(rows):
        y = Inches(2.25) + i * Inches(1.15)
        lab = sl.shapes.add_textbox(Inches(0.7), y, Inches(2.2), Inches(0.8))
        add_lines(lab.text_frame, [name, when], 14, INK, bold=True, space=2)
        lab.text_frame.paragraphs[1].runs[0].font.bold = False
        set_run(lab.text_frame.paragraphs[1].runs[0], 11, MUTED)
        track = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, track_l, y + Inches(0.12), track_w, Inches(0.48))
        track.adjustments[0] = 0.2
        track.fill.solid()
        track.fill.fore_color.rgb = RGBColor(0xEB, 0xE4, 0xD8)
        track.line.fill.background()
        bar = sl.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE,
            track_l + int(track_w * leftp),
            y + Inches(0.16),
            int(track_w * wp),
            Inches(0.40),
        )
        bar.adjustments[0] = 0.25
        bar.fill.solid()
        bar.fill.fore_color.rgb = color
        bar.line.fill.background()
        add_text(bar.text_frame, label, 11, WHITE, align=PP_ALIGN.CENTER)
    legend = sl.shapes.add_textbox(Inches(0.7), Inches(5.85), Inches(12), Inches(0.4))
    add_text(legend.text_frame, "绿：接进日常工作     金：收成可回看的故事     蓝：展示给老师和各组", 13, MUTED)
    footer(sl, "2026.09 — 2026.11", "04")


def slide5(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    bg(sl)
    kicker(sl, "INTEGRATION")
    title(sl, "PlantCog 负责过程，其他模块消费结果")
    # connectors
    v = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(6.64), Inches(1.85), Inches(0.03), Inches(4.0))
    v.fill.solid()
    v.fill.fore_color.rgb = SAGE2
    v.line.fill.background()
    h = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(2.7), Inches(3.85), Inches(7.9), Inches(0.03))
    h.fill.solid()
    h.fill.fore_color.rgb = SAGE2
    h.line.fill.background()

    def node(x, y, w, hgt, fill, title_, sub, tc=INK, sc=MUTED):
        sh = box(sl, x, y, w, hgt, fill, fill if fill == SAGE else LINE)
        tf = sh.text_frame
        tf.clear()
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = title_
        set_run(r, 16, tc, True)
        p2 = tf.add_paragraph()
        p2.alignment = PP_ALIGN.CENTER
        r2 = p2.add_run()
        r2.text = sub
        set_run(r2, 12, sc)

    node(Inches(5.15), Inches(1.45), Inches(3.0), Inches(1.05), CARD, "Situated UI", "数据入口 · 最小情境")
    node(Inches(0.55), Inches(3.35), Inches(2.85), Inches(1.15), CARD, "CareMemory", "长期照护记录")
    node(Inches(4.85), Inches(3.15), Inches(3.6), Inches(1.55), SAGE, "PlantCog", "园艺活动过程\n观察 · 表达 · 确认 · 复看", WHITE, WHITE)
    node(Inches(9.9), Inches(3.35), Inches(2.85), Inches(1.15), CARD, "护工任务", "日常待办与复看")
    node(Inches(5.15), Inches(5.15), Inches(3.0), Inches(1.05), CARD, "健康计划", "活动安排调整")
    footer(sl, "不替代其他模块 · 只输出确认后的活动信息", "05")


def slide6(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    bg(sl)
    kicker(sl, "HCI EXPLORATION")
    title(sl, "园艺活动中的认知相关行为探索")
    s = sl.shapes.add_textbox(Inches(0.7), Inches(1.2), Inches(12), Inches(0.35))
    add_text(s.text_frame, "园艺提供自然情境。我们观察现场行为，不给疾病标签。", 15, MUTED)
    dims = [
        ("回忆", "能否接上上次的植物状态"),
        ("观察", "能否发现叶子、土壤的变化"),
        ("表达", "能否说出触摸、气味与感受"),
        ("决策", "能否提出下一步养护"),
        ("持续参与", "能否保持投入并接续"),
    ]
    for i, (h, d) in enumerate(dims):
        sh = box(sl, Inches(0.5) + i * Inches(2.5), Inches(1.75), Inches(2.36), Inches(2.15), CARD)
        tf = sh.text_frame
        tf.clear()
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = h
        set_run(r, 20, INK, True)
        p2 = tf.add_paragraph()
        p2.alignment = PP_ALIGN.CENTER
        r2 = p2.add_run()
        r2.text = d
        set_run(r2, 12, MUTED)
    yes = box(sl, Inches(0.55), Inches(4.2), Inches(6.0), Inches(1.7), CARD)
    tf = yes.text_frame
    tf.clear()
    tf.word_wrap = True
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = "输出给护工"
    set_run(r, 12, SAGE, True)
    p2 = tf.add_paragraph()
    r2 = p2.add_run()
    r2.text = "今天回忆上次植物状态，需要更多提示。"
    set_run(r2, 18, INK, True)
    accent = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.55), Inches(4.2), Inches(0.08), Inches(1.7))
    accent.fill.solid()
    accent.fill.fore_color.rgb = SAGE
    accent.line.fill.background()

    no = box(sl, Inches(6.8), Inches(4.2), Inches(5.9), Inches(1.7), CARD)
    tf = no.text_frame
    tf.clear()
    tf.word_wrap = True
    p = tf.paragraphs[0]
    r = p.add_run()
    r.text = "不这样写"
    set_run(r, 12, ROSE, True)
    p2 = tf.add_paragraph()
    r2 = p2.add_run()
    r2.text = "认知下降。"
    set_run(r2, 18, INK, True)
    accent2 = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(6.8), Inches(4.2), Inches(0.08), Inches(1.7))
    accent2.fill.solid()
    accent2.fill.fore_color.rgb = ROSE
    accent2.line.fill.background()
    footer(sl, "支持照护现场，而不是做评估量表", "06")


def slide7(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    bg(sl)
    kicker(sl, "NOVEMBER OUTCOME")
    t = sl.shapes.add_textbox(Inches(0.7), Inches(0.7), Inches(12), Inches(0.55))
    add_text(t.text_frame, "11 月底项目目标", 28, INK, bold=True, align=PP_ALIGN.CENTER)
    items = [
        ("园艺活动", CARD, INK),
        ("AI 辅助", CARD, INK),
        ("护工确认", CARD, INK),
        ("任务与计划", CARD, INK),
        ("长期记录", SAGE, WHITE),
    ]
    x = Inches(0.45)
    for i, (label, fill, col) in enumerate(items):
        sh = box(sl, x, Inches(2.15), Inches(2.05), Inches(1.25), fill, fill if fill == SAGE else LINE)
        add_text(sh.text_frame, label, 16, col, True, PP_ALIGN.CENTER)
        if i < 4:
            arr = sl.shapes.add_textbox(x + Inches(2.0), Inches(2.5), Inches(0.38), Inches(0.4))
            add_text(arr.text_frame, "→", 20, SAGE, align=PP_ALIGN.CENTER)
        x += Inches(2.55)
    s = sl.shapes.add_textbox(Inches(1.2), Inches(3.8), Inches(11), Inches(0.5))
    add_text(s.text_frame, "完成一个面向养老场景的 AI 辅助园艺共护模块", 18, SAGE, True, PP_ALIGN.CENTER)
    for i, txt in enumerate(["不替代人工判断", "不进行医学诊断", "数据经过人工确认"]):
        sh = box(sl, Inches(2.0) + i * Inches(3.2), Inches(4.7), Inches(2.95), Inches(0.55), CARD)
        add_text(sh.text_frame, txt, 14, INK, align=PP_ALIGN.CENTER)
    footer(sl, "PlantCog · CareBridge", "07")


def main():
    prs = Presentation()
    prs.slide_width = W
    prs.slide_height = H
    slide1(prs)
    slide2(prs)
    slide3(prs)
    slide4(prs)
    slide5(prs)
    slide6(prs)
    slide7(prs)
    out = "/Users/vera/Desktop/plantcog/docs/PlantCog_阶段汇报.pptx"
    prs.save(out)
    print(out)


if __name__ == "__main__":
    main()
