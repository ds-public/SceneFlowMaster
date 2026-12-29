"""素材の取り込み。"""

import json

from PIL import Image
import pytest

from sample import FONTS, build, tree
from scene_flow_master.cli import execute


@pytest.fixture
def root(tmp_path):
    return build(tmp_path / "Game")


def image(tmp_path, name="Icon.png", color="red"):
    path = tmp_path / name
    Image.new("RGBA", (16, 16), color).save(path)
    return path


def bring(root, *args):
    return execute(["import", *map(str, args), "--project", str(root)])


def assets(root):
    return json.loads((root / "Assets.json").read_bytes())["assets"]


def test_import(root, tmp_path):
    files = image(tmp_path), image(tmp_path, "Mark.png", "blue")
    result = bring(root, *files, "--kind", "image", "--border", "1,2,3,4")
    assert result["success"], result
    assert sorted(result["data"]["createdFiles"]) == ["Assets/Images/Icon.png", "Assets/Images/Mark.png"]
    found = assets(root)
    assert found["Icon"]["path"] == "Assets/Images/Icon.png" and found["Icon"]["provisional"] and found["Icon"]["border"] == [1, 2, 3, 4]
    assert (root / "Assets/Images/Icon.png").read_bytes() == files[0].read_bytes()
    assert str(tmp_path) not in (root / "Assets.json").read_text("utf-8")
    source = tmp_path / "Operations.json"
    source.write_text(json.dumps(dict(type="Operations", formatVersion=1, operations=[dict(
        op="AddElement", scene="Shop", element=dict(id="Picture", type="Image", image="Icon", rect=dict(sizeDelta=[16, 16])))])), "utf-8")
    assert execute(["apply", "--input", str(source), "--project", str(root)])["success"]
    assert "PROVISIONAL_ASSET" in [item["code"] for item in execute(["validate", "--project", str(root)])["warnings"]]


def test_final_font_with_license(root):
    result = bring(root, FONTS / "PixelMplus10-Regular.ttf", "--kind", "font", "--id", "Small", "--final", "--base-size", 10,
                   "--license", FONTS / "PixelMplus.LICENSE.txt")
    assert result["success"], result
    item = assets(root)["Small"]
    assert not item.get("provisional") and item["render"] == "Bitmap" and item["baseSize"] == 10
    assert (root / item["license"]).read_bytes() == (FONTS / "PixelMplus.LICENSE.txt").read_bytes()


def test_replace_needs_confirm_and_can_be_undone(root, tmp_path):
    before = tree(root)
    file = image(tmp_path)
    result = bring(root, file, "--kind", "image", "--id", "Frame")
    assert result["errors"][0]["code"] == "CONFIRMATION_REQUIRED" and tree(root) == before
    result = bring(root, file, "--kind", "image", "--id", "Frame", "--confirm")
    assert result["success"], result
    # 指定していない四辺と、ファイルの場所を保つ
    assert assets(root)["Frame"]["border"] == [2, 2, 2, 2] and assets(root)["Frame"]["path"] == "Assets/Images/Frame.png"
    assert (root / "Assets/Images/Frame.png").read_bytes() == file.read_bytes()
    assert execute(["undo", "--project", str(root)])["success"]
    assert (root / "Assets/Images/Frame.png").read_bytes() == before["Assets/Images/Frame.png"]
    assert execute(["redo", "--project", str(root)])["success"]
    assert (root / "Assets/Images/Frame.png").read_bytes() == file.read_bytes()


def test_unregistered_file_is_not_overwritten(root, tmp_path):
    other = root / "Assets/Images/Icon.png"
    other.write_bytes(b"mine")
    assert bring(root, image(tmp_path), "--kind", "image")["success"]
    assert other.read_bytes() == b"mine" and assets(root)["Icon"]["path"] == "Assets/Images/Icon_2.png"


def test_dry_run(root, tmp_path):
    before = tree(root)
    result = bring(root, image(tmp_path), "--kind", "image", "--dry-run")
    assert result["success"] and not result["data"]["committed"] and tree(root) == before


@pytest.mark.parametrize("make, args, code", [
    (lambda tmp: [image(tmp, "絵.png")], ["--kind", "image"], None),
    (lambda tmp: [image(tmp), image(tmp, "B.png")], ["--kind", "image", "--id", "X"], "INVALID_ARGUMENT"),
    (lambda tmp: [image(tmp)], ["--kind", "se"], "INVALID_ASSET"),
    (lambda tmp: [tmp / "None.png"], ["--kind", "image"], "READ_FAILED"),
    (lambda tmp: [image(tmp)], ["--kind", "image", "--base-size", "12"], "INVALID_ARGUMENT"),
    (lambda tmp: [image(tmp)], ["--kind", "image", "--border", "1,2"], "INVALID_ARGUMENT"),
    (lambda tmp: [image(tmp)], ["--kind", "image", "--id", "Main", "--confirm"], "INVALID_VALUE")])
def test_refused(root, tmp_path, make, args, code):
    before = tree(root)
    result = bring(root, *make(tmp_path), *args)
    assert not result["success"] and tree(root) == before
    assert code is None or result["errors"][0]["code"] == code, result


def test_broken_image_is_refused_as_a_whole(root, tmp_path):
    before = tree(root)
    broken = tmp_path / "Broken.png"
    broken.write_bytes(b"not a picture")
    result = bring(root, image(tmp_path), broken, "--kind", "image")
    assert result["errors"][0]["code"] == "INVALID_ASSET" and tree(root) == before
