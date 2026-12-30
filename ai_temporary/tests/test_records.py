"""受け入れ試験の対応表（documents/09-Acceptance.md 第 2 章）が、仕様書の節と、実在する試験に合うことを確かめる。"""

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
TABLE = (ROOT / "documents/09-Acceptance.md").read_text("utf-8").partition("## 2. ")[2].partition("## 3. ")[0]


def test_every_section_has_a_test():
    source = re.sub("(?ms)^```.*?^```", "", (ROOT / "documents/02-Specification.md").read_text("utf-8"))
    parts = re.findall(r"(?m)^### (\d+\.\d+) ", source)
    chapters = re.findall(r"(?m)^## (\d+)\. ", source)
    wanted = parts + [chapter for chapter in chapters if not any(part.startswith(f"{chapter}.") for part in parts)]
    rows = dict(re.findall(r"(?m)^\| (\d+(?:\.\d+)?) \| (.*?) \|", TABLE))
    assert sorted(rows) == sorted(wanted)
    # 14 は、初版で扱わないものの一覧
    assert all("`test_" in text for number, text in rows.items() if number != "14")


def test_named_tests_exist():
    names = re.findall(r"`(test_\w+\.py)(?:::(\w+))?`", TABLE)
    assert len(names) > 60
    for file, name in names:
        path = ROOT / "ai_temporary/tests" / file
        assert path.is_file(), file
        assert not name or re.search(rf"(?m)^def {name}\(", path.read_text("utf-8")), (file, name)
