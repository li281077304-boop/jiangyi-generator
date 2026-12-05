"""Fill the team's 1-to-1 template from the fixed Yilin Unit 1 format."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml.ns import qn
from docx.shared import Pt
from pagination import flow_template_table
from merge import (
    BlockImporter, EDITIONS, InputError, TOPICS, body, discover, ensure_numbering_part,
    images, plan, validate_package,
)

TEMPLATE = (Path(__file__).resolve().parents[1] /
            "v1.1-stable/res/app/2025+1v1讲义模板(2).docx")
MODULES = (
    "一、课堂启动", "二、知识回顾", "知识精讲&例题讲解",
    "即时训练", "五、归纳总结", "六、巩固练习",
)
INSERTIONS = (
    (2, (("重点词汇", 0, "重点词汇"), ("语法知识", 0, "语法知识"),
         ("主题阅读", 0, "主题阅读方法"))),
    (3, (("重点词汇", 1, "词汇练习"), ("语法知识", 1, "语法练习"))),
    (5, (("主题阅读", 1, "主题阅读"),)),
)


def text(block):
    return "".join(n.text or "" for n in block.iter(qn("w:t"))).strip()


def split(doc, origin):
    blocks = [b for b in doc.element.body if b.tag != qn("w:sectPr")]
    matches = lambda label: [i for i, b in enumerate(blocks)
                             if b.tag == qn("w:p") and text(b) == label]
    knowledge, practice = matches("必备知识清单"), matches("综合实战演练")
    if len(knowledge) != 1 or len(practice) != 1 or not 1 <= knowledge[0] < practice[0] < len(blocks)-1:
        raise InputError(f"无法确认知识和练习的边界：{origin}")
    # Only discard the source cover/title and the duplicated exercise divider.
    # The source's actual tables, examples, question groups and answers stay intact.
    return blocks[knowledge[0]:practice[0]], blocks[practice[0]+1:]


def content_signature(doc, blocks):
    """Compare text, block types, tables and embedded images of a selected range."""
    result = []
    rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    for block in blocks:
        picture_refs = Counter()
        for node in block.iter():
            for key, value in node.attrib.items():
                if not key.startswith(rel_ns) or value not in doc.part.rels:
                    continue
                rel = doc.part.rels[value]
                if not rel.is_external and rel.reltype.endswith("/image"):
                    picture_refs[sha256(rel.target_part.blob).digest()] += 1
        result.append((block.tag, tuple(n.text for n in block.iter(qn("w:t"))), picture_refs))
    return result


def fill_cell(cell, content):
    p = cell.paragraphs[0]
    if p.runs:
        p.runs[0].text = content
        for extra in p.runs[1:]:
            extra.text = ""
    else:
        p.add_run(content)


def one_edition(items, edition, title, output):
    target = Document(TEMPLATE)
    ensure_numbering_part(target)
    form = target.tables[0]
    for run in form.cell(0, 0).paragraphs[0].runs:
        if run.text == "数学":
            run.text = "英语"
    p = form.rows[0].cells[-1].paragraphs[0]
    for run in p.runs:
        run.text = run.text.replace("高三", "七年级")
    fill_cell(form.cell(1, 1), f"Unit 1 {title}")
    fill_cell(form.cell(1, 3), f"同步讲义·{EDITIONS[edition]}")
    fill_cell(form.cell(2, 1), "能用单元词汇和 am / is / are 介绍自己与同学；能从短文定位人物信息。")
    fill_cell(form.cell(3, 1), "be 动词与主语一致；用原文细节判断人物特点。")

    # The original template is one bordered table, with all six modules
    # inside its final merged cell. Keep that cell, dividers and numbering.
    teaching = form.rows[-1].cells[0]
    module_paragraphs = [p for p in teaching.paragraphs if p.text.strip() in MODULES]
    if tuple(p.text.strip() for p in module_paragraphs) != MODULES:
        raise InputError("一对一模板的六个栏位已变更，未写入。")
    for paragraph in module_paragraphs:
        paragraph.paragraph_format.keep_with_next = True

    # Keep the template's dividers and a small editable space in the three
    # unfilled sections, rather than carrying over dozens of placeholder lines.
    children = list(teaching._tc)
    for index in (0, 1, 4):
        start = children.index(module_paragraphs[index]._p)
        stop = children.index(module_paragraphs[index+1]._p)
        blanks = [b for b in children[start+1:stop]
                  if b.tag == qn("w:p") and not text(b)
                  and not any(e.tag in {qn("w:drawing"), qn("w:pict"),
                                       qn("w:bookmarkStart"), qn("w:bookmarkEnd")}
                              for e in b.iter())]
        for b in blanks[2:]:
            teaching._tc.remove(b)

    style = target.styles.add_style("Yilin Topic", WD_STYLE_TYPE.PARAGRAPH)
    style.base_style = target.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(11)
    style.font.bold = True
    style.paragraph_format.space_before = Pt(9)
    style.paragraph_format.space_after = Pt(4)
    style.paragraph_format.keep_with_next = True

    payloads = {}
    for topic in TOPICS:
        src = items[1, topic, edition]
        doc = Document(BytesIO(src.data))
        knowledge, practice = split(doc, src.origin)
        imported, report = BlockImporter(doc, target).import_blocks(knowledge + practice)
        if report["unsupported"]:
            raise InputError(f"{topic}·{edition}：{report['unsupported']}")
        if content_signature(doc, knowledge + practice) != content_signature(target, imported):
            raise InputError(f"{topic}·{edition}：迁移后正文、表格或图片与原件不一致。")
        payloads[topic] = (imported[:len(knowledge)], imported[len(knowledge):])

    for module_index, specs in INSERTIONS:
        # Insert immediately after the retained module heading, so the
        # existing decorative divider still closes the section.
        anchor = module_paragraphs[module_index]._p
        for topic, side, label in specs:
            subtitle = teaching.add_paragraph(label, style=style)
            anchor.addnext(subtitle._p)
            anchor = subtitle._p
            for block in payloads[topic][side]:
                anchor.addnext(block)
                anchor = block

    note = target.add_paragraph("素材来源：学科网《七年级英语知识点梳理与巩固（译林版2024）》Unit 1。")
    note.paragraph_format.space_before = Pt(9)
    note.runs[0].font.size = Pt(9)

    flow_template_table(form._tbl)

    before_text = body(target)
    before_images = images(target)
    target.save(output)
    reopened = Document(output)
    if body(reopened) != before_text or images(reopened) != before_images:
        raise InputError("保存后正文或图片与预期不一致。")
    check = validate_package(output)
    if not check["valid"]:
        raise InputError("输出结构校验未通过：" + "；".join(check["errors"][:5]))


def sample(paths, output):
    items = discover(paths)
    units = plan(items)
    if list(units) != [1]:
        raise InputError("样张阶段只处理 Unit 1。请选择含 Unit 1 的原始 ZIP。")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    for edition, label in EDITIONS.items():
        one_edition(items, edition, units[1], output / f"Unit 01 This is me - {label}.docx")
    return output
