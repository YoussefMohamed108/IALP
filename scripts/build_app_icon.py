"""Rasterize our simple editable SVG mark into PNG and multi-resolution ICO.

Only the vector primitives used by this source are supported. Pillow is a
build-time dependency, never imported by the application at startup.
"""
from pathlib import Path
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "app" / "static" / "ialp-icon.svg"
SIZES = (16, 24, 32, 48, 64, 128, 256)


def render_icon(size: int = 1024) -> Image.Image:
    svg = ET.parse(SOURCE).getroot()
    # Supersampling keeps diagonals and rounded corners clean at shortcut sizes.
    scale = size * 4 / 512
    canvas = Image.new("RGBA", (size * 4, size * 4))
    draw = ImageDraw.Draw(canvas)
    for element in svg:
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "title":
            continue
        fill = element.attrib["fill"]
        if tag == "rect":
            x, y, width, height = (
                float(element.attrib[field]) * scale
                for field in ("x", "y", "width", "height")
            )
            radius = float(element.attrib.get("rx", "0")) * scale
            draw.rounded_rectangle((x, y, x + width, y + height), radius, fill)
        elif tag == "polygon":
            points = [
                tuple(float(value) * scale for value in point.split(","))
                for point in element.attrib["points"].split()
            ]
            draw.polygon(points, fill)
        else:
            raise ValueError(f"Unsupported icon primitive: {tag}")
    result = canvas.resize((size, size), Image.Resampling.LANCZOS)
    # Remove nearly invisible resampling halos in otherwise transparent corners.
    result.putalpha(result.getchannel("A").point(lambda alpha: 0 if alpha < 4 else alpha))
    return result


def main() -> None:
    image = render_icon()
    image.save(SOURCE.with_suffix(".png"))
    frames = [render_icon(size) for size in SIZES]
    frames[-1].save(
        SOURCE.with_suffix(".ico"), format="ICO",
        sizes=[(size, size) for size in SIZES], append_images=frames[:-1],
    )
    print(f"Built {SOURCE.with_suffix('.ico')} ({', '.join(map(str, SIZES))}px)")


if __name__ == "__main__":
    main()
