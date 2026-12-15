"""Small editable bilingual product vocabulary; suggestions never remove source identity."""
import re
import unicodedata
from difflib import SequenceMatcher

ALIASES = {
    "vollmilch": ("Whole milk", "Dairy"), "milch": ("Milk", "Dairy"),
    "haferflocken": ("Oats", "Grains"), "basmati reis": ("Basmati rice", "Grains"),
    "reis": ("Rice", "Grains"), "knoblauch": ("Garlic", "Vegetables"),
    "blumenkohl": ("Cauliflower", "Vegetables"), "erdnusse": ("Peanuts", "Snacks"),
    "zucker": ("Sugar", "Pantry"), "bananen": ("Bananas", "Fruit"),
    "apfel": ("Apples", "Fruit"), "tomaten": ("Tomatoes", "Vegetables"),
    "kartoffeln": ("Potatoes", "Vegetables"), "eier": ("Eggs", "Dairy"),
    "hahnchenbrust": ("Chicken breast", "Meat"), "nudeln": ("Pasta", "Grains"),
    "joghurt": ("Yogurt", "Dairy"), "butter": ("Butter", "Dairy"),
    "brot": ("Bread", "Bakery"), "spinat": ("Spinach", "Vegetables"),
    "kase": ("Cheese", "Dairy"), "gurke": ("Cucumber", "Vegetables"),
    "bananas": ("Bananas", "Fruit"), "milk": ("Milk", "Dairy"),
    "oats": ("Oats", "Grains"), "chicken": ("Chicken", "Meat"),
    "rice": ("Rice", "Grains"), "sugar": ("Sugar", "Pantry"),
}
def normalize(text):
    text = text.casefold().replace("ß","ss")
    return " ".join(re.sub(r"[^a-z0-9]+"," ", "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))).split())
def suggest(name):
    key = normalize(name)
    for alias in sorted(ALIASES, key=len, reverse=True):
        if re.search(r"\b"+re.escape(alias)+r"\b",key):
            en,cat=ALIASES[alias]; return {"english":en,"category":cat,"score":100,"method":"alias"}
    try:
        from rapidfuzz import fuzz, process
        hit=process.extractOne(key, ALIASES.keys(),scorer=fuzz.WRatio)
        match,score=(hit[0],hit[1]) if hit else ("",0)
    except ImportError:
        score,match=max(((SequenceMatcher(None,key,a).ratio()*100,a) for a in ALIASES),default=(0,""))
    if score>=85 and len(key)>=4:
        en,cat=ALIASES[match]; return {"english":en,"category":cat,"score":round(score),"method":"fuzzy"}
    return {"english":name,"category":"Unclassified","score":0,"method":"unmatched"}
