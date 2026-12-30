"""ヘルプ。版とライセンスを示し、付属のページを既定のブラウザで開く。documents/05-GuiSpecification.md 第 11 章。

手順の参考: EventSceneMaster event_scene_master/help.py
"""

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QTabWidget, QVBoxLayout

from .. import VERSION
from ..core.problem import Problem
from .flow_inspector import line
from .tips import Dialog
from .widgets import plain

ROOT = Path(__file__).resolve().parents[2]
MANUAL, NOTES = "Manual/index.html", "ReleaseNote/index.html"
COPYRIGHT = "Copyright (c) 2026 DS-Works"
LICENSES = (
    ("日本語", "LICENSE.ja.txt", "このツールのライセンスの参考訳です。効力を持つのは、英語の原文です"),
    ("English", "LICENSE.txt", "このツールのライセンスの原文です"),
    ("M PLUS 1", "scene_flow_master/fonts/MPLUS1.LICENSE.txt", "付属のフォントのライセンスです。指示書にも含めます"),
    ("PixelMplus", "scene_flow_master/fonts/PixelMplus.LICENSE.txt", "付属のフォントのライセンスです。指示書にも含めます"),
)
ICON = 96


def open_page(name):
    path = ROOT / name
    if not path.is_file() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
        raise Problem("READ_FAILED", f"ページを開けません。{path}")


class AboutDialog(Dialog):
    def __init__(self, host):
        super().__init__(host)
        self.setWindowTitle("このソフトウェアについて")
        self.resize(720, 560)
        icon, ratio = QLabel(), self.devicePixelRatioF()
        picture, width = QPixmap(str(Path(__file__).with_name("scene_flow_master.png"))), round(ICON * ratio)
        # 整数倍なら、画素の形を保つ
        way = Qt.TransformationMode.SmoothTransformation if width % picture.width() else Qt.TransformationMode.FastTransformation
        picture = picture.scaledToWidth(width, way)
        picture.setDevicePixelRatio(ratio)
        icon.setPixmap(picture)
        words = QVBoxLayout(spacing=4)
        name = plain("SceneFlowMaster")
        name.setStyleSheet("font-size: 26px; font-weight: bold;")
        for part in (name, plain(f"Version {VERSION}"), plain("ライセンス: MIT"), plain(COPYRIGHT, objectName="weak")):
            words.addWidget(part)
        words.addStretch()
        head = QHBoxLayout(spacing=24)
        head.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        head.addLayout(words, 1)
        self.tabs = QTabWidget()
        for index, (label, file, tip) in enumerate(LICENSES):
            try:
                text = (ROOT / file).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                text = f"ライセンスの文書を読み込めません。\n{ROOT / file}"
            self.tabs.addTab(QPlainTextEdit(text, readOnly=True, toolTip=tip), label)
            self.tabs.setTabToolTip(index, tip)
        close = QPushButton("閉じる")
        close.clicked.connect(self.accept)
        column = QVBoxLayout(self)
        column.addLayout(head)
        column.addWidget(self.tabs, 1)
        column.addWidget(line(close))
