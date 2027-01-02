"""説明書とリリースノート。リンクと画像があり、画面の言葉とコマンドが、実際のものと合うことを確かめる。"""

from html.parser import HTMLParser
from pathlib import Path
import os
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from scene_flow_master import VERSION
from scene_flow_master.cli import execute

ROOT = Path(__file__).resolve().parents[2]
PAGES = sorted([*(ROOT / "Manual").glob("*.html"), ROOT / "ReleaseNote/index.html"])
# 画面の部品の名前ではない「」。例、見本の名前、ほかのソフトウェアの表示
# ショートカットの作り方に出てくる、Windows の画面の言葉
WINDOWS = {"その他のオプションを確認", "ショートカットの作成", "アイコンの変更", "プロパティ"}
OTHERS = {"購入確認", "お金が足りる", "足りない", "もどる", "はい", "いいえ", "森のお店", "作業ボード", "（プロジェクトの場所）", "準備が完了しました。", "カーソルがある", "トップメニュー", "品の選択", "購入の確認", "大カテゴリー", "お店"}
VOID = {"meta", "link", "img", "br"}


class Reader(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.links, self.ids, self.images, self.open, self.text = [], set(), [], [], ""
        self.feed(path.read_text("utf-8"))
        assert not self.open, (path, self.open)

    def handle_starttag(self, tag, attributes):
        found = dict(attributes)
        if tag not in VOID:
            self.open.append(tag)
        if "id" in found:
            assert found["id"] not in self.ids, found["id"]
            self.ids.add(found["id"])
        self.links += [found[name] for name in ("href", "src") if name in found]
        if tag == "img":
            assert "alt" in found
            self.images.append(found["src"])

    def handle_endtag(self, tag):
        assert self.open.pop() == tag, tag

    def handle_data(self, data):
        self.text += data


@pytest.fixture(scope="module")
def pages():
    return {path: Reader(path) for path in PAGES}


def test_links_and_images(pages):
    used = set()
    for path, page in pages.items():
        for link in page.links:
            if link.startswith("https://"):
                continue
            name, _, place = link.partition("#")
            target = (path.parent / name).resolve() if name else path
            assert target.is_file(), (path.name, link)
            assert not place or place in pages[target].ids, (path.name, link)
            used.add(target)
    # どこからも開けないページと、使っていない画像を残さない
    assert {path.resolve() for path in [*PAGES, *(ROOT / "Manual/images").iterdir()]} <= used


def test_words_are_on_the_screen(pages):
    source = "\n".join(path.read_text("utf-8") for path in (ROOT / "scene_flow_master").rglob("*.py")) + (ROOT / "tools/setup_env.py").read_text("utf-8")
    missing = {(path.stem, word) for path, page in pages.items() if path.parent.name == "Manual" for word in re.findall("「([^「」]+)」", page.text) if word not in OTHERS | WINDOWS and word not in source}
    assert not missing, sorted(missing)


def test_commands_exist(pages):
    known = set(execute(["capabilities"])["data"]["commands"])
    page = pages[ROOT / "Manual/ai.html"]
    table = (ROOT / "Manual/ai.html").read_text("utf-8").partition("<tbody>")[2].partition("</tbody>")[0]
    named = {word.split()[0] for cell in re.findall("<tr><td>(.*?)</td>", table) for word in re.findall("<code>(.*?)</code>", cell)}
    assert len(named) > 12 and named <= known, named - known
    for line in re.findall(r"\.\\sfm\.bat (\S+)", "".join(found.text for found in pages.values())):
        assert line in known, line
    assert page.ids


def test_version_and_licenses(pages):
    note = (ROOT / "ReleaseNote/index.html").read_text("utf-8")
    assert re.search("<h2>Version (.*?)</h2>", note)[1] == VERSION
    from scene_flow_master.gui.help import LICENSES, MANUAL, NOTES
    assert all((ROOT / name).is_file() for name in (MANUAL, NOTES, *(file for _, file, _ in LICENSES)))
    assert "README.md" in {path.name for path in ROOT.iterdir()}


def test_help_menu(qtbot, tmp_path, monkeypatch):
    pytest.importorskip("pytestqt")
    from sample import build
    from scene_flow_master.gui import help as pages
    from test_scene_page import opened
    window = opened(qtbot, monkeypatch, build(tmp_path / "Game"))
    asked = []
    monkeypatch.setattr(pages.QDesktopServices, "openUrl", lambda url: asked.append(Path(url.toLocalFile())) or True)
    menu = next(action.menu() for action in window.menuBar().actions() if action.text() == "ヘルプ")
    entries = {action.text(): action for action in menu.actions() if action.text()}
    entries["マニュアル"].trigger()
    entries["リリースノート"].trigger()
    assert asked == [ROOT / "Manual/index.html", ROOT / "ReleaseNote/index.html"]
    shown = []
    monkeypatch.setattr(pages.AboutDialog, "exec", lambda dialog: shown.append([dialog.tabs.widget(index).toPlainText() for index in range(dialog.tabs.count())]))
    entries["このソフトウェアについて…"].trigger()
    assert "MIT ライセンス" in shown[0][0] and "MIT License" in shown[0][1] and "SIL OPEN FONT LICENSE" in shown[0][2] and "M+ FONTS" in shown[0][3]
    # 開けないときは、理由を示す
    monkeypatch.setattr(pages, "ROOT", tmp_path)
    entries["マニュアル"].trigger()
    assert "ページを開けません" in window.asked[-1][1]
