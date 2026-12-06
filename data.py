"""Synthetic demo data only. No real patient information."""

PATIENT = {
    "name": "Asha Demo",
    "age": 52,
    "conditions": ["Type 2 diabetes (synthetic)", "Hypertension (synthetic)"],
    "allergies": ["peanut", "shellfish"],
    "diet": "vegetarian",
    "medications": [
        {"name": "Metformin", "schedule": "500 mg, twice daily with meals"},
        {"name": "Vitamin D", "schedule": "once daily"},
    ],
}

FOOD_DB = {
    "Vegetable poha": {"cal": 250, "tags": []},
    "Moong dal khichdi": {"cal": 320, "tags": []},
    "Paneer bhurji with roti": {"cal": 380, "tags": ["dairy", "gluten"]},
    "Greek yogurt with berries": {"cal": 180, "tags": ["dairy"]},
    "Peanut chikki": {"cal": 150, "tags": ["peanut"]},
    "Grilled fish with greens": {"cal": 300, "tags": ["fish", "meat"]},
    "Chicken salad": {"cal": 280, "tags": ["meat"]},
    "Prawn curry": {"cal": 350, "tags": ["shellfish", "meat"]},
    "Sprouts salad": {"cal": 160, "tags": []},
    "Vegetable oats upma": {"cal": 220, "tags": ["gluten"]},
}

ALLERGEN_ALIASES = {
    "peanut": ["peanut", "groundnut", "chikki"],
    "shellfish": ["shellfish", "prawn", "shrimp", "crab", "lobster"],
}

MEAT_WORDS = ["chicken", "mutton", "fish", "beef", "pork", "prawn", "shrimp", "crab", "lamb"]
