from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from PIL import Image

from corpus_qa import body, images
from merge import discover, InputError, merge_edition, run, Source, TOPICS, EDITIONS


def fixture(unit, topic, edition, marker=""):
    d = Document()
    d.add_paragraph(f"Unit {unit} · {topic} · {edition} {marker}")
    d.add_paragraph("Exercise 1", style="List Number")
    d.add_table(1, 1).cell(0, 0).text = "Question or answer table"
    pic = BytesIO()
    Image.new("RGB", (12, 12), ((unit*29) % 255, len(marker), len(edition))).save(pic, "PNG")
    pic.seek(0)
    d.add_picture(pic)
    buffer = BytesIO()
    d.save(buffer)
    return buffer.getvalue()


def name(unit, topic, edition):
    return f"01.Unit {unit} Sample（{topic}）（{edition}）.docx"


def archive(path, unit, skip=None):
    with ZipFile(path, "w") as outer:
        for topic in (*TOPICS, "书面表达", "综合练习"):
            nested = BytesIO()
            with ZipFile(nested, "w") as inner:
                for edition in EDITIONS:
                    if (topic, edition) == skip:
                        continue
                    inner.writestr(name(unit, topic, edition), fixture(unit, topic, edition))
            outer.writestr(f"Unit {unit} Sample（{topic}）.zip", nested.getvalue())


class TestMerge(unittest.TestCase):
    def setUp(self):
        self.root = TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.base = Path(self.root.name)
        self.out = self.base / "results"

    def test_two_units_nested_zip(self):
        paths = [self.base/f"input{i}.zip" for i in (2, 1)]
        for p, unit in zip(paths, (2, 1)):
            archive(p, unit)
        target, count = run(paths, self.out)
        self.assertEqual(count, 2)
        self.assertEqual(len(list(target.glob("*.docx"))), 4)
        found = discover(paths)
        for (unit, edition) in ((u, e) for u in (1, 2) for e in EDITIONS):
            label = EDITIONS[edition]
            result = Document(next(target.glob(f"Unit {unit:02d} * - {label}.docx")))
            expected = [Document(BytesIO(found[unit, topic, edition].data)) for topic in TOPICS]
            self.assertEqual(body(result), sum((body(x) for x in expected), []))
            self.assertEqual(len(result.tables), 3)
            self.assertEqual(sum(images(result).values()), 3)
            self.assertEqual(sum(p.paragraph_format.page_break_before is True for p in result.paragraphs), 2)

    def test_missing_pair_no_partial(self):
        path = self.base / "missing.zip"
        archive(path, 1, ("主题阅读", "解析版"))
        with self.assertRaisesRegex(InputError, "主题阅读·解析版"):
            run([path], self.out)
        self.assertFalse(self.out.exists())

    def test_duplicate_identical_accepted_conflicting_rejected(self):
        path = self.base / "source.zip"
        archive(path, 3)
        key = name(3, TOPICS[0], "原卷版")
        loose = self.base / key
        loose.write_bytes(discover([path])[3, TOPICS[0], "原卷版"].data)
        self.assertEqual(len(discover([path, loose])), 6)
        loose.write_bytes(fixture(3, TOPICS[0], "原卷版", "difference"))
        with self.assertRaisesRegex(InputError, "不同版本"):
            discover([path, loose])

    def test_first_topic_missing_numbering_part(self):
        docs = []
        for topic in TOPICS:
            d = Document()
            d.add_paragraph(topic)
            if topic == TOPICS[0]:
                rel = next(r for r in d.part.rels.values() if r.reltype == RELATIONSHIP_TYPE.NUMBERING)
                del d.part.rels[rel.rId]
                # Model a valid source with no numbering *and* no dangling
                # list references in Word's default bundled style catalogs.
                from docx.opc.packuri import PackURI
                from docx.oxml import parse_xml
                from docx.oxml.ns import qn
                for part in d.part.package.parts:
                    if part.partname not in {PackURI("/word/styles.xml"), PackURI("/word/stylesWithEffects.xml")}:
                        continue
                    root = part.element if hasattr(part, "element") else parse_xml(part.blob)
                    for node in list(root.iter(qn("w:numPr"))):
                        node.getparent().remove(node)
                    if not hasattr(part, "element"):
                        from lxml import etree
                        part._blob = etree.tostring(root)
            else:
                p = d.add_paragraph("Numbered exercise")
                p._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = 1
            buf = BytesIO()
            d.save(buf)
            docs.append(Source(topic, topic, buf.getvalue(), b""))
        out = self.base / "regression.docx"
        merge_edition(docs, out)
        result = Document(out)
        nums = [p._p.pPr.numPr.numId.val for p in result.paragraphs
                if p.text == "Numbered exercise"]
        self.assertEqual(len(set(nums)), 2)

    def test_no_input(self):
        with self.assertRaisesRegex(InputError, "没找到"):
            discover([self.base])


if __name__ == "__main__":
    unittest.main()
