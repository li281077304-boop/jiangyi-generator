"""Private corpus QA. Pass sample archives as arguments; no fixtures shipped."""
import sys
from collections import Counter
from io import BytesIO
from tempfile import TemporaryDirectory

from docx import Document
from merge import body, images, discover, plan, run, TOPICS, EDITIONS


def main(paths):
    items = discover(paths)
    units = plan(items)
    with TemporaryDirectory() as temp:
        output, count = run(paths, temp)
        assert count == len(units)
        for unit in units:
            docs = sorted(output.glob(f"Unit {unit:02d} *.docx"))
            assert len(docs) == 2, docs
            for edition, label in EDITIONS.items():
                out = next(x for x in docs if x.name.endswith(f" - {label}.docx"))
                sources = [Document(BytesIO(items[unit, t, edition].data)) for t in TOPICS]
                actual = Document(out)
                expect = sum((body(s) for s in sources), [])
                assert body(actual) == expect, out.name
                assert images(actual) == sum((images(x) for x in sources), Counter()), out.name
                print(f"{out.name}: {len(expect)} blocks, {sum(images(actual).values())} image references")


if __name__ == "__main__":
    main(sys.argv[1:])
