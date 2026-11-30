import colorsys
import io
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image


ASSETS = Path(__file__).resolve().parents[1] / "assets" / "ticket"


def hex_hsv(hue, saturation, value):
    return "#" + "".join(f"{round(channel * 255):02x}" for channel in colorsys.hsv_to_rgb(hue, saturation, value))


def sampled_palette(poster):
    image = Image.open(io.BytesIO(poster)).convert("RGB")
    image.thumbnail((96, 96))
    quantized = image.quantize(colors=12, method=Image.Quantize.MEDIANCUT).convert("RGB")
    colors = quantized.getcolors(96 * 96) or []
    candidates = []
    for count, rgb in colors:
        hue, saturation, value = colorsys.rgb_to_hsv(*(channel / 255 for channel in rgb))
        if saturation >= 0.22 and 0.20 <= value <= 0.96:
            candidates.append((count * saturation, hue))
    hue = max(candidates)[1] if candidates else 0.09
    return dict(
        paper=hex_hsv(hue, 0.12, 0.90),
        rule=hex_hsv(hue, 0.14, 0.73),
        rating_text=hex_hsv(hue, 0.25, 0.34),
        title=hex_hsv(hue, 0.24, 0.43),
        subtitle=hex_hsv(hue, 0.14, 0.43),
    )


def palettes_by_name():
    return json.loads((ASSETS / "palettes.json").read_text(encoding="utf-8"))


def prepare_movie(movie, poster):
    known = palettes_by_name()
    movie.palette = SimpleNamespace(**(known.get(movie.name or movie.subname) or sampled_palette(poster)))


def line_urls():
    assets = json.loads((ASSETS / "wechat-line-assets.json").read_text(encoding="utf-8"))
    return dict(upper_line_url=assets["upper"]["url"], lower_line_url=assets["lower"]["url"])
