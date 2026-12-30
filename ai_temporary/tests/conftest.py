"""試験の共通の準備。"""

import os
from pathlib import Path

import pytest

# 画面を出さずに試験する。その場合の Qt は、文字の形を自分では見つけられない
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Fonts"))
# 別プロセスの `-m scene_flow_master` が、どの作業フォルダからでもこのツールを見つけられるようにする
os.environ["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])


def pytest_addoption(parser):
    parser.addoption("--part", default="1/1", help="時間のかかるファイルを分けて実行する。2/3 なら、3 つに分けた 2 つ目")


def pytest_collection_modifyitems(config, items):
    number, whole = map(int, config.getoption("--part").split("/"))
    items[:] = items[number - 1::whole]


@pytest.fixture(autouse=True)
def personal(tmp_path, monkeypatch):
    """利用者の個人設定を、読み書きしない。"""
    monkeypatch.setenv("SCENEFLOWMASTER_SYSTEM", str(tmp_path / "System"))
