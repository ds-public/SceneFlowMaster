"""到達点 C の手順。画面の操作だけで、小さな制作プロジェクトを、新規の作成から指示書の出力まで作る。"""

import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("pytestqt")

from PySide6.QtCore import QPointF

from gui_sample import Silent
from sample import build
from scene_driver import Artist
from scene_flow_master.application import queries, saving
from scene_flow_master.cli import execute
from scene_flow_master.gui import desk
from scene_flow_master.gui.start import NewProject
from test_desk import ASSETS, picture, take
from test_scene_page import opened


def test_whole_project(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(desk.Audition, "make", Silent)
    window = opened(qtbot, monkeypatch, build(tmp_path / "Other"))
    hand = Artist(window, monkeypatch)
    # 新規に作る
    made = NewProject(window, tmp_path)
    made.name.setText("小さなゲーム")
    made.folder.setText("Small")
    made.grid.setChecked(True)
    made.finish()
    assert made.path and window.open_project(made.path)
    root = Path(made.path)
    assert list(hand.model.scenes) == ["Title"]
    # 素材
    window.tabs.setCurrentWidget(window.assets)
    def kinds(dialog):
        for row in dialog.rows:
            if row["path"].stem == "ForestTheme":
                row["kinds"].setCurrentIndex(row["kinds"].findText("BGM"))
        dialog.check()
    take(hand, [ASSETS / "Images/ButtonFrame.png", ASSETS / "Se/Decide.wav", picture(tmp_path / "Back.png", (64, 36), "navy"), *(ASSETS / "Bgm").glob("*.*")], kinds)
    window.assets.select("ButtonFrame")
    hand.fill(window.assets.form, border=[4, 4, 4, 4])
    # スタイル
    window.tabs.setCurrentWidget(window.styles)
    hand.answers.append(lambda dialog: dialog.line.setText("Main"))
    window.styles.add_style()
    hand.fill(window.styles.form, image="ButtonFrame", tint="#FF406080", background="#00000000")
    window.styles.show_state("Focused")
    hand.fill(window.styles.form, tint="#FFC09030")
    hand.answers.append(lambda dialog: dialog.line.setText("FadeIn"))
    window.styles.add_preset()
    # シーンと遷移
    window.tabs.setCurrentIndex(0)
    hand.scene("Screen", "Game", "ゲーム")
    hand.scene("Dialog", "Quit", "終了の確認")
    hand.part("Title", "Button", "Start")
    hand.part("Game", "Button", "Back")
    hand.wire("Title", ("Start", "Click"), (), "Game")
    hand.wire("Game", ("Back", "Click"), (), "Title")
    hand.results("Quit", [dict(id="No", name="いいえ")], "No")
    hand.part("Quit", "Button", "Close")
    hand.part("Title", "Button", "Exit")
    hand.wire("Title", ("Exit", "Click"), (), "Quit")
    hand.build("Quit", ("Close", "Click"), (), [dict(action="CloseDialog", result="No")])
    # 見た目
    page = hand.open("Title")
    hand.drop("Label", QPointF(page.canvas.width() / 2, page.canvas.height() / 3))
    page.canvas.choose(["Start"])
    hand.fill(page.element_panel, style="Main")
    hand.choose(page.tween_panel.preset_menu, "FadeIn")
    # 共通設定
    window.tabs.setCurrentWidget(window.common)
    hand.fill(window.common, **{"startScreen": "Title", "se.submit": "Decide", "fade.out": 0.3})
    hand.choose(window.common.inputs.menus["keys"], "文字", "Z")
    window.check_problems()
    assert window.problems[0] == [], [item.message for item in window.problems[0]]
    # 指示書
    def deploy(dialog):
        dialog.verify.click()
        dialog.begin()
        qtbot.waitUntil(lambda: dialog.job is None, timeout=60000)
        assert "すべて一致" in dialog.notice.text(), dialog.notice.text()
        dialog.reject()
        return True
    hand.answers.append(deploy)
    window.deploy()
    assert not hand.answers and not window.asked and not window.session.dirty
    window.close()
    # CLI からも、同じ内容として読める
    found = saving.load(root)
    assert queries.validate(found)[0] == [] and set(found.model.scenes) == {"Title", "Game", "Quit"}
    again = execute(["deploy", "--project", str(root), "--dry-run"])
    assert again["success"], json.dumps(again, ensure_ascii=False)
