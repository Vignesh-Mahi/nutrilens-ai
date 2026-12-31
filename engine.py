"""Local OCR and deliberately fictional, transparent demonstration scoring."""
import re
import shutil
import subprocess
from io import BytesIO
from PIL import Image, ImageOps, ImageFilter

FIELDS = {
    "sugar": (r"(?:total\s+sugars?|சர்க்கரை|sugars?)", "g"),
    "sat_fat": (r"(?:saturated\s+fat|saturates|நிறைவுற்ற\s+கொழுப்பு)", "g"),
    "sodium": (r"(?:sodium|சோடியம்)", "mg"),
    "fiber": (r"(?:dietary\s+fib(?:er|re)|fib(?:er|re)|நார்ச்சத்து)", "g"),
}
SAMPLES = {
    "biscuit": """DEMO PRODUCT: Cocoa crunch biscuits
NUTRITION FACTS - PER 100 g
Total sugars 28 g
Saturated fat 12 g
Sodium 420 mg
Dietary fibre 3 g
INGREDIENTS: Wheat flour, sugar, palm oil, cocoa powder, milk solids, salt.
CONTAINS: Wheat, milk.
FICTIONAL LABEL - NOT A REAL PRODUCT""",
    "oats": """DEMO PRODUCT: Plain oat flakes
NUTRITION FACTS - PER 100 g
Total sugars 1.2 g
Saturated fat 1.4 g
Sodium 7 mg
Dietary fibre 10 g
INGREDIENTS: Rolled oats.
FICTIONAL LABEL - NOT A REAL PRODUCT""",
}
PROFILES = {
    "general": {"sugar":1,"sat_fat":1,"sodium":1,"fiber":1},
    "sugar": {"sugar":2,"sat_fat":1,"sodium":1,"fiber":1},
    "fat": {"sugar":1,"sat_fat":2,"sodium":1,"fiber":1},
    "sodium": {"sugar":1,"sat_fat":1,"sodium":2,"fiber":1},
}

def get_ocr_languages():
    if not shutil.which("tesseract"):
        return []
    p = subprocess.run(["tesseract","--list-langs"],capture_output=True,text=True,timeout=10)
    return p.stdout.splitlines()[1:]

def extract_image(raw, language="eng"):
    if len(raw) > 8*1024*1024:
        raise ValueError("Image exceeds 8 MB.")
    if not shutil.which("tesseract"):
        raise RuntimeError("Tesseract not installed. Use manual entry.")
    with Image.open(BytesIO(raw)) as img:
        if img.width * img.height > 24_000_000:
            raise ValueError("Image exceeds 24 megapixels.")
        image = ImageOps.exif_transpose(img).convert("L")
        if max(image.size) < 1600:
            factor = min(2, 1600/max(image.size))
            image = image.resize((int(image.width*factor), int(image.height*factor)))
        image.thumbnail((2500,2500))
        image = ImageOps.autocontrast(image).filter(ImageFilter.SHARPEN)
        buf=BytesIO()
        image.save(buf,format="PNG")
    p=subprocess.run(["tesseract","stdin","stdout","-l",language,"--psm","6"],
                     input=buf.getvalue(),capture_output=True,timeout=35)
    if p.returncode:
        raise RuntimeError("OCR failed. Check language installation or use manual entry.")
    return p.stdout.decode("utf-8",errors="replace").strip()

def parse_label(text):
    result={}
    for key,(name,target) in FIELDS.items():
        # Match ONLY explicitly labelled lines and units. Multi-column labels remain manual.
        pattern=rf"^\s*{name}\s*[:=]?\s*(\d+(?:[.,]\d+)?)\s*(mg|g|மி\.கி\.?|கி\.?|கிராம்)\b"
        matches=re.findall(pattern,text,re.I|re.M)
        values=[]
        for num,unit in matches:
            val=float(num.replace(",","."))
            unit=unit.lower()
            mg=unit=="mg" or unit.startswith("மி")
            if mg and target=="g": val/=1000
            if not mg and target=="mg": val*=1000
            if 0 <= val <= (1000 if target=="mg" else 100):
                values.append(val)
            elif target=="mg" and val <= 100000:
                values.append(val)
        result[key]=values[0] if len(values)==1 else None
    return result

def ingredient_flags(text):
    """Literal keyword matches, NOT allergen clearance or ingredient safety judgments."""
    rules={
        "wheat":r"\bwheat\b|கோதுமை",
        "milk":r"\b(?:milk|whey|casein)\b|பால்",
        "soy":r"\b(?:soy|soya|soybean)\b|சோயா",
        "nuts":r"\b(?:peanuts?|almonds?|cashews?|walnuts?|hazelnuts?)\b|வேர்க்கடலை|முந்திரி|பாதாம்",
        "egg":r"\beggs?\b|முட்டை",
        "sugar":r"\b(?:sugar|sucrose|glucose syrup|fructose)\b|சர்க்கரை",
    }
    return [key for key,pattern in rules.items() if re.search(pattern,text,re.I)]

def score(values,profile):
    """Fictional example scales, not dietary guidance, standards or clinical thresholds."""
    if any(values.get(k) is None for k in FIELDS):
        raise ValueError("All four verified fields are needed.")
    if any(not 0<=values[k]<=(100000 if k=="sodium" else 100) for k in FIELDS):
        raise ValueError("Invalid nutrition values.")
    # These deliberately chosen scales demonstrate weighted normalization only.
    subs={
        "sugar":100*(1-min(values["sugar"]/40,1)),
        "sat_fat":100*(1-min(values["sat_fat"]/20,1)),
        "sodium":100*(1-min(values["sodium"]/1000,1)),
        "fiber":100*min(values["fiber"]/10,1),
    }
    weights=PROFILES[profile]
    return round(sum(subs[k]*weights[k] for k in subs)/sum(weights.values())),subs,weights
