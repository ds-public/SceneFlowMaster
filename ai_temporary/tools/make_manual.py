"""説明書の画像（Manual/images/）を、画面から作り直す。使い方: .venv\\Scripts\\python.exe ai_temporary/tools/make_manual.py

見本の複製を開き、個人設定も作業用のフォルダに置くため、利用者の設定と見本は変わらない。
"""

import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "ai_temporary/tests")]
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts"))
work = tempfile.TemporaryDirectory(dir=ROOT / "ai_temporary", prefix="manual_")
os.environ["SCENEFLOWMASTER_SYSTEM"] = str(Path(work.name) / "System")

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QLabel

from gui_sample import Pad, Silent
from samples import copied
from scene_flow_master.adapters import settings
from scene_flow_master.gui import desk, preview, start
from scene_flow_master.gui import window as window_module
from scene_flow_master.gui.deploy_dialog import DeployDialog
from scene_flow_master.gui.guide_view import IconDialog

OUTPUT = ROOT / "Manual/images"
app = QApplication([])
app.setStyle("Fusion")
# 画面を出さない Qt は、Windows の既定のフォントを選ばず、TTC も自分では見つけられない
for file in ("YuGothR.ttc", "YuGothB.ttc"):
    QFontDatabase.addApplicationFont(str(Path(os.environ["QT_QPA_FONTDIR"]) / file))
app.setFont(QFont("Yu Gothic UI", 9))


def wait(milliseconds=400):
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


def shot(widget, name, seconds=0.4):
    wait(round(seconds * 1000))
    # 作業用のフォルダの場所を、例の場所に替えて示す
    for label in widget.findChildren(QLabel):
        label.setText(label.text().replace(work.name, "D:\\Games"))
    # 画面の文字と色だけなので、色の数を減らしても見た目は変わらない
    image = widget.grab().toImage()
    path = OUTPUT / f"{name}.png"
    image.save(str(path))
    from PIL import Image
    Image.open(path).convert("RGB").quantize(256, dither=Image.Dither.NONE).save(path, optimize=True)
    print(name, image.width(), image.height(), path.stat().st_size)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    settings.save(theme="light", sceneGrid=8)
    desk.Audition.make = Silent
    window_module.PreviewWindow = lambda parent: preview.PreviewWindow(parent, audio=Silent, pad=Pad())
    for name in ("ForestShop", "TaskBoard"):
        copied(name, Path(work.name) / name)
    window = window_module.Window()
    window.resize(1440, 900)
    window.show()
    window.open_project(Path(work.name) / "ForestShop")
    window.select("Title")
    window.flow.view_all()
    shot(window, "flow", 3)
    # 2 つにまとめ、片方を折り畳み、右側も畳んだ姿
    window.edit([dict(op="SetContainers", containers=[dict(name="設定", memo="設定の画面と、そのタブ", scenes=["Setting", "SettingSound", "SettingGame"]),
                                                      dict(name="買い物", scenes=["Opening", "Shop"], closed=True), dict(name="これから作る", size=[600, 300], scenes=[])]), dict(op="ArrangeNodes")], "")
    window.flow.open_side(False)
    window.flow.view.choose(container=0)
    wait()
    window.flow.view.show_all()
    shot(window, "container")
    window.flow.open_side(True)
    window.undo()
    page = window.open_scene("Title")
    wait()
    page.canvas.fit()
    page.canvas.choose(["Logo"])
    shot(window, "scene", 1)
    page.canvas.choose(["Start"])
    page.focus_mode.click()
    page.canvas.fit()
    shot(page.canvas, "focus")
    page.place_mode.click()
    # 再生のボタンを使える姿にするため、動きを付ける
    from scene_flow_master.application import composing
    window.edit([composing.set_tweens(window.project.model.prefabs["ShopItem"], "Root", "enter", [composing.new_tween("opacity")])], "")
    window.tabs.setCurrentWidget(window.prefabs)
    shot(window, "prefab")
    window.undo()
    window.tabs.setCurrentWidget(window.assets)
    window.assets.select("ButtonFrame")
    shot(window, "assets")
    window.tabs.setCurrentWidget(window.styles)
    window.styles.select("Button")
    window.styles.show_state("Focused")
    shot(window, "styles")
    window.tabs.setCurrentWidget(window.common)
    shot(window, "common")
    icons = IconDialog(window, window.project)
    icons.show()
    shot(icons, "guides")
    icons.close()
    window.open_toast()
    shot(window, "toast")
    page = window.open_common_dialog()
    page.title_text.setPlainText("旅の道具屋")
    page.message_text.setPlainText("この品は、一度買うと返せません。\n本当に買いますか？")
    shot(window, "dialog")
    # 動作の編集
    window.tabs.setCurrentIndex(0)
    window.select("Title")
    window.flow.pick_start("Title", "Quit_Click")
    editor = window.flow.inspector.start_panel.editor
    editor.tree.setCurrentItem(editor.rows[(0,)])
    shot(window.flow.inspector, "action")
    window.preview.resize(1080, 640)
    window.preview.open(window.project, "Shop")
    window.preview.show()
    shot(window.preview, "preview", 2)
    window.preview.close()
    window.check_problems()
    dialog = DeployDialog(window)
    dialog.show()
    shot(dialog, "deploy")
    dialog.close()
    # 場所を示す画面では、どの PC でも同じ見え方になるよう、見本のフォルダだけを並べる
    chooser = start.Start([str(ROOT / "Samples" / name) for name in ("ForestShop", "TaskBoard")], window)
    chooser.show()
    shot(chooser, "start")
    chooser.close()
    # テーブルから読む一覧の設定。ほかの分類は閉じ、1 つの画面に収める
    page = window.open_scene("Shop")
    wait()
    page.canvas.fit()
    page.element_panel.closed |= {"基本", "配置", "見た目", "内容", "操作", "カーソルの移動"}
    page.canvas.choose(["Goods"])
    shot(window, "table", 1)
    page.element_panel.closed.clear()
    window.common.closed |= {"プロジェクト", "解像度", "既定のフォント", "画面の切り替え", "共通の SE", "カーソル", "入力ガイド"}
    window.common.key = None
    window.common.refresh()
    window.tabs.setCurrentWidget(window.common)
    shot(window, "data")
    window.open_tests("Poor")
    shot(window, "trial")
    page = window.open_scene("Shop")
    page.open_state("Category")
    wait()
    page.canvas.fit()
    page.canvas.choose(["Talk"])
    shot(window, "state", 1)
    page.open_graph("Top")
    wait(1500)
    page.flow.view_all()
    shot(window, "stategraph", 1)
    window.close()


main()
work.cleanup()
