"""素材の読み込み。描画の処理に、内容を渡す。"""

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image

from ..core.painting import Painter
from ..core.problem import Problem


def painter(project):
    """プロジェクトの素材で描く Painter。一度作ったものを使い続ける。"""
    if project.painter is None:
        project.painter = _painter(project)
    return project.painter


@lru_cache(maxsize=None)
def letters():
    """入力ガイドアイコンの文字に使う、付属のフォント。"""
    return (Path(__file__).resolve().parents[1] / "fonts/MPLUS1-Regular.ttf").read_bytes()


def _painter(project):
    def read(name):
        path = project.model.assets.data["assets"][name]["path"]
        raw = project.bytes(path)
        if raw is None:
            raise Problem("MISSING_FILE", f"素材 {name} のファイルがありません。", file=path, value=name)
        return raw

    @lru_cache(maxsize=None)
    def open_image(name):
        try:
            with Image.open(BytesIO(read(name)), formats=["PNG"]) as image:
                return image.convert("RGBA")
        except (OSError, SyntaxError, ValueError) as exc:
            raise Problem("INVALID_ASSET", f"素材 {name} のファイルを読み込めません。{exc}", value=name) from exc
    return Painter(project.model, read, open_image, letters())
