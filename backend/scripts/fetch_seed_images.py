"""Fetch real plated food photographs from Wikipedia pageimages API and regenerate PWA icons.

Saves:
- frontend/public/images/restaurants/<restaurant_id>.jpg (800x480)
- frontend/public/images/dishes/<dish_id>.jpg (440x330)
- frontend/public/icons/{icon-192.png,icon-512.png,icon-maskable-512.png,apple-touch-icon.png}
"""

from __future__ import annotations

import io
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

REPO_ROOT = Path(__file__).resolve().parents[2]
RESTAURANTS_DIR = REPO_ROOT / "frontend" / "public" / "images" / "restaurants"
DISHES_DIR = REPO_ROOT / "frontend" / "public" / "images" / "dishes"
ICONS_DIR = REPO_ROOT / "frontend" / "public" / "icons"

USER_AGENT = "TwiggyFoodCatalog/1.0 (https://twiggy.local)"

RESTAURANT_IMAGE_TITLES: dict[str, str] = {
    "rest-vidyarthi-tiffin": "Masala dosa",
    "rest-deccan-dum": "Hyderabadi biryani",
    "rest-hearth-crust": "Neapolitan pizza",
    "rest-botanical-bowls": "Buddha bowl",
    "rest-copper-tandoor": "Butter chicken",
    "rest-malabar-coast": "Malabar matthi curry",
    "rest-saffron-crumb": "Kouign-amann",
}

DISH_IMAGE_TITLES: dict[str, str] = {
    # Dakshin Heritage Tiffin
    "dish-ghee-podi-dosa": "Dosa (food)",
    "dish-benne-masala-dosa": "Benne dose",
    "dish-thatte-idli": "Idli",
    "dish-kesari-bath": "Kesari bat",
    "dish-filter-coffee": "Indian filter coffee",
    "dish-medu-vada": "Medu vada",
    # Deccan Charcoal Dum House
    "dish-hyderabadi-chicken-biryani": "Hyderabadi biryani",
    "dish-jackfruit-dum-biryani": "Pilaf",
    "dish-mutton-zafrani-biryani": "Biryani",
    "dish-chicken-65": "Chicken 65",
    "dish-mirchi-ka-salan": "Mirchi ka salan",
    "dish-double-ka-meetha": "Double ka meetha",
    # Hearth & Basil Wood-Fired
    "dish-burrata-margherita": "Burrata",
    "dish-truffle-mushroom-pizza": "Pizza",
    "dish-hot-honey-pepperoni": "Pepperoni",
    "dish-garlic-knots": "Garlic knot",
    "dish-tiramisu": "Tiramisu",
    "dish-pesto-burrata-salad": "Caprese salad",
    # Botanical Harvest Bowls
    "dish-herb-tofu-quinoa": "Buddha bowl",
    "dish-mediterranean-falafel": "Falafel",
    "dish-paneer-tikka-bowl": "Paneer tikka",
    "dish-matcha-chia-jar": "Parfait",
    "dish-avocado-kale-smoothie": "Smoothie",
    "dish-roasted-pumpkin-soup": "Pumpkin soup",
    # Copper Tandoor Kitchen
    "dish-smoked-butter-chicken": "Butter chicken",
    "dish-dal-makhani": "Dal makhani",
    "dish-garlic-naan": "Naan",
    "dish-paneer-lababdar": "Shahi paneer",
    "dish-tandoori-broccoli": "Tabbouleh",
    "dish-masala-chaas": "Chaas",
    # Malabar Spice & Tide
    "dish-malabar-fish-curry": "Malabar matthi curry",
    "dish-malabar-parotta": "South Indian parotta",
    "dish-prawn-roast": "Gambas al ajillo",
    "dish-veg-stew-appam": "Appam",
    "dish-chicken-ghee-roast": "Chicken ghee roast",
    "dish-ada-pradhaman": "Kheer",
    # Saffron & Cardamom Bakehouse
    "dish-pistachio-tres-leches": "Tres leches cake",
    "dish-cardamom-croissant": "Croissant",
    "dish-dark-choco-cookie": "Chocolate chip cookie",
    "dish-mango-cheesecake": "Basque cheesecake",
    "dish-iced-rose-matcha": "Latte",
    "dish-almond-tart": "Bakewell tart",
}


def _fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _fetch_bytes(url: str, retries: int = 3) -> bytes:
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=25) as resp:
                return resp.read()
        except Exception as exc:
            last_err = exc
            time.sleep(0.8 * (attempt + 1))
    assert last_err is not None
    raise last_err


def _resolve_thumbnail_urls(titles: list[str], thumb_size: int = 960) -> dict[str, str]:
    unique_titles = sorted(set(titles))
    resolved: dict[str, str] = {}
    batch_size = 20
    for idx in range(0, len(unique_titles), batch_size):
        batch = unique_titles[idx : idx + batch_size]
        query = urllib.parse.urlencode(
            {
                "action": "query",
                "titles": "|".join(batch),
                "prop": "pageimages",
                "piprop": "thumbnail",
                "pithumbsize": str(thumb_size),
                "redirects": "1",
                "format": "json",
            }
        )
        data = _fetch_json(f"https://en.wikipedia.org/w/api.php?{query}")
        q = data.get("query", {})
        norm_map = {n["from"]: n["to"] for n in q.get("normalized", [])}
        redir_map = {r["from"]: r["to"] for r in q.get("redirects", [])}
        page_thumbs: dict[str, str] = {}
        for page in q.get("pages", {}).values():
            src = page.get("thumbnail", {}).get("source")
            if src:
                page_thumbs[page["title"]] = src
        for orig in batch:
            cur = orig
            seen: set[str] = set()
            while cur not in page_thumbs and cur not in seen:
                seen.add(cur)
                if cur in norm_map:
                    cur = norm_map[cur]
                elif cur in redir_map:
                    cur = redir_map[cur]
                else:
                    break
            if cur in page_thumbs:
                resolved[orig] = page_thumbs[cur]
    return resolved


def _save_cropped_jpeg(raw: bytes, out_path: Path, size: tuple[int, int]) -> int:
    with Image.open(io.BytesIO(raw)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 249, 245))
            rgba = img.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[-1])
            rgb = bg
        else:
            rgb = img.convert("RGB")
        fitted = ImageOps.fit(rgb, size, method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fitted.save(out_path, format="JPEG", quality=84, optimize=True)
    return out_path.stat().st_size


def _draw_brand_icon(size: int, *, maskable: bool = False) -> Image.Image:
    # Supersample 4x for crisp anti-aliased curves matching icon.svg
    scale = 4
    S = 512 * scale
    bg_color = (209, 59, 31, 255)      # #D13B1F Spiced Vermilion
    handle_color = (255, 218, 210, 255)  # #FFDAD2 Warm Blush
    bag_color = (255, 249, 245, 255)   # #FFF9F5 Sesame Ivory
    accent_color = (245, 158, 11, 255) # #F59E0B Saffron-Marigold

    if maskable:
        canvas = Image.new("RGBA", (S, S), bg_color)
    else:
        canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d_bg = ImageDraw.Draw(canvas)
        d_bg.rounded_rectangle([0, 0, S - 1, S - 1], radius=112 * scale, fill=bg_color)

    draw = ImageDraw.Draw(canvas)

    # Slight inner safe-zone scale for maskable icon
    pad = 0.80 if maskable else 1.0
    cx = S / 2
    cy = S / 2

    def pt(x: float, y: float) -> tuple[float, float]:
        return (cx + (x - 256) * scale * pad, cy + (y - 256) * scale * pad)

    def sc(v: float) -> float:
        return v * scale * pad

    # Handle arc: draw thick ring via concentric outer/inner ellipses for seamless round caps
    outer_r = sc(96 + 13)
    inner_r = sc(96 - 13)
    cx_h, cy_h = pt(256, 198)
    draw.pieslice([cx_h - outer_r, cy_h - outer_r, cx_h + outer_r, cy_h + outer_r], start=180, end=360, fill=handle_color)
    draw.pieslice([cx_h - inner_r, cy_h - inner_r, cx_h + inner_r, cy_h + inner_r], start=180, end=360, fill=bg_color)
    # Rounded caps on handle ends
    cap_r = sc(13)
    for ex in (160, 352):
        px, py = pt(ex, 198)
        draw.ellipse([px - cap_r, py - cap_r, px + cap_r, py + cap_r], fill=handle_color)

    # Bag trapezoid with rounded bottom corners
    bag_pts = [
        pt(128, 214),
        pt(384, 214),
        pt(360, 368),
        pt(340, 404),
        pt(300, 414),
        pt(212, 414),
        pt(172, 404),
        pt(152, 368),
    ]
    draw.polygon(bag_pts, fill=bag_color)
    # Soften bottom-left and bottom-right curves with circles
    cr = sc(48)
    for bx, by in ((208, 366), (304, 366)):
        px, py = pt(bx, by)
        draw.ellipse([px - cr, py - cr, px + cr, py + cr], fill=bag_color)
    # Clean flat bottom bar connecting the rounded corners
    bx0, by0 = pt(208, 366)
    bx1, by1 = pt(304, 414)
    draw.rectangle([bx0, by0, bx1, by1], fill=bag_color)

    # Flame / spice drop emblem inside bag
    flame_top_y = 248
    flame_mid_y = 312
    flame_r = sc(52)
    fx, fy = pt(256, flame_mid_y)
    draw.ellipse([fx - flame_r, fy - flame_r, fx + flame_r, fy + flame_r], fill=bg_color)
    draw.polygon(
        [
            pt(256, flame_top_y),
            pt(256 - 48, flame_mid_y - 16),
            pt(256 + 48, flame_mid_y - 16),
        ],
        fill=bg_color,
    )

    # Saffron-Marigold center dot
    dr = sc(16)
    dx, dy = pt(256, 314)
    draw.ellipse([dx - dr, dy - dr, dx + dr, dy + dr], fill=accent_color)

    return canvas.resize((size, size), resample=Image.Resampling.LANCZOS)


def regenerate_icons() -> None:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    targets = [
        ("icon-192.png", 192, False),
        ("icon-512.png", 512, False),
        ("icon-maskable-512.png", 512, True),
        ("apple-touch-icon.png", 180, True),
    ]
    for filename, size, maskable in targets:
        img = _draw_brand_icon(size, maskable=maskable)
        out = ICONS_DIR / filename
        if maskable:
            img.convert("RGB").save(out, format="PNG", optimize=True)
        else:
            img.save(out, format="PNG", optimize=True)
        print(f"ICON {filename} ({size}x{size}) -> {out.stat().st_size} bytes")


def main() -> int:
    all_titles = list(RESTAURANT_IMAGE_TITLES.values()) + list(DISH_IMAGE_TITLES.values())
    print(f"Resolving thumbnail URLs for {len(set(all_titles))} unique Wikipedia titles...")
    url_map = _resolve_thumbnail_urls(all_titles, thumb_size=960)

    missing = [t for t in sorted(set(all_titles)) if t not in url_map]
    if missing:
        print(f"ERROR: Missing Wikipedia thumbnail URLs for: {missing}", file=sys.stderr)
        return 1

    # Cache downloaded raw bytes by title using bounded concurrency
    from concurrent.futures import ThreadPoolExecutor, as_completed

    raw_cache: dict[str, bytes] = {}
    unique_titles = sorted(set(all_titles))
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(_fetch_bytes, url_map[t]): t for t in unique_titles}
        for idx, fut in enumerate(as_completed(futures), start=1):
            t = futures[fut]
            raw_cache[t] = fut.result()
            print(f"[{idx}/{len(unique_titles)}] Downloaded {t} ({len(raw_cache[t])} bytes)", flush=True)

    for rest_id, title in RESTAURANT_IMAGE_TITLES.items():
        out = RESTAURANTS_DIR / f"{rest_id}.jpg"
        nbytes = _save_cropped_jpeg(raw_cache[title], out, (800, 480))
        if nbytes <= 5000:
            raise RuntimeError(f"Image too small for {out}: {nbytes} bytes")
        print(f"REST {rest_id}.jpg <- {title} ({nbytes} bytes)")

    for dish_id, title in DISH_IMAGE_TITLES.items():
        out = DISHES_DIR / f"{dish_id}.jpg"
        nbytes = _save_cropped_jpeg(raw_cache[title], out, (440, 330))
        if nbytes <= 5000:
            raise RuntimeError(f"Image too small for {out}: {nbytes} bytes")
        print(f"DISH {dish_id}.jpg <- {title} ({nbytes} bytes)")

    regenerate_icons()

    rest_files = list(RESTAURANTS_DIR.glob("*.jpg"))
    dish_files = list(DISHES_DIR.glob("*.jpg"))
    assert len(rest_files) == len(RESTAURANT_IMAGE_TITLES), f"Expected 7 restaurant images, got {len(rest_files)}"
    assert len(dish_files) == len(DISH_IMAGE_TITLES), f"Expected 42 dish images, got {len(dish_files)}"
    print(f"SUCCESS: {len(rest_files)} restaurant images + {len(dish_files)} dish images + 4 PWA PNG icons generated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
