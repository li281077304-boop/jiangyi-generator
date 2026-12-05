"""Keep the original frame but let the long teaching body flow as multiple rows."""
from copy import deepcopy

from docx.oxml import OxmlElement
from docx.oxml.ns import qn


def word(name):
    return qn("w:" + name)


def cell_blocks(cell):
    return [node for node in cell if node.tag != word("tcPr")]


def row_groups(blocks, maximum=7):
    group = []
    for node in blocks:
        group.append(node)
        keep = node.find(word("pPr") + "/" + word("keepNext"))
        if keep is not None and keep.get(word("val"), "1") not in {"0", "false", "off"}:
            continue
        if len(group) >= maximum or node.tag == word("tbl"):
            yield group
            group = []
    if group:
        yield group


def border(cell, name, model):
    pr = cell.get_or_add_tcPr()
    borders = pr.find(word("tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        pr.insert_element_before(borders, "w:shd", "w:noWrap", "w:tcMar", "w:textDirection",
                                 "w:tcFitText", "w:vAlign", "w:hideMark", "w:tcPrChange")
    node = deepcopy(model)
    node.tag = word(name)
    old = borders.find(node.tag)
    if old is not None:
        borders.replace(old, node)
    else:
        borders.append(node)


def end_cell_after_table(cell):
    # A Word cell must end with a paragraph even when its last payload
    # block is a nested table. This spacer is one point, not a blank line.
    p = OxmlElement("w:p")
    props = p.get_or_add_pPr()
    spacing = OxmlElement("w:spacing")
    for key, value in {"before": "0", "after": "0", "line": "20", "lineRule": "exact"}.items():
        spacing.set(word(key), value)
    props.append(spacing)
    cell.append(p)


def flow_template_table(table):
    """Reflow one merged body cell without changing its content or inner tables."""
    rows = table.findall(word("tr"))
    row = rows[-1]
    cells = row.findall(word("tc"))
    if len(cells) != 1:
        raise ValueError("模板教学内容行不再是一个合并单元格。")
    cell = cells[0]
    groups = list(row_groups(cell_blocks(cell)))
    if len(groups) < 2:
        return

    frame = table.tblPr.find(word("tblBorders"))
    separator = deepcopy(frame.find(word("insideH")))
    frame.find(word("insideH")).set(word("val"), "nil")
    # Keep the horizontal dividers of the original information form only.
    for front_row in rows[:-1]:
        for front_cell in front_row.findall(word("tc")):
            border(front_cell, "bottom", separator)

    for group in groups:
        new_row = OxmlElement("w:tr")
        row_properties = row.find(word("trPr"))
        if row_properties is not None:
            new_row.append(deepcopy(row_properties))
        new_cell = OxmlElement("w:tc")
        new_cell.append(deepcopy(cell.tcPr))
        # Inner source tables can have coloured edges. Set the enclosing
        # cell's upright frame edges explicitly to the school template's black.
        for side in ("left", "right"):
            stroke = deepcopy(frame.find(word(side)))
            stroke.set(word("color"), "000000")
            border(new_cell, side, stroke)
        new_row.append(new_cell)
        row.addprevious(new_row)
        for node in group:
            new_cell.append(node)
        if group[-1].tag != word("p"):
            end_cell_after_table(new_cell)
    table.remove(row)
