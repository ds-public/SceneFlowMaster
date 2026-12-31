"""排他、保存、中断後の復旧、履歴、作業区間。"""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading

import pytest

from sample import build, button, tree
from scene_flow_master.adapters import handover, history, locking, transactions, work, working
from scene_flow_master.application import saving
from scene_flow_master.cli import execute
from scene_flow_master.core.problem import Problem

TESTS = Path(__file__).parent
CHANGE = [dict(op="SetScene", id="Title", values=dict(name="変更後")), dict(op="CreateScene", kind="Dialog", id="New", values=dict(elements=[button("Shut", [dict(action="CloseDialog")])])),
          dict(op="RenameScene", id="Goods", to="Items"), dict(op="SetStyle", id="Basic", values=dict(name="変更後"))]


def operations(items):
    return json.dumps(dict(type="Operations", formatVersion=1, operations=items)).encode()


def apply(root, items=CHANGE, **options):
    return saving.apply(root, operations(items), [], **options)


def name(root, text, **options):
    return apply(root, [dict(op="SetScene", id="Title", values=dict(name=text))], **options)


def code(action):
    with pytest.raises(Problem) as caught:
        action()
    return caught.value.code


def call(root, *argv):
    return execute([*map(str, argv), "--project", str(root)])


@pytest.fixture
def root(tmp_path):
    return build(tmp_path / "Game")


# 強制終了の試験を分ける数
PARTS = 3


@pytest.fixture
def file(tmp_path):
    path = tmp_path / "Operations.json"
    path.write_bytes(operations(CHANGE))
    return path


@pytest.mark.parametrize("part", range(PARTS))
def test_kill_at_every_file_change(root, file, tmp_path, part):
    """ファイルを変える処理 1 回ごとに、その直前で強制終了して復旧を確かめる。別々のプロセスで実行できるように、回数を分担する。"""
    before = tree(root)
    empty = tmp_path / "Empty.json"
    empty.write_bytes(operations([]))

    def kill(number, *argv):
        done = subprocess.run([sys.executable, str(TESTS / "killer.py"), str(number), *map(str, argv)], capture_output=True)
        return done.returncode, done.stderr

    def attempt(number):
        copied = tmp_path / f"run{number}"
        shutil.copytree(root, copied)
        status, errors = kill(number, "apply", "--input", file, "--project", copied)
        read = call(copied, "info")["exitCode"]
        # 復旧そのものも途中で強制終了させ、もう一度復旧できることを確かめる
        kill(1 + number % 7, "apply", "--input", empty, "--project", copied)
        done = call(copied, "apply", "--input", empty)
        assert done["success"], (number, done["errors"])
        return status, errors, read, tree(copied)

    status, errors, _, after = attempt(0)
    assert status == 0 and after != before
    count = int(errors.split()[-1])
    assert count > 30
    numbers = range(1 + part, count + 1, PARTS)
    with ThreadPoolExecutor(max(1, os.cpu_count() // PARTS)) as pool:
        results = list(pool.map(attempt, numbers))
    outcomes = set()
    for number, (status, _, read, final) in zip(numbers, results):
        assert status == 99 and final in (before, after) and read in (0, 5), number
        outcomes.add((read, final == after))
    # 反映前、反映の途中、反映後のすべてを通ったこと
    assert outcomes == {(0, False), (5, False), (0, True)}


@pytest.mark.parametrize("phase", ["Prepared", "Applying", "Applied"])
def test_error_while_saving_restores_everything(root, phase):
    before = tree(root)

    def fail(current):
        if current == phase:
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        apply(root, checkpoint=fail)
    assert tree(root) == before


@pytest.mark.parametrize("target", ["Scenes/Screens/Title.json", "Scenes/Screens/Shop.json", "Scenes/Dialogs/New.json", "Assets/Se/Decide.wav"])
def test_external_change_before_saving(root, target):
    """読み込み後に、変える対象かどうかによらず、制作データが変わっていたら保存しない。"""
    def touch(phase):
        if phase == "Prepared":
            (root / target).write_bytes(b"{}")
    assert code(lambda: apply(root, checkpoint=touch)) == "EXTERNAL_MODIFICATION"
    assert (root / target).read_bytes() == b"{}" and (root / "Scenes/Layouts/Goods.json").exists()


def test_failed_restore_keeps_backup(root):
    def fail(phase):
        if phase == "Applied":
            for path in ("Scenes/Screens/Title.json", "Styles.json", "Scenes/Layouts/Goods.json"):
                (root / path).write_bytes(b"other")
            raise KeyboardInterrupt
    assert code(lambda: apply(root, checkpoint=fail)) == "EXTERNAL_MODIFICATION"
    assert transactions.pending(root) and (root / "Styles.json").read_bytes() == b"other"


def test_second_writer_is_refused(root, file):
    """別のプロセスが編集中なら、終了コード 5 とし、何も変えない。"""
    holder = subprocess.Popen([sys.executable, "-c", (
        "import pathlib, sys; from scene_flow_master.adapters.locking import editing\n"
        "with editing(pathlib.Path(sys.argv[1]), 'CLI'): print('ready', flush=True); sys.stdin.read()"), str(root)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert holder.stdout.readline().strip() == b"ready"
        before = tree(root)
        result = call(root, "apply", "--input", file)
        assert result["exitCode"] == 5 and result["errors"][0]["code"] == "SESSION_LOCKED" and tree(root) == before
        # 読み取りと --dry-run は、編集中でも使える
        assert call(root, "info")["success"] and call(root, "apply", "--input", file, "--dry-run")["success"]
    finally:
        holder.communicate(b"")
    assert call(root, "apply", "--input", file)["success"]


def test_simultaneous_writers(root, tmp_path):
    """同時に始めた書き込みは、成功したものだけがすべて残る。"""
    def attempt(number):
        source = tmp_path / f"{number}.json"
        source.write_bytes(operations([dict(op="CreateScene", kind="Layout", id=f"L{number}")]))
        return subprocess.run([sys.executable, "-m", "scene_flow_master", "apply", "--input", str(source), "--project", str(root)],
                              capture_output=True).returncode
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(attempt, range(6)))
    assert set(codes) <= {0, 5} and 0 in codes
    for number, status in enumerate(codes):
        assert (root / f"Scenes/Layouts/L{number}.json").exists() == (status == 0)
    assert history.read(root)["position"] == codes.count(0)


def test_dry_run_and_revision(root, file):
    before, revision = tree(root), call(root, "info")["data"]["revision"]
    planned = call(root, "apply", "--input", file, "--dry-run")["data"]
    assert not planned["committed"] and tree(root) == before
    assert call(root, "apply", "--input", file, "--expect-revision", "x")["exitCode"] == 6 and tree(root) == before
    done = call(root, "apply", "--input", file, "--expect-revision", revision)["data"]
    assert done == planned | dict(committed=True) and done["revision"] == call(root, "info")["data"]["revision"]
    assert done["deletedFiles"] == ["Scenes/Layouts/Goods.json"] and done["createdFiles"] == ["Scenes/Dialogs/New.json", "Scenes/Layouts/Items.json"]


def test_history(root):
    states = [tree(root)]
    for number in range(3):
        name(root, f"名前{number}", message=f"{number} 回目") if number < 2 else apply(root)
        states.append(tree(root))
    data = call(root, "history")["data"]
    assert (data["undoCount"], data["redoCount"]) == (3, 0) and data["generations"][1]["message"] == "1 回目"
    assert not call(root, "undo", "--dry-run")["data"]["committed"] and tree(root) == states[3]
    for state in states[2::-1]:
        assert call(root, "undo")["success"] and tree(root) == state
    assert call(root, "undo")["exitCode"] == 3
    for state in states[1:]:
        assert call(root, "redo")["success"] and tree(root) == state
    assert call(root, "redo")["exitCode"] == 3
    # 戻した後の新しい保存で、やり直しは捨てる
    call(root, "undo")
    name(root, "別の内容")
    data = call(root, "history")["data"]
    assert (data["undoCount"], data["redoCount"]) == (3, 0)
    assert len([path for path in (root / history.FOLDER).iterdir() if path.is_dir()]) == 3
    # 履歴に残らない変更があれば、戻さない
    (root / "Styles.json").write_bytes((root / "Styles.json").read_bytes() + b"\n")
    assert call(root, "undo")["exitCode"] == 6


def test_history_limits(root, monkeypatch):
    monkeypatch.setattr(history, "GENERATIONS", 2)
    for number in range(4):
        name(root, str(number))
    assert history.read(root)["position"] == 2 and saving.step(root, True, [])["undoCount"] == 1
    monkeypatch.setattr(history, "CAPACITY", 10)
    warnings = []
    saving.apply(root, operations(CHANGE), warnings)
    assert [item.code for item in warnings if item.code == "HISTORY_NOT_KEPT"] and history.read(root)["generations"] == []


def test_work_without_screen(root, file):
    idle = dict(state="idle", text="", screenOpen=False, elapsedSeconds=0)
    assert call(root, "work", "status")["data"] == idle and call(root, "work", "end")["data"]["ended"] is False
    assert call(root, "work", "begin", "一")["data"]["state"] == "active" and working.roots() == [root.resolve()]
    assert call(root, "work", "begin", "二")["data"]["text"] == "二"
    assert call(root, "apply", "--input", file)["success"]
    assert call(root, "work", "end")["data"] == idle | dict(ended=True) and working.roots() == [] and not (root / work.FILE).exists()
    for argv in ([], ["begin"], ["begin", " "], ["begin", "あ" * 201], ["end", "余分"], ["other"]):
        assert call(root, "work", *argv)["exitCode"] == 2, argv


def test_work_expires(root):
    call(root, "work", "begin", "作業")

    def age(seconds):
        import dataclasses
        import time
        with work._state(root):
            work._save(root, dataclasses.replace(work._load(root), updated=time.time() - seconds))
    age(200)
    call(root, "list")
    assert work.read(root).quiet < 10
    age(work.TIMEOUT + 1)
    assert call(root, "work", "status")["data"]["state"] == "idle"


def test_work_with_screen(root, file, monkeypatch):
    """画面が開いていれば、答えを待つ。強制解除の後は、もう一度始めるまで書き込めない。"""
    def screen_answers(state):
        def run():
            for _ in range(200):
                current = work.read(root)
                if current.state == work.REQUESTED:
                    return work.answer(root, current, state)
                threading.Event().wait(0.02)
        thread = threading.Thread(target=run)
        thread.start()
        return thread
    with work.screen(root):
        thread = screen_answers(work.ACTIVE)
        assert call(root, "work", "begin", "作業")["data"]["screenOpen"]
        thread.join()
        with pytest.raises(Problem, match="作業中"), saving.writing(root, "GUI"):
            pass
        work.answer(root, work.read(root), work.RELEASED)
        result = call(root, "apply", "--input", file)
        assert result["exitCode"] == 5 and "強制解除" in result["errors"][0]["message"]
        thread = screen_answers(work.REFUSED)
        assert call(root, "work", "begin", "作業")["exitCode"] == 5
        thread.join()


def test_handover_from_screen(root, file, monkeypatch):
    """画面に未保存の変更があれば、CLI は答えを待つ。"""
    def screen(answer):
        def run():
            with locking.editing(root, "GUI"):
                ready.set()
                for _ in range(200):
                    if request := handover.waiting(root):
                        if answer == "refuse":
                            handover.answer(root, request, handover.REFUSED, "利用者が断りました。")
                            finished.wait(10)
                        return
                    threading.Event().wait(0.02)
        ready, finished = threading.Event(), threading.Event()
        thread = threading.Thread(target=run)
        thread.start()
        ready.wait(10)
        result = call(root, "apply", "--input", file)
        finished.set()
        thread.join()
        return result
    before = tree(root)
    result = screen("refuse")
    assert result["exitCode"] == 5 and "断りました" in result["errors"][0]["message"] and tree(root) == before
    assert screen("release")["success"] and tree(root) != before


def test_managed_folder_is_ignored_by_git(root, file):
    call(root, "apply", "--input", file)
    assert (root / ".SceneFlowMaster/.gitignore").read_bytes() == b"*\n"
