"""試験の共通の準備。"""

import os
from pathlib import Path

import pytest

# 別プロセスの `-m scene_flow_master` が、どの作業フォルダからでもこのツールを見つけられるようにする
os.environ["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])


@pytest.fixture(autouse=True)
def personal(tmp_path, monkeypatch):
    """利用者の個人設定を、読み書きしない。"""
    monkeypatch.setenv("SCENEFLOWMASTER_SYSTEM", str(tmp_path / "System"))
