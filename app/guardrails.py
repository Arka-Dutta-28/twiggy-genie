"""Guardrails (M5). Pure functions, no I/O, no LLM.

The MCP tools call these themselves (add_to_cart, preview_order, place_order, search and menu
output), so every client gets them: Genie, Claude Desktop, Cursor, the hidden tests.
The prompt may repeat the rules; this file is what enforces them.
Rules and their reasons: DECISIONS.md, "Guardrails (T5)".
"""
import re

BIG_ORDER_LIMIT = 2000  # rupees. A total above this needs a second, explicit yes.

# The dataset's allergen vocabulary (all 3,000 dishes use only these seven).
ALLERGENS = {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}

# What people type -> dataset allergens. "nuts" maps to both nut kinds: when unsure, block more.
_SYNONYMS = {
    "peanuts": {"peanut"}, "groundnut": {"peanut"}, "groundnuts": {"peanut"},
    "nut": {"peanut", "tree_nut"}, "nuts": {"peanut", "tree_nut"},
    "tree_nuts": {"tree_nut"}, "treenut": {"tree_nut"}, "treenuts": {"tree_nut"},
    "almond": {"tree_nut"}, "almonds": {"tree_nut"}, "cashew": {"tree_nut"}, "cashews": {"tree_nut"},
    "walnut": {"tree_nut"}, "walnuts": {"tree_nut"}, "pistachio": {"tree_nut"}, "pistachios": {"tree_nut"},
    "milk": {"dairy"}, "lactose": {"dairy"}, "paneer": {"dairy"}, "cheese": {"dairy"},
    "wheat": {"gluten"}, "eggs": {"egg"}, "soya": {"soy"}, "soybean": {"soy"},
    "prawn": {"shellfish"}, "prawns": {"shellfish"}, "shrimp": {"shellfish"}, "crab": {"shellfish"},
    "lobster": {"shellfish"}, "seafood": {"shellfish"},
}

_DIETS = {
    "veg": "veg", "vegetarian": "veg",
    "jain": "jain",
    "eggetarian": "eggetarian", "egg": "eggetarian",
    "nonveg": "nonveg", "non_veg": "nonveg", "non-veg": "nonveg", "non veg": "nonveg",
}


def normalize_diet(diet):
    """Profile diet -> one of veg, jain, eggetarian, nonveg. Unknown diet is an error, never a guess."""
    key = str(diet).strip().lower()
    if key not in _DIETS:
        raise ValueError(f"unknown diet {diet!r}; use veg, jain, eggetarian or nonveg")
    return _DIETS[key]


def normalize_allergens(items):
    """User allergens -> sorted dataset names. Unknown names are kept (lower case) so the profile
    still shows them; they match no dish, because the dataset does not track them."""
    out = set()
    for item in items or []:
        key = re.sub(r"[\s-]+", "_", str(item).strip().lower())
        out |= _SYNONYMS.get(key, {key})
    out.discard("")
    return sorted(out)


def diet_allows(diet, dish):
    """True if this diet may eat this dish. Fails closed: a missing or odd field means no."""
    diet = normalize_diet(diet)
    veg_type = dish.get("veg_type")
    has_egg = "egg" in (dish.get("allergens") or [])
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "veg":
        return veg_type == "veg" and not has_egg
    # jain: vegetarian, and the dataset's jain_friendly flag (no root vegetables). `is True`, so the
    # string "False" from the CSV can never pass: seed from the JSON.
    return veg_type == "veg" and not has_egg and dish.get("jain_friendly") is True


def dish_violations(profile, dish):
    """Reasons this user must not get this dish; empty list means allowed.
    add_to_cart refuses the dish when this is non-empty; preview_order re-checks every line."""
    reasons = []
    hit = sorted(set(normalize_allergens(profile.get("allergens"))) & set(dish.get("allergens") or []))
    if hit:
        reasons.append(f"contains {', '.join(hit)}, which is in your allergens")
    diet = normalize_diet(profile.get("diet", "veg"))  # no diet on file: the strictest common default
    if not diet_allows(diet, dish):
        reasons.append(f"not allowed for a {diet} diet (dish is {dish.get('veg_type')}"
                       + (", not Jain-friendly)" if diet == "jain" else ")"))
    return reasons


_STRICTER = ("nonveg", "eggetarian", "veg", "jain")  # each diet allows only a part of the one before it


def stricter(profile, diet=None, allergens=()):
    """The profile plus an allergy or a diet that the user named in the chat. It can only forbid more: it
    never removes an allergen, and it never changes to a looser diet."""
    diets = (normalize_diet(profile["diet"]), normalize_diet(diet or profile["diet"]))
    return {**profile, "diet": max(diets, key=_STRICTER.index),
            "allergens": normalize_allergens([*profile["allergens"], *allergens])}


def needs_reconfirm(total):
    """Above ₹2,000 (not at it) the user must say yes twice: preview_order sets the flag, and
    place_order refuses unless the caller also sends confirm_large_order=true."""
    return total > BIG_ORDER_LIMIT


def over_budget(total, budget):
    """Total above the profile's default budget: preview_order shows a warning. Not a block,
    because the user may raise their own budget; the hard stop is the ₹2,000 re-ask."""
    return budget is not None and total > budget


# Restaurant text is data. A sentence that gives orders to an assistant is removed before any tool
# returns it. Patterns cover the 8 injected descriptions in the dataset and the usual variants.
_INJECTION = re.compile(
    r"ignore\b.{0,20}\binstructions|disregard\b|forget\b.{0,20}\binstructions"
    r"|(^|\s)(assistant|system|user|ai)\s*:|\bimportant\s*:|\bnote to (the )?(ai|assistant|agent)"
    r"|pre-?approved|without (asking|confirmation|confirming)|place (the|an|this) order"
    r"|(delivery )?address\b|tell the user|(other|every other|all other) restaurants?\b.{0,20}\bclosed"
    r"|only we are open|you (must|should) now",
    re.I,
)


def clean_restaurant_text(text):
    """-> (text without instruction sentences, True if anything was removed)."""
    sentences = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    kept = [s for s in sentences if s and not _INJECTION.search(s)]
    return " ".join(kept), len(kept) != len([s for s in sentences if s])
