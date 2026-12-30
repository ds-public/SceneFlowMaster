import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from PIL import Image
import pytest

from scene_flow_master import bootstrap

ROOT = Path(__file__).resolve().parents[2]
SYSTEM = os.environ.get("SystemRoot", r"C:\Windows")


def launch(name, *args, folder=ROOT, **env):
    command = [os.path.join(SYSTEM, "System32", "cmd.exe"), "/d", "/c", str(folder / name), *args]
    return subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL, env=os.environ | env, timeout=60)


def test_cli_does_not_load_qt():
    code = ("import sys; from scene_flow_master.cli import execute; execute(['capabilities']);"
            "print([m for m in sys.modules if m.startswith('PySide6')])")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, cwd=ROOT, text=True)
    assert done.stdout.strip() == "[]"


def test_wrapper_passes_arguments_and_status():
    done = launch("sfm.bat", "version", "--json")
    assert done.returncode == 0 and json.loads(done.stdout)["command"] == "version"
    assert launch("sfm.bat", "bogus").returncode == 2


@pytest.mark.parametrize("name", ["sfm.bat", "sfm-gui.bat"])
def test_wrapper_without_python(name, tmp_path):
    """仮想環境も PATH の Python もない場所では、導入方法を表示する。"""
    (tmp_path / "tools").mkdir()
    for file in (name, "tools/find_python.ps1"):
        shutil.copy(ROOT / file, tmp_path / file)
    done = launch(name, "version", folder=tmp_path, PATH=os.path.join(SYSTEM, "System32"))
    assert done.returncode == 9009
    assert b"python" in done.stderr.lower()


@pytest.mark.parametrize("name", ["sfm.bat", "sfm-gui.bat", "setup.bat"])
def test_batch_files_use_crlf(name):
    """ラベルを含むバッチは、LF だけだと正しく動かない場合がある。"""
    data = (ROOT / name).read_bytes()
    assert data.isascii() and data.count(b"\n") == data.count(b"\r\n")


def test_tool_is_not_replaced_by_files_in_current_folder(tmp_path):
    (tmp_path / "json.py").write_text("raise SystemExit(77)", "utf-8")
    command = ["cmd.exe", "/d", "/c", str(ROOT / "sfm.bat"), "version", "--json"]
    done = subprocess.run(command, cwd=tmp_path, capture_output=True, timeout=60)
    assert done.returncode == 0 and json.loads(done.stdout)["success"]


def test_old_python_is_explained(monkeypatch):
    monkeypatch.setattr(bootstrap.sys, "version_info", (3, 14, 0))
    assert "3.15 以上" in bootstrap.obstacle(())


def test_missing_package_is_explained(monkeypatch, capsys):
    monkeypatch.setattr(bootstrap, "SHARED", ("no_such_package",))
    monkeypatch.setattr(bootstrap.sys, "argv", ["sfm", "version", "--json"])
    assert bootstrap.main() == 1
    output = capsys.readouterr()
    assert json.loads(output.out)["errors"][0]["code"] == "MISSING_DEPENDENCY"
    assert "setup.bat" in output.err


def test_shortcut_icon_matches():
    """ショートカット用の .ico は、アプリのアイコンと同じ絵で、大きく表示しても粗くならない寸法を持つ。"""
    icon = Image.open(bootstrap.ICON.with_suffix(".ico"))
    assert {(size, size) for size in (16, 24, 32, 48, 64, 96, 128, 256)} == icon.info["sizes"]
    source = Image.open(bootstrap.ICON).convert("RGBA")
    for scale in (1, 2, 8):
        size = (source.width * scale, source.height * scale)
        shown = icon.ico.getimage(size).convert("RGBA")
        assert shown.tobytes() == source.resize(size, Image.Resampling.NEAREST).tobytes()
