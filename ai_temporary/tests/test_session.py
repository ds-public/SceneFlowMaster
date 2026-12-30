"""画面での編集の状態と、フロー編集の操作列。画面は使わない。"""

import json

import pytest

from sample import build, tree
from scene_flow_master.adapters import autosaves
from scene_flow_master.application import flowing, saving, viewing
from scene_flow_master.application.session import Session
from scene_flow_master.cli import execute
from scene_flow_master.core.problem import Problem, Problems


@pytest.fixture
def root(tmp_path):
    return build(tmp_path / "Game")


@pytest.fixture
def session(root):
    found = Session(viewing.open_project(root))
    yield found
    found.close()


def name(id, text):
    return [dict(op="SetScene", id=id, values=dict(name=text))]


def shown(session, id="Title"):
    return session.project.model.scenes[id].data["name"]


def cli(root, *items):
    file = root.parent / "Operations.json"
    file.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=items)), "utf-8")
    return execute(["apply", "--input", str(file), "--project", str(root)])


def code(run):
    with pytest.raises(Problem) as caught:
        run()
    return caught.value.code


# ---- 編集の状態

def test_undo_and_redo_keep_files(session, root):
    before = tree(root)
    assert session.edit(name("Title", "1"), "a") and session.edit(name("Shop", "2"), "b") and session.dirty and session.holding
    assert not session.edit(name("Shop", "2"), "同じ") and len(session.undo_stack) == 2
    assert session.undo() == "b" and shown(session, "Shop") == "" and shown(session) == "1"
    assert session.undo() == "a" and not session.dirty and not session.holding and session.undo() is None
    assert session.redo() == "a" and session.redo() == "b" and session.redo() is None and shown(session, "Shop") == "2"
    session.undo()
    session.edit(name("Shop", "3"), "c")
    assert not session.redo_stack and tree(root) == before


def test_edits_with_same_mark_are_one_step(session):
    for text in "123":
        session.edit(name("Title", text), "名前", merge="Title")
    session.edit(name("Title", "4"), "名前")
    assert len(session.undo_stack) == 2 and session.undo() and shown(session) == "3" and session.undo() and shown(session) == "タイトル"


def test_edit_reads_only_changed_files(session, root):
    """編集の間に外で変わったファイルを、編集中の内容に混ぜない。"""
    session.edit(name("Title", "1"), "a")
    path = root / "Scenes/Screens/Shop.json"
    path.write_text("{ 壊れた", "utf-8")
    assert session.edit(name("Title", "2"), "b") and shown(session) == "2" and session.project.model.scenes["Shop"].data["layouts"]


def test_save_is_one_unit_and_can_be_undone_after(session, root):
    def history():
        return [item["message"] for item in execute(["history", "--project", str(root)])["data"]["generations"]]
    session.edit(name("Title", "1"), "名前を変える")
    session.edit([dict(op="DeleteTrigger", scene="Title", trigger="Wait")], "きっかけを消す")
    assert session.save([]) and not session.dirty and not session.holding and not session.save([])
    assert history() == ["名前を変える、きっかけを消す"]
    assert saving.load(root).model.scenes["Title"].data["name"] == "1"
    session.undo()
    session.undo()
    assert session.dirty and session.save([]) and saving.load(root).model.scenes["Title"].data["name"] == "タイトル"
    assert set(history()) == {"名前を変える、きっかけを消す", "元に戻す: きっかけを消す、元に戻す: 名前を変える"}
    session.edit(name("Title", "2"), "もう一度")
    session.save([])
    assert len(history()) == 3 and "もう一度" in history()


def test_same_file_as_cli(session, root, tmp_path):
    other = build(tmp_path / "Other")
    items = [dict(op="CreateScene", kind="Layout", id="Menu", values=dict(name="一覧")), dict(op="SetScreenLayout", screen="Shop", layout="Menu", initial=True),
             dict(op="RenameScene", id="Saved", to="Notice"), dict(op="ArrangeNodes")]
    for item in items:
        session.edit([item], "")
    session.save([])
    assert cli(other, *items)["success"] and tree(root) == tree(other)


def test_lock_only_while_unsaved(session, root):
    assert cli(root, *name("Shop", "外"))["success"]
    assert code(lambda: session.edit(name("Title", "1"), "a")) == "EXTERNAL_MODIFICATION" and not session.dirty and not session.holding
    session.reset(viewing.open_project(root))
    session.edit(name("Title", "1"), "a")
    assert not cli(root, *name("Shop", "2"))["success"]
    session.undo()
    assert cli(root, *name("Shop", "2"))["success"]


def test_conflict_and_overwrite(session, root):
    session.edit(name("Title", "画面"), "a")
    path = root / "Scenes/Screens/Title.json"
    path.write_bytes(path.read_bytes().replace("タイトル".encode(), "外の名前".encode()))
    assert code(lambda: session.save([])) == "EXTERNAL_MODIFICATION" and session.dirty and "外の名前" in path.read_text("utf-8")
    assert session.save([], overwrite=True) and not session.dirty and not session.undo_stack
    assert "画面" in path.read_text("utf-8")


def test_refused_edit_changes_nothing(session):
    for items in (name("Nothing", "x"), [dict(op="SetScene", id="Title", values=dict(rect=1))], [dict(op="DeleteScene", id="Confirm")]):
        with pytest.raises((Problem, Problems)):
            session.edit(items, "")
    assert not session.dirty and not session.undo_stack and not session.holding


def test_confirmation(session):
    session.edit([dict(op="CreateScene", kind="Dialog", id="Spare")], "")
    with pytest.raises(Problems) as caught:
        session.edit([dict(op="DeleteScene", id="Spare")], "")
    assert {item.code for item in caught.value.items} == {"CONFIRMATION_REQUIRED"} and "Spare" in session.project.model.scenes
    assert session.edit([dict(op="DeleteScene", id="Spare")], "", confirm=True) and not session.dirty


def test_autosave_and_restore(session, root):
    assert not session.autosave()
    session.edit(name("Title", "1"), "a")
    assert session.autosave() and not session.autosave() and len(autosaves.listing(root)) == 1
    session.edit(name("Title", "2"), "b")
    assert session.autosave() and len(autosaves.listing(root)) == 1
    token = autosaves.listing(root)[0]["id"]
    # 画面が落ちた後に、開き直す
    session.release()
    session.project = session.saved
    again = Session(viewing.open_project(root))
    before = tree(root)
    again.restore(token)
    assert shown(again) == "2" and again.dirty and tree(root) == before and again.undo() and shown(again) == "タイトル"
    again.redo()
    again.save([])
    assert not autosaves.listing(root) and saving.load(root).model.scenes["Title"].data["name"] == "2"
    session.kept = None


def test_saving_clears_autosave(session, root):
    session.edit(name("Title", "1"), "a")
    session.autosave()
    session.save([])
    assert not autosaves.listing(root)
    session.edit(name("Title", "3"), "a")
    session.autosave()
    session.discard()
    assert not autosaves.listing(root) and shown(session) == "1"


# ---- フロー編集の操作列

def place(scene, element, start, event="Click", screen=None):
    return flowing.Place(scene, element, start, event, screen)


def run(session, items):
    session.edit(items, "")
    return session.project


def acts(session, where):
    return flowing.actions(session.project, where)


CLOSE = place("Goods", "Close", "Close_Click")


def test_connect_each_kind(session):
    run(session, flowing.add_part(session.project, "Title", "Button", "Go"))
    where = place("Title", "Go", None)
    run(session, flowing.connect(session.project, where, (), "Shop"))
    where = place("Title", "Go", "Go_Click")
    assert acts(session, where) == [dict(action="GoToScreen", screen="Shop")]
    # トーストは、移る前に表示する
    run(session, flowing.connect(session.project, where, (), "Saved"))
    assert [item["action"] for item in acts(session, where)] == ["ShowToast", "GoToScreen"]
    assert flowing.crowded(session.project, where, (), "Dialog") and not flowing.crowded(session.project, where, (), "Toast")
    assert code(lambda: flowing.connect(session.project, where, (), "Confirm")) == "INVALID_VALUE"
    run(session, flowing.connect(session.project, where, (), "Confirm", flowing.REPLACE))
    assert acts(session, where) == [dict(action="ShowToast", toast="Saved"), dict(action="OpenDialog", dialog="Confirm")]
    run(session, flowing.connect(session.project, where, (1, "results", "Yes"), "Shop"))
    assert acts(session, where)[1]["results"] == {"Yes": [dict(action="GoToScreen", screen="Shop")]}
    run(session, flowing.disconnect(session.project, where, (1, "results", "Yes", 0)))
    assert not acts(session, where)[1].get("results", {}).get("Yes")


def test_connect_as_branch(session):
    run(session, flowing.connect(session.project, CLOSE, (), "Confirm", flowing.BRANCH))
    run(session, flowing.connect(session.project, CLOSE, (), "Saved"))
    run(session, flowing.connect(session.project, CLOSE, (), "Shop", flowing.BRANCH))
    items = acts(session, CLOSE)
    cases = next(item for item in items if item["action"] == "Branch")["cases"]
    assert [case["name"] for case in cases] == ["行き先 1", "行き先 2", "行き先 3"]
    assert [case["actions"][0]["action"] for case in cases] == ["CloseLayout", "OpenDialog", "GoToScreen"]
    assert not session.validate()[0]


def test_layout_is_listed_on_every_screen_that_shows_it(session):
    session.edit([dict(op="CreateScene", kind="Layout", id="Extra")], "")
    back = place("Footer", "Back", "Back_Click")
    run(session, flowing.connect(session.project, back, (), "Extra", flowing.REPLACE))
    assert set(flowing.using(session.project, "Extra")) == {"Shop", "Title"}
    assert not session.validate()[0]


def test_new_scene_in_same_operations(session):
    where = place("Shop", "Item", "Item_Buy", "Buy")
    items = [flowing.create_scene("Layout", "Extra"), *flowing.connect(session.project, where, (), "Extra", flowing.REPLACE, "Layout")]
    run(session, items)
    assert acts(session, where) == [dict(action="OpenLayout", layout="Extra")] and flowing.used_layout(session.project, "Shop", "Extra")
    run(session, [flowing.create_scene("Toast", "Hello")])
    assert not session.validate()[0]


def test_override_is_edited_apart(session):
    shop = place("Footer", "Back", "Back_Click", "Click", "Shop")
    title = place("Footer", "Back", "Back_Click", "Click", "Title")
    assert acts(session, shop) == [dict(action="GoBack")] and acts(session, title) == [dict(action="Quit")]
    run(session, flowing.connect(session.project, shop, (), "Title", flowing.REPLACE))
    assert acts(session, shop) == [dict(action="GoToScreen", screen="Title")] and acts(session, title) == [dict(action="Quit")]
    assert set(flowing.overriding(session.project, "Footer", "Back_Click")) == {"Shop", "Title"}
    assert acts(session, place("Footer", "Back", "Back_Click")) == [dict(action="GoBack")]
    run(session, flowing.rename_start(session.project, place("Footer", "Back", "Back_Click"), "Return"))
    assert acts(session, place("Footer", "Back", "Return", "Click", "Shop")) == [dict(action="GoToScreen", screen="Title")]
    assert not session.validate()[0]


def test_every_part_can_be_added_and_started(session):
    for index, kind in enumerate(flowing.PARTS):
        run(session, flowing.add_part(session.project, "Title", kind, f"Part{index}", "文", "ShopItem" if kind == "ListView" else None))
        for event in flowing.events(session.project, "Title", f"Part{index}"):
            items, where = flowing.add_start(session.project, "Title", f"Part{index}", event)
            run(session, items)
            assert flowing.start(session.project, where)["event"] == event
        assert not flowing.events(session.project, "Title", f"Part{index}")
    for event in flowing.events(session.project, "Title", None):
        run(session, flowing.add_start(session.project, "Title", None, event)[0])
    assert not session.validate()[0]


def test_results_follow_new_id(session):
    results = [dict(id="Sure"), dict(id="No")]
    run(session, flowing.set_results(session.project, "Confirm", results, ("Yes", "Sure")))
    start = place("Title", "Start", "Start_Click")
    assert list(acts(session, start)[1]["cases"][0]["actions"][0]["results"]) == ["Sure"]
    assert acts(session, place("Confirm", "Yes", "Yes_Click")) == [dict(action="CloseDialog", result="Sure")]
    assert flowing.result_used(session.project, "Confirm", "Sure") == 2 and flowing.result_used(session.project, "Confirm", "No") == 1
    run(session, flowing.set_results(session.project, "Confirm", [dict(id="Sure"), dict(id="Cancel")], ("No", "Cancel")))
    assert session.project.model.scenes["Confirm"].data["cancelResult"] == "Cancel" and not session.validate()[0]


def test_free_place_and_settled_nodes(session):
    from scene_flow_master.core import graph
    assert flowing.new_scene_id(session.project, "Screen") == "Screen1" and flowing.counted("sho", ["SHO1", "x"]) == "sho2"
    before = graph.places(session.project.model)
    run(session, [*flowing.settle_places(session.project, {"Shop"}), flowing.move_node("Shop", (3000.4, 20))])
    after = graph.places(session.project.model)
    assert after["Shop"] == (3000, 20) and all(after[id] == before[id] for id in before if id != "Shop")
    for index in range(4):
        spot = flowing.free_place(session.project, (0, 0))
        run(session, [flowing.create_scene("Screen", f"New{index}"), flowing.move_node(f"New{index}", spot)])
    from test_deploy import overlap
    assert not overlap(session.project.model)
