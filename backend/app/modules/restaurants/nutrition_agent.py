"""AI Dietary & Nutrition Calculation Agent for Twiggy menus.

Parses natural ingredient quantities into grams, gathers per-100g nutritional data
from online food databases (USDA FoodData Central / OpenFoodFacts) with a short
timeout and in-memory cache, and backs it with a curated IFCT/USDA Indian & global
culinary reference database so calculations remain fast, accurate, and deterministic
even offline.

FSSAI Veg/Non-Veg/Eggetarian classification and major allergen flags are always
derived authoritatively from ingredient safety rules (avoiding false positives like
`egg` in `eggplant`, `nut` in `coconut`, or `milk` in `coconut milk`).
"""

from __future__ import annotations

import os
import re
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Public Pydantic Schemas
# ---------------------------------------------------------------------------


class IngredientInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    quantity: str = Field(min_length=1, max_length=60)
    note: str = Field(default="", max_length=160)


class AnalyzedIngredient(BaseModel):
    name: str
    quantity: str
    note: str
    grams_estimated: float
    calories: int
    protein_g: float
    carbs_g: float
    fat_g: float
    fiber_g: float
    is_allergen: bool
    allergen_groups: list[str]
    diet_class: str
    source: str


class NutritionAnalysisResult(BaseModel):
    calories: int
    protein_g: int
    carbs_g: int
    fat_g: int
    fiber_g: int
    serving_weight_g: int
    is_veg: bool
    dietary_classification: str
    dietary_tags: list[str]
    allergens: list[str]
    ingredients: list[AnalyzedIngredient]
    nutrition_source: str
    suggested_description: str


# ---------------------------------------------------------------------------
# Curated IFCT / USDA Culinary Reference (per 100g)
# tuple: (kcal, protein_g, carbs_g, fat_g, fiber_g, label)
# ---------------------------------------------------------------------------

_CULINARY_DB: dict[str, tuple[float, float, float, float, float]] = {
    # Grains, batters, flours, breads
    "sona masoori rice batter": (168, 4.2, 34.0, 1.5, 1.8),
    "rice batter": (168, 4.2, 34.0, 1.5, 1.8),
    "dosa batter": (168, 4.2, 34.0, 1.5, 1.8),
    "idli batter": (152, 4.5, 31.0, 1.0, 1.6),
    "basmati rice": (130, 2.7, 28.0, 0.3, 0.4),
    "rice": (130, 2.7, 28.0, 0.3, 0.4),
    "brown rice": (123, 2.7, 25.6, 1.0, 1.8),
    "ragi flour": (336, 7.3, 72.0, 1.3, 11.5),
    "ragi": (336, 7.3, 72.0, 1.3, 11.5),
    "finger millet": (336, 7.3, 72.0, 1.3, 11.5),
    "oats": (389, 16.9, 66.3, 6.9, 10.6),
    "quinoa": (120, 4.4, 21.3, 1.9, 2.8),
    "wheat flour": (341, 12.1, 69.5, 1.7, 11.2),
    "atta": (341, 12.1, 69.5, 1.7, 11.2),
    "maida": (364, 10.3, 76.3, 1.0, 2.7),
    "semolina": (360, 12.7, 72.8, 1.1, 3.9),
    "rava": (360, 12.7, 72.8, 1.1, 3.9),
    "sooji": (360, 12.7, 72.8, 1.1, 3.9),
    "poha": (356, 6.6, 77.3, 1.2, 2.4),
    "sourdough": (260, 9.0, 50.0, 1.8, 3.0),
    "bread": (265, 9.0, 49.0, 3.2, 2.7),
    "pasta": (158, 5.8, 30.9, 0.9, 1.8),
    "noodles": (138, 4.5, 25.2, 2.1, 1.2),
    "vermicelli": (150, 5.0, 30.0, 0.8, 1.4),
    "besan": (387, 22.4, 57.8, 6.7, 10.8),
    "gram flour": (387, 22.4, 57.8, 6.7, 10.8),
    "millet": (119, 3.5, 23.7, 1.0, 1.3),
    "barley": (123, 2.3, 28.2, 0.4, 3.8),
    "corn flour": (361, 6.9, 76.8, 3.9, 7.3),
    # Lentils, dals, legumes
    "urad dal": (341, 24.0, 59.0, 1.4, 18.3),
    "toor dal": (343, 22.3, 62.8, 1.7, 15.0),
    "moong dal": (347, 23.9, 62.6, 1.2, 16.3),
    "chana dal": (360, 20.8, 59.8, 5.3, 15.0),
    "masoor dal": (352, 24.6, 63.1, 1.1, 10.7),
    "dal": (345, 22.5, 61.0, 1.8, 15.0),
    "chickpeas": (164, 8.9, 27.4, 2.6, 7.6),
    "chana": (164, 8.9, 27.4, 2.6, 7.6),
    "rajma": (127, 8.7, 22.8, 0.5, 6.4),
    "kidney beans": (127, 8.7, 22.8, 0.5, 6.4),
    "black beans": (132, 8.9, 23.7, 0.5, 8.7),
    "edamame": (121, 11.9, 8.9, 5.2, 5.2),
    "sprouts": (30, 3.0, 5.9, 0.2, 1.8),
    "lentils": (116, 9.0, 20.1, 0.4, 7.9),
    # Dairy & cheese
    "paneer": (265, 18.3, 3.6, 20.8, 0.0),
    "cottage cheese": (265, 18.3, 3.6, 20.8, 0.0),
    "ghee": (897, 0.3, 0.0, 99.5, 0.0),
    "clarified butter": (897, 0.3, 0.0, 99.5, 0.0),
    "butter": (717, 0.9, 0.1, 81.1, 0.0),
    "cream": (340, 2.1, 2.8, 36.1, 0.0),
    "malai": (340, 2.1, 2.8, 36.1, 0.0),
    "milk": (62, 3.2, 4.8, 3.3, 0.0),
    "curd": (60, 3.1, 4.4, 3.4, 0.0),
    "yogurt": (61, 3.5, 4.7, 3.3, 0.0),
    "greek yogurt": (97, 9.0, 3.9, 5.0, 0.0),
    "buttermilk": (40, 3.3, 4.8, 0.9, 0.0),
    "burrata": (280, 17.5, 2.5, 22.0, 0.0),
    "mozzarella": (280, 22.0, 2.2, 20.0, 0.0),
    "parmesan": (431, 38.0, 4.1, 29.0, 0.0),
    "cheddar": (403, 25.0, 1.3, 33.0, 0.0),
    "feta": (264, 14.2, 4.1, 21.3, 0.0),
    "cheese": (300, 21.0, 2.5, 23.0, 0.0),
    "khoya": (389, 14.6, 20.5, 27.6, 0.0),
    "whey": (380, 75.0, 8.0, 4.5, 0.0),
    # Plant proteins & dairy alternatives
    "tofu": (144, 15.8, 3.9, 8.7, 2.3),
    "tempeh": (192, 20.3, 7.6, 10.8, 5.0),
    "soy sauce": (53, 8.1, 4.9, 0.6, 0.8),
    "soy": (173, 16.6, 9.9, 9.0, 6.0),
    "coconut milk": (197, 2.0, 2.8, 21.3, 0.0),
    "coconut cream": (330, 3.6, 6.6, 34.7, 2.2),
    "almond milk": (17, 0.6, 0.6, 1.5, 0.3),
    "oat milk": (48, 1.0, 7.0, 1.5, 0.8),
    "coconut": (354, 3.3, 15.2, 33.5, 9.0),
    # Eggs, meat, poultry
    "egg white": (52, 10.9, 0.7, 0.2, 0.0),
    "egg yolk": (322, 15.9, 3.6, 26.5, 0.0),
    "egg": (155, 12.6, 1.1, 10.6, 0.0),
    "chicken breast": (165, 31.0, 0.0, 3.6, 0.0),
    "chicken": (195, 27.0, 0.0, 9.3, 0.0),
    "mutton": (258, 25.0, 0.0, 17.0, 0.0),
    "lamb": (258, 25.0, 0.0, 17.0, 0.0),
    "beef": (250, 26.0, 0.0, 15.0, 0.0),
    "pork": (242, 27.0, 0.0, 14.0, 0.0),
    "bacon": (541, 37.0, 1.4, 42.0, 0.0),
    "turkey": (189, 29.0, 0.0, 7.0, 0.0),
    # Seafood & shellfish
    "prawn": (99, 24.0, 0.2, 0.3, 0.0),
    "shrimp": (99, 24.0, 0.2, 0.3, 0.0),
    "crab": (97, 19.0, 0.0, 1.5, 0.0),
    "lobster": (89, 19.0, 0.0, 0.9, 0.0),
    "squid": (92, 15.6, 3.1, 1.4, 0.0),
    "calamari": (92, 15.6, 3.1, 1.4, 0.0),
    "salmon": (208, 20.4, 0.0, 13.4, 0.0),
    "tuna": (144, 23.3, 0.0, 4.9, 0.0),
    "seer fish": (126, 20.0, 0.0, 4.8, 0.0),
    "pomfret": (118, 19.5, 0.0, 4.2, 0.0),
    "king fish": (126, 20.0, 0.0, 4.8, 0.0),
    "fish": (136, 20.5, 0.0, 5.6, 0.0),
    # Nuts, seeds & nut butters
    "peanut butter": (588, 25.1, 20.0, 50.4, 6.0),
    "peanut": (567, 25.8, 16.1, 49.2, 8.5),
    "groundnut": (567, 25.8, 16.1, 49.2, 8.5),
    "cashew": (553, 18.2, 30.2, 43.9, 3.3),
    "almond": (579, 21.2, 21.6, 49.9, 12.5),
    "pistachio": (560, 20.2, 27.2, 45.3, 10.6),
    "walnut": (654, 15.2, 13.7, 65.2, 6.7),
    "pecan": (691, 9.2, 13.9, 72.0, 9.6),
    "hazelnut": (628, 15.0, 16.7, 60.8, 9.7),
    "sesame": (573, 17.7, 23.5, 49.7, 11.8),
    "tahini": (595, 17.0, 21.2, 53.8, 9.3),
    "mustard seed": (508, 26.1, 28.1, 36.2, 12.2),
    "flax": (534, 18.3, 28.9, 42.2, 27.3),
    "chia": (486, 16.5, 42.1, 30.7, 34.4),
    "pumpkin seed": (559, 30.2, 10.7, 49.1, 6.0),
    # Oils & fats
    "olive oil": (884, 0.0, 0.0, 100.0, 0.0),
    "coconut oil": (862, 0.0, 0.0, 100.0, 0.0),
    "mustard oil": (884, 0.0, 0.0, 100.0, 0.0),
    "sesame oil": (884, 0.0, 0.0, 100.0, 0.0),
    "sunflower oil": (884, 0.0, 0.0, 100.0, 0.0),
    "cooking oil": (884, 0.0, 0.0, 100.0, 0.0),
    "oil": (884, 0.0, 0.0, 100.0, 0.0),
    # Vegetables & greens
    "spinach": (23, 2.9, 3.6, 0.4, 2.2),
    "palak": (23, 2.9, 3.6, 0.4, 2.2),
    "potato": (77, 2.0, 17.5, 0.1, 2.2),
    "sweet potato": (86, 1.6, 20.1, 0.1, 3.0),
    "onion": (40, 1.1, 9.3, 0.1, 1.7),
    "shallot": (72, 2.5, 16.8, 0.1, 3.2),
    "tomato": (18, 0.9, 3.9, 0.2, 1.2),
    "cherry tomato": (18, 0.9, 3.9, 0.2, 1.2),
    "mushroom": (22, 3.1, 3.3, 0.3, 1.0),
    "broccoli": (34, 2.8, 6.6, 0.4, 2.6),
    "cauliflower": (25, 1.9, 5.0, 0.3, 2.0),
    "carrot": (41, 0.9, 9.6, 0.2, 2.8),
    "green peas": (81, 5.4, 14.5, 0.4, 5.7),
    "peas": (81, 5.4, 14.5, 0.4, 5.7),
    "beans": (31, 1.8, 7.0, 0.1, 2.7),
    "capsicum": (26, 0.9, 6.0, 0.2, 1.7),
    "bell pepper": (26, 0.9, 6.0, 0.2, 1.7),
    "sweet corn": (86, 3.3, 18.7, 1.4, 2.0),
    "corn": (86, 3.3, 18.7, 1.4, 2.0),
    "avocado": (160, 2.0, 8.5, 14.7, 6.7),
    "eggplant": (25, 1.0, 5.9, 0.2, 3.0),
    "brinjal": (25, 1.0, 5.9, 0.2, 3.0),
    "okra": (33, 1.9, 7.5, 0.2, 3.2),
    "bhindi": (33, 1.9, 7.5, 0.2, 3.2),
    "cabbage": (25, 1.3, 5.8, 0.1, 2.5),
    "zucchini": (17, 1.2, 3.1, 0.3, 1.0),
    "cucumber": (15, 0.7, 3.6, 0.1, 0.5),
    "beetroot": (43, 1.6, 9.6, 0.2, 2.8),
    "pumpkin": (26, 1.0, 6.5, 0.1, 0.5),
    "butternut": (45, 1.0, 11.7, 0.1, 2.0),
    "lettuce": (15, 1.4, 2.9, 0.2, 1.3),
    "drumstick": (37, 2.1, 8.5, 0.2, 3.2),
    # Aromatics, herbs, spices, condiments, sweeteners
    "garlic": (149, 6.4, 33.1, 0.5, 2.1),
    "ginger": (80, 1.8, 17.8, 0.8, 2.0),
    "green chilli": (40, 2.0, 8.8, 0.2, 1.5),
    "chili": (40, 2.0, 8.8, 0.2, 1.5),
    "curry leaves": (108, 6.1, 18.7, 1.0, 6.4),
    "coriander": (23, 2.1, 3.7, 0.5, 2.8),
    "cilantro": (23, 2.1, 3.7, 0.5, 2.8),
    "mint": (44, 3.3, 8.4, 0.7, 6.8),
    "basil": (23, 3.2, 2.7, 0.6, 1.6),
    "turmeric": (312, 9.7, 67.1, 3.3, 22.7),
    "cumin": (375, 17.8, 44.2, 22.3, 10.5),
    "black pepper": (251, 10.4, 64.0, 3.3, 25.3),
    "garam masala": (320, 12.0, 52.0, 9.0, 18.0),
    "podi": (370, 19.5, 48.0, 11.0, 13.0),
    "masala": (310, 11.0, 50.0, 8.0, 15.0),
    "tamarind": (239, 2.8, 62.5, 0.6, 5.1),
    "lemon": (29, 1.1, 9.3, 0.3, 2.8),
    "lime": (30, 0.7, 10.5, 0.2, 2.8),
    "pineapple": (50, 0.5, 13.1, 0.1, 1.4),
    "mango": (60, 0.8, 15.0, 0.4, 1.6),
    "banana": (89, 1.1, 22.8, 0.3, 2.6),
    "jaggery": (383, 0.4, 98.0, 0.1, 0.0),
    "sugar": (387, 0.0, 100.0, 0.0, 0.0),
    "honey": (304, 0.3, 82.4, 0.0, 0.2),
    "cocoa": (228, 19.6, 57.9, 13.7, 33.2),
    "dark chocolate": (546, 4.9, 61.2, 31.3, 7.0),
    "chocolate": (540, 6.0, 59.0, 31.0, 5.0),
    "coffee": (2, 0.1, 0.0, 0.0, 0.0),
    "salt": (0, 0.0, 0.0, 0.0, 0.0),
    "water": (0, 0.0, 0.0, 0.0, 0.0),
    "saffron": (310, 11.4, 65.4, 5.9, 3.9),
    "cardamom": (311, 10.8, 68.5, 6.7, 28.0),
}

_ONLINE_CACHE: dict[str, dict[str, Any] | None] = {}

_COUNT_UNIT_GRAMS: dict[str, float] = {
    "egg": 50.0,
    "clove": 4.0,
    "pod": 0.5,
    "slice": 25.0,
    "sprig": 5.0,
    "handful": 18.0,
    "pinch": 1.5,
    "dash": 1.0,
    "leaf": 1.5,
    "leaves": 1.5,
    "stick": 5.0,
    "stalk": 25.0,
    "bunch": 35.0,
    "piece": 30.0,
    "pc": 30.0,
    "pcs": 30.0,
    "no": 35.0,
    "nos": 35.0,
}

_VOLUME_UNIT_ML: dict[str, float] = {
    "ml": 1.0,
    "l": 1000.0,
    "ltr": 1000.0,
    "liter": 1000.0,
    "litre": 1000.0,
    "tbsp": 15.0,
    "tablespoon": 15.0,
    "tsp": 5.0,
    "teaspoon": 5.0,
    "cup": 240.0,
    "katori": 150.0,
    "ladle": 60.0,
}


def _parse_number(raw: str) -> float:
    raw = raw.strip()
    if " " in raw and "/" in raw:
        parts = raw.split(None, 1)
        try:
            whole = float(parts[0])
            num, den = parts[1].split("/", 1)
            return whole + (float(num) / float(den))
        except (ValueError, ZeroDivisionError):
            pass
    if "/" in raw:
        try:
            num, den = raw.split("/", 1)
            return float(num) / float(den)
        except (ValueError, ZeroDivisionError):
            pass
    try:
        return float(raw)
    except ValueError:
        return 1.0


def parse_quantity_to_grams(ingredient_name: str, quantity_str: str) -> float:
    """Convert a human-readable culinary quantity string into estimated grams."""
    q = (quantity_str or "").strip().lower()
    name_l = (ingredient_name or "").strip().lower()
    if not q:
        return 30.0
    if any(phrase in q for phrase in ("to taste", "as needed", "for garnish", "pinch")):
        return 1.5 if "pinch" in q or "taste" in q else 5.0

    # Range like "100-120 g" -> midpoint
    range_match = re.search(
        r"(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)\s*([a-z]+)?", q
    )
    if range_match:
        low = float(range_match.group(1))
        high = float(range_match.group(2))
        amount = (low + high) / 2.0
        unit = (range_match.group(3) or "").strip()
    else:
        single_match = re.search(
            r"(\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)\s*([a-z]+)?", q
        )
        if not single_match:
            if "handful" in q:
                return 18.0
            if "sprig" in q:
                return 5.0
            return 30.0
        amount = _parse_number(single_match.group(1))
        unit = (single_match.group(2) or "").strip()

    # Metric weights
    if unit in ("g", "gm", "gms", "gram", "grams"):
        return round(max(0.5, amount), 1)
    if unit in ("kg", "kgs", "kilogram", "kilograms"):
        return round(max(1.0, amount * 1000.0), 1)
    if unit in ("mg",):
        return round(max(0.1, amount / 1000.0), 2)
    if unit in ("oz", "ounce", "ounces"):
        return round(max(1.0, amount * 28.35), 1)
    if unit in ("lb", "lbs", "pound", "pounds"):
        return round(max(1.0, amount * 453.6), 1)

    # Volumes with density heuristic
    if unit in _VOLUME_UNIT_ML:
        ml = amount * _VOLUME_UNIT_ML[unit]
        if any(k in name_l for k in ("oil", "ghee", "butter")):
            density = 0.91
        elif any(k in name_l for k in ("flour", "atta", "maida", "rava", "ragi", "besan", "oats", "sugar", "podi", "powder")):
            density = 0.55
        elif any(k in name_l for k in ("spice", "masala", "turmeric", "cumin", "pepper", "salt")):
            density = 0.45
        else:
            density = 1.0
        return round(max(0.5, ml * density), 1)

    # Count / piece units
    if unit in _COUNT_UNIT_GRAMS:
        base = _COUNT_UNIT_GRAMS[unit]
        if unit in ("pc", "pcs", "piece", "no", "nos"):
            if "egg" in name_l:
                base = 50.0
            elif "potato" in name_l or "onion" in name_l or "tomato" in name_l:
                base = 90.0
            elif "chilli" in name_l or "chili" in name_l:
                base = 6.0
            elif "clove" in name_l or "garlic" in name_l:
                base = 4.0
        return round(max(0.5, amount * base), 1)

    # Unitless count (e.g. "2" for "Egg")
    if "egg" in name_l:
        return round(max(10.0, amount * 50.0), 1)
    if "garlic" in name_l or "clove" in name_l:
        return round(max(1.0, amount * 4.0), 1)
    if "curry" in name_l or "leaf" in name_l:
        return round(max(1.0, amount * 1.5), 1)
    return round(max(1.0, amount * 30.0), 1)


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", (text or "").lower()))


def classify_ingredient_safety(name: str) -> dict[str, Any]:
    """Deterministically classify FSSAI diet class & allergens avoiding substring false positives."""
    l = (name or "").strip().lower()
    tokens = _tokenize(l)

    allergens: set[str] = set()
    diet_class = "vegan"
    contains_gluten = False

    # 1. Shellfish (non-veg)
    if tokens & {"prawn", "prawns", "shrimp", "shrimps", "crab", "lobster", "squid", "calamari", "mussel", "mussels", "oyster", "clam", "shellfish"}:
        allergens.add("Shellfish")
        diet_class = "non_veg"

    # 2. Fish / Seafood (non-veg)
    if tokens & {"fish", "salmon", "tuna", "seer", "pomfret", "mackerel", "sardine", "anchovy", "cod", "rohu", "hilsa", "basa"}:
        allergens.add("Seafood")
        diet_class = "non_veg"

    # 3. Meat / Poultry (non-veg)
    if tokens & {"chicken", "mutton", "lamb", "beef", "pork", "bacon", "ham", "sausage", "turkey", "duck", "goat", "keema", "meat", "gelatin"}:
        diet_class = "non_veg"

    # 4. Eggs (avoid false positive on eggplant / eggfruit)
    if (tokens & {"egg", "eggs", "mayonnaise", "mayo", "omelette", "meringue"}) and "eggplant" not in tokens:
        allergens.add("Eggs")
        if diet_class != "non_veg":
            diet_class = "egg"

    # 5. Peanuts / Groundnuts (plant-based, NOT dairy even for "peanut butter")
    has_peanut = bool(tokens & {"peanut", "peanuts", "groundnut", "groundnuts", "moongphali"})
    if has_peanut:
        allergens.add("Peanuts")

    # 6. Tree Nuts (avoid false positive on coconut / butternut / nutmeg)
    tree_nut_tokens = tokens & {"cashew", "cashews", "kaju", "almond", "almonds", "badam", "walnut", "walnuts", "pistachio", "pistachios", "pista", "hazelnut", "hazelnuts", "pecan", "pecans", "macadamia", "pine", "brazi"}
    if tree_nut_tokens:
        allergens.add("Tree Nuts")

    # 7. Dairy (exclude plant milks/creams and nut/vegetable butters)
    is_plant_milk_or_cream = (
        "coconut milk" in l
        or "coconut cream" in l
        or "almond milk" in l
        or "oat milk" in l
        or "soy milk" in l
        or "soya milk" in l
        or "rice milk" in l
        or "cashew cream" in l
    )
    is_non_dairy_butter = (
        "peanut butter" in l
        or "almond butter" in l
        or "cashew butter" in l
        or "cocoa butter" in l
        or "shea butter" in l
        or "butternut" in l
    )
    dairy_tokens = tokens & {
        "milk", "ghee", "butter", "cream", "malai", "paneer", "curd", "dahi",
        "yogurt", "yoghurt", "buttermilk", "cheese", "mozzarella", "burrata",
        "parmesan", "cheddar", "feta", "ricotta", "mascarpone", "khoya",
        "mawa", "whey", "casein", "lactose", "benne",
    }
    if dairy_tokens and not is_plant_milk_or_cream and not is_non_dairy_butter:
        allergens.add("Dairy")
        if diet_class == "vegan":
            diet_class = "dairy_veg"

    # 8. Honey (vegetarian, not strictly vegan)
    if "honey" in tokens and diet_class == "vegan":
        diet_class = "honey_veg"

    # 9. Gluten
    if tokens & {"wheat", "atta", "maida", "semolina", "rava", "sooji", "barley", "rye", "sourdough", "bread", "pasta", "noodles", "vermicelli", "seitan", "couscous", "flour"}:
        # Exclude explicitly gluten-free flours
        if not (tokens & {"ragi", "rice", "besan", "gram", "corn", "millet", "buckwheat", "almond", "coconut", "jowar", "bajra"}):
            allergens.add("Gluten")
            contains_gluten = True
    if "soy sauce" in l or "soya sauce" in l:
        allergens.add("Gluten")
        contains_gluten = True

    # 10. Soy
    if tokens & {"soy", "soya", "tofu", "tempeh", "edamame", "miso"}:
        allergens.add("Soy")

    # 11. Sesame
    if tokens & {"sesame", "til", "tahini"}:
        allergens.add("Sesame")

    # 12. Mustard
    if tokens & {"mustard", "rai", "sarson"}:
        allergens.add("Mustard")

    return {
        "diet_class": diet_class,
        "allergen_groups": sorted(allergens),
        "contains_gluten": contains_gluten,
    }


def _lookup_local_nutrition(name: str) -> tuple[float, float, float, float, float, str] | None:
    l = (name or "").strip().lower()
    if l in _CULINARY_DB:
        k, p, c, f, fi = _CULINARY_DB[l]
        return (k, p, c, f, fi, "IFCT & USDA Culinary Reference")

    # Prefer longest phrase match inside ingredient name (e.g. "peanut butter" before "butter")
    for key in sorted(_CULINARY_DB.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", l):
            k, p, c, f, fi = _CULINARY_DB[key]
            return (k, p, c, f, fi, "IFCT & USDA Culinary Reference")

    return None


def fetch_online_nutrition_per_100g(ingredient_name: str) -> dict[str, Any] | None:
    """Query USDA FoodData Central / OpenFoodFacts with short timeout and in-memory cache."""
    if os.getenv("TWIGGY_DISABLE_ONLINE_NUTRITION") == "1":
        return None
    cache_key = ingredient_name.strip().lower()
    if cache_key in _ONLINE_CACHE:
        return _ONLINE_CACHE[cache_key]

    result: dict[str, Any] | None = None
    api_key = os.getenv("USDA_FDC_API_KEY", "DEMO_KEY")

    try:
        with httpx.Client(timeout=2.0) as client:
            # 1. USDA FoodData Central
            try:
                resp = client.get(
                    "https://api.nal.usda.gov/fdc/v1/foods/search",
                    params={"query": ingredient_name, "pageSize": 3, "api_key": api_key},
                )
                if resp.status_code == 200:
                    foods = resp.json().get("foods") or []
                    for food in foods:
                        nutrients = {
                            str(n.get("nutrientNumber") or n.get("nutrientId") or ""): float(
                                n.get("value") or 0.0
                            )
                            for n in (food.get("foodNutrients") or [])
                            if n.get("value") is not None
                        }
                        kcal = nutrients.get("208") or nutrients.get("1008")
                        if kcal is not None and kcal >= 0:
                            result = {
                                "kcal": kcal,
                                "protein_g": nutrients.get("203") or nutrients.get("1003") or 0.0,
                                "carbs_g": nutrients.get("205") or nutrients.get("1005") or 0.0,
                                "fat_g": nutrients.get("204") or nutrients.get("1004") or 0.0,
                                "fiber_g": nutrients.get("291") or nutrients.get("1079") or 0.0,
                                "source": "Online Agent · USDA FoodData Central",
                            }
                            break
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                pass

            # 2. Fallback to OpenFoodFacts
            if result is None:
                try:
                    resp = client.get(
                        "https://world.openfoodfacts.org/cgi/search.pl",
                        params={
                            "search_terms": ingredient_name,
                            "search_simple": 1,
                            "action": "process",
                            "json": 1,
                            "page_size": 3,
                        },
                    )
                    if resp.status_code == 200:
                        products = resp.json().get("products") or []
                        for prod in products:
                            nut = prod.get("nutriments") or {}
                            kcal = nut.get("energy-kcal_100g")
                            if kcal is not None:
                                result = {
                                    "kcal": float(kcal),
                                    "protein_g": float(nut.get("proteins_100g") or 0.0),
                                    "carbs_g": float(nut.get("carbohydrates_100g") or 0.0),
                                    "fat_g": float(nut.get("fat_100g") or 0.0),
                                    "fiber_g": float(nut.get("fiber_100g") or 0.0),
                                    "source": "Online Agent · OpenFoodFacts",
                                }
                                break
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    pass
    except Exception:
        result = None

    _ONLINE_CACHE[cache_key] = result
    return result


def analyze_dish_ingredients(
    dish_name: str,
    ingredients: list[IngredientInput],
    *,
    allow_online: bool = True,
    prefer_online: bool = False,
) -> NutritionAnalysisResult:
    """Calculate macros, serving weight, FSSAI veg classification, dietary tags & allergens."""
    analyzed: list[AnalyzedIngredient] = []
    sources_used: set[str] = set()
    all_allergens: set[str] = set()
    any_non_veg = False
    any_egg = False
    any_dairy_or_honey = False
    any_gluten = False
    any_nuts = False

    total_kcal = 0.0
    total_protein = 0.0
    total_carbs = 0.0
    total_fat = 0.0
    total_fiber = 0.0
    total_grams = 0.0

    for idx, item in enumerate(ingredients):
        grams = parse_quantity_to_grams(item.name, item.quantity)
        safety = classify_ingredient_safety(item.name)
        diet_class = safety["diet_class"]
        ing_allergens = safety["allergen_groups"]

        if diet_class == "non_veg":
            any_non_veg = True
        elif diet_class == "egg":
            any_egg = True
        elif diet_class in ("dairy_veg", "honey_veg"):
            any_dairy_or_honey = True
        if safety["contains_gluten"]:
            any_gluten = True
        if "Peanuts" in ing_allergens or "Tree Nuts" in ing_allergens:
            any_nuts = True
        all_allergens.update(ing_allergens)

        profile: dict[str, Any] | None = None
        if prefer_online and allow_online:
            profile = fetch_online_nutrition_per_100g(item.name)

        if profile is None:
            local = _lookup_local_nutrition(item.name)
            if local is not None:
                profile = {
                    "kcal": local[0],
                    "protein_g": local[1],
                    "carbs_g": local[2],
                    "fat_g": local[3],
                    "fiber_g": local[4],
                    "source": local[5],
                }
            elif allow_online and not prefer_online:
                profile = fetch_online_nutrition_per_100g(item.name)

        if profile is None:
            # Conservative fallback heuristic for unknown whole-food ingredients
            profile = {
                "kcal": 120.0,
                "protein_g": 4.0,
                "carbs_g": 18.0,
                "fat_g": 3.5,
                "fiber_g": 2.5,
                "source": "AI Agent · Category Heuristic Estimate",
            }

        factor = grams / 100.0
        kcal = round(profile["kcal"] * factor)
        prot = round(profile["protein_g"] * factor, 1)
        carbs = round(profile["carbs_g"] * factor, 1)
        fat = round(profile["fat_g"] * factor, 1)
        fiber = round(profile["fiber_g"] * factor, 1)

        total_kcal += kcal
        total_protein += prot
        total_carbs += carbs
        total_fat += fat
        total_fiber += fiber
        total_grams += grams
        sources_used.add(profile["source"])

        note = item.note.strip()
        if not note:
            role = "Primary base" if idx == 0 else "Measured ingredient"
            note = f"~{int(round(grams))} g · {role}"

        analyzed.append(
            AnalyzedIngredient(
                name=item.name.strip(),
                quantity=item.quantity.strip(),
                note=note,
                grams_estimated=round(grams, 1),
                calories=kcal,
                protein_g=prot,
                carbs_g=carbs,
                fat_g=fat,
                fiber_g=fiber,
                is_allergen=bool(ing_allergens),
                allergen_groups=ing_allergens,
                diet_class=diet_class,
                source=profile["source"],
            )
        )

    final_kcal = int(round(total_kcal))
    final_protein = int(round(total_protein))
    final_carbs = int(round(total_carbs))
    final_fat = int(round(total_fat))
    final_fiber = int(round(total_fiber))
    serving_g = max(1, int(round(total_grams)))

    if any_non_veg:
        is_veg = False
        classification = "Non-Vegetarian"
    elif any_egg:
        is_veg = False
        classification = "Eggetarian"
    elif any_dairy_or_honey:
        is_veg = True
        classification = "Vegetarian"
    else:
        is_veg = True
        classification = "Vegan"

    tags: list[str] = [classification]
    if final_protein >= 18 or (final_protein >= 10 and (final_protein * 4) >= 0.22 * max(final_kcal, 1)):
        tags.append("High-Protein")
    if not any_gluten:
        tags.append("Gluten-Free")
    if "Dairy" not in all_allergens:
        tags.append("Dairy-Free")
    if not any_nuts:
        tags.append("Nut-Free")
    if final_fiber >= 6:
        tags.append("High-Fiber")
    if final_carbs <= 18 and final_kcal >= 100:
        tags.append("Low-Carb")

    if len(sources_used) == 1:
        source_summary = f"AI Agent · {next(iter(sources_used))}"
    elif any("Online Agent" in s for s in sources_used):
        source_summary = "AI Agent · Online DB + IFCT/USDA Culinary Reference"
    else:
        source_summary = "AI Agent · IFCT & USDA Culinary Reference"

    top_names = [a.name for a in analyzed[:3]]
    suggested_desc = (
        f"Prepared with {', '.join(top_names)}."
        if top_names
        else f"Freshly prepared {dish_name}."
    )

    return NutritionAnalysisResult(
        calories=final_kcal,
        protein_g=final_protein,
        carbs_g=final_carbs,
        fat_g=final_fat,
        fiber_g=final_fiber,
        serving_weight_g=serving_g,
        is_veg=is_veg,
        dietary_classification=classification,
        dietary_tags=tags,
        allergens=sorted(all_allergens),
        ingredients=analyzed,
        nutrition_source=source_summary,
        suggested_description=suggested_desc,
    )


def derive_dietary_tags_for_existing_dish(
    *,
    is_veg: bool,
    allergens: list[str],
    ingredients: list[dict[str, Any]],
    calories: int,
    protein_g: int,
    carbs_g: int,
    fiber_g: int = 3,
) -> list[str]:
    """Backfill dietary tags deterministically for existing seeded dishes."""
    allergen_set = {a.strip().lower() for a in allergens}
    names_safety = [classify_ingredient_safety(str(i.get("name", ""))) for i in ingredients]

    has_egg = any(s["diet_class"] == "egg" for s in names_safety) or "eggs" in allergen_set
    has_non_veg = any(s["diet_class"] == "non_veg" for s in names_safety) or not is_veg
    has_dairy = any("Dairy" in s["allergen_groups"] for s in names_safety) or "dairy" in allergen_set
    has_gluten = any(s["contains_gluten"] for s in names_safety) or "gluten" in allergen_set
    has_nuts = (
        any(("Peanuts" in s["allergen_groups"] or "Tree Nuts" in s["allergen_groups"]) for s in names_safety)
        or "peanuts" in allergen_set
        or "tree nuts" in allergen_set
        or "nuts" in allergen_set
    )
    has_honey = any(s["diet_class"] == "honey_veg" for s in names_safety)

    if has_non_veg and not has_egg:
        primary = "Non-Vegetarian"
    elif has_non_veg and has_egg:
        primary = "Non-Vegetarian"
    elif has_egg:
        primary = "Eggetarian"
    elif has_dairy or has_honey:
        primary = "Vegetarian"
    else:
        primary = "Vegan"

    tags = [primary]
    if protein_g >= 18 or (protein_g >= 10 and (protein_g * 4) >= 0.22 * max(calories, 1)):
        tags.append("High-Protein")
    if not has_gluten:
        tags.append("Gluten-Free")
    if not has_dairy:
        tags.append("Dairy-Free")
    if not has_nuts:
        tags.append("Nut-Free")
    if fiber_g >= 6:
        tags.append("High-Fiber")
    if carbs_g <= 18 and calories >= 100:
        tags.append("Low-Carb")
    return tags
