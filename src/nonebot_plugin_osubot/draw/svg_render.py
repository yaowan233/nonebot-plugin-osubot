"""Fast native SVG rasterization helpers for fixed-layout image cards."""

import asyncio
import base64
import html
import hashlib
import mimetypes
import re
import threading
import xml.etree.ElementTree as ElementTree
from io import BytesIO
from pathlib import Path
from functools import lru_cache

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps
from resvg_py import svg_to_bytes
from expiringdict import ExpiringDict


FONT_PATH = Path(__file__).parent.parent / "osufile" / "fonts" / "Torus Regular.otf"
LATIN_FONT_PATH = Path(__file__).parent / "template_assets" / "torus-regular.woff"
EXTRA_FONT_PATH = Path(__file__).parent / "template_assets" / "extra.woff"
CARD_ASSETS = Path(__file__).with_name("player_card_assets")
CARD_LABEL_CHARS = frozenset((CARD_ASSETS / "CardSans-coverage.txt").read_text("utf8"))
FONT_FAMILY = "Source Han Sans SC"
_thumbnail_locks: dict[Path, threading.Lock] = {}
_thumbnail_locks_guard = threading.Lock()
_NATIVE_RENDER_FONT_SIZES = (8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 22, 24, 25, 28, 31, 34, 35, 43)
_XML_INVALID_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _xml_safe_text(value: object) -> str:
    return _XML_INVALID_CHARACTERS.sub("", str(value))


def escape_text(value: object) -> str:
    return html.escape(_xml_safe_text(value), quote=True)


@lru_cache(maxsize=128)
def _font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def font_for_text(value: object, size: int, font_kind: str | None = None) -> ImageFont.FreeTypeFont:
    value = _xml_safe_text(value)
    if font_kind in {"torus", "torus-semibold", "torus-bold"} and all(ord(ch) < 256 or ch in "…–—" for ch in value):
        filename = {
            "torus": "Torus-Regular.otf",
            "torus-semibold": "Torus-SemiBold.otf",
            "torus-bold": "Torus-Bold.otf",
        }[font_kind]
        path = CARD_ASSETS / filename
    elif font_kind == "torus" and CARD_LABEL_CHARS.issuperset(value):
        path = CARD_ASSETS / "CardSans-Regular.ttf"
    elif font_kind == "extra":
        path = EXTRA_FONT_PATH
    else:
        path = LATIN_FONT_PATH if str(value).isascii() else FONT_PATH
    return _font(path, size)


def fit_text(value: object, max_width: int, start_size: int, min_size: int, *, font_kind: str | None = None) -> int:
    """Return the largest font size that fits a fixed SVG text slot."""
    text = _xml_safe_text(value)
    font = font_for_text(text, start_size, font_kind)
    width = font.getlength(text)
    if width <= max_width:
        return start_size
    # Font metrics scale linearly. Start at the projected size and only correct
    # rounding instead of opening the (large CJK) font once for every size.
    size = max(min_size, min(start_size, int(start_size * max_width / width)))
    while size > min_size and font_for_text(text, size, font_kind).getlength(text) > max_width:
        size -= 1
    return size


def text_width(value: object, size: int, *, font_kind: str | None = None) -> float:
    text = _xml_safe_text(value)
    return font_for_text(text, size, font_kind).getlength(text)


def truncate_text(
    value: object, max_width: float, size: int, *, font_kind: str | None = None, suffix: str = "…"
) -> str:
    """Truncate a single line using the exact font metrics used by the renderer."""
    text = _xml_safe_text(value)
    if text_width(text, size, font_kind=font_kind) <= max_width:
        return text
    available = max(0, max_width - text_width(suffix, size, font_kind=font_kind))
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if text_width(text[:middle], size, font_kind=font_kind) <= available:
            low = middle
        else:
            high = middle - 1
    return text[:low] + suffix


def wrap_text(
    value: object, max_width: float, size: int, *, separator: str = " ", font_kind: str | None = None
) -> list[str]:
    """Wrap every character of a label without silently dropping text."""
    words = str(value or "").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current}{separator}{word}" if current else word
        if text_width(candidate, size, font_kind=font_kind) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = ""
        while text_width(word, size, font_kind=font_kind) > max_width:
            split_at, high = 1, len(word)
            while split_at < high:
                middle = (split_at + high + 1) // 2
                if text_width(word[:middle], size, font_kind=font_kind) <= max_width:
                    split_at = middle
                else:
                    high = middle - 1
            lines.append(word[:split_at])
            word = word[split_at:]
        current = word
    if current:
        lines.append(current)
    return lines


@lru_cache(maxsize=512)
def file_data_uri(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    encoded = base64.b64encode(path.read_bytes()).decode()
    return f"data:{mime};base64,{encoded}"


@lru_cache(maxsize=512)
def _thumbnail_data_uri(
    path: Path,
    modified_ns: int,
    file_size: int,
    max_width: int,
    max_height: int,
    quality: int,
) -> str:
    del modified_ns, file_size  # They invalidate cached thumbnails when a source revision changes.
    cache_path = path.with_name(f"{path.stem}.card-{max_width}x{max_height}-q{quality}.jpg")
    with _thumbnail_locks_guard:
        cache_lock = _thumbnail_locks.setdefault(cache_path, threading.Lock())
    with cache_lock:
        if not cache_path.exists() or cache_path.stat().st_mtime_ns < path.stat().st_mtime_ns:
            temporary = cache_path.with_name(f".{cache_path.name}.{threading.get_ident()}.tmp")
            try:
                with Image.open(path) as source:
                    source.draft("RGB", (max_width, max_height))
                    thumbnail = ImageOps.fit(
                        source.convert("RGB"),
                        (max_width, max_height),
                        method=Image.Resampling.LANCZOS,
                    )
                    thumbnail.save(temporary, "JPEG", quality=quality)
                    thumbnail.close()
                temporary.replace(cache_path)
            finally:
                temporary.unlink(missing_ok=True)
        encoded = base64.b64encode(cache_path.read_bytes()).decode()
    return f"data:image/jpeg;base64,{encoded}"


def thumbnail_data_uri(
    path: Path,
    *,
    max_width: int = 512,
    max_height: int = 256,
    quality: int = 84,
) -> str:
    """Return a source-revision-aware card thumbnail without caching final cards."""
    stat = path.stat()
    return _thumbnail_data_uri(path.resolve(), stat.st_mtime_ns, stat.st_size, max_width, max_height, quality)


# Cache only the lossless geometry layer, never the final text, background or JPEG.
# Keying by the entire serialized geometry also covers inline artwork and graph changes.
# A typical 30-play BP list occupies ~2.3 MiB. Cap the 12 cached layers at 36 MiB in total.
_MAX_GEOMETRY_BYTES = 3 * 1024 * 1024
_geometry_cache = ExpiringDict(max_len=12, max_age_seconds=120)


def _rasterize_geometry(svg: str, width: int, height: int, image_rendering: str) -> bytes:
    key = (hashlib.sha256(svg.encode()).digest(), width, height, image_rendering)
    cached = _geometry_cache.get(key)
    if cached is not None:
        return cached
    png = svg_to_bytes(
        svg_string=svg,
        width=width,
        height=height,
        skip_system_fonts=True,
        image_rendering=image_rendering,
    )
    if len(png) <= _MAX_GEOMETRY_BYTES:
        _geometry_cache[key] = png
    return png


def render_svg_jpeg(
    svg: str,
    *,
    width: int,
    height: int,
    quality: int = 92,
    image_rendering: str = "optimize_quality",
    background_data_uri: str | None = None,
    background_size: tuple[int, int] | None = None,
) -> BytesIO:
    """Rasterize SVG geometry, then composite cached-font text and encode JPEG."""
    root = ElementTree.fromstring(svg)
    player_card = root.get("data-font") == "torus"
    shade_markup = None
    if background_data_uri and root.get("data-artwork-align") == "right":
        shade = next((layer for layer in root if layer.get("data-role") == "score-artwork-shade"), None)
        if shade is not None:
            shade_markup = ElementTree.tostring(shade, encoding="unicode")
            root.remove(shade)
    text_specs = []
    for parent in root.iter():
        for child in list(parent):
            if child.tag.rsplit("}", 1)[-1] != "text":
                continue
            text_specs.append(
                (
                    float(child.attrib.get("x", 0)),
                    float(child.attrib.get("y", 0)),
                    "".join(child.itertext()),
                    round(float(child.attrib.get("font-size", 16))),
                    child.attrib.get("fill", "#000000"),
                    child.attrib.get("text-anchor", "start"),
                    float(child.attrib.get("opacity", 1)),
                    child.attrib.get("data-gradient-start"),
                    child.attrib.get("data-gradient-end"),
                    child.attrib.get("data-gradient-stops"),
                    child.attrib.get("data-font") or root.get("data-font"),
                )
            )
            parent.remove(child)
    geometry_svg = ElementTree.tostring(root, encoding="unicode")
    png = _rasterize_geometry(geometry_svg, width, height, image_rendering)
    result = BytesIO()
    with Image.open(BytesIO(png)) as image:
        geometry = image.convert("RGBA")
    if background_data_uri:
        # Beatmap cards share a fixed-height cover above a variable-height body.
        bg_width, bg_height = background_size or (width, height)
        fitted = _fitted_background_jpeg(
            background_data_uri, bg_width, bg_height, root.get("data-artwork-align"), shade_markup
        )
        with Image.open(BytesIO(fitted)) as background:
            if background.size == (width, height):
                composed = background.convert("RGBA")
            else:
                composed = Image.new("RGBA", (width, height))
                composed.paste(background, (0, 0))
        composed.alpha_composite(geometry)
        geometry.close()
    else:
        composed = geometry
    draw = ImageDraw.Draw(composed)
    anchors = {"start": "ls", "middle": "ms", "end": "rs"}
    for x, y, value, size, fill, text_anchor, opacity, gradient_start, gradient_end, stops, font_kind in text_specs:
        anchor = anchors.get(text_anchor, "ls")
        font = font_for_text(value, size, font_kind)
        if gradient_start and gradient_end:
            left, top, right, bottom = (round(v) for v in draw.textbbox((x, y), value, font=font, anchor=anchor))
            if right <= left or bottom <= top:
                continue
            mask = Image.new("L", (right - left, bottom - top))
            ImageDraw.Draw(mask).text(
                (x - left, y - top),
                value,
                font=font,
                fill=round(255 * opacity),
                anchor=anchor,
            )
            if bounds := mask.getbbox():
                extent = (bounds[2] - bounds[0], bounds[3] - bounds[1])
                origin = (left + bounds[0], top + bounds[1])
                if stops:
                    colours = [ImageColor.getrgb(c) for c in stops.split()]
                    ramp = Image.new("RGB", (len(colours), 1))
                    ramp.putdata(colours)
                    # Project in glyph-height units: the same diagonal stays
                    # gold longer on #1 and reaches violet on the wider #54.
                    scale = (len(colours) - 1) / (1.88 * max(1, extent[1] - 1))
                    gradient = ramp.transform(
                        extent,
                        Image.Transform.AFFINE,
                        (0.32 * scale, scale, 0.5, 0, 0, 0.5),
                        Image.Resampling.BILINEAR,
                        fillcolor=colours[-1],
                    )
                    # The reference has a soft dark outline and a narrow highlight
                    # along the inside of the large digits. Scale both with the type.
                    radius = max(1, round(extent[1] / 25))
                    pad = radius + 2
                    padded = ImageOps.expand(mask, pad)
                    edge = padded.filter(ImageFilter.MaxFilter(2 * radius + 1)).filter(ImageFilter.GaussianBlur(0.7))
                    composed.paste((20, 14, 24, 255), (left - pad, top - pad + 1), edge.point(lambda v: round(v * 0.8)))
                    if radius > 1:
                        highlight = ImageChops.subtract(padded, ImageChops.offset(padded, radius, radius))
                        highlight = highlight.crop(tuple(v + pad for v in bounds))
                        gradient.paste((255, 244, 217), mask=highlight.point(lambda v: round(v * 0.33)))
                else:
                    vertical = Image.linear_gradient("L").resize((1, extent[1])).resize(extent)
                    gradient = ImageOps.colorize(vertical, gradient_start, gradient_end)
                composed.paste(gradient, origin, mask.crop(bounds))
                gradient.close()
            mask.close()
            continue
        red, green, blue, alpha = ImageColor.getcolor(fill, "RGBA")
        if player_card and opacity * alpha < 255:
            # Blend each antialiased stroke into the underlying artwork.
            # Writing RGBA directly would discard its alpha at JPEG encoding.
            bounds = tuple(round(v) for v in draw.textbbox((x, y), value, font=font, anchor=anchor))
            if bounds[2] > bounds[0] and bounds[3] > bounds[1]:
                mask = Image.new("L", (bounds[2] - bounds[0], bounds[3] - bounds[1]))
                ImageDraw.Draw(mask).text(
                    (x - bounds[0], y - bounds[1]), value, font=font, fill=round(alpha * opacity), anchor=anchor
                )
                composed.paste((red, green, blue, 255), bounds, mask)
            continue
        draw.text(
            (x, y),
            value,
            font=font,
            fill=(red, green, blue, round(alpha * opacity)),
            anchor=anchor,
        )
    # Preserve chroma on fine letters and rules against coloured card artwork.
    jpeg_options = {"subsampling": 0} if player_card else {}
    composed.convert("RGB").save(result, "JPEG", quality=quality, **jpeg_options)
    composed.close()
    result.seek(0)
    return result


async def render_svg_jpeg_async(
    svg: str,
    *,
    width: int,
    height: int,
    quality: int = 92,
    image_rendering: str = "optimize_quality",
    background_data_uri: str | None = None,
    background_size: tuple[int, int] | None = None,
) -> BytesIO:
    """Keep native rasterization and JPEG encoding away from the bot event loop."""
    return await asyncio.to_thread(
        render_svg_jpeg,
        svg,
        width=width,
        height=height,
        quality=quality,
        image_rendering=image_rendering,
        background_data_uri=background_data_uri,
        background_size=background_size,
    )


def trim_horizontal_bars(image):
    # Test complete rows rather than a bounding box: JPEG ringing at one
    # corner must not leave a black hairline through an extended banner.
    rows = image.convert("L").resize((1, image.height), Image.Resampling.BOX).tobytes()
    first = next((i for i, v in enumerate(rows) if v > 15), 0)
    last = next((i for i in range(len(rows) - 1, -1, -1) if rows[i] > 15), len(rows) - 1)
    if not (0 < first < image.height * 0.25 and 0 < image.height - last - 1 < image.height * 0.25):
        return image
    return image.crop((0, first + 1, image.width, max(first + 2, last)))


@lru_cache(maxsize=32)
def _fitted_background_jpeg(
    data_uri: str, width: int, height: int, artwork_align: str | None = None, shade_markup: str | None = None
) -> bytes:
    """Cache the cover resize outside the SVG rasterizer."""
    encoded = data_uri.split(",", 1)[1]
    with Image.open(BytesIO(base64.b64decode(encoded))) as source:
        rgb = source.convert("RGB")
        if artwork_align == "right":
            # Reserve a quiet text column. Fade the same cover into the left
            # edge of the sharp artwork, irrespective of the source aspect.
            # Some covers contain encoded black cinema bars.
            rgb = trim_horizontal_bars(rgb)
            # Very saturated artwork otherwise competes with white score text
            # even at low luminance. Scale all channels together to retain hue.
            saturation = rgb.resize((32, 32), Image.Resampling.BOX).convert("HSV").getchannel("S")
            mean_sat = sum(i * count for i, count in enumerate(saturation.histogram())) / (255 * 32 * 32)
            gain = 0.94 - 0.26 * max(0, min(1, (mean_sat - 0.48) / 0.32))
            rgb = rgb.point([round(v * gain) for v in range(256)] * 3)
            lane = round(width * 0.7)
            # Frame the right-hand image so background motifs near the edge
            # survive in a landscape card, including on tall source covers.
            viewport_h = min(height, max(round(height * 0.86), round(lane * rgb.height / rgb.width)))
            art = ImageOps.fit(rgb, (lane, viewport_h), centering=(0.36, 0.36))
            art = art.resize((lane, height), Image.Resampling.LANCZOS)
            left = width - lane
            # Extend the edge of the *same* background through the text area.
            # A whole-image blur mixes skin, highlights and shadows into grey.
            edge = art.crop((0, 0, max(1, lane // 14), height)).resize((24, 60)).filter(ImageFilter.GaussianBlur(3))
            fitted = edge.resize((width, height), Image.Resampling.BILINEAR)
            # Fade just the seam. Keep the main artwork at source colour.
            fade = Image.new("L", (lane, 1))
            fade.putdata([min(255, round(255 * x / max(1, lane * 0.065))) for x in range(lane)])
            fitted.paste(art, (left, 0), fade.resize(art.size))
        else:
            fitted = ImageOps.fit(rgb, (width, height), method=Image.Resampling.BILINEAR)
    if shade_markup:
        # Both gradients use normalized coordinates. Rasterize the wash once
        # per cached cover, independently of the score text and badges.
        layer_svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256">{shade_markup}</svg>'
        with Image.open(BytesIO(render_svg_png(layer_svg, width=256, height=256))) as layer:
            overlay = layer.convert("RGBA").resize(fitted.size, Image.Resampling.BILINEAR)
        fitted.paste(overlay, (0, 0), overlay.getchannel("A"))
    output = BytesIO()
    try:
        fitted.save(output, "JPEG", quality=90)
    finally:
        fitted.close()
    return output.getvalue()


def render_svg_png(svg: str, *, width: int, height: int) -> bytes:
    """Rasterize an SVG shape/image layer without loading any fonts."""
    return svg_to_bytes(
        svg_string=svg,
        width=width,
        height=height,
        skip_system_fonts=True,
        image_rendering="optimize_quality",
    )


def _warm_up_native_renderer_sync() -> None:
    """Load common card fonts and initialize resvg before the first command."""
    for size in _NATIVE_RENDER_FONT_SIZES:
        font_for_text("OSU 0123456789", size)
        font_for_text("谱面成绩", size)
    font_for_text("\ue800", 25, "extra")
    render_svg_png(
        '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16">'
        '<rect width="16" height="16" fill="#101824"/>'
        "</svg>",
        width=16,
        height=16,
    )


async def warm_up_native_renderer() -> None:
    """Warm the native card renderer without blocking plugin startup."""
    await asyncio.to_thread(_warm_up_native_renderer_sync)
