"""アプリのアイコンの PNG から、同じ場所にショートカット用の .ico を作る。PNG を変えたら実行する。

使い方: .venv\\Scripts\\python.exe ai_temporary/tools/make_icon.py
コピー元: TileMapMaster ai_temporary/tools/make_icon.py
"""

from pathlib import Path

from PIL import Image

SOURCE = Path(__file__).resolve().parents[2] / "scene_flow_master/gui/scene_flow_master.png"
SIZES = (16, 24, 32, 48, 64, 96, 128, 256)


def scaled(image, size):
    """整数倍はぼかさずに拡大する。割り切れない寸法は、大きく拡大してから平均して縮める。"""
    side = image.width
    if size % side == 0:
        return image.resize((size, size), Image.Resampling.NEAREST)
    return image.resize((size * 4, size * 4) if size * 4 % side == 0 else (side * 3, side * 3),
                        Image.Resampling.NEAREST).resize((size, size), Image.Resampling.BOX)


if __name__ == "__main__":
    images = [scaled(Image.open(SOURCE).convert("RGBA"), size) for size in SIZES]
    images[-1].save(SOURCE.with_suffix(".ico"), sizes=[item.size for item in images], append_images=images[:-1])
