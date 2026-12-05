from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from docx import Document
from merge import EDITIONS, InputError, TOPICS
from docx.oxml.ns import qn
from template_sample import MODULES, TEMPLATE, sample, split, text


class TemplateSampleTest(unittest.TestCase):
    def test_unit_one_into_school_template(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for topic in TOPICS:
                for edition in EDITIONS:
                    d = Document()
                    d.add_paragraph("Source title")
                    d.add_paragraph("必备知识清单")
                    d.add_paragraph(topic + "知识")
                    d.add_paragraph("综合实战演练")
                    d.add_table(rows=1, cols=1).cell(0, 0).text = topic + "题目"
                    if edition == "解析版":
                        d.add_paragraph("【解析】This is the original answer.")
                    d.save(root / f"Unit 1 This is me({topic})({edition}).docx")
            out = sample([root], root/"result")
            for p in sorted(out.glob("*.docx")):
                d = Document(p)
                assert "七年级" in d.tables[0].rows[0].cells[-1].text
                original = Document(TEMPLATE).tables[0]
                self.assertEqual(len(d.tables), 1)
                self.assertGreater(len(d.tables[0].rows), len(original.rows))
                self.assertEqual(
                    [(x.tag, dict(x.attrib)) for x in d.tables[0]._tbl.tblPr.find(qn("w:tblBorders")) if x.tag != qn("w:insideH")],
                    [(x.tag, dict(x.attrib)) for x in original._tbl.tblPr.find(qn("w:tblBorders")) if x.tag != qn("w:insideH")],
                )
                cells = [row.cells[0] for row in d.tables[0].rows[5:]]
                self.assertEqual(sum(len(cell.tables) for cell in cells), 3)
                self.assertEqual(tuple(p.text for cell in cells for p in cell.paragraphs if p.text in MODULES), MODULES)
                self.assertEqual(sum(1 for cell in cells for n in cell._tc.iter(qn("w:drawing"))), 6)
                nodes = [node for cell in cells for node in cell._tc]
                bounds = [next(i for i,b in enumerate(nodes) if text(b)==title) for title in MODULES]
                sections = [" ".join(text(b) for b in nodes[a:i]) for a,i in zip(bounds, bounds[1:]+[len(nodes)])]
                chunks = [sections[i] for i in (2, 3, 5)]
                for i in (0, 1, 4):
                    self.assertNotIn("题目", sections[i])
                self.assertNotIn("题目", chunks[0])
                self.assertIn("语法知识题目", chunks[1])
                self.assertIn("重点词汇题目", chunks[1])
                self.assertNotIn("主题阅读题目", chunks[1])
                self.assertIn("主题阅读题目", chunks[2])
                self.assertEqual(sum(c.count("【解析】") for c in chunks), 3 if "解析版" in p.name else 0)

    def test_missing_boundary_rejected(self):
        d = Document()
        d.add_paragraph("Title")
        d.add_paragraph("必备知识清单")
        d.add_paragraph("Text, but no practice heading")
        with self.assertRaisesRegex(InputError, "无法确认"):
            split(d, "fixture")


if __name__ == "__main__":
    unittest.main()
