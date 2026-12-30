"""アプリのアイコンを描く。形を変えたら実行する。

使い方: python ai_temporary/tools/make_icon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

TARGET = Path(__file__).resolve().parents[2] / "scene_flow_master/gui/scene_flow_master.png"
MANY = 4


def box(draw, x, y, wide, high, fill):
    draw.rounded_rectangle([value * MANY for value in (x, y, x + wide, y + high)], 5 * MANY, fill="#1E2733", outline=fill, width=4 * MANY)
    draw.rectangle([value * MANY for value in (x + 4, y + 4, x + wide - 4, y + 11)], fill=fill)


image = Image.new("RGBA", (64 * MANY, 64 * MANY))
draw = ImageDraw.Draw(image)
box(draw, 3, 5, 36, 28, "#66B8FF")
box(draw, 25, 31, 36, 28, "#48D9BE")
# 2 つの画面をつなぐ矢印
draw.line([value * MANY for value in (12, 35, 12, 47, 19, 47)], fill="#FFCE65", width=4 * MANY, joint="curve")
draw.polygon([value * MANY for value in (17, 41, 24, 47, 17, 53)], fill="#FFCE65")
image.resize((64, 64), Image.Resampling.BOX).save(TARGET)
