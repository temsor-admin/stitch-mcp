"""Static catalogues the MCP tools expose (mirrors share.GARMENTS, fabric presets,
size chips on the try page). Kept here so the MCP package does not import the
FastAPI app or stitch engine — it only talks HTTP to the public API.
"""
from __future__ import annotations

FORMATS = ("dst", "pes", "jef", "exp", "vp3", "pec", "xxx", "u01", "tbf", "tap", "dsb", "dsz")  # mirrors stitch.params.EXPORT_FORMATS
DOWNLOAD_KINDS = FORMATS + ("preview",)

FABRICS = (
    {"id": "woven", "label": "Woven cotton / twill", "hint": "shirts, jackets, aprons, totes, patches"},
    {"id": "denim", "label": "Denim / heavy canvas", "hint": "jeans, denim jackets, workwear, heavy totes"},
    {"id": "knit", "label": "Knit jersey", "hint": "t-shirts, beanies"},
    {"id": "pique", "label": "Pique knit", "hint": "polo shirts"},
    {"id": "performance", "label": "Performance / stretch", "hint": "sportswear, lycra, dri-fit"},
    {"id": "fleece", "label": "Fleece / sweatshirt", "hint": "hoodies, sweatshirts"},
    {"id": "towel", "label": "Towel / terry", "hint": "towels, bathrobes"},
    {"id": "cap", "label": "Cap twill", "hint": "structured cap fronts"},
    {"id": "nylon", "label": "Nylon / windbreaker", "hint": "windbreakers, jackets, bags"},
    {"id": "silk", "label": "Satin / silk", "hint": "linings, satin jackets, fine wovens"},
    {"id": "leather", "label": "Leather / vinyl", "hint": "patches on leather, bags"},
)

GARMENTS = (
    {"id": "flat", "label": "In the hoop / flat"},
    {"id": "tshirt", "label": "T-shirt", "fabric_hint": "knit"},
    {"id": "polo", "label": "Polo", "fabric_hint": "pique"},
    {"id": "hoodie", "label": "Hoodie", "fabric_hint": "fleece"},
    {"id": "jacket", "label": "Jacket back", "fabric_hint": "woven"},
    {"id": "cap", "label": "Cap", "fabric_hint": "cap"},
    {"id": "beanie", "label": "Beanie", "fabric_hint": "knit"},
    {"id": "tote", "label": "Tote bag", "fabric_hint": "woven"},
    {"id": "apron", "label": "Apron", "fabric_hint": "woven"},
    {"id": "patch", "label": "Embroidered patch", "fabric_hint": "woven"},
    {"id": "photo", "label": "Photo tee (photoreal)", "fabric_hint": "knit"},
    {"id": "photo-hoodie", "label": "Photo hoodie (photoreal)", "fabric_hint": "fleece"},
    {"id": "photo-cap", "label": "Photo cap (photoreal)", "fabric_hint": "cap"},
    {"id": "photo-tote", "label": "Photo tote (photoreal)", "fabric_hint": "woven"},
)

# Size chips on the try page (web/index.html #sizePresets).
SIZE_PRESETS = (
    {"id": "chest", "label": "Left chest", "mm": 90, "mode": "max", "garment": "tshirt"},
    {"id": "pocket", "label": "Pocket", "mm": 70, "mode": "max", "garment": None},
    {"id": "cap", "label": "Cap front", "mm": 55, "mode": "height", "garment": "cap"},
    {"id": "jacket", "label": "Jacket back", "mm": 250, "mode": "max", "garment": "jacket"},
    {"id": "patch", "label": "Patch", "mm": 80, "mode": "max", "garment": "patch"},
    {"id": "sleeve", "label": "Sleeve", "mm": 75, "mode": "max", "garment": None},
    {"id": "back", "label": "Full back", "mm": 280, "mode": "width", "garment": None},
)

MOCKUP_SIZES = (
    {"id": "p34", "label": "3:4 listing", "width": 900, "height": 1200},
    {"id": "sq", "label": "Square (Shopify/Etsy)", "width": 2048, "height": 2048},
    {"id": "ig", "label": "Instagram post", "width": 1080, "height": 1350},
    {"id": "story", "label": "Story / Reels", "width": 1080, "height": 1920},
    {"id": "etsy", "label": "Etsy listing", "width": 2700, "height": 2025},
    {"id": "pin", "label": "Pinterest", "width": 1000, "height": 1500},
)


def catalogue() -> dict:
    return {
        "formats": list(FORMATS),
        "download_kinds": list(DOWNLOAD_KINDS),
        "fabrics": [dict(x) for x in FABRICS],
        "garments": [dict(x) for x in GARMENTS],
        "size_presets": [dict(x) for x in SIZE_PRESETS],
        "mockup_sizes": [dict(x) for x in MOCKUP_SIZES],
        "notes": {
            "digitize": "POST /v1/digitize is synchronous: the JSON response is the job status "
                        "(metrics, quality, download paths). Jobs expire after about 30 minutes.",
            "api_key": "Send Authorization: Bearer <key> (or X-API-Key). Set STITCH_API_KEY in the "
                       "environment when running this MCP server.",
            "mockups": "Garment mockup PNGs are produced in the browser Studio; this MCP downloads "
                       "machine files (DST/PES/…) and the stitch preview PNG from the API.",
        },
    }
