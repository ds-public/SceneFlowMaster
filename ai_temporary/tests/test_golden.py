"""人間が承認した見本との比較。golden の画像は、試験の結果から更新しない。人間の確認を受けたときだけ差し替える。"""

from pathlib import Path
import sys

from PIL import Image, ImageChops
import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "tools"))
from make_gallery import OPTIONS, make  # noqa: E402


@pytest.mark.parametrize("name", OPTIONS)
def test_gallery(tmp_path, name):
    make(tmp_path / name, *OPTIONS[name])
    wanted = sorted((TESTS / "golden").glob(f"{name}-*.png"))
    made = sorted((tmp_path / name).glob("*.png"))
    assert [f"{name}-{path.name}" for path in made] == [path.name for path in wanted] and len(wanted) == 4
    for left, right in zip(made, wanted):
        with Image.open(left) as a, Image.open(right) as b:
            assert a.size == b.size and ImageChops.difference(a.convert("RGBA"), b.convert("RGBA")).getbbox(alpha_only=False) is None, right.name
