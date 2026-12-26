"""Idempotent seed data for Twiggy's customer workflow.

Seeds 7 diverse Bengaluru restaurants, 42+ dishes (every dish carries a complete
ingredient breakdown with quantities, culinary notes, and allergen highlights),
internal delivery partner records (never exposed as a directory), and one optional
demo CUSTOMER account (arjun@twiggy.local / TwiggyPass123!) for real login testing.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

from app.core.security import hash_password, verify_password
from app.database.db import get_connection
from app.modules.restaurants.nutrition_agent import derive_dietary_tags_for_existing_dish
from app.modules.restaurants.portal_service import (
    ensure_business_day,
    get_ist_business_date,
)

DEMO_CUSTOMER_ID = "11111111-1111-4111-8111-111111111111"
DEMO_CUSTOMER_EMAIL = "arjun@twiggy.local"
DEMO_CUSTOMER_PASSWORD = "TwiggyPass123!"

DEMO_OWNER_ID = "22222222-2222-4222-8222-222222222222"
DEMO_OWNER_EMAIL = "owner.dakshin@twiggy.local"
DEMO_OWNER_PASSWORD = "TwiggyPass123!"

DEMO_HANDLER_1_ID = "33333333-3333-4333-8333-333333333333"
DEMO_HANDLER_1_EMAIL = "handler.kiran@twiggy.local"
DEMO_HANDLER_1_PASSWORD = "TwiggyPass123!"

DEMO_HANDLER_2_ID = "44444444-4444-4444-8444-444444444444"
DEMO_HANDLER_2_EMAIL = "handler.divya@twiggy.local"
DEMO_HANDLER_2_PASSWORD = "TwiggyPass123!"

DEMO_SEED_CUSTOMER_ID = "55555555-5555-4555-8555-555555555555"
DEMO_SEED_CUSTOMER_EMAIL = "kavya.seed@twiggy.local"

DEMO_ADMIN_ID = "88888888-8888-4888-8888-888888888888"
DEMO_ADMIN_EMAIL = "admin@twiggy.local"
DEMO_ADMIN_PASSWORD = "TwiggyPass123!"

DEMO_CRM_MANAGER_ID = "99999999-9999-4999-8999-999999999901"
DEMO_CRM_MANAGER_EMAIL = "crm.manager@twiggy.local"
DEMO_CRM_AGENT_1_ID = "99999999-9999-4999-8999-999999999902"
DEMO_CRM_AGENT_1_EMAIL = "crm.agent1@twiggy.local"
DEMO_CRM_AGENT_2_ID = "99999999-9999-4999-8999-999999999903"
DEMO_CRM_AGENT_2_EMAIL = "crm.agent2@twiggy.local"

SEED_RESTAURANT_ID = "rest-vidyarthi-tiffin"


def get_demo_password() -> str:
    """Return deployment TWIGGY_DEMO_PASSWORD when set, else default local demo password."""
    return os.getenv("TWIGGY_DEMO_PASSWORD", "").strip() or DEMO_CUSTOMER_PASSWORD


EXTRA_RESTAURANT_HANDLERS = [
    ("66666666-6666-4666-8666-666666666701", "handler.deccan@twiggy.local", "Suresh Babu", "+91 98450 13001", "rest-deccan-dum", "Biryani & Dum Dispatch", "66666666-6666-4666-8666-666666666601"),
    ("66666666-6666-4666-8666-666666666702", "handler.hearth@twiggy.local", "Anjali Rao", "+91 98450 13002", "rest-hearth-crust", "Wood-Fired Oven & Packing", "66666666-6666-4666-8666-666666666602"),
]

EXTRA_RESTAURANT_OWNERS = [
    ("66666666-6666-4666-8666-666666666601", "owner.deccan@twiggy.local", "Imran Qureshi", "+91 98450 12001", "TwiggyPass123!", "rest-deccan-dum", "Owner · Dum Kitchen"),
    ("66666666-6666-4666-8666-666666666602", "owner.hearth@twiggy.local", "Neha Kulkarni", "+91 98450 12002", "TwiggyPass123!", "rest-hearth-crust", "Owner · Wood-Fired Oven"),
    ("66666666-6666-4666-8666-666666666603", "owner.botanical@twiggy.local", "Maya Deshpande", "+91 98450 12003", "TwiggyPass123!", "rest-botanical-bowls", "Owner · Harvest Kitchen"),
    ("66666666-6666-4666-8666-666666666604", "owner.copper@twiggy.local", "Vikram Malhotra", "+91 98450 12004", "TwiggyPass123!", "rest-copper-tandoor", "Owner · Tandoor Line"),
    ("66666666-6666-4666-8666-666666666605", "owner.malabar@twiggy.local", "Anitha Kurup", "+91 98450 12005", "TwiggyPass123!", "rest-malabar-coast", "Owner · Coastal Kitchen"),
    ("66666666-6666-4666-8666-666666666606", "owner.saffron@twiggy.local", "Kabir Sen", "+91 98450 12006", "TwiggyPass123!", "rest-saffron-crumb", "Owner · Bakehouse"),
]


def _ing(name: str, quantity: str, note: str, is_allergen: bool = False) -> dict[str, object]:
    return {
        "name": name,
        "quantity": quantity,
        "note": note,
        "is_allergen": is_allergen,
    }


DELIVERY_PARTNERS = [
    ("dp-001", "Karthik Nair", "Electric Scooter · KA-01-EV-4021"),
    ("dp-002", "Rohan Deshmukh", "EV Bike · KA-03-EV-8812"),
    ("dp-003", "Farhan Siddiqui", "City Scooter · KA-05-HM-2940"),
    ("dp-004", "Meera Krishnan", "Electric Scooter · KA-01-EV-7734"),
]

DELIVERY_PARTNER_ACCOUNTS = [
    (
        "dp-001",
        "77777777-7777-4777-8777-777777777701",
        "partner.karthik@twiggy.local",
        "Karthik Nair",
        "+91 98450 31001",
        "TwiggyPass123!",
        "Electric Scooter · KA-01-EV-4021",
        4.9,
        342,
        12.9742,
        77.6395,
    ),
    (
        "dp-002",
        "77777777-7777-4777-8777-777777777702",
        "partner.rohan@twiggy.local",
        "Rohan Deshmukh",
        "+91 98450 31002",
        "TwiggyPass123!",
        "EV Bike · KA-03-EV-8812",
        4.8,
        285,
        12.9720,
        77.6415,
    ),
    (
        "dp-003",
        "77777777-7777-4777-8777-777777777703",
        "partner.farhan@twiggy.local",
        "Farhan Siddiqui",
        "+91 98450 31003",
        "TwiggyPass123!",
        "City Scooter · KA-05-HM-2940",
        4.7,
        214,
        12.9685,
        77.6370,
    ),
    (
        "dp-004",
        "77777777-7777-4777-8777-777777777704",
        "partner.meera@twiggy.local",
        "Meera Krishnan",
        "+91 98450 31004",
        "TwiggyPass123!",
        "Electric Scooter · KA-01-EV-7734",
        4.9,
        196,
        12.9755,
        77.6402,
    ),
]

SEED_DELIVERY_TIPS = {
    "TWG-SEED-001": 20,
    "TWG-SEED-004": 30,
    "TWG-SEED-006": 15,
    "TWG-SEED-009": 25,
    "TWG-SEED-101": 20,
    "TWG-SEED-102": 15,
}

RESTAURANTS = [
    {
        "id": "rest-vidyarthi-tiffin",
        "name": "Dakshin Heritage Tiffin",
        "slug": "dakshin-heritage-tiffin",
        "cuisine_tags": ["South Indian", "Tiffin", "Filter Coffee"],
        "rating": 4.7,
        "rating_count": 2840,
        "delivery_time_mins": 21,
        "cost_for_two": 260,
        "distance_base_km": 1.1,
        "lat": 12.9749,
        "lng": 77.6387,
        "locality": "100 Feet Road, Indiranagar",
        "offer_text": "20% OFF up to ₹80 · HERB20",
        "is_pure_veg": True,
        "fssai_license": "11223344001021",
        "hero_theme": "vermilion-tiffin",
        "image_url": "/images/restaurants/rest-vidyarthi-tiffin.jpg",
    },
    {
        "id": "rest-deccan-dum",
        "name": "Deccan Charcoal Dum House",
        "slug": "deccan-charcoal-dum-house",
        "cuisine_tags": ["Biryani", "Hyderabadi", "Kebabs"],
        "rating": 4.5,
        "rating_count": 4120,
        "delivery_time_mins": 32,
        "cost_for_two": 540,
        "distance_base_km": 2.8,
        "lat": 12.9585,
        "lng": 77.6481,
        "locality": "HAL 2nd Stage, Indiranagar",
        "offer_text": "₹50 OFF above ₹199 · TWIGGY50",
        "is_pure_veg": False,
        "fssai_license": "11223344001189",
        "hero_theme": "amber-biryani",
        "image_url": "/images/restaurants/rest-deccan-dum.jpg",
    },
    {
        "id": "rest-hearth-crust",
        "name": "Hearth & Basil Wood-Fired",
        "slug": "hearth-basil-wood-fired",
        "cuisine_tags": ["Pizza", "Italian", "Sourdough"],
        "rating": 4.6,
        "rating_count": 1930,
        "delivery_time_mins": 29,
        "cost_for_two": 680,
        "distance_base_km": 2.1,
        "lat": 12.9792,
        "lng": 77.6408,
        "locality": "12th Main, Indiranagar",
        "offer_text": "Free Delivery on ₹299+ · FREEDEL",
        "is_pure_veg": False,
        "fssai_license": "11223344001254",
        "hero_theme": "terracotta-pizza",
        "image_url": "/images/restaurants/rest-hearth-crust.jpg",
    },
    {
        "id": "rest-botanical-bowls",
        "name": "Botanical Harvest Bowls",
        "slug": "botanical-harvest-bowls",
        "cuisine_tags": ["Healthy", "Salads", "High Protein"],
        "rating": 4.8,
        "rating_count": 1150,
        "delivery_time_mins": 19,
        "cost_for_two": 420,
        "distance_base_km": 0.9,
        "lat": 12.9710,
        "lng": 77.6419,
        "locality": "CMH Road, Indiranagar",
        "offer_text": "20% OFF · HERB20",
        "is_pure_veg": True,
        "fssai_license": "11223344001302",
        "hero_theme": "paprika-bowl",
        "image_url": "/images/restaurants/rest-botanical-bowls.jpg",
    },
    {
        "id": "rest-copper-tandoor",
        "name": "Copper Tandoor Kitchen",
        "slug": "copper-tandoor-kitchen",
        "cuisine_tags": ["North Indian", "Tandoor", "Curries"],
        "rating": 4.4,
        "rating_count": 3290,
        "delivery_time_mins": 34,
        "cost_for_two": 590,
        "distance_base_km": 3.4,
        "lat": 12.9532,
        "lng": 77.6305,
        "locality": "Domlur Layout",
        "offer_text": "₹50 OFF above ₹199 · TWIGGY50",
        "is_pure_veg": False,
        "fssai_license": "11223344001476",
        "hero_theme": "copper-tandoor",
        "image_url": "/images/restaurants/rest-copper-tandoor.jpg",
    },
    {
        "id": "rest-malabar-coast",
        "name": "Malabar Spice & Tide",
        "slug": "malabar-spice-tide",
        "cuisine_tags": ["Coastal", "Kerala", "Seafood"],
        "rating": 4.6,
        "rating_count": 1640,
        "delivery_time_mins": 38,
        "cost_for_two": 620,
        "distance_base_km": 4.1,
        "lat": 12.9395,
        "lng": 77.6248,
        "locality": "Koramangala 4th Block",
        "offer_text": "Free Delivery · FREEDEL",
        "is_pure_veg": False,
        "fssai_license": "11223344001598",
        "hero_theme": "kokum-coast",
        "image_url": "/images/restaurants/rest-malabar-coast.jpg",
    },
    {
        "id": "rest-saffron-crumb",
        "name": "Saffron & Cardamom Bakehouse",
        "slug": "saffron-cardamom-bakehouse",
        "cuisine_tags": ["Desserts", "Bakery", "Beverages"],
        "rating": 4.9,
        "rating_count": 880,
        "delivery_time_mins": 24,
        "cost_for_two": 340,
        "distance_base_km": 1.6,
        "lat": 12.9668,
        "lng": 77.6352,
        "locality": "Defence Colony, Indiranagar",
        "offer_text": "20% OFF · HERB20",
        "is_pure_veg": True,
        "fssai_license": "11223344001644",
        "hero_theme": "saffron-bakery",
        "image_url": "/images/restaurants/rest-saffron-crumb.jpg",
    },
]

MENU_ITEMS = [
    # 1. Dakshin Heritage Tiffin
    {
        "id": "dish-ghee-podi-dosa",
        "restaurant_id": "rest-vidyarthi-tiffin",
        "category": "Signature Dosas",
        "name": "Crispy Ghee Podi Roast Dosa",
        "description": "Fermented heirloom rice crepe seared in cultured A2 ghee with house-ground gun powder, paired with coconut chutney and sambar.",
        "price": 145,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MEDIUM",
        "calories": 410,
        "protein_g": 9,
        "carbs_g": 56,
        "fat_g": 17,
        "rating": 4.8,
        "rating_count": 940,
        "allergens": ["Dairy"],
        "ingredients": [
            _ing("Sona Masoori Rice Batter", "150 g", "14-hour naturally fermented"),
            _ing("Whole Urad Dal", "45 g", "Stone-ground for crisp lace edges"),
            _ing("Cultured A2 Cow Ghee", "18 g", "Slow-clarified for nutty aroma", True),
            _ing("Roasted Chana Dal Podi", "14 g", "Coarse spiced lentil gunpowder"),
            _ing("Byadgi Red Chillies", "6 g", "Mild fruity warmth & colour"),
            _ing("Curry Leaves", "2 g", "Freshly tempered into podi"),
            _ing("Cold-Pressed Sesame Oil", "5 ml", "Toasts spice blend evenly"),
            _ing("Fresh Grated Coconut", "55 g", "Side chutney base"),
            _ing("Rock Salt (Sendha Namak)", "3 g", "Balanced seasoning"),
        ],
    },
    {
        "id": "dish-benne-masala-dosa",
        "restaurant_id": "rest-vidyarthi-tiffin",
        "category": "Signature Dosas",
        "name": "Davangere Benne Masala Dosa",
        "description": "Golden thick-crisp dosa topped with white farm butter and mildly spiced potato palya.",
        "price": 165,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 495,
        "protein_g": 10,
        "carbs_g": 62,
        "fat_g": 23,
        "rating": 4.7,
        "rating_count": 620,
        "allergens": ["Dairy"],
        "ingredients": [
            _ing("Fermented Rice & Poha Batter", "175 g", "Fluffy interior with crisp base"),
            _ing("White Farm Butter (Benne)", "24 g", "Unrefined cultured butter", True),
            _ing("Yukon Potato Palya", "90 g", "Smashed lightly with mustard & green chilli"),
            _ing("Red Onions", "25 g", "Finely sliced for sweetness"),
            _ing("Roasted Green Chillies", "4 g", "Gentle bright heat"),
            _ing("Black Mustard Seeds", "2 g", "Popped in warm ghee"),
            _ing("Turmeric Root Powder", "1 g", "Earthy golden tint"),
            _ing("Fresh Coriander Leaves", "5 g", "Finishing garnish"),
        ],
    },
    {
        "id": "dish-thatte-idli",
        "restaurant_id": "rest-vidyarthi-tiffin",
        "category": "Steamed Classics",
        "name": "Podi Ghee Thatte Idli (2 pcs)",
        "description": "Pillow-soft wide steamed rice cakes brushed with warm ghee and toasted lentil podi.",
        "price": 115,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 320,
        "protein_g": 8,
        "carbs_g": 52,
        "fat_g": 9,
        "rating": 4.6,
        "rating_count": 410,
        "allergens": ["Dairy"],
        "ingredients": [
            _ing("Idli Rice", "120 g", "Soaked & steamed on muslin"),
            _ing("Husked Urad Dal", "40 g", "Aerated wet-grinder batter"),
            _ing("Sabudana (Tapioca Pearls)", "10 g", "Adds signature bounce"),
            _ing("Cultured Ghee", "10 g", "Drizzled hot before packing", True),
            _ing("House Gun Powder", "8 g", "Roasted dal & black pepper"),
            _ing("Sambar Vegetables", "70 g", "Drumstick, shallot & carrot stew"),
            _ing("Tamarind Pulp", "6 g", "Tangy depth in sambar"),
            _ing("Asafoetida (Hing)", "0.5 g", "Digestive aromatic spice"),
        ],
    },
    {
        "id": "dish-kesari-bath",
        "restaurant_id": "rest-vidyarthi-tiffin",
        "category": "Sweet & Beverages",
        "name": "Saffron Pineapple Kesari Bath",
        "description": "Warm roasted rava pudding steeped in Kashmiri saffron, ripe pineapple, and toasted cashews.",
        "price": 95,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 340,
        "protein_g": 5,
        "carbs_g": 48,
        "fat_g": 14,
        "rating": 4.8,
        "rating_count": 290,
        "allergens": ["Gluten", "Dairy", "Tree Nuts"],
        "ingredients": [
            _ing("Fine Semolina (Rava)", "65 g", "Slow-roasted in ghee", True),
            _ing("Cane Sugar", "45 g", "Dissolved in warm saffron water"),
            _ing("Ripe Vazhakulam Pineapple", "35 g", "Caramelised sweet-tart cubes"),
            _ing("Pure Cow Ghee", "18 g", "Silky rich finish", True),
            _ing("Kashmiri Saffron Strands", "0.1 g", "Infused in warm milk"),
            _ing("Roasted Cashew Halves", "12 g", "Crunchy golden topping", True),
            _ing("Green Cardamom Pods", "1 g", "Freshly crushed seeds"),
        ],
    },
    {
        "id": "dish-filter-coffee",
        "restaurant_id": "rest-vidyarthi-tiffin",
        "category": "Sweet & Beverages",
        "name": "Chikmagalur Degree Filter Coffee",
        "description": "Fresh brass-filter decoction frothed with farm milk and raw cane sugar (flask of 250ml).",
        "price": 75,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 140,
        "protein_g": 5,
        "carbs_g": 14,
        "fat_g": 7,
        "rating": 4.9,
        "rating_count": 780,
        "allergens": ["Dairy"],
        "ingredients": [
            _ing("80% Arabica Coffee Roast", "18 g", "Chikmagalur single-estate beans"),
            _ing("20% Roasted Chicory", "4.5 g", "Classic South Indian body"),
            _ing("Full-Cream Farm Milk", "190 ml", "Steamed & yard-poured", True),
            _ing("Unrefined Cane Sugar", "10 g", "Light caramel sweetness"),
            _ing("Filtered Spring Water", "55 ml", "First-press brass decoction"),
            _ing("Pinch of Cocoa Husk", "0.3 g", "Subtle aromatic finish"),
            _ing("Green Cardamom Dust", "0.1 g", "Optional micro-infusion"),
        ],
    },
    {
        "id": "dish-medu-vada",
        "restaurant_id": "rest-vidyarthi-tiffin",
        "category": "Steamed Classics",
        "name": "Crispy Pepper Medu Vada (2 pcs)",
        "description": "Savory urad lentil doughnuts studded with crushed black pepper, ginger, and curry leaves.",
        "price": 99,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MEDIUM",
        "calories": 310,
        "protein_g": 11,
        "carbs_g": 38,
        "fat_g": 13,
        "rating": 4.5,
        "rating_count": 350,
        "allergens": [],
        "ingredients": [
            _ing("Whole Urad Dal", "110 g", "Whipped airy with cold water"),
            _ing("Crushed Black Peppercorns", "3 g", "Bold warm crackle"),
            _ing("Fresh Ginger Root", "5 g", "Finely minced"),
            _ing("Curry Leaves", "3 g", "Hand-torn for aroma"),
            _ing("Rice Flour", "10 g", "Crisp golden crust"),
            _ing("Cold-Pressed Peanut Oil", "12 ml", "Absorbed during frying"),
            _ing("Coconut Chutney", "50 g", "Tempered with mustard & lentil"),
            _ing("Sea Salt", "2 g", "Evenly seasoned"),
        ],
    },
    # 2. Deccan Charcoal Dum House
    {
        "id": "dish-hyderabadi-chicken-biryani",
        "restaurant_id": "rest-deccan-dum",
        "category": "Dum Biryanis",
        "name": "Royal Kacchi Chicken Dum Biryani",
        "description": "Long-grain aged basmati layered with yogurt-marinated chicken, caramelized onions, mint, and saffron steam-sealed in a clay handi.",
        "price": 329,
        "is_veg": False,
        "is_bestseller": True,
        "spice_level": "MEDIUM",
        "calories": 720,
        "protein_g": 34,
        "carbs_g": 82,
        "fat_g": 27,
        "rating": 4.6,
        "rating_count": 1820,
        "allergens": ["Dairy"],
        "ingredients": [
            _ing("Aged Basmati Rice (2 Years)", "200 g", "Parboiled with whole spices"),
            _ing("Free-Range Chicken Thigh & Drum", "190 g", "Marinated 8 hours overnight"),
            _ing("Hung Curd (Yogurt)", "65 g", "Tenderizes chicken gently", True),
            _ing("Birista (Crispy Fried Onions)", "40 g", "Slow-golden shallots"),
            _ing("Kashmiri Saffron & Warm Milk", "15 ml", "Layered for floral aroma", True),
            _ing("Fresh Mint & Coriander", "18 g", "Bright herbal contrast"),
            _ing("Shahi Jeera & Black Cardamom", "4 g", "Whole royal garam masala"),
            _ing("Ginger-Garlic Paste", "16 g", "Stone-ground fresh"),
            _ing("Desi Cow Ghee", "16 g", "Sealed inside clay handi", True),
            _ing("Kewra Essence", "2 drops", "Traditional Hyderabadi finish"),
        ],
    },
    {
        "id": "dish-jackfruit-dum-biryani",
        "restaurant_id": "rest-deccan-dum",
        "category": "Dum Biryanis",
        "name": "Subz & Tender Jackfruit Dum Biryani",
        "description": "Young smoky jackfruit slow-cooked with saffron basmati, roasted cashews, and rose-water aromatics.",
        "price": 279,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MEDIUM",
        "calories": 610,
        "protein_g": 13,
        "carbs_g": 88,
        "fat_g": 21,
        "rating": 4.5,
        "rating_count": 640,
        "allergens": ["Dairy", "Tree Nuts"],
        "ingredients": [
            _ing("Aged Basmati Rice", "195 g", "Fluffy long individual grains"),
            _ing("Tender Young Jackfruit (Kathal)", "140 g", "Braised in saffron spices"),
            _ing("Caramelised Golden Onions", "38 g", "Deep sweet savouriness"),
            _ing("Toasted Cashew Nuts", "14 g", "Rich buttery crunch", True),
            _ing("Thick Yogurt Marinade", "55 g", "Velvety spice coating", True),
            _ing("Fresh Pudina (Mint)", "15 g", "Fragrant layered herb"),
            _ing("Star Anise & Mace", "3 g", "Warm aromatic notes"),
            _ing("Kewra & Saffron Infusion", "12 ml", "Delicate floral steam"),
            _ing("Pure Ghee", "14 g", "Rich dum finish", True),
        ],
    },
    {
        "id": "dish-mutton-zafrani-biryani",
        "restaurant_id": "rest-deccan-dum",
        "category": "Dum Biryanis",
        "name": "Nizami Mutton Zafrani Biryani",
        "description": "Bone-in tender goat braised on low charcoal with saffron, raw papaya, and fragrant deccan spices.",
        "price": 419,
        "is_veg": False,
        "is_bestseller": False,
        "spice_level": "HOT",
        "calories": 790,
        "protein_g": 38,
        "carbs_g": 78,
        "fat_g": 34,
        "rating": 4.7,
        "rating_count": 730,
        "allergens": ["Dairy"],
        "ingredients": [
            _ing("Bone-in Tender Mutton", "210 g", "Slow-braised 4 hours"),
            _ing("Extra-Long Basmati Rice", "200 g", "Soaked & layered"),
            _ing("Raw Papaya Paste", "12 g", "Natural tenderizer"),
            _ing("Kashmiri Saffron Milk", "18 ml", "Rich royal infusion", True),
            _ing("Crispy Fried Shallots", "45 g", "Layered between rice"),
            _ing("Green Chilli & Mint Paste", "18 g", "Vibrant spicy lift"),
            _ing("Cinnamon, Clove & Cardamom", "5 g", "Freshly cracked spice mix"),
            _ing("Cultured Ghee", "18 g", "Traditional dum richness", True),
        ],
    },
    {
        "id": "dish-chicken-65",
        "restaurant_id": "rest-deccan-dum",
        "category": "Charcoal Starters",
        "name": "Hyderabadi Curry-Leaf Chicken 65",
        "description": "Crisp spiced chicken morsels tossed in garlic, green chillies, yogurt glaze, and crackling curry leaves.",
        "price": 249,
        "is_veg": False,
        "is_bestseller": True,
        "spice_level": "HOT",
        "calories": 440,
        "protein_g": 28,
        "carbs_g": 22,
        "fat_g": 26,
        "rating": 4.5,
        "rating_count": 510,
        "allergens": ["Dairy", "Eggs"],
        "ingredients": [
            _ing("Boneless Chicken Breast", "180 g", "Cut into crisp bite cubes"),
            _ing("Fresh Curry Leaves", "8 g", "Flash-fried for aroma"),
            _ing("Slit Green Chillies", "10 g", "Bright fiery kick"),
            _ing("Crushed Garlic Cloves", "14 g", "Tossed in tempering"),
            _ing("Yogurt Glaze", "35 g", "Tangy red coating", True),
            _ing("Rice Flour & Egg White", "25 g", "Extra-crisp dredge", True),
            _ing("Kashmiri Chilli Powder", "6 g", "Deep crimson hue"),
            _ing("Lemon Juice", "8 ml", "Fresh zesty finish"),
        ],
    },
    {
        "id": "dish-mirchi-ka-salan",
        "restaurant_id": "rest-deccan-dum",
        "category": "Sides & Accompaniments",
        "name": "Roasted Peanut Mirchi ka Salan",
        "description": "Traditional tangy-nutty gravy with blistered mild green chillies, sesame, and coconut.",
        "price": 129,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MEDIUM",
        "calories": 290,
        "protein_g": 7,
        "carbs_g": 16,
        "fat_g": 22,
        "rating": 4.4,
        "rating_count": 215,
        "allergens": ["Peanuts", "Sesame"],
        "ingredients": [
            _ing("Mild Bhavnagari Chillies", "70 g", "Lightly blistered"),
            _ing("Roasted Peanuts", "35 g", "Ground velvety thick", True),
            _ing("White Sesame Seeds", "18 g", "Toasted aromatic nuttiness", True),
            _ing("Dry Coconut Flakes", "20 g", "Slow-simmered creaminess"),
            _ing("Aged Tamarind Extract", "18 ml", "Bright tart backbone"),
            _ing("Fenugreek & Kalonji Seeds", "3 g", "Classic Hyderabadi tadka"),
            _ing("Turmeric & Coriander", "4 g", "Earthy warmth"),
        ],
    },
    {
        "id": "dish-double-ka-meetha",
        "restaurant_id": "rest-deccan-dum",
        "category": "Desserts",
        "name": "Saffron Double ka Meetha",
        "description": "Ghee-toasted brioche soaked in cardamom rabri, saffron syrup, and roasted pistachios.",
        "price": 149,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 420,
        "protein_g": 8,
        "carbs_g": 54,
        "fat_g": 19,
        "rating": 4.6,
        "rating_count": 190,
        "allergens": ["Gluten", "Dairy", "Tree Nuts"],
        "ingredients": [
            _ing("Artisan Milk Bread", "75 g", "Ghee-toasted crisp", True),
            _ing("Reduced Milk Rabri", "90 ml", "Slow-simmered 2 hours", True),
            _ing("Pure Desi Ghee", "14 g", "Golden caramel edge", True),
            _ing("Saffron Sugar Syrup", "40 ml", "Cardamom & rose infused"),
            _ing("Slivered Pistachios", "10 g", "Emerald garnish", True),
            _ing("Toasted Almond Flakes", "8 g", "Crunchy aroma", True),
            _ing("Green Cardamom Powder", "0.5 g", "Floral warmth"),
        ],
    },
    # 3. Hearth & Basil Wood-Fired
    {
        "id": "dish-burrata-margherita",
        "restaurant_id": "rest-hearth-crust",
        "category": "Sourdough Pizzas",
        "name": "Burrata & San Marzano Margherita",
        "description": "48-hour fermented sourdough crust blistered in a wood oven with crushed San Marzano tomatoes, creamy burrata, and basil oil.",
        "price": 399,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 680,
        "protein_g": 26,
        "carbs_g": 78,
        "fat_g": 29,
        "rating": 4.8,
        "rating_count": 810,
        "allergens": ["Gluten", "Dairy"],
        "ingredients": [
            _ing("48h Sourdough Tipo 00 Flour", "240 g", "Wild starter airy cornicione", True),
            _ing("San Marzano DOP Tomatoes", "110 g", "Hand-crushed with sea salt"),
            _ing("Fresh Creamy Burrata", "100 g", "Placed whole post-bake", True),
            _ing("Fior di Latte Mozzarella", "75 g", "Melts into golden stretch", True),
            _ing("Sweet Genovese Basil", "10 g", "Fresh leaves & cold infusion"),
            _ing("Extra Virgin Olive Oil", "12 ml", "First cold press finish"),
            _ing("Flaky Sea Salt", "2 g", "Brings out tomato sweetness"),
            _ing("Garlic Confit Cloves", "8 g", "Soft sweet background"),
        ],
    },
    {
        "id": "dish-truffle-mushroom-pizza",
        "restaurant_id": "rest-hearth-crust",
        "category": "Sourdough Pizzas",
        "name": "Wild Mushroom & Truffle Cream Pizza",
        "description": "Roasted oyster, shiitake, and cremini mushrooms over thyme ricotta, fior di latte, and black truffle oil.",
        "price": 449,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 730,
        "protein_g": 24,
        "carbs_g": 76,
        "fat_g": 36,
        "rating": 4.7,
        "rating_count": 465,
        "allergens": ["Gluten", "Dairy"],
        "ingredients": [
            _ing("Sourdough Pizza Dough", "240 g", "Wood-fired 450°C crust", True),
            _ing("Oyster & Shiitake Mushrooms", "110 g", "Roasted with fresh thyme"),
            _ing("Whipped Herb Ricotta", "65 g", "White sauce base", True),
            _ing("Aged Parmigiano-Reggiano", "25 g", "Sharp umami finish", True),
            _ing("Black Truffle Olive Oil", "6 ml", "Drizzled before serving"),
            _ing("Caramelised Shallots", "30 g", "Sweet savoury balance"),
            _ing("Fresh Lemon Thyme", "3 g", "Aromatic herb garnish"),
            _ing("Cracked Tellicherry Pepper", "1.5 g", "Warm peppery lift"),
        ],
    },
    {
        "id": "dish-hot-honey-pepperoni",
        "restaurant_id": "rest-hearth-crust",
        "category": "Sourdough Pizzas",
        "name": "Smoked Chicken & Chilli Honey Pizza",
        "description": "Charred chicken pepperoni slices, smoked scamorza, jalapenos, and wildflower chilli honey drizzle.",
        "price": 469,
        "is_veg": False,
        "is_bestseller": False,
        "spice_level": "MEDIUM",
        "calories": 790,
        "protein_g": 33,
        "carbs_g": 80,
        "fat_g": 37,
        "rating": 4.6,
        "rating_count": 320,
        "allergens": ["Gluten", "Dairy"],
        "ingredients": [
            _ing("48h Sourdough Dough", "240 g", "Crisp blistered crust", True),
            _ing("Smoked Chicken Pepperoni", "85 g", "Curled crispy edges"),
            _ing("Smoked Scamorza Cheese", "80 g", "Campfire depth", True),
            _ing("Crushed Plum Tomatoes", "95 g", "Bright acidic base"),
            _ing("Wildflower Chilli Honey", "18 g", "Sweet-heat finishing swirl"),
            _ing("Pickled Jalapeños", "18 g", "Tangy crisp spice"),
            _ing("Oregano Leaves", "2 g", "Dried Mediterranean herb"),
        ],
    },
    {
        "id": "dish-garlic-knots",
        "restaurant_id": "rest-hearth-crust",
        "category": "Small Plates",
        "name": "Rosemary Confit Garlic Knots (6 pcs)",
        "description": "Hand-tied sourdough knots brushed with slow-roasted garlic butter, parsley, and aged parmesan.",
        "price": 189,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 380,
        "protein_g": 10,
        "carbs_g": 52,
        "fat_g": 15,
        "rating": 4.5,
        "rating_count": 210,
        "allergens": ["Gluten", "Dairy"],
        "ingredients": [
            _ing("Sourdough Flour Dough", "160 g", "Naturally leavened knots", True),
            _ing("Confit Garlic Butter", "28 g", "Slow-roasted sweet garlic", True),
            _ing("Fresh Rosemary Needles", "3 g", "Piney aromatic herb"),
            _ing("Grated Parmesan", "15 g", "Golden savoury crust", True),
            _ing("Flat-Leaf Parsley", "5 g", "Bright green finish"),
            _ing("Olive Oil Dip", "15 ml", "Balsamic reduction side"),
            _ing("Sea Salt Flakes", "1.5 g", "Crisp crunch"),
        ],
    },
    {
        "id": "dish-tiramisu",
        "restaurant_id": "rest-hearth-crust",
        "category": "Desserts",
        "name": "Classic Espresso Mascarpone Tiramisu",
        "description": "Single-origin espresso-dipped ladyfingers layered with whipped mascarpone and Dutch cocoa.",
        "price": 249,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 430,
        "protein_g": 7,
        "carbs_g": 42,
        "fat_g": 26,
        "rating": 4.9,
        "rating_count": 395,
        "allergens": ["Gluten", "Dairy", "Eggs"],
        "ingredients": [
            _ing("Mascarpone Cheese", "95 g", "Whipped silky smooth", True),
            _ing("Savoiardi Ladyfingers", "55 g", "Light airy sponge biscuits", True),
            _ing("Single-Origin Espresso", "45 ml", "Chilled double shot"),
            _ing("Eggless Vanilla Cream", "30 g", "Folded for lightness", True),
            _ing("Dutch-Processed Cocoa", "6 g", "Bittersweet dusting"),
            _ing("Caster Sugar", "24 g", "Delicate balanced sweet"),
            _ing("Pasteurised Egg Yolk Custard", "25 g", "Traditional richness", True),
        ],
    },
    {
        "id": "dish-pesto-burrata-salad",
        "restaurant_id": "rest-hearth-crust",
        "category": "Small Plates",
        "name": "Heirloom Tomato & Basil Pesto Bowl",
        "description": "Vine-ripened heirloom tomatoes, toasted pine nuts, arugula, and vibrant house basil pesto.",
        "price": 279,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 320,
        "protein_g": 9,
        "carbs_g": 18,
        "fat_g": 24,
        "rating": 4.6,
        "rating_count": 145,
        "allergens": ["Dairy", "Tree Nuts"],
        "ingredients": [
            _ing("Heirloom Cherry Tomatoes", "120 g", "Halved & sea-salted"),
            _ing("Sweet Basil Pesto", "32 g", "Freshly stone-pounded"),
            _ing("Toasted Pine Nuts", "12 g", "Buttery resinous crunch", True),
            _ing("Wild Baby Arugula", "45 g", "Peppery leafy greens"),
            _ing("Bocconcini Pearls", "55 g", "Fresh mild mozzarella", True),
            _ing("Aged Balsamic Glaze", "10 ml", "Sweet tangy drizzle"),
            _ing("Extra Virgin Olive Oil", "12 ml", "Herbaceous finish"),
        ],
    },
    # 4. Botanical Harvest Bowls
    {
        "id": "dish-herb-tofu-quinoa",
        "restaurant_id": "rest-botanical-bowls",
        "category": "Protein Grain Bowls",
        "name": "Miso Glazed Tofu & Quinoa Harvest Bowl",
        "description": "Seared organic tofu, tri-color quinoa, roasted sweet potato, edamame, avocado, and toasted sesame ginger dressing.",
        "price": 289,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 510,
        "protein_g": 27,
        "carbs_g": 48,
        "fat_g": 23,
        "rating": 4.9,
        "rating_count": 520,
        "allergens": ["Soy", "Sesame"],
        "ingredients": [
            _ing("Organic Firm Tofu", "140 g", "Pan-seared in white miso", True),
            _ing("Tri-Color Quinoa", "130 g", "Fluffy complete protein grain"),
            _ing("Shelled Edamame Beans", "55 g", "Steamed tender green soy", True),
            _ing("Roasted Sweet Potato", "75 g", "Caramelised with paprika"),
            _ing("Hass Avocado Slices", "45 g", "Creamy healthy fats"),
            _ing("Shaved Purple Cabbage", "35 g", "Crisp antioxidant crunch"),
            _ing("White Miso Ginger Dressing", "30 ml", "Fermented umami depth", True),
            _ing("Toasted Black & White Sesame", "6 g", "Nutty finish", True),
            _ing("Microgreens & Scallions", "8 g", "Fresh bright topping"),
        ],
    },
    {
        "id": "dish-mediterranean-falafel",
        "restaurant_id": "rest-botanical-bowls",
        "category": "Protein Grain Bowls",
        "name": "Crispy Herb Falafel & Hummus Bowl",
        "description": "Baked chickpea-herb falafel over lemon bulgur, silky tahini hummus, pickled turnip, and cucumber tabbouleh.",
        "price": 269,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 540,
        "protein_g": 19,
        "carbs_g": 62,
        "fat_g": 24,
        "rating": 4.7,
        "rating_count": 380,
        "allergens": ["Gluten", "Sesame"],
        "ingredients": [
            _ing("Herb Chickpea Falafel (4 pcs)", "135 g", "Baked golden crisp"),
            _ing("Lemon Mint Bulgur Wheat", "125 g", "Light nutty grain base", True),
            _ing("Whipped Tahini Hummus", "65 g", "Velvety chickpea dip", True),
            _ing("Persian Cucumber & Tomato", "70 g", "Diced fresh salad"),
            _ing("Pickled Pink Turnips", "25 g", "Bright crunchy tang"),
            _ing("Kalamata Olives", "20 g", "Briny Mediterranean bite"),
            _ing("Sumac & Za'atar Spice", "3 g", "Citrus herbal dusting"),
            _ing("Extra Virgin Olive Oil", "12 ml", "Rich fruity finish"),
        ],
    },
    {
        "id": "dish-paneer-tikka-bowl",
        "restaurant_id": "rest-botanical-bowls",
        "category": "Protein Grain Bowls",
        "name": "Charred Paneer Tikka & Millet Bowl",
        "description": "Smoky malai paneer cubes over foxtail millet, charred peppers, mint-greek yogurt drizzle, and crunchy chickpeas.",
        "price": 299,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MEDIUM",
        "calories": 565,
        "protein_g": 29,
        "carbs_g": 44,
        "fat_g": 29,
        "rating": 4.8,
        "rating_count": 295,
        "allergens": ["Dairy"],
        "ingredients": [
            _ing("Low-Fat Artisanal Paneer", "145 g", "Char-grilled on skewers", True),
            _ing("Steamed Foxtail Millet", "130 g", "Low-GI ancient Indian grain"),
            _ing("Roasted Bell Peppers", "65 g", "Red & yellow smoky strips"),
            _ing("Greek Yogurt Mint Chutney", "45 g", "Cooling protein sauce", True),
            _ing("Spiced Roasted Chickpeas", "30 g", "Crispy salad topper"),
            _ing("Baby Spinach Leaves", "35 g", "Tender iron-rich greens"),
            _ing("Tandoori Spice Blend", "6 g", "Cumin, ajwain & smoked paprika"),
            _ing("Pomegranate Seeds", "18 g", "Sweet ruby bursts"),
        ],
    },
    {
        "id": "dish-matcha-chia-jar",
        "restaurant_id": "rest-botanical-bowls",
        "category": "Smoothies & Elixirs",
        "name": "Matcha Almond Chia Parfait",
        "description": "Ceremonial Uji matcha soaked chia pudding layered with coconut yogurt, sliced kiwi, and toasted almond granola.",
        "price": 179,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 285,
        "protein_g": 8,
        "carbs_g": 30,
        "fat_g": 15,
        "rating": 4.8,
        "rating_count": 160,
        "allergens": ["Tree Nuts"],
        "ingredients": [
            _ing("Organic Chia Seeds", "30 g", "Omega-3 gel base"),
            _ing("Unsweetened Almond Milk", "150 ml", "Overnight soak", True),
            _ing("Ceremonial Uji Matcha", "2.5 g", "Vibrant antioxidant green tea"),
            _ing("Thick Coconut Yogurt", "60 g", "Probiotic silky layer"),
            _ing("Fresh Green Kiwi", "45 g", "Tart vitamin-C slices"),
            _ing("Toasted Almond Granola", "28 g", "Crunchy maple oats", True),
            _ing("Raw Honey Drizzle", "10 g", "Light natural sweetness"),
        ],
    },
    {
        "id": "dish-avocado-kale-smoothie",
        "restaurant_id": "rest-botanical-bowls",
        "category": "Smoothies & Elixirs",
        "name": "Green Botanical Glow Smoothie",
        "description": "Cold-blended avocado, baby kale, green apple, ginger, lime, and raw hemp hearts (300ml).",
        "price": 159,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 230,
        "protein_g": 7,
        "carbs_g": 26,
        "fat_g": 12,
        "rating": 4.7,
        "rating_count": 130,
        "allergens": [],
        "ingredients": [
            _ing("Ripe Hass Avocado", "55 g", "Creamy fibre-rich body"),
            _ing("Organic Baby Kale", "35 g", "Mineral-dense leafy base"),
            _ing("Granny Smith Green Apple", "85 g", "Crisp refreshing tartness"),
            _ing("Fresh Cold-Pressed Ginger", "6 g", "Zesty warming lift"),
            _ing("Shelled Hemp Hearts", "14 g", "Plant protein boost"),
            _ing("Key Lime Juice", "12 ml", "Bright citrus snap"),
            _ing("Chilled Coconut Water", "140 ml", "Electrolyte hydration"),
        ],
    },
    {
        "id": "dish-roasted-pumpkin-soup",
        "restaurant_id": "rest-botanical-bowls",
        "category": "Soups & Sides",
        "name": "Charred Pumpkin & Sage Soup",
        "description": "Velvety oven-roasted butternut squash blended with coconut milk, crispy sage leaves, and toasted pepitas.",
        "price": 189,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 245,
        "protein_g": 6,
        "carbs_g": 28,
        "fat_g": 12,
        "rating": 4.6,
        "rating_count": 118,
        "allergens": [],
        "ingredients": [
            _ing("Roasted Butternut Squash", "190 g", "Slow-caramelised sweet flesh"),
            _ing("Light Coconut Milk", "60 ml", "Dairy-free silkiness"),
            _ing("Vegetable Herb Broth", "120 ml", "Simmered celery & carrot"),
            _ing("Crispy Fresh Sage Leaves", "3 g", "Earthy aromatic crunch"),
            _ing("Toasted Pumpkin Seeds", "12 g", "Nutty green garnish"),
            _ing("Nutmeg & Black Pepper", "1 g", "Subtle warming spice"),
            _ing("Olive Oil Swirl", "6 ml", "Golden glossy finish"),
        ],
    },
    # 5. Copper Tandoor Kitchen
    {
        "id": "dish-smoked-butter-chicken",
        "restaurant_id": "rest-copper-tandoor",
        "category": "Tandoor Curries",
        "name": "Old Delhi Smoked Butter Chicken",
        "description": "Char-grilled chicken tikka simmered in silky heirloom tomato-cashew makhani sauce finished with kasuri methi.",
        "price": 349,
        "is_veg": False,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 640,
        "protein_g": 32,
        "carbs_g": 24,
        "fat_g": 46,
        "rating": 4.6,
        "rating_count": 1210,
        "allergens": ["Dairy", "Tree Nuts"],
        "ingredients": [
            _ing("Tandoor Chicken Tikka", "185 g", "Smoked over live charcoal"),
            _ing("Vine-Ripened Plum Tomatoes", "190 g", "Strained velvety makhani"),
            _ing("Soaked Whole Cashews", "26 g", "Natural creamy richness", True),
            _ing("Cultured White Butter", "32 g", "Slow-emulsified silkiness", True),
            _ing("Fresh Dairy Cream", "28 ml", "Finishing swirl", True),
            _ing("Dried Kasuri Methi", "3 g", "Toasted fenugreek perfume"),
            _ing("Kashmiri Red Chilli", "6 g", "Vibrant mild sunset hue"),
            _ing("Ginger Juliennes", "6 g", "Bright fresh bite"),
            _ing("Wildflower Honey", "6 g", "Softens tomato acidity"),
        ],
    },
    {
        "id": "dish-dal-makhani",
        "restaurant_id": "rest-copper-tandoor",
        "category": "Tandoor Curries",
        "name": "24-Hour Charcoal Dal Makhani",
        "description": "Whole black urad lentils slow-simmered overnight on dying embers with butter, cream, and tomato puree.",
        "price": 269,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 480,
        "protein_g": 16,
        "carbs_g": 46,
        "fat_g": 26,
        "rating": 4.7,
        "rating_count": 980,
        "allergens": ["Dairy"],
        "ingredients": [
            _ing("Whole Black Urad Dal", "130 g", "Simmered 24 hours overnight"),
            _ing("Red Kidney Beans (Rajma)", "20 g", "Creamy lentil body"),
            _ing("Fresh Tomato Puree", "95 g", "Slow-cooked sweet tang"),
            _ing("Cultured Table Butter", "28 g", "Velvety emulsion", True),
            _ing("Heavy Dairy Cream", "25 ml", "Signature swirl", True),
            _ing("Smoked Garlic & Ginger", "12 g", "Aromatic base"),
            _ing("Kasuri Methi Leaves", "2 g", "Warm earthy finish"),
            _ing("Kashmiri Chilli", "3 g", "Gentle colour & warmth"),
        ],
    },
    {
        "id": "dish-garlic-naan",
        "restaurant_id": "rest-copper-tandoor",
        "category": "Clay Oven Breads",
        "name": "Blistered Burnt-Garlic Butter Naan",
        "description": "Hand-stretched leavened flatbread slapped on a roaring clay tandoor wall with charred garlic and coriander.",
        "price": 75,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 260,
        "protein_g": 7,
        "carbs_g": 41,
        "fat_g": 8,
        "rating": 4.5,
        "rating_count": 850,
        "allergens": ["Gluten", "Dairy"],
        "ingredients": [
            _ing("Refined Wheat Flour (Maida)", "105 g", "Fermented soft dough", True),
            _ing("Fresh Curd & Milk", "25 ml", "Tender chew", True),
            _ing("Minced Burnt Garlic", "10 g", "Caramelised nutty flavour"),
            _ing("Brushed Farm Butter", "8 g", "Applied piping hot", True),
            _ing("Chopped Fresh Coriander", "4 g", "Bright herbal fleck"),
            _ing("Black Nigella (Kalonji)", "1 g", "Earthy toasted crunch"),
            _ing("Sea Salt", "1.5 g", "Balanced crust"),
        ],
    },
    {
        "id": "dish-paneer-lababdar",
        "restaurant_id": "rest-copper-tandoor",
        "category": "Tandoor Curries",
        "name": "Grated Paneer & Cashew Lababdar",
        "description": "Soft cottage cheese cubes cooked in a rich onion-tomato gravy thickened with grated paneer and melon seeds.",
        "price": 299,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MEDIUM",
        "calories": 530,
        "protein_g": 21,
        "carbs_g": 26,
        "fat_g": 38,
        "rating": 4.5,
        "rating_count": 430,
        "allergens": ["Dairy", "Tree Nuts"],
        "ingredients": [
            _ing("Fresh Malai Paneer Cubes", "150 g", "Velvety soft texture", True),
            _ing("Grated Paneer", "30 g", "Thickens gravy naturally", True),
            _ing("Melon Seeds & Cashews", "28 g", "Smooth royal paste", True),
            _ing("Caramelised Onions", "60 g", "Rich sweet depth"),
            _ing("Plum Tomato Reduction", "110 g", "Tangy savoury body"),
            _ing("Cumin & Coriander", "5 g", "Freshly roasted spices"),
            _ing("Cream & Butter", "20 g", "Glossy rich finish", True),
        ],
    },
    {
        "id": "dish-tandoori-broccoli",
        "restaurant_id": "rest-copper-tandoor",
        "category": "Starters",
        "name": "Malai Charred Broccoli (6 pcs)",
        "description": "Tender broccoli florets marinated in hung curd, green cardamom, and aged cheddar, blistered in a clay oven.",
        "price": 259,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 310,
        "protein_g": 12,
        "carbs_g": 16,
        "fat_g": 22,
        "rating": 4.6,
        "rating_count": 210,
        "allergens": ["Dairy", "Tree Nuts"],
        "ingredients": [
            _ing("Fresh Broccoli Florets", "175 g", "Blanched & flame-blistered"),
            _ing("Hung Yogurt", "45 g", "Velvety white marinade", True),
            _ing("Aged Cheddar & Cream", "28 g", "Golden smoky char", True),
            _ing("Cashew Nut Paste", "18 g", "Creamy mild base", True),
            _ing("Green Cardamom Powder", "1.5 g", "Fragrant royal note"),
            _ing("Chaat Masala & Lime", "4 g", "Bright tangy finish"),
            _ing("White Pepper", "1 g", "Gentle subtle warmth"),
        ],
    },
    {
        "id": "dish-masala-chaas",
        "restaurant_id": "rest-copper-tandoor",
        "category": "Beverages",
        "name": "Smoked Cumin Mint Chaas (300ml)",
        "description": "Cooling churned buttermilk tempered with roasted jeera, black salt, ginger, and crushed mint.",
        "price": 85,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 105,
        "protein_g": 6,
        "carbs_g": 10,
        "fat_g": 4,
        "rating": 4.6,
        "rating_count": 190,
        "allergens": ["Dairy"],
        "ingredients": [
            _ing("Fresh Farm Curd", "160 g", "Whisked airy with cold water", True),
            _ing("Roasted Cumin Powder", "2.5 g", "Earthy nutty aroma"),
            _ing("Kala Namak (Black Salt)", "1.5 g", "Crisp savoury tang"),
            _ing("Fresh Mint Leaves", "6 g", "Cooling herbal lift"),
            _ing("Ginger Juice", "3 ml", "Subtle zing"),
            _ing("Coriander Leaves", "4 g", "Fresh green finish"),
            _ing("Chilled Spring Water", "140 ml", "Light drinkable texture"),
        ],
    },
    # 6. Malabar Spice & Tide
    {
        "id": "dish-malabar-fish-curry",
        "restaurant_id": "rest-malabar-coast",
        "category": "Coastal Curries",
        "name": "Alleppey Mango Seer Fish Curry",
        "description": "Line-caught seer fish simmered in creamy raw mango, first-press coconut milk, and curry leaf tadka.",
        "price": 389,
        "is_veg": False,
        "is_bestseller": True,
        "spice_level": "MEDIUM",
        "calories": 490,
        "protein_g": 34,
        "carbs_g": 16,
        "fat_g": 32,
        "rating": 4.7,
        "rating_count": 510,
        "allergens": ["Fish"],
        "ingredients": [
            _ing("Seer Fish (Neymeen) Steaks", "190 g", "Wild-caught boneless centre cut", True),
            _ing("First-Press Coconut Milk", "120 ml", "Silky velvety base"),
            _ing("Raw Green Mango Strips", "55 g", "Bright coastal tang"),
            _ing("Red Shallots (Ulli)", "40 g", "Slow-sweated sweetness"),
            _ing("Kashmiri Red Chilli", "6 g", "Vibrant mild sunset hue"),
            _ing("Cold-Pressed Coconut Oil", "12 ml", "Signature Kerala aroma"),
            _ing("Curry Leaves & Fenugreek", "4 g", "Fragrant tempering"),
            _ing("Ginger & Green Chilli", "12 g", "Fresh aromatic heat"),
        ],
    },
    {
        "id": "dish-malabar-parotta",
        "restaurant_id": "rest-malabar-coast",
        "category": "Breads & Appams",
        "name": "Flaky Layered Malabar Parotta (2 pcs)",
        "description": "Hand-flung multi-layered golden flatbread griddled crisp on cast iron.",
        "price": 95,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 420,
        "protein_g": 8,
        "carbs_g": 56,
        "fat_g": 18,
        "rating": 4.7,
        "rating_count": 680,
        "allergens": ["Gluten", "Dairy"],
        "ingredients": [
            _ing("Fine Wheat Flour", "150 g", "Rested 4 hours for stretch", True),
            _ing("Cultured Ghee & Oil", "18 g", "Creates 40+ crisp ribbons", True),
            _ing("Whole Milk Splash", "15 ml", "Tender flaky crumb", True),
            _ing("Cane Sugar Pinch", "2 g", "Golden caramelised edges"),
            _ing("Sea Salt", "2 g", "Balanced savoury base"),
            _ing("Filtered Water", "60 ml", "Hand-kneaded supple dough"),
            _ing("Toasted Fennel Dust", "0.5 g", "Subtle coastal warmth"),
        ],
    },
    {
        "id": "dish-prawn-roast",
        "restaurant_id": "rest-malabar-coast",
        "category": "Coastal Starters",
        "name": "Pepper & Kokum Prawn Roast",
        "description": "Jumbo tiger prawns tossed with caramelised shallots, cracked Tellicherry pepper, kokum, and roasted coconut chips.",
        "price": 419,
        "is_veg": False,
        "is_bestseller": True,
        "spice_level": "HOT",
        "calories": 380,
        "protein_g": 31,
        "carbs_g": 14,
        "fat_g": 22,
        "rating": 4.8,
        "rating_count": 430,
        "allergens": ["Shellfish"],
        "ingredients": [
            _ing("Jumbo Tiger Prawns", "185 g", "Deveined & flash-seared", True),
            _ing("Caramelised Small Onions", "65 g", "Dark jammy masala base"),
            _ing("Tellicherry Black Pepper", "5 g", "Freshly cracked bold heat"),
            _ing("Kokum (Kudampuli) Extract", "8 ml", "Smoky sour depth"),
            _ing("Roasted Coconut Slices", "15 g", "Crisp golden crunch"),
            _ing("Fresh Curry Leaves", "6 g", "Crisped in coconut oil"),
            _ing("Cold-Pressed Coconut Oil", "14 ml", "Authentic coastal aroma"),
            _ing("Garlic & Ginger Paste", "14 g", "Deep savoury lift"),
        ],
    },
    {
        "id": "dish-veg-stew-appam",
        "restaurant_id": "rest-malabar-coast",
        "category": "Breads & Appams",
        "name": "Lacy Appam & Coconut Veg Ishtu",
        "description": "Two fermented rice-coconut hoppers served with delicately spiced vegetable coconut milk stew.",
        "price": 239,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 430,
        "protein_g": 8,
        "carbs_g": 58,
        "fat_g": 18,
        "rating": 4.6,
        "rating_count": 295,
        "allergens": [],
        "ingredients": [
            _ing("Fermented Rice Hopper Batter", "160 g", "Crisp lace edge, soft centre"),
            _ing("Fresh Coconut Milk", "140 ml", "Fragrant silky stew base"),
            _ing("Carrot, Potato & Green Peas", "110 g", "Gently simmered tender"),
            _ing("Whole Green Cardamom & Clove", "2 g", "Subtle sweet aroma"),
            _ing("Cinnamon Bark", "1 g", "Delicate spiced infusion"),
            _ing("Slit Green Chillies", "4 g", "Mild clean warmth"),
            _ing("Coconut Oil & Curry Leaves", "8 ml", "Aromatic final tempering"),
        ],
    },
    {
        "id": "dish-chicken-ghee-roast",
        "restaurant_id": "rest-malabar-coast",
        "category": "Coastal Starters",
        "name": "Mangalorean Chicken Ghee Roast",
        "description": "Fiery-tangy Byadgi chilli chicken slow-tossed in golden cow ghee with roasted fenugreek and jaggery.",
        "price": 339,
        "is_veg": False,
        "is_bestseller": False,
        "spice_level": "HOT",
        "calories": 520,
        "protein_g": 30,
        "carbs_g": 18,
        "fat_g": 36,
        "rating": 4.7,
        "rating_count": 390,
        "allergens": ["Dairy"],
        "ingredients": [
            _ing("Boneless Chicken Thighs", "190 g", "Juicy tender morsels"),
            _ing("Byadgi Red Chillies", "14 g", "Rich crimson low-seed paste"),
            _ing("Pure Cow Ghee", "26 g", "Caramelises masala slowly", True),
            _ing("Tamarind & Palm Jaggery", "14 g", "Sweet-sour balance"),
            _ing("Roasted Fenugreek & Cumin", "4 g", "Deep nutty undertone"),
            _ing("Thick Yogurt", "35 g", "Tenderizing marinade", True),
            _ing("Fresh Curry Leaves", "5 g", "Crackling herbal finish"),
        ],
    },
    {
        "id": "dish-ada-pradhaman",
        "restaurant_id": "rest-malabar-coast",
        "category": "Desserts",
        "name": "Jaggery Ada Pradhaman Payasam",
        "description": "Traditional Kerala rice-flake pudding simmered in coconut milk, dark palm jaggery, and ghee-fried cashews.",
        "price": 159,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 340,
        "protein_g": 4,
        "carbs_g": 52,
        "fat_g": 13,
        "rating": 4.8,
        "rating_count": 175,
        "allergens": ["Dairy", "Tree Nuts"],
        "ingredients": [
            _ing("Handmade Rice Ada Flakes", "55 g", "Silky tender ribbons"),
            _ing("Dark Palm Jaggery", "45 g", "Rich molasses caramel"),
            _ing("First & Second Coconut Milk", "140 ml", "Velvety dairy-free body"),
            _ing("Ghee-Fried Cashews", "12 g", "Crunchy golden topping", True),
            _ing("Raisins & Coconut Bites", "14 g", "Sweet chewy contrast"),
            _ing("Dry Ginger & Cardamom", "1 g", "Traditional festive finish"),
            _ing("Cultured Ghee", "6 g", "Glossy nutty aroma", True),
        ],
    },
    # 7. Saffron & Cardamom Bakehouse
    {
        "id": "dish-pistachio-tres-leches",
        "restaurant_id": "rest-saffron-crumb",
        "category": "Signature Cakes",
        "name": "Iranian Pistachio Saffron Tres Leches",
        "description": "Feather-light vanilla sponge soaked in saffron three-milk cream, crowned with whipped chantilly and crushed pistachios.",
        "price": 239,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 440,
        "protein_g": 9,
        "carbs_g": 48,
        "fat_g": 23,
        "rating": 4.9,
        "rating_count": 410,
        "allergens": ["Gluten", "Dairy", "Tree Nuts"],
        "ingredients": [
            _ing("Eggless Vanilla Sponge", "85 g", "Airy honeycomb crumb", True),
            _ing("Saffron Three-Milk Soak", "95 ml", "Whole, evaporated & condensed milk", True),
            _ing("Iranian Green Pistachios", "22 g", "Finely ground & whole garnish", True),
            _ing("Kashmiri Saffron Threads", "0.1 g", "Warm golden floral tint"),
            _ing("Whipped Chantilly Cream", "45 g", "Lightly sweetened topping", True),
            _ing("Madagascar Vanilla Bean", "0.5 g", "Warm speckled aroma"),
            _ing("Dried Rose Petals", "1 g", "Delicate floral finish"),
        ],
    },
    {
        "id": "dish-cardamom-croissant",
        "restaurant_id": "rest-saffron-crumb",
        "category": "Viennoiserie",
        "name": "Brown-Butter Cardamom Kouign-Amann",
        "description": "Caramelised laminated pastry layered with brown butter, cane sugar, and freshly crushed green cardamom.",
        "price": 165,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 390,
        "protein_g": 6,
        "carbs_g": 42,
        "fat_g": 22,
        "rating": 4.8,
        "rating_count": 265,
        "allergens": ["Gluten", "Dairy"],
        "ingredients": [
            _ing("French Pastry Flour", "75 g", "27 laminated butter layers", True),
            _ing("Cultured Brown Butter", "32 g", "Toasted hazelnut aroma", True),
            _ing("Organic Demerara Sugar", "28 g", "Crisp caramelised crust"),
            _ing("Green Cardamom Seeds", "2 g", "Freshly mortar-crushed"),
            _ing("Fleur de Sel Sea Salt", "1 g", "Sharpens buttery sweetness"),
            _ing("Whole Farm Milk", "20 ml", "Tender interior layers", True),
            _ing("Fresh Baker's Yeast", "1.5 g", "Slow cold proof"),
        ],
    },
    {
        "id": "dish-dark-choco-cookie",
        "restaurant_id": "rest-saffron-crumb",
        "category": "Cookies & Tarts",
        "name": "Sea-Salt 70% Dark Chocolate Cookie",
        "description": "Thick gooey-centre cookie studded with Idukki single-origin dark chocolate puddles and flaky Maldon salt.",
        "price": 129,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 330,
        "protein_g": 5,
        "carbs_g": 38,
        "fat_g": 18,
        "rating": 4.9,
        "rating_count": 320,
        "allergens": ["Gluten", "Dairy", "Soy"],
        "ingredients": [
            _ing("70% Idukki Dark Chocolate", "38 g", "Hand-chopped melty feves", True),
            _ing("Unbleached Wheat Flour", "58 g", "Chewy golden edges", True),
            _ing("Browned Unsalted Butter", "26 g", "Deep toffee flavour", True),
            _ing("Muscovado Brown Sugar", "24 g", "Moist caramel core"),
            _ing("Flaky Maldon Sea Salt", "1 g", "Crisp savoury finish"),
            _ing("Natural Vanilla Extract", "2 ml", "Smooth rounded sweetness"),
            _ing("Oat Flour Touch", "10 g", "Soft bakery crumb"),
        ],
    },
    {
        "id": "dish-mango-cheesecake",
        "restaurant_id": "rest-saffron-crumb",
        "category": "Signature Cakes",
        "name": "Alphonso Mango Basque Cheesecake",
        "description": "Burnt-top crustless cheesecake folded with Ratnagiri Alphonso mango puree and tangy cream cheese.",
        "price": 269,
        "is_veg": True,
        "is_bestseller": True,
        "spice_level": "MILD",
        "calories": 465,
        "protein_g": 8,
        "carbs_g": 36,
        "fat_g": 32,
        "rating": 4.9,
        "rating_count": 290,
        "allergens": ["Dairy"],
        "ingredients": [
            _ing("Full-Fat Cream Cheese", "125 g", "Whipped silky & airy", True),
            _ing("Ratnagiri Alphonso Puree", "65 g", "Naturally sweet golden mango"),
            _ing("Heavy Whipping Cream", "45 ml", "Custardy molten centre", True),
            _ing("Fine Cane Sugar", "28 g", "Caramelises dark top"),
            _ing("Cornstarch", "6 g", "Eggless Basque structure"),
            _ing("Fresh Lemon Zest", "1 g", "Bright citrus lift"),
            _ing("Vanilla Pod Paste", "1 g", "Aromatic richness"),
        ],
    },
    {
        "id": "dish-iced-rose-matcha",
        "restaurant_id": "rest-saffron-crumb",
        "category": "Beverages",
        "name": "Iced Rose & Oat Milk Matcha Latte",
        "description": "Whisked ceremonial matcha poured over chilled oat milk and Damask rose blossom syrup.",
        "price": 175,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 165,
        "protein_g": 3,
        "carbs_g": 24,
        "fat_g": 6,
        "rating": 4.8,
        "rating_count": 140,
        "allergens": ["Gluten"],
        "ingredients": [
            _ing("Ceremonial Grade Matcha", "3 g", "Hand-whisked smooth foam"),
            _ing("Barista Oat Milk", "180 ml", "Naturally creamy dairy-free", True),
            _ing("Damask Rose Syrup", "15 ml", "Delicate floral sweet"),
            _ing("Filtered Ice Cubes", "80 g", "Crisp refreshing chill"),
            _ing("Filtered Hot Water", "35 ml", "For bamboo whisking"),
            _ing("Pinch of Sea Salt", "0.2 g", "Enhances green tea sweetness"),
            _ing("Edible Rose Dust", "0.3 g", "Botanical visual garnish"),
        ],
    },
    {
        "id": "dish-almond-tart",
        "restaurant_id": "rest-saffron-crumb",
        "category": "Cookies & Tarts",
        "name": "Salted Caramel Almond Frangipane Tart",
        "description": "Crisp butter sablé shell filled with roasted almond cream and dark amber salted caramel.",
        "price": 195,
        "is_veg": True,
        "is_bestseller": False,
        "spice_level": "MILD",
        "calories": 410,
        "protein_g": 7,
        "carbs_g": 39,
        "fat_g": 25,
        "rating": 4.7,
        "rating_count": 105,
        "allergens": ["Gluten", "Dairy", "Tree Nuts"],
        "ingredients": [
            _ing("Sweet Butter Sablé Crust", "55 g", "Crisp golden pastry shell", True),
            _ing("Toasted Almond Flour", "40 g", "Rich moist frangipane", True),
            _ing("Dark Salted Caramel", "30 g", "Slow-cooked amber pool", True),
            _ing("Cultured French Butter", "22 g", "Silky nutty crumb", True),
            _ing("Flaked Roasted Almonds", "12 g", "Crunchy golden topping", True),
            _ing("Sea Salt Crystals", "0.8 g", "Balances deep sweetness"),
            _ing("Vanilla Extract", "1.5 ml", "Warm floral aroma"),
        ],
    },
]


def seed_db() -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        # Internal delivery partners (never listed to customers)
        for dp_id, display_name, vehicle_label in DELIVERY_PARTNERS:
            conn.execute(
                """
                INSERT OR IGNORE INTO delivery_partner_directory (id, display_name, vehicle_label, is_active)
                VALUES (?, ?, ?, 1)
                """,
                (dp_id, display_name, vehicle_label),
            )

        # Restaurants
        for r in RESTAURANTS:
            img_url = r.get("image_url") or f"/images/restaurants/{r['id']}.jpg"
            conn.execute(
                """
                INSERT OR IGNORE INTO restaurants (
                    id, name, slug, cuisine_tags_json, rating, rating_count,
                    delivery_time_mins, cost_for_two, distance_base_km, lat, lng,
                    locality, offer_text, is_pure_veg, fssai_license, hero_theme, image_url, is_open
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    r["id"],
                    r["name"],
                    r["slug"],
                    json.dumps(r["cuisine_tags"]),
                    r["rating"],
                    r["rating_count"],
                    r["delivery_time_mins"],
                    r["cost_for_two"],
                    r["distance_base_km"],
                    r["lat"],
                    r["lng"],
                    r["locality"],
                    r["offer_text"],
                    1 if r["is_pure_veg"] else 0,
                    r["fssai_license"],
                    r["hero_theme"],
                    img_url,
                ),
            )
            # Idempotent backfill for existing seeded rows missing image_url or still using legacy green hero_theme
            conn.execute(
                """
                UPDATE restaurants
                SET image_url = CASE WHEN image_url IS NULL OR image_url = '' THEN ? ELSE image_url END,
                    hero_theme = CASE WHEN hero_theme IN ('emerald-tiffin', 'sage-bowl', 'coastal-teal') THEN ? ELSE hero_theme END
                WHERE id = ?
                """,
                (img_url, r["hero_theme"], r["id"]),
            )

        # Menu items with full ingredient breakdowns, AI dietary tags, real photos & opening stock
        for item in MENU_ITEMS:
            dish_img_url = item.get("image_url") or f"/images/dishes/{item['id']}.jpg"
            tags = derive_dietary_tags_for_existing_dish(
                is_veg=bool(item["is_veg"]),
                allergens=list(item["allergens"]),
                ingredients=list(item["ingredients"]),
                calories=int(item["calories"]),
                protein_g=int(item["protein_g"]),
                carbs_g=int(item["carbs_g"]),
                fiber_g=3,
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO menu_items (
                    id, restaurant_id, category, name, description, price, is_veg,
                    is_bestseller, spice_level, calories, protein_g, carbs_g, fat_g,
                    fiber_g, serving_weight_g, rating, rating_count, ingredients_json,
                    allergens_json, dietary_tags_json, nutrition_source, image_url, is_available,
                    stock_quantity, reserved_quantity, opening_stock_quantity,
                    picked_up_count, manual_out_of_stock, last_stocked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 3, 250, ?, ?, ?, ?, ?, 'AI Agent · IFCT & USDA Culinary Reference', ?, 1, 40, 0, 40, 0, 0, ?)
                """,
                (
                    item["id"],
                    item["restaurant_id"],
                    item["category"],
                    item["name"],
                    item["description"],
                    item["price"],
                    1 if item["is_veg"] else 0,
                    1 if item["is_bestseller"] else 0,
                    item["spice_level"],
                    item["calories"],
                    item["protein_g"],
                    item["carbs_g"],
                    item["fat_g"],
                    item["rating"],
                    item["rating_count"],
                    json.dumps(item["ingredients"]),
                    json.dumps(item["allergens"]),
                    json.dumps(tags),
                    dish_img_url,
                    now,
                ),
            )
            conn.execute(
                """
                UPDATE menu_items
                SET image_url = ?
                WHERE id = ? AND (image_url IS NULL OR image_url = '')
                """,
                (dish_img_url, item["id"]),
            )

        # Idempotent backfill for existing menu items missing dietary_tags_json
        missing_tags = conn.execute(
            """
            SELECT id, is_veg, allergens_json, ingredients_json, calories, protein_g, carbs_g, fiber_g
            FROM menu_items
            WHERE dietary_tags_json IS NULL OR dietary_tags_json = '[]' OR dietary_tags_json = ''
            """
        ).fetchall()
        for row in missing_tags:
            derived = derive_dietary_tags_for_existing_dish(
                is_veg=bool(row["is_veg"]),
                allergens=json.loads(row["allergens_json"] or "[]"),
                ingredients=json.loads(row["ingredients_json"] or "[]"),
                calories=int(row["calories"] or 0),
                protein_g=int(row["protein_g"] or 0),
                carbs_g=int(row["carbs_g"] or 0),
                fiber_g=int(row["fiber_g"] or 3),
            )
            conn.execute(
                "UPDATE menu_items SET dietary_tags_json = ? WHERE id = ?",
                (json.dumps(derived), row["id"]),
            )

        # Optional demo CUSTOMER account (standard PBKDF2 hash, verified through real login)
        existing_demo = conn.execute(
            "SELECT id FROM users WHERE email = ?", (DEMO_CUSTOMER_EMAIL,)
        ).fetchone()
        if existing_demo is None:
            conn.execute(
                """
                INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'CUSTOMER', 1, ?, ?)
                """,
                (
                    DEMO_CUSTOMER_ID,
                    DEMO_CUSTOMER_EMAIL,
                    "Arjun Mehta",
                    "+91 98450 22109",
                    hash_password(get_demo_password()),
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO customer_profiles (user_id, diet_preference, allergens_json, spice_level, default_budget, favourite_restaurant_ids_json, updated_at)
                VALUES (?, 'ANY', '[]', 'MEDIUM', 450, ?, ?)
                """,
                (
                    DEMO_CUSTOMER_ID,
                    json.dumps(["rest-vidyarthi-tiffin", "rest-botanical-bowls"]),
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO customer_addresses (id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at)
                VALUES (?, ?, 'Home', '42, 6th Cross, HAL 2nd Stage', 'Near Metro Pillar 54', 'Indiranagar', 'Bengaluru', '560038', 12.9716, 77.6412, 1, ?)
                """,
                ("addr-demo-home", DEMO_CUSTOMER_ID, now),
            )
            conn.execute(
                """
                INSERT INTO customer_addresses (id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at)
                VALUES (?, ?, 'Work', 'WeWork Prestige Central, Infantry Rd', 'Opposite Commercial St', 'Shivajinagar', 'Bengaluru', '560001', 12.9815, 77.6050, 0, ?)
                """,
                ("addr-demo-work", DEMO_CUSTOMER_ID, now),
            )

        # Always run idempotent restaurant owner/handler portal seeding
        _seed_restaurant_portal_data(conn, now)
        # Always run idempotent delivery partner portal seeding
        _seed_delivery_partner_data(conn, now)
        # Always run idempotent platform admin demo account seeding
        _seed_admin_demo_account(conn, now)
        # Always run idempotent CRM manager & agent seeding (no customer portals)
        _seed_crm_accounts_and_conversation(conn, now)
        _sync_picker_demo_passwords(conn, now)
        # Always run idempotent support tickets / complaints seeding for admin & owner portals
        _seed_support_tickets_data(conn, now)
        # Always run idempotent invoice/transaction ID backfill for orders
        _backfill_order_invoice_and_txn_ids(conn)


def _sync_picker_demo_passwords(conn, now_iso: str) -> None:
    """Reset the fixed demo-picker identities (including CRM demo accounts) to the configured demo password."""
    accounts = (
        (DEMO_CUSTOMER_ID, DEMO_CUSTOMER_EMAIL, "CUSTOMER"),
        (DEMO_OWNER_ID, DEMO_OWNER_EMAIL, "RESTAURANT"),
        (DEMO_HANDLER_1_ID, DEMO_HANDLER_1_EMAIL, "RESTAURANT"),
        ("77777777-7777-4777-8777-777777777701", "partner.karthik@twiggy.local", "DELIVERY_PARTNER"),
        (DEMO_ADMIN_ID, DEMO_ADMIN_EMAIL, "CUSTOMER"),
        (DEMO_CRM_MANAGER_ID, DEMO_CRM_MANAGER_EMAIL, "CUSTOMER_RELATIONSHIP_MANAGER"),
        (DEMO_CRM_AGENT_1_ID, DEMO_CRM_AGENT_1_EMAIL, "CUSTOMER_RELATIONSHIP_AGENT"),
        (DEMO_CRM_AGENT_2_ID, DEMO_CRM_AGENT_2_EMAIL, "CUSTOMER_RELATIONSHIP_AGENT"),
    )
    password = get_demo_password()
    for user_id, email, account_type in accounts:
        user = conn.execute(
            "SELECT password_hash FROM users WHERE id = ? AND email = ? AND account_type = ?",
            (user_id, email, account_type),
        ).fetchone()
        if user is not None and not verify_password(password, user["password_hash"]):
            conn.execute(
                "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ? AND email = ? AND account_type = ?",
                (hash_password(password), now_iso, user_id, email, account_type),
            )


def _seed_restaurant_portal_data(conn, now_iso: str) -> None:
    """Idempotently seed Owners for all 7 restaurants, 4 Handlers, reviews, historical orders, and live tickets."""
    demo_pw = get_demo_password()
    staff_users = [
        (DEMO_OWNER_ID, DEMO_OWNER_EMAIL, "Raghavendra Rao", "+91 98450 11001", demo_pw, SEED_RESTAURANT_ID, "OWNER", "Owner · Full Kitchen", DEMO_OWNER_ID),
        (DEMO_HANDLER_1_ID, DEMO_HANDLER_1_EMAIL, "Kiran Shetty", "+91 98450 11002", demo_pw, SEED_RESTAURANT_ID, "HANDLER", "Dosa & Hot Tawa Line", DEMO_OWNER_ID),
        (DEMO_HANDLER_2_ID, DEMO_HANDLER_2_EMAIL, "Divya Menon", "+91 98450 11003", demo_pw, SEED_RESTAURANT_ID, "HANDLER", "Packing & Dispatch Counter", DEMO_OWNER_ID),
    ]
    for uid, email, name, phone, _pwd, rest_id, station in EXTRA_RESTAURANT_OWNERS:
        staff_users.append((uid, email, name, phone, demo_pw, rest_id, "OWNER", station, uid))
    for uid, email, name, phone, rest_id, station, created_by in EXTRA_RESTAURANT_HANDLERS:
        staff_users.append((uid, email, name, phone, demo_pw, rest_id, "HANDLER", station, created_by))

    for uid, email, name, phone, pwd, rest_id, role, station, created_by in staff_users:
        existing_u = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing_u is None:
            conn.execute(
                """
                INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'RESTAURANT', 1, ?, ?)
                """,
                (uid, email, name, phone, hash_password(pwd), now_iso, now_iso),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO customer_profiles (user_id, diet_preference, allergens_json, allergen_ingredients_json, spice_level, default_budget, favourite_restaurant_ids_json, updated_at)
                VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
                """,
                (uid, now_iso),
            )
        conn.execute(
            """
            INSERT OR IGNORE INTO restaurant_memberships (
                id, user_id, restaurant_id, membership_role, station_label,
                is_active, created_by_user_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (f"mem-seed-{uid[-12:]}", uid, rest_id, role, station, created_by, now_iso, now_iso),
        )

    # Separate seed customer for historical restaurant orders (never pollutes arjun@twiggy.local)
    existing_sc = conn.execute(
        "SELECT id FROM users WHERE email = ?", (DEMO_SEED_CUSTOMER_EMAIL,)
    ).fetchone()
    if existing_sc is None:
        conn.execute(
            """
            INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
            VALUES (?, ?, 'Kavya Subramanian', '+91 98450 55412', ?, 'CUSTOMER', 1, ?, ?)
            """,
            (DEMO_SEED_CUSTOMER_ID, DEMO_SEED_CUSTOMER_EMAIL, hash_password(get_demo_password()), now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO customer_profiles (user_id, diet_preference, allergens_json, allergen_ingredients_json, spice_level, default_budget, favourite_restaurant_ids_json, updated_at)
            VALUES (?, 'VEG', '["Dairy"]', '[]', 'MEDIUM', 400, '[]', ?)
            """,
            (DEMO_SEED_CUSTOMER_ID, now_iso),
        )

    # Seed historical & live orders only once for this restaurant
    seeded_check = conn.execute(
        "SELECT COUNT(*) AS cnt FROM orders WHERE id LIKE 'TWG-SEED-%'"
    ).fetchone()
    if seeded_check and int(seeded_check["cnt"]) == 0:
        now_dt = datetime.now(timezone.utc)
        addr_json = json.dumps(
            {
                "label": "Home",
                "line1": "14, 4th Cross, Defence Colony",
                "landmark": "Near CMH Park",
                "area": "Indiranagar",
                "city": "Bengaluru",
                "pincode": "560038",
                "lat": 12.9718,
                "lng": 77.6435,
            }
        )

        # (suffix, days_ago, status, handler_id, item_list, discount, settlement_status, partner_id, note)
        order_specs = [
            ("001", 6, "DELIVERED", DEMO_HANDLER_1_ID, [("dish-ghee-podi-dosa", "Crispy Ghee Podi Roast Dosa", 145, 2, True, False, [])], 0, "CREDITED", "dp-001", ""),
            ("002", 6, "DELIVERED", DEMO_HANDLER_2_ID, [("dish-open-butter-masala", "Davangere Benne Open Masala", 139, 3, True, False, [])], 40, "CREDITED", "dp-002", ""),
            ("003", 5, "DELIVERED", DEMO_HANDLER_1_ID, [("dish-thatte-idli", "Mallige Thatte Idli with Podi", 99, 2, True, False, []), ("dish-filter-kaapi", "Degree Brass Filter Kaapi", 69, 2, True, False, [])], 0, "CREDITED", "dp-003", ""),
            ("004", 5, "DELIVERED", DEMO_OWNER_ID, [("dish-ghee-podi-dosa", "Crispy Ghee Podi Roast Dosa", 145, 3, True, False, []), ("dish-kesari-bath", "Pineapple Rava Kesari Bath", 89, 1, True, False, [])], 50, "CREDITED", "dp-001", ""),
            ("005", 4, "DELIVERED", DEMO_HANDLER_2_ID, [("dish-open-butter-masala", "Davangere Benne Open Masala", 139, 2, True, False, []), ("dish-filter-kaapi", "Degree Brass Filter Kaapi", 69, 2, True, False, [])], 0, "CREDITED", "dp-004", ""),
            ("006", 4, "DELIVERED", DEMO_HANDLER_1_ID, [("dish-ghee-podi-dosa", "Crispy Ghee Podi Roast Dosa", 145, 4, True, False, [])], 60, "CREDITED", "dp-002", ""),
            ("007", 3, "DELIVERED", DEMO_HANDLER_1_ID, [("dish-thatte-idli", "Mallige Thatte Idli with Podi", 99, 3, True, False, []), ("dish-kesari-bath", "Pineapple Rava Kesari Bath", 89, 2, True, False, [])], 0, "CREDITED", "dp-003", ""),
            ("008", 3, "DELIVERED", DEMO_OWNER_ID, [("dish-ghee-podi-dosa", "Crispy Ghee Podi Roast Dosa", 145, 2, True, False, []), ("dish-open-butter-masala", "Davangere Benne Open Masala", 139, 2, True, False, [])], 50, "CREDITED", "dp-004", ""),
            ("009", 2, "DELIVERED", DEMO_HANDLER_2_ID, [("dish-ghee-podi-dosa", "Crispy Ghee Podi Roast Dosa", 145, 3, True, False, []), ("dish-filter-kaapi", "Degree Brass Filter Kaapi", 69, 3, True, False, [])], 0, "CREDITED", "dp-001", ""),
            ("010", 2, "DELIVERED", DEMO_HANDLER_1_ID, [("dish-open-butter-masala", "Davangere Benne Open Masala", 139, 4, True, False, [])], 50, "CREDITED", "dp-002", ""),
            ("011", 1, "DELIVERED", DEMO_HANDLER_2_ID, [("dish-ghee-podi-dosa", "Crispy Ghee Podi Roast Dosa", 145, 3, True, False, []), ("dish-kesari-bath", "Pineapple Rava Kesari Bath", 89, 2, True, False, [])], 40, "CREDITED", "dp-003", ""),
            ("012", 1, "DELIVERED", DEMO_OWNER_ID, [("dish-thatte-idli", "Mallige Thatte Idli with Podi", 99, 4, True, False, []), ("dish-filter-kaapi", "Degree Brass Filter Kaapi", 69, 2, True, False, [])], 0, "CREDITED", "dp-004", ""),
            # Today delivered orders currently in CACHED status waiting for settlement / early claim
            ("101", 0, "DELIVERED", DEMO_HANDLER_1_ID, [("dish-ghee-podi-dosa", "Crispy Ghee Podi Roast Dosa", 145, 2, True, False, []), ("dish-filter-kaapi", "Degree Brass Filter Kaapi", 69, 2, True, False, [])], 0, "CACHED", "dp-001", ""),
            ("102", 0, "DELIVERED", DEMO_HANDLER_2_ID, [("dish-open-butter-masala", "Davangere Benne Open Masala", 139, 3, True, False, []), ("dish-kesari-bath", "Pineapple Rava Kesari Bath", 89, 1, True, False, [])], 30, "CACHED", "dp-002", ""),
            # Live kitchen tickets
            ("201", 0, "CONFIRMED", None, [("dish-ghee-podi-dosa", "Crispy Ghee Podi Roast Dosa", 145, 2, True, True, ["Ghee"]), ("dish-thatte-idli", "Mallige Thatte Idli with Podi", 99, 1, True, False, [])], 0, "PENDING", "dp-003", "Pack sambar separately and keep crisp"),
            ("202", 0, "PREPARING", DEMO_HANDLER_1_ID, [("dish-open-butter-masala", "Davangere Benne Open Masala", 139, 2, True, False, []), ("dish-filter-kaapi", "Degree Brass Filter Kaapi", 69, 1, True, False, [])], 0, "PENDING", "dp-004", "Less spicy chutney please"),
        ]

        credited_total = 0
        batch_id = "SETTLE-SEED-PREV"
        prev_gross = 0
        prev_comm = 0
        prev_net = 0
        prev_count = 0
        prev_bdate = get_ist_business_date(now_dt - timedelta(days=1))
        conn.execute(
            """
            INSERT OR IGNORE INTO restaurant_settlement_batches (
                id, restaurant_id, business_date, trigger_type, claim_number,
                order_count, gross_total, commission_total, net_credited_amount,
                initiated_by_user_id, created_at
            ) VALUES (?, ?, ?, 'END_OF_DAY', NULL, 0, 0, 0, 0, NULL, ?)
            """,
            (batch_id, SEED_RESTAURANT_ID, prev_bdate, (now_dt - timedelta(days=1)).isoformat()),
        )

        for suffix, days_ago, st, h_id, raw_items, disc, settle_st, partner_id, cook_note in order_specs:
            order_id = f"TWG-SEED-{suffix}"
            ts_dt = now_dt - timedelta(days=days_ago, hours=1 if days_ago == 0 else 3)
            ts = ts_dt.isoformat()
            bdate = get_ist_business_date(ts_dt)
            ensure_business_day(conn, SEED_RESTAURANT_ID, bdate)

            items_payload = []
            item_total = 0
            food_cost = 0
            for idx, (mid, nm, price, qty, is_veg, warn, matched) in enumerate(raw_items):
                line_total = price * qty
                item_total += line_total
                food_cost += round(line_total * 0.36)
                note = "For guest: severe ghee allergy — cook on clean pan" if (suffix == "201" and idx == 0) else ""
                items_payload.append(
                    {
                        "menu_item_id": mid,
                        "name": nm,
                        "unit_price": price,
                        "quantity": qty,
                        "line_total": line_total,
                        "is_veg": is_veg,
                        "allergens": ["Dairy"] if is_veg else [],
                        "dish_allergens": ["Dairy"] if is_veg else [],
                        "matched_allergens": matched,
                        "has_allergen_warning": warn,
                        "allergen_note": note,
                    }
                )
            gross = max(0, item_total - disc)
            comm = round(gross * 0.12)
            net = gross - comm
            profit = net - food_cost
            tax = round(gross * 0.05)
            grand = gross + 29 + 6 + tax

            conn.execute(
                """
                INSERT INTO orders (
                    id, user_id, restaurant_id, address_snapshot_json, items_snapshot_json,
                    item_total, delivery_fee, platform_fee, tax_amount, discount_amount,
                    tip_amount, grand_total, coupon_code, payment_method,
                    cooking_instructions, opt_out_cutlery, status, assigned_partner_id,
                    handled_by_user_id, packed_at, ready_at, picked_up_at, delivered_at,
                    settlement_status, placed_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 29, 6, ?, ?, 0, ?, NULL, 'UPI', ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    DEMO_SEED_CUSTOMER_ID,
                    SEED_RESTAURANT_ID,
                    addr_json,
                    json.dumps(items_payload),
                    item_total,
                    tax,
                    disc,
                    grand,
                    cook_note,
                    st,
                    partner_id,
                    h_id,
                    ts if st == "DELIVERED" else None,
                    ts if st == "DELIVERED" else None,
                    ts if st == "DELIVERED" else None,
                    ts if st == "DELIVERED" else None,
                    settle_st,
                    ts,
                    ts,
                ),
            )

            if settle_st == "CREDITED":
                prev_gross += gross
                prev_comm += comm
                prev_net += net
                prev_count += 1
                credited_total += net
                conn.execute(
                    """
                    INSERT OR IGNORE INTO restaurant_payment_cache (
                        id, restaurant_id, business_date, order_id,
                        gross_amount, commission_amount, food_cost_amount, net_amount, profit_amount,
                        status, settlement_batch_id, cached_at, credited_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'CREDITED', ?, ?, ?)
                    """,
                    (
                        f"cache-seed-{suffix}",
                        SEED_RESTAURANT_ID,
                        bdate,
                        order_id,
                        gross,
                        comm,
                        food_cost,
                        net,
                        profit,
                        batch_id,
                        ts,
                        ts,
                    ),
                )
            elif settle_st == "CACHED":
                conn.execute(
                    """
                    INSERT OR IGNORE INTO restaurant_payment_cache (
                        id, restaurant_id, business_date, order_id,
                        gross_amount, commission_amount, food_cost_amount, net_amount, profit_amount,
                        status, cached_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'CACHED', ?)
                    """,
                    (
                        f"cache-seed-{suffix}",
                        SEED_RESTAURANT_ID,
                        bdate,
                        order_id,
                        gross,
                        comm,
                        food_cost,
                        net,
                        profit,
                        ts,
                    ),
                )

        if prev_count > 0:
            conn.execute(
                """
                UPDATE restaurant_settlement_batches
                SET order_count = ?, gross_total = ?, commission_total = ?, net_credited_amount = ?
                WHERE id = ?
                """,
                (prev_count, prev_gross, prev_comm, prev_net, batch_id),
            )
            conn.execute(
                "UPDATE restaurants SET credited_balance = ? WHERE id = ?",
                (credited_total, SEED_RESTAURANT_ID),
            )

    # Seed verified customer reviews
    existing_rev = conn.execute(
        "SELECT COUNT(*) AS cnt FROM restaurant_reviews WHERE restaurant_id = ?",
        (SEED_RESTAURANT_ID,),
    ).fetchone()
    if existing_rev and int(existing_rev["cnt"]) == 0:
        now_dt = datetime.now(timezone.utc)
        reviews = [
            ("rev-001", "Ananya Kulkarni", 5, "Crispy Ghee Podi Roast Dosa", "Arrived steaming crisp with generous podi and balanced coconut chutney.", 0),
            ("rev-002", "Vikram Joshi", 5, "Davangere Benne Open Masala", "Best benne dosa in Indiranagar. Tamper-evident QR seal was intact on pickup.", 1),
            ("rev-003", "Sneha Rao", 4, "Mallige Thatte Idli with Podi", "Super fluffy idlis! Slightly more sambar would make it a 5/5.", 2),
            ("rev-004", "Harish Bhat", 5, "Degree Brass Filter Kaapi", "Strong, frothy decoction — packed hot without spilling a drop.", 2),
            ("rev-005", "Neha Verma", 5, "Crispy Ghee Podi Roast Dosa", "Thank you for respecting my dairy allergen note on the packing slip!", 3),
            ("rev-006", "Siddharth Nair", 4, "Pineapple Rava Kesari Bath", "Comforting sweet finish, not overly sugary.", 4),
            ("rev-007", "Meenakshi S.", 5, "Davangere Benne Open Masala", "Consistently quick kitchen turnaround every weekend morning.", 5),
            ("rev-008", "Pranav Menon", 3, "Mallige Thatte Idli with Podi", "Taste was good but delivery took a few extra minutes in rain.", 6),
        ]
        for rid, cname, rating, dish, comment, d_ago in reviews:
            conn.execute(
                """
                INSERT INTO restaurant_reviews (id, restaurant_id, order_id, customer_name, rating, dish_highlight, comment, created_at)
                VALUES (?, ?, NULL, ?, ?, ?, ?, ?)
                """,
                (rid, SEED_RESTAURANT_ID, cname, rating, dish, comment, (now_dt - timedelta(days=d_ago)).isoformat()),
            )


def _seed_delivery_partner_data(conn, now_iso: str) -> None:
    """Idempotently seed DELIVERY_PARTNER accounts linked to delivery_partner_directory + payout/tip backfill."""
    demo_pw = get_demo_password()
    for (
        dp_id,
        uid,
        email,
        full_name,
        phone,
        _password,
        vehicle,
        rating,
        rating_count,
        lat,
        lng,
    ) in DELIVERY_PARTNER_ACCOUNTS:
        existing_u = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing_u is None:
            conn.execute(
                """
                INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'DELIVERY_PARTNER', 1, ?, ?)
                """,
                (uid, email, full_name, phone, hash_password(demo_pw), now_iso, now_iso),
            )
        conn.execute(
            """
            INSERT OR IGNORE INTO customer_profiles (user_id, diet_preference, allergens_json, allergen_ingredients_json, spice_level, default_budget, favourite_restaurant_ids_json, updated_at)
            VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
            """,
            (uid, now_iso),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO customer_addresses (id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at)
            VALUES (?, ?, 'Home', '100 Feet Road, Indiranagar', 'Near CMH Metro', 'Indiranagar', 'Bengaluru', '560038', ?, ?, 1, ?)
            """,
            (f"addr-seed-{dp_id}", uid, lat, lng, now_iso),
        )
        existing_dp = conn.execute(
            "SELECT id, user_id FROM delivery_partner_directory WHERE id = ?", (dp_id,)
        ).fetchone()
        if existing_dp is None:
            conn.execute(
                """
                INSERT INTO delivery_partner_directory (
                    id, user_id, display_name, vehicle_label, rating, rating_count,
                    availability_status, current_lat, current_lng, location_updated_at, is_active
                ) VALUES (?, ?, ?, ?, ?, ?, 'AVAILABLE', ?, ?, ?, 1)
                """,
                (dp_id, uid, full_name, vehicle, rating, rating_count, lat, lng, now_iso),
            )
        elif not existing_dp["user_id"]:
            conn.execute(
                """
                UPDATE delivery_partner_directory
                SET user_id = ?, rating = ?, rating_count = ?,
                    current_lat = ?, current_lng = ?,
                    location_updated_at = COALESCE(location_updated_at, ?)
                WHERE id = ?
                """,
                (uid, rating, rating_count, lat, lng, now_iso, dp_id),
            )

    # Idempotent backfill of partner payouts and customer tips on seeded orders
    # (does not mutate restaurant gross/net/commission caches)
    conn.execute(
        """
        UPDATE orders
        SET partner_payout_amount = 35
        WHERE id LIKE 'TWG-SEED-%' AND (partner_payout_amount IS NULL OR partner_payout_amount = 0)
        """
    )
    conn.execute(
        """
        UPDATE orders
        SET dispatch_status = CASE
            WHEN status = 'DELIVERED' THEN 'DELIVERED'
            WHEN status = 'CANCELLED' THEN 'CANCELLED'
            WHEN status IN ('PICKED_UP', 'ON_THE_WAY') THEN 'PICKED_UP'
            WHEN assigned_partner_id IS NULL THEN 'WAITING_FOR_PARTNER'
            ELSE 'ASSIGNED'
        END
        WHERE id LIKE 'TWG-SEED-%' AND (dispatch_status IS NULL OR dispatch_status = '')
        """
    )
    for oid, tip_amt in SEED_DELIVERY_TIPS.items():
        conn.execute(
            """
            UPDATE orders
            SET tip_amount = ?
            WHERE id = ? AND (tip_amount IS NULL OR tip_amount = 0)
            """,
            (tip_amt, oid),
        )


def _seed_admin_demo_account(conn, now_iso: str) -> None:
    """Idempotently seed the demo platform admin account (CUSTOMER base type; allowlisted via TWIGGY_ADMIN_USER_IDS)."""
    existing_admin = conn.execute(
        "SELECT id FROM users WHERE email = ?", (DEMO_ADMIN_EMAIL,)
    ).fetchone()
    if existing_admin is None:
        conn.execute(
            """
            INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'CUSTOMER', 1, ?, ?)
            """,
            (
                DEMO_ADMIN_ID,
                DEMO_ADMIN_EMAIL,
                "Priya Nair",
                "+91 98450 90001",
                hash_password(get_demo_password()),
                now_iso,
                now_iso,
            ),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO customer_profiles (
                user_id, diet_preference, allergens_json, allergen_ingredients_json,
                spice_level, default_budget, favourite_restaurant_ids_json, updated_at
            ) VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
            """,
            (DEMO_ADMIN_ID, now_iso),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO customer_addresses (
                id, user_id, label, line1, landmark, area, city, pincode, lat, lng, is_default, created_at
            ) VALUES (?, ?, 'Office', '12, Residency Road, Ashok Nagar', 'Near Richmond Circle', 'Ashok Nagar', 'Bengaluru', '560025', 12.9719, 77.6012, 1, ?)
            """,
            ("addr-demo-admin", DEMO_ADMIN_ID, now_iso),
        )


def _seed_crm_accounts_and_conversation(conn, now_iso: str) -> None:
    """Idempotently seed CRM Manager, two CRM Agents (no customer portals), and one sample escalated chat."""
    demo_pw = get_demo_password()
    crm_accounts = [
        (DEMO_CRM_MANAGER_ID, DEMO_CRM_MANAGER_EMAIL, "Ananya Rao", "+91 98450 88001", "CUSTOMER_RELATIONSHIP_MANAGER"),
        (DEMO_CRM_AGENT_1_ID, DEMO_CRM_AGENT_1_EMAIL, "Vikram Nair", "+91 98450 88002", "CUSTOMER_RELATIONSHIP_AGENT"),
        (DEMO_CRM_AGENT_2_ID, DEMO_CRM_AGENT_2_EMAIL, "Meenakshi Iyer", "+91 98450 88003", "CUSTOMER_RELATIONSHIP_AGENT"),
    ]
    for uid, email, full_name, phone, acct_type in crm_accounts:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO users (
                    id, email, full_name, phone, password_hash, account_type,
                    is_active, auth_provider, avatar_url, email_verified, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, 'PASSWORD', '', 1, ?, ?)
                """,
                (uid, email, full_name, phone, hash_password(demo_pw), acct_type, now_iso, now_iso),
            )

    existing_conv = conn.execute(
        "SELECT id FROM support_conversations WHERE id = 'CONV-SEED-001'"
    ).fetchone()
    if existing_conv is None:
        now_dt = datetime.now(timezone.utc)
        c_created = (now_dt - timedelta(hours=2)).isoformat()
        c_esc = (now_dt - timedelta(hours=1, minutes=50)).isoformat()
        conn.execute(
            """
            INSERT OR IGNORE INTO support_conversations (
                id, customer_user_id, order_id, subject, status, escalation_reason,
                ai_confusion_count, human_request_count, assigned_agent_id,
                assigned_manager_id, priority, created_at, updated_at, escalated_at
            ) VALUES (?, ?, ?, ?, 'AGENT_ACTIVE', 'CUSTOMER_REQUESTED_MULTIPLE_TIMES', 0, 2, ?, ?, 'HIGH', ?, ?, ?)
            """,
            (
                "CONV-SEED-001",
                DEMO_SEED_CUSTOMER_ID,
                "TWG-SEED-102",
                "Late delivery & rude call from rider",
                DEMO_CRM_AGENT_1_ID,
                DEMO_CRM_MANAGER_ID,
                c_created,
                c_esc,
                c_esc,
            ),
        )
        msgs = [
            ("cmsg-seed-001", "CONV-SEED-001", "CUSTOMER", DEMO_SEED_CUSTOMER_ID, "Kavya Subramanian", "My order TWG-SEED-102 was very late and I want to speak to a human support agent.", 0, c_created),
            ("cmsg-seed-002", "CONV-SEED-001", "AI", None, "Twiggy AI Support", "I can check order TWG-SEED-102 right away. If you'd like a human agent, please ask again and I will connect you.", 0, c_created),
            ("cmsg-seed-003", "CONV-SEED-001", "CUSTOMER", DEMO_SEED_CUSTOMER_ID, "Kavya Subramanian", "Please connect me to customer support agent now, the delivery partner spoke rudely.", 0, c_esc),
            ("cmsg-seed-004", "CONV-SEED-001", "SYSTEM", None, "Twiggy Support", "Escalated to Customer Relationship Agent Vikram Nair because the customer requested human support multiple times.", 0, c_esc),
            ("cmsg-seed-005", "CONV-SEED-001", "AGENT", DEMO_CRM_AGENT_1_ID, "Vikram Nair", "Hello Kavya, I'm sorry about your experience with TWG-SEED-102. I'm reviewing the delivery log and can register a formal complaint right away.", 0, c_esc),
        ]
        for mid, cid, stype, suid, slabel, content, internal, created in msgs:
            conn.execute(
                """
                INSERT OR IGNORE INTO support_conversation_messages (
                    id, conversation_id, sender_type, sender_user_id, sender_label,
                    content, metadata_json, is_internal, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, '{}', ?, ?)
                """,
                (mid, cid, stype, suid, slabel, content, internal, created),
            )


def _seed_support_tickets_data(conn, now_iso: str) -> None:
    """Idempotently seed sample support tickets & events for Admin and Owner review queues."""
    existing = conn.execute(
        "SELECT COUNT(*) AS cnt FROM order_support_tickets WHERE id LIKE 'TKT-SEED-%'"
    ).fetchone()
    if existing and int(existing["cnt"]) > 0:
        return

    now_dt = datetime.now(timezone.utc)
    t1_created = (now_dt - timedelta(hours=5)).isoformat()
    t2_created = (now_dt - timedelta(hours=18)).isoformat()
    t2_updated = (now_dt - timedelta(hours=10)).isoformat()
    t3_created = (now_dt - timedelta(days=2)).isoformat()
    t3_resolved = (now_dt - timedelta(days=1, hours=6)).isoformat()

    tickets = [
        (
            "TKT-SEED-001",
            "TWG-SEED-101",
            DEMO_SEED_CUSTOMER_ID,
            SEED_RESTAURANT_ID,
            "Missing coconut chutney cup",
            "MISSING_ITEM",
            "REFUND",
            "The dosa pack arrived hot and crisp, but the extra coconut chutney cup was missing from the bag.",
            "The dosa pack arrived hot and crisp, but the extra coconut chutney cup was missing from the bag.",
            "OPEN",
            "",
            t1_created,
            t1_created,
            None,
        ),
        (
            "TKT-SEED-002",
            "TWG-SEED-102",
            DEMO_SEED_CUSTOMER_ID,
            SEED_RESTAURANT_ID,
            "Order arrived later than quoted ETA",
            "LATE_DELIVERY",
            "QUALITY_AUDIT",
            "Delivery took about 20 minutes longer than the quoted arrival time during the evening rush.",
            "Delivery took about 20 minutes longer than the quoted arrival time during the evening rush.",
            "IN_REVIEW",
            "Kitchen prep timing under review.",
            t2_created,
            t2_updated,
            None,
        ),
        (
            "TKT-SEED-003",
            None,
            DEMO_SEED_CUSTOMER_ID,
            None,
            "Duplicate UPI charge resolved",
            "OTHER",
            "REFUND",
            "Saw a pending duplicate UPI authorization hold in my bank app after completing checkout.",
            "Saw a pending duplicate UPI authorization hold in my bank app after completing checkout.",
            "RESOLVED",
            "Verified single capture; duplicate hold released.",
            t3_created,
            t3_resolved,
            t3_resolved,
        ),
    ]

    for row in tickets:
        conn.execute(
            """
            INSERT OR IGNORE INTO order_support_tickets (
                id, order_id, user_id, restaurant_id, subject, issue_category,
                requested_resolution, description, raw_message, status,
                resolution_note, created_at, updated_at, resolved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            row,
        )

    events = [
        ("evt-seed-001", "TKT-SEED-001", "CUSTOMER", "Kavya Subramanian", "CREATED", "Reported missing coconut chutney cup for order TWG-SEED-101.", t1_created),
        ("evt-seed-002", "TKT-SEED-002", "CUSTOMER", "Kavya Subramanian", "CREATED", "Reported delayed arrival for order TWG-SEED-102.", t2_created),
        ("evt-seed-003", "TKT-SEED-002", "SYSTEM", "Twiggy Support", "STATUS_CHANGED", "Ticket moved to IN_REVIEW. Kitchen prep timing under review.", t2_updated),
        ("evt-seed-004", "TKT-SEED-003", "CUSTOMER", "Kavya Subramanian", "CREATED", "Reported pending duplicate UPI authorization hold.", t3_created),
        ("evt-seed-005", "TKT-SEED-003", "SYSTEM", "Twiggy Support", "RESOLVED", "Verified single capture; duplicate hold released.", t3_resolved),
    ]
    for ev in events:
        conn.execute(
            """
            INSERT OR IGNORE INTO support_ticket_events (
                id, ticket_id, actor_type, actor_label, event_type, message, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ev,
        )


def _backfill_order_invoice_and_txn_ids(conn) -> None:
    """Idempotently populate missing transaction_id, invoice_number, and invoice_generated_at."""
    from app.modules.orders.router import generate_invoice_number, generate_transaction_id

    rows = conn.execute(
        """
        SELECT id, payment_method, placed_at, delivered_at, transaction_id, invoice_number, invoice_generated_at
        FROM orders
        WHERE COALESCE(transaction_id, '') = ''
           OR COALESCE(invoice_number, '') = ''
           OR invoice_generated_at IS NULL
        """
    ).fetchall()
    for row in rows:
        oid = str(row["id"])
        txn = str(row["transaction_id"] or "").strip() or generate_transaction_id(oid, row["payment_method"])
        inv = str(row["invoice_number"] or "").strip() or generate_invoice_number(oid, row["placed_at"])
        inv_at = row["invoice_generated_at"] or row["delivered_at"] or row["placed_at"]
        conn.execute(
            """
            UPDATE orders
            SET transaction_id = ?, invoice_number = ?, invoice_generated_at = ?
            WHERE id = ?
            """,
            (txn, inv, inv_at, oid),
        )
