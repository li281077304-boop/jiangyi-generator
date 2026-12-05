"""Offline merger for the Yilin 2024 Grade 7 first term series."""
import argparse
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import sys
from tempfile import TemporaryDirectory, mkdtemp
import unicodedata
from zipfile import ZipFile, BadZipFile

from docx import Document
from docx.opc.constants import CONTENT_TYPE, RELATIONSHIP_TYPE
from docx.opc.packuri import PackURI
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.parts.numbering import NumberingPart

sys.path.insert(0, str(Path(__file__).resolve().parents[1] /
                       "v1.2-xml-experiment/res/app"))
from block_importer import BlockImporter
from package_validator import validate_package

TOPICS = ("重点词汇", "语法知识", "主题阅读")
EDITIONS = {"原卷版": "学生版", "解析版": "教师解析版"}
DOC = re.compile(r"\bUnit\s*([1-8])\s+(.+?)\s*\((重点词汇|语法知识|主题阅读)\)\s*\((原卷版|解析版)\)\.docx$", re.I)
MAX_MEMBER = 96 * 1024 * 1024


class InputError(ValueError):
    """A source or complete result could not be verified."""


@dataclass(frozen=True)
class Source:
    title: str
    origin: str
    data: bytes
    digest: bytes


def skip(name):
    return name.startswith((".", "~$"))


def normalize(name):
    return unicodedata.normalize("NFKC", name)


def add(match, origin, data, found):
    unit, title, topic, edition = match.groups()
    key = (int(unit), topic, edition)
    digest = sha256(data).digest()
    other = found.get(key)
    if other and other.digest != digest:
        raise InputError(f"Unit {unit} 的{topic}·{edition}有不同版本，请只选一份。\n"
                         f"{other.origin}\n{origin}")
    if not other:
        found[key] = Source(title.strip(), origin, data, digest)


def scan_zip(file, origin, found, seen, depth=0):
    if depth > 3:
        raise InputError(f"压缩包嵌套超过预期：{origin}")
    try:
        with ZipFile(file) as z:
            for member in z.infolist():
                path = PurePosixPath(member.filename)
                name = normalize(path.name)
                if member.is_dir() or any(skip(p) or p == "__MACOSX" for p in path.parts):
                    continue
                match = DOC.search(name)
                nested = name.lower().endswith(".zip") and any(f"({t})" in name for t in TOPICS)
                if not match and not nested:
                    continue
                where = f"{origin} › {path.name}"
                if member.file_size > MAX_MEMBER:
                    raise InputError(f"文件过大：{where}")
                data = z.read(member)
                if match:
                    add(match, where, data, found)
                elif (digest := sha256(data).digest()) not in seen:
                    seen.add(digest)
                    scan_zip(BytesIO(data), where, found, seen, depth + 1)
    except (BadZipFile, OSError, RuntimeError, NotImplementedError) as exc:
        raise InputError(f"无法读取压缩包：{origin}\n{exc}") from exc


def discover(paths):
    found, seen = {}, set()
    for path in map(Path, paths):
        if not path.exists():
            raise InputError(f"找不到：{path}")
        for file in sorted(path.rglob("*")) if path.is_dir() else [path]:
            if not file.is_file() or skip(file.name):
                continue
            name = normalize(file.name)
            if match := DOC.search(name):
                if file.stat().st_size > MAX_MEMBER:
                    raise InputError(f"文件过大：{file.name}")
                add(match, str(file), file.read_bytes(), found)
            elif file.suffix.lower() == ".zip":
                scan_zip(file, str(file), found, seen)
    if not found:
        raise InputError("没找到适用资料。请选择原下载 ZIP 或本套资料解压后的文件夹。")
    return found


def plan(found):
    units = {}
    for unit in sorted({k[0] for k in found}):
        missing = [f"{t}·{e}" for t in TOPICS for e in EDITIONS if (unit, t, e) not in found]
        if missing:
            raise InputError(f"Unit {unit} 缺少：" + "、".join(missing))
        titles = {found[unit, t, e].title for t in TOPICS for e in EDITIONS}
        if len(titles) != 1:
            raise InputError(f"Unit {unit} 标题不一致：" + "、".join(sorted(titles)))
        units[unit] = titles.pop()
    return units


def body(doc):
    return [(block.tag, tuple(t.text for t in block.iter(qn("w:t"))))
            for block in doc.element.body if block.tag != qn("w:sectPr")]


def images(doc):
    rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    found = Counter()
    for block in doc.element.body:
        for node in block.iter():
            for key, value in node.attrib.items():
                if not key.startswith(rel_ns) or value not in doc.part.rels:
                    continue
                rel = doc.part.rels[value]
                if not rel.is_external and rel.reltype.endswith("/image"):
                    found[sha256(rel.target_part.blob).hexdigest()] += 1
    return found



def ensure_numbering_part(doc):
    # Some source vocabulary documents have no list definitions at all.
    # python-docx cannot lazily create that part, but later topics can need it.
    part = doc.part
    try:
        part.part_related_by(RELATIONSHIP_TYPE.NUMBERING)
    except KeyError:
        name = PackURI("/word/numbering.xml")
        numbering = NumberingPart(name, CONTENT_TYPE.WML_NUMBERING,
                                  OxmlElement("w:numbering"), part.package)
        part.relate_to(numbering, RELATIONSHIP_TYPE.NUMBERING)


def merge_edition(sources, output):
    docs = [Document(BytesIO(s.data)) for s in sources]
    if any(len(d.sections) != 1 for d in docs):
        raise InputError("遇到多分节原卷，无法保证分页，未生成。")
    expected_text = sum((body(d) for d in docs), [])
    expected_images = sum((images(d) for d in docs), Counter())
    first = docs[0]
    ensure_numbering_part(first)
    for doc, src in zip(docs[1:], sources[1:]):
        blocks, report = BlockImporter(doc, first).import_blocks(list(doc.element.body))
        if report["unsupported"]:
            raise InputError(f"{src.origin}：不支持的 Word 结构 {report['unsupported']}")
        if not blocks:
            raise InputError(f"Word 内没有正文：{src.origin}")
        if blocks[0].tag == qn("w:p"):
            blocks[0].get_or_add_pPr().get_or_add_pageBreakBefore().val = True
        else:
            raise InputError(f"专题不是从标题段开始：{src.origin}")
        for block in blocks:
            first.element.body.insert_element_before(block, "w:sectPr")
    first.save(output)
    result = Document(output)
    actual_text = body(result)
    if actual_text != expected_text or images(result) != expected_images:
        raise InputError("合并前后正文或图片不一致，未生成。")
    report = validate_package(output)
    if not report["valid"]:
        raise InputError("成品未通过校验：" + "；".join(report["errors"][:5]))


def run(paths, out_parent, log=lambda s: None):
    found = discover(paths)
    units = plan(found)
    out_parent = Path(out_parent)
    out_parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".yilin-", dir=out_parent) as temp:
        temp = Path(temp)
        for unit, title in units.items():
            log(f"Unit {unit} · {title}")
            safe = re.sub(r'[<>:"/\\|?*]', "_", title).strip(". ")
            for edition, label in EDITIONS.items():
                out = temp / f"Unit {unit:02d} {safe} - {label}.docx"
                try:
                    merge_edition([found[unit, t, edition] for t in TOPICS], out)
                except Exception as exc:
                    raise InputError(f"Unit {unit} {label}：{str(exc) or type(exc).__name__}") from exc
        target = Path(mkdtemp(prefix="译林七上_三专题讲义_", dir=out_parent))
        try:
            temp.rename(target)  # replace only our freshly created empty directory
        except OSError:
            # Windows does not replace an existing directory even when empty.
            target.rmdir()
            temp.rename(target)
    return target, len(units)


def main():
    parser = argparse.ArgumentParser(description="译林七上英语专版：合并词汇、语法、主题阅读")
    parser.add_argument("inputs", type=Path, nargs="+")
    parser.add_argument("--output", "-o", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        output, count = run(args.inputs, args.output, print)
    except (InputError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"完成：{count} 个单元，{count*2} 份 Word\n{output}")


if __name__ == "__main__":
    main()
