import streamlit as st
from io import BytesIO
import re
import unicodedata
from PIL import Image
from engine import SAMPLES, FIELDS, PROFILES, extract_image, get_ocr_languages, parse_label, ingredient_flags, score

st.set_page_config(page_title="NutriLens AI | PIETech",page_icon="🌿",layout="wide")
st.markdown("""<style>
.block-container{max-width:1120px;padding-top:2rem;padding-bottom:3rem}
[data-testid="stSidebar"]{background:#eaf3ed}
.hero{background:#133c30;border-radius:22px;padding:30px 32px;color:white;margin:8px 0 22px}
.hero h1{font-size:clamp(2rem,4vw,3rem);line-height:1.05;margin:8px 0;color:#fff;letter-spacing:-1.4px}
.hero p{color:#d6e8db;max-width:760px;margin:0;line-height:1.5}
.eyebrow{color:#b8e5be;font-size:.78rem;letter-spacing:2px;text-transform:uppercase;font-weight:700}
div[data-testid="stMetric"]{border:1px solid #cce0d1;background:white;border-radius:14px;padding:14px}
div[data-testid="stVerticalBlockBorderWrapper"]{background:white;border-radius:16px}
@media(max-width:600px){.hero{padding:22px}.block-container{padding-top:1rem}}
</style>""", unsafe_allow_html=True)

lang=st.sidebar.radio("Language / மொழி",["English","தமிழ்"])
def tr(en,ta): return ta if lang=="தமிழ்" else en

def score_band(total):
    """Colour bands for the illustrative integer index, not clinical cutoffs."""
    if total <= 50:
        return "#B91C1C", "#FDE8E8", "0–50", "Red", "சிவப்பு"
    if total <= 75:
        return "#9A6700", "#FFF2BF", "51–75", "Yellow", "மஞ்சள்"
    return "#137A42", "#E1F5E8", "76–100", "Green", "பச்சை"


def partial_demo_score(values, profile, basis, serving_size=None, serving_unit="g"):
    """Educational-only weighted index using any known scoring inputs.
    No missing values are imputed. Per-volume and per-mass indexes are separate.
    """
    if basis not in ("100g","100ml","serving"):
        return None,"basis"
    if basis=="serving" and (serving_size is None or serving_size<=0):
        return None,"serving"
    factor=100/serving_size if basis=="serving" else 1.0
    norm={k:float(values[k])*factor for k in FIELDS if values.get(k) is not None}
    normalized_basis=("100g" if serving_unit=="g" else "100ml") if basis=="serving" else basis
    if any(v<0 or (normalized_basis=="100g" and v>(100000 if k=="sodium" else 100)) for k,v in norm.items()):
        return None,"inconsistent"
    if normalized_basis=="100g" and any(values.get(k) is not None and values[k]*factor>100 for k in ("total_fat","carbohydrates","protein")):
        return None,"inconsistent"
    if values.get("total_fat") is not None and values.get("sat_fat") is not None and values["sat_fat"]>values["total_fat"]:
        return None,"inconsistent"
    if values.get("carbohydrates") is not None and values.get("sugar") is not None and values["sugar"]>values["carbohydrates"]:
        return None,"inconsistent"
    if not norm:
        return None,"coverage"
    scales={"sugar":40,"sat_fat":20,"sodium":1000,"fiber":10}
    subs={k:100*(min(v/scales[k],1) if k=="fiber" else 1-min(v/scales[k],1)) for k,v in norm.items()}
    all_weights=PROFILES[profile]
    weights={k:all_weights[k] for k in subs}
    total=round(sum(subs[k]*weights[k] for k in subs)/sum(weights.values()))
    missing=[k for k in FIELDS if k not in norm]
    return (total,subs,weights,missing,normalized_basis),None

# Keep the original four-component scoring formula unchanged. The expanded
# nutrition panel reports additional declared quantities without inventing values.
DISPLAY_FIELDS = {
    "energy_kcal": (r"energy|calories?|calorific value|ஆற்றல்|கலோரிகள்", "kcal", 10000.0),
    "energy_kj": (r"energy|calories?|calorific value|ஆற்றல்|கலோரிகள்", "kJ", 41840.0),
    "total_fat": (r"total\s+fat|fat|மொத்த\s+கொழுப்பு", "g", 1000.0),
    "sat_fat": (r"(?:of\s+which\s+)?saturated\s+fat(?:ty\s+acids)?|saturates|நிறைவுற்ற\s+கொழுப்பு", "g", 1000.0),
    "cholesterol": (r"cholesterol|cholestrol|கொலஸ்ட்ரால்|கொலஸ்டிரால்", "mg", 1000000.0),
    "sodium": (r"sodium|சோடியம்", "mg", 1000000.0),
    "carbohydrates": (r"total\s+carbohydrates?|carbohydrates?|carbs|கார்போஹைட்ரேட்|மாவுச்சத்து", "g", 1000.0),
    "sugar": (r"total\s+sugars?|(?:of\s+which\s+)?sugars?|மொத்த\s+சர்க்கரை|சர்க்கரை", "g", 1000.0),
    "fiber": (r"dietary\s+fib(?:er|re)|fib(?:er|re)|நார்ச்சத்து", "g", 1000.0),
    "protein": (r"total\s+protein|protein|புரதம்", "g", 1000.0),
}
labels={
    "energy_kcal":tr("Calories / Energy","கலோரிகள் / ஆற்றல்"),
    "energy_kj":tr("Energy","ஆற்றல்"),
    "total_fat":tr("Total fat","மொத்த கொழுப்பு"),
    "sat_fat":tr("Saturated fat","நிறைவுற்ற கொழுப்பு"),
    "cholesterol":tr("Cholesterol","கொலஸ்ட்ரால்"),
    "sodium":tr("Sodium","சோடியம்"),
    "carbohydrates":tr("Total carbohydrates","மொத்த கார்போஹைட்ரேட்"),
    "sugar":tr("Total sugars","மொத்த சர்க்கரை"),
    "fiber":tr("Dietary fibre","நார்ச்சத்து"),
    "protein":tr("Protein","புரதம்"),
}
def parse_extended_label(raw, column="auto", assume_units=False, evidence=False):
    """Extract candidates from OCR rows, preserving ambiguity and source text.
    A column is selected only by the user. Unitless suggestions require opt-in.
    """
    result={k:None for k in DISPLAY_FIELDS}
    seen={k:[] for k in DISPLAY_FIELDS}
    details={k:[] for k in DISPLAY_FIELDS}
    number=r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?|\.\d+)"
    unit=r"(?:kilocalories?|kilojoules?|k\s*cal|k\s*j|milligrams?|m\s*gs?|grams?|gms?|g|மி\.கி\.?|கி\.?|கிராம்)"
    def numeric(value):
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?",value):
            return float(value.replace(",",""))
        return float(value.replace(",","."))
    def canonical(value):
        value=re.sub(r"\s+","",value.lower()).rstrip(".")
        if value in ("kcal","kilocalorie","kilocalories"): return "kcal"
        if value in ("kj","kilojoule","kilojoules"): return "kJ"
        if value in ("mg","mgs","milligram","milligrams") or value.startswith("மி"): return "mg"
        return "g"
    # Common OCR and manufacturer label variants.
    aliases={
        "energy_kcal":r"energy(?:\s+value)?|calories?|calorific\s+value|ஆற்றல்|கலோரிகள்",
        "energy_kj":r"energy(?:\s+value)?|calories?|calorific\s+value|ஆற்றல்|கலோரிகள்",
        "total_fat":r"total\s+fats?|fats?|மொத்த\s+கொழுப்பு",
        "sat_fat":r"(?:of\s+which\s+)?sat(?:urated)?\.?\s+fat(?:s|ty\s+acids)?|saturates|sfa|நிறைவுற்ற\s+கொழுப்பு",
        "cholesterol":r"cholesterol|cholestrol|cholestero[l1]|கொலஸ்ட்ரால்|கொலஸ்டிரால்",
        "carbohydrates":r"total\s+carbohydrates?|carbohydrates?|carbs|carbohydrate\s*\(total\)|கார்போஹைட்ரேட்|மாவுச்சத்து",
        "sugar":r"total\s+sugars?|(?:of\s+which\s+)?sugars?(?:\s*\(total\))?|மொத்த\s+சர்க்கரை|சர்க்கரை",
        "fiber":r"(?:total\s+)?dietary\s+fib(?:er|re)|fib(?:er|re)|நார்ச்சத்து",
    }
    raw=unicodedata.normalize("NFKC",raw).replace("–","-").replace("—","-").replace("−","-")
    # OCR often merges many nutrient entries into one sentence. Split at a
    # delimiter ONLY when another nutrient name follows; preserve 55,3 and 1,200.
    all_names="|".join(f"(?:{aliases.get(k, name)})" for k,(name,_,_) in DISPLAY_FIELDS.items())
    # Added sugars / trans fat etc. are distinct from total sugars / total fat.
    # Split them too so their values cannot contaminate the preceding nutrient.
    auxiliary=r"(?:added\s+sugars?|trans\s+fats?|monounsaturated\s+fats?|polyunsaturated\s+fats?|salt|potassium|calcium|iron|vitamins?(?:\s+[A-Z0-9]+)?|moisture|ash)"
    next_label=rf"(?:{all_names}|{auxiliary})(?=\s|[:(=\-.,\d]|$)"
    raw=re.sub(rf"[,;|]\s*(?={next_label})","\n",raw,flags=re.I)
    # Also split a new nutrient label after an explicit unit or percent, even
    # if OCR omitted the original comma. Do not split 'Saturated fat' itself.
    raw=re.sub(rf"(\b(?:kcal|kj|mg|g|gm|gms|grams?)\.?|\d\s*%|[¢€])\s+(?={next_label})",r"\1\n",raw,flags=re.I)
    lines=[re.sub(r"^[\s•·*|:>\-]+","",line).strip() for line in raw.splitlines() if line.strip()]
    def note(k,source,status,quantity=""):
        details[k].append((source,status,quantity))
    for i,line in enumerate(lines):
        for key,(default_name,target,maximum) in DISPLAY_FIELDS.items():
            name=aliases.get(key,default_name)
            m=re.match(rf"^(?:{name})(?=\s|[:(=/\-.,\d]|$)",line,re.I)
            if not m: continue
            tail=line[m.end():].strip()
            # Prevent generic 'fat' or 'sugar' labels from taking a different named row.
            if key=="sugar" and re.match(r"(?i)^\s*added\b",tail): continue
            if key=="total_fat" and re.match(r"(?i)^\s*(?:saturated|trans)\b",tail): continue
            if re.match(r"(?i)^\s*(?:content\s+)?(?:per\s+)?100\s*(?:g|ml)\b",tail):
                tail=re.sub(r"(?i)^\s*(?:content\s+)?(?:per\s+)?100\s*(?:g|ml)\b","",tail,1)
            tail=re.sub(r"(?i)^\s*(?:content\b|value\b|amount\b)\s*","",tail)
            tail=re.sub(r"^-\s+","",tail.lstrip(" :;=,|"))
            # Units may be written as (g), [mg], /g, g or kcal before the values.
            unit_match=re.match(rf"^(?:[\[(]\s*({unit})\s*\.?\s*[\])]|/?\s*({unit})(?=\s|[:=]|\d|$))",tail,re.I)
            prefix_unit=None
            if unit_match:
                prefix_unit=unit_match.group(1) or unit_match.group(2)
                tail=re.sub(r"^-\s+","",tail[unit_match.end():].lstrip(" :;=,|"))
            source=line
            # OCR can put a row's numbers on its next line. Join only a numeric row.
            if not tail and i+1<len(lines):
                following=lines[i+1]
                if re.match(rf"^(?:{number}|[<>≤≥]\s*{number})",following):
                    tail=following
                    source=line+" / "+following
            # A less-than or range is not a measured exact value.
            if re.search(r"[<>≤≥]|\bless than\b|\btrace\b",tail,re.I) or re.search(rf"{number}\s*[-–]\s*{number}",tail):
                note(key,source,"qualifier"); continue
            # A glyph such as ¢ sometimes replaces 'g' during OCR. Retain it
            # in source evidence; treat it as an uncertain unit, never a verified one.
            ocr_unit_glyph=bool(re.search(r"(?<=\d)\s*[¢€](?=\s*[,;|]?$)",tail))
            if ocr_unit_glyph:
                if target!="g" or not assume_units:
                    suspected=re.search(number,tail)
                    note(key,source,"unit_missing",suspected.group(0) if suspected else "")
                    continue
                tail=re.sub(r"[¢€](?=\s*[,;|]?$)","",tail)
            # Remove explicit daily-value percentages, never an unidentified numeric column.
            tail=re.sub(rf"{number}\s*%\s*(?:DV|RDA)?","",tail,flags=re.I).strip().rstrip(",;|")
            token_pattern=rf"({number})\s*({unit})?(?=\s|[,;|/()\[\]]|$)"
            matches=list(re.finditer(token_pattern,tail,re.I))
            if not matches:
                note(key,source,"no_value"); continue
            residual=re.sub(token_pattern," ",tail,flags=re.I)
            if re.search(r"[^\s,;|/()\[\].]",residual):
                note(key,source,"unclear"); continue
            # Header/row unit applies to all columns; otherwise infer only from an
            # explicit unit in the same row if all explicit units agree.
            explicit={canonical(x.group(2)) for x in matches if x.group(2)}
            common=prefix_unit or (next(iter(explicit)) if len(explicit)==1 else None)
            pairs=[(x.group(1),x.group(2) or common) for x in matches]
            energy=key.startswith("energy_")
            if energy and len(pairs)==2 and all(u for _,u in pairs) and {canonical(u) for _,u in pairs}=={"kcal","kJ"}:
                # Two energy units describe one quantity, not two table columns.
                pairs=[(n,u) for n,u in pairs if canonical(u)==target]
            elif len(pairs)>1:
                if column=="auto":
                    note(key,source,"multiple", " / ".join(n+(" "+u if u else "") for n,u in pairs)); continue
                idx=int(column)-1
                if idx>=len(pairs):
                    note(key,source,"column_missing"); continue
                pairs=[pairs[idx]]
            elif column in ("2","3"):
                # The OCR may have missed a column: do not mix a one-value row
                # with an explicitly selected later nutrition column.
                note(key,source,"column_missing"); continue
            for n,u in pairs:
                status="assumed_unit" if ocr_unit_glyph else "picked"
                if not u:
                    if energy and re.match(r"(?i)^calories?\b",line):
                        u="kcal"
                    elif assume_units:
                        u="kcal" if energy else target
                        status="assumed_unit"
                    else:
                        note(key,source,"unit_missing",n); continue
                actual=canonical(u)
                if energy:
                    if actual!=target: continue
                elif actual not in ("g","mg"): continue
                v=numeric(n)
                if actual=="mg" and target=="g": v/=1000
                elif actual=="g" and target=="mg": v*=1000
                if 0<=v<=maximum:
                    seen[key].append(v)
                    note(key,source,status,f"{v:g} {target}")
                else: note(key,source,"out_of_range")
    for key,vals in seen.items():
        unique=set(vals)
        if len(unique)==1 and not any(item[1] in ("multiple","column_missing","qualifier","unclear") for item in details[key]):
            result[key]=vals[0]
        elif len(unique)>1:
            note(key,"","conflict"," / ".join(f"{v:g}" for v in sorted(unique)))
    return (result,details) if evidence else result

profile_labels={
    "general":tr("General demo","பொது மாதிரி"),
    "sugar":tr("Simulated sugar focus","சர்க்கரை கவன மாதிரி"),
    "fat":tr("Simulated saturated-fat focus","கொழுப்பு கவன மாதிரி"),
    "sodium":tr("Simulated sodium focus","சோடியம் கவன மாதிரி"),
}
mode=st.sidebar.radio(tr("Analysis mode","பகுப்பாய்வு முறை"),["ingredients","nutrition"],format_func={"ingredients":tr("Ingredient Analysis","பொருட்கள் பகுப்பாய்வு"),"nutrition":tr("Nutritional Analysis","ஊட்டச்சத்து பகுப்பாய்வு")}.get,key="analysis_mode")
st.sidebar.subheader(tr("Demo settings","மாதிரி அமைப்புகள்"))
profile="general"
if mode=="nutrition":
    profile=st.sidebar.selectbox(tr("Fictional comparison profile","கற்பனை ஒப்பீட்டு சுயவிவரம்"),list(PROFILES),format_func=profile_labels.get)
    st.sidebar.caption(tr("Changes only the mathematical example weights; not personalised medical advice.","கணித மாதிரியின் எடைகளை மட்டுமே மாற்றும்; தனிப்பட்ட மருத்துவ ஆலோசனை அல்ல."))
st.sidebar.divider()
st.sidebar.markdown("**Pollachi Institute of Engineering and Technology**")
st.sidebar.caption("NutriLens AI • Project prototype")
st.markdown(f"""<div class="hero"><div class="eyebrow">NUTRILENS AI / PIETECH</div><h1>{tr('Understand what is on your food label.','உணவுப் பொட்டலத் தகவலைப் புரிந்துகொள்ளுங்கள்.')}</h1><p>{tr('Scan a label to identify ingredients, additives and label warnings, or analyse verified nutritional values.','உணவுப் பொட்டலத்தை ஸ்கேன் செய்து பொருட்கள், சேர்க்கைகள், எச்சரிக்கைகளைப் பாருங்கள்; அல்லது சரிபார்த்த ஊட்டச்சத்து மதிப்புகளைப் பகுப்பாய்வு செய்யுங்கள்.')}</p></div>""",unsafe_allow_html=True)
st.warning(tr("Educational prototype only. Scores are fictional, not clinically validated, not a food safety rating or treatment advice. Do not upload medical records or personal information.","கல்வி மாதிரி மட்டுமே. மதிப்பெண்கள் கற்பனையானவை; மருத்துவ ரீதியாகச் சரிபார்க்கப்படவில்லை. உணவுப் பாதுகாப்பு மதிப்பீடோ சிகிச்சை ஆலோசனையோ அல்ல. மருத்துவப் பதிவுகள் அல்லது தனிப்பட்ட தகவலைப் பதிவேற்ற வேண்டாம்."))

if "label_text" not in st.session_state: st.session_state.label_text=""
if "reset_counter" not in st.session_state: st.session_state.reset_counter=0
if "field_version" not in st.session_state: st.session_state.field_version=0

def set_text(value):
    st.session_state.label_text=value
    st.session_state.field_version+=1
CHOCOLATE_SAMPLE = """Ingredients: Sugar, Milk Solids (25%), Cocoa Butter, Cocoa Solids, Emulsifiers (442, 476).
Contains added flavour (Ethyl Vanillin).
Allergen information: Contains milk.
Manufactured on equipment that also processes products containing nuts and wheat.
Fictional demonstration label."""
def use_sample(sample):
    if sample=="chocolate":
        set_text(CHOCOLATE_SAMPLE)
        return
    extras={
        "biscuit":"Energy 480 kcal\nTotal fat 22 g\nCholesterol 8 mg\nTotal carbohydrates 66 g\nProtein 6 g\n",
        "oats":"Energy 380 kcal\nTotal fat 7 g\nCholesterol 0 mg\nTotal carbohydrates 67 g\nProtein 13 g\n",
    }
    set_text(SAMPLES[sample].replace("Total sugars",extras[sample]+"Total sugars",1))
def clear():
    set_text("")
    st.session_state.reset_counter+=1

st.subheader(tr("1. Scan or try a sample","1. ஸ்கேன் அல்லது மாதிரி"))
scan,example=st.columns([1.2,1])
with scan:
    with st.container(border=True):
        st.markdown("**"+tr("Upload food label","உணவுப் பொட்டலத்தைப் பதிவேற்று")+"**")
        upload=st.file_uploader(tr("Photo of ingredient list or nutrition table (no personal data)","பொருட்கள் மற்றும் ஊட்டச்சத்து அட்டவணையின் படம் (தனிப்பட்ட தகவல் வேண்டாம்)"),type=["png","jpg","jpeg","webp"],key=f"upload_{st.session_state.reset_counter}")
        ocr_lang=st.selectbox(tr("Text on label","படத்தில் உள்ள மொழி"),["eng","tam","eng+tam"],format_func={"eng":"English","tam":"தமிழ்","eng+tam":"English + தமிழ்"}.get)
        if upload is not None:
            try:
                raw=upload.getvalue()
                with Image.open(BytesIO(raw)) as img:
                    if img.width*img.height>24_000_000: raise ValueError("Image too large")
                    preview=img.copy()
                    preview.thumbnail((700,500))
                st.image(preview,caption=tr("Uploaded label","பதிவேற்றிய படம்"))
                if st.button(tr("Extract label text","படத்திலிருந்து உரை எடு"),type="primary",use_container_width=True):
                    with st.spinner(tr("Reading image…","படத்தைப் படிக்கிறது…")):
                        missing=set(ocr_lang.split("+"))-set(get_ocr_languages())
                        if missing: raise RuntimeError("OCR language unavailable")
                        extracted=extract_image(raw,ocr_lang)
                        set_text(extracted)
                        if extracted: st.success(tr("Text extracted. Verify every value.","உரை எடுக்கப்பட்டது. ஒவ்வொரு மதிப்பையும் சரிபார்க்கவும்."))
                        else: st.info(tr("No text detected; enter it manually.","உரை கிடைக்கவில்லை; கைமுறையாக உள்ளிடவும்."))
            except Exception:
                st.error(tr("Cannot read this image or OCR language is unavailable. Try a clear image or manual entry.","படத்தைப் படிக்க முடியவில்லை அல்லது OCR மொழி கிடைக்கவில்லை. தெளிவான படம் அல்லது கைமுறை உள்ளீட்டை முயற்சிக்கவும்."))
with example:
    with st.container(border=True):
        st.markdown("**"+tr("Ready-to-use fictional examples","பயன்படுத்தத் தயாரான கற்பனை மாதிரிகள்")+"**")
        st.write(tr("Try fictional labels for ingredient or nutrition analysis. No uploaded photo required.","மதிப்பெண் மாற்றத்தை விளக்க இரண்டு மாதிரி லேபிள்களை முயற்சிக்கவும். படம் தேவையில்லை."))
        st.button(tr("Cocoa crunch biscuits","கோகோ பிஸ்கட்"),on_click=use_sample,args=("biscuit",),use_container_width=True)
        st.button(tr("Plain oat flakes","சாதாரண ஓட்ஸ்"),on_click=use_sample,args=("oats",),use_container_width=True)
        st.button(tr("Chocolate ingredients sample","சாக்லேட் பொருட்கள் மாதிரி"),on_click=use_sample,args=("chocolate",),use_container_width=True)
        st.button(tr("Clear session inputs","உள்ளீடுகளை அழி"),on_click=clear,use_container_width=True)
        st.caption(tr("Sample data is invented for the presentation. OCR and manual entry work without any paid AI API.","மாதிரித் தரவு விளக்கக்காட்சிக்காக உருவாக்கப்பட்டது. OCR மற்றும் கைமுறை உள்ளீட்டிற்கு கட்டண AI API தேவையில்லை."))

st.subheader(tr("2. Review extracted data","2. எடுக்கப்பட்ட தரவைச் சரிபார்"))
with st.container(border=True):
    text=st.text_area(tr("Editable label text","திருத்தக்கூடிய லேபிள் உரை"),key="label_text",on_change=lambda: setattr(st.session_state,"field_version",st.session_state.field_version+1),height=160,placeholder=tr("OCR output appears here. You can also type the label text.","OCR உரை இங்கு வரும். உரையை நீங்களும் உள்ளிடலாம்."))

if mode=="nutrition":
    with st.container(border=True):
        st.button(tr("Read values from text","உரையிலிருந்து மதிப்புகளை எடு"),on_click=lambda: setattr(st.session_state,"field_version",st.session_state.field_version+1))
        extraction_column=st.selectbox(tr("Nutrition table columns","ஊட்டச்சத்து அட்டவணை நெடுவரிசைகள்"),["auto","1","2","3"],format_func={"auto":tr("Automatic — only clear single values","தானாக — தெளிவான ஒற்றை மதிப்புகள்"),"1":tr("First numeric column","முதல் எண் நெடுவரிசை"),"2":tr("Second numeric column","இரண்டாம் எண் நெடுவரிசை"),"3":tr("Third numeric column","மூன்றாம் எண் நெடுவரிசை")}.get,key="extract_column",on_change=lambda: setattr(st.session_state,"field_version",st.session_state.field_version+1))
        assume_units=st.checkbox(tr("Suggest standard units for rows with no printed unit (check each suggestion)","அலகு இல்லாத வரிகளுக்கு வழக்கமான அலகுகளை பரிந்துரைக்கவும் (ஒவ்வொன்றையும் சரிபார்க்கவும்)"),value=False,key="extract_assume_units",on_change=lambda: setattr(st.session_state,"field_version",st.session_state.field_version+1))
        parsed,extraction_details=parse_extended_label(text,extraction_column,assume_units,evidence=True)
        ver=st.session_state.field_version
        st.caption(tr("Select the correct numeric column if OCR shows more than one value per nutrient. The selected column must match the label basis below.","ஒரு ஊட்டச்சத்துக்கு பல மதிப்புகள் இருந்தால் சரியான எண் நெடுவரிசையைத் தேர்ந்தெடுக்கவும். அது கீழேயுள்ள அளவு அடிப்படையுடன் பொருந்த வேண்டும்."))
        if text.strip():
            found=sum(v is not None for v in parsed.values())
            st.write(tr("Auto-filled nutrition fields: ","தானாக நிரப்பப்பட்ட ஊட்டச்சத்து மதிப்புகள்: ")+f"{found}/{len(DISPLAY_FIELDS)}")
            status_names={
              "picked":tr("Extracted — verify","எடுக்கப்பட்டது — சரிபார்க்கவும்"),
              "assumed_unit":tr("Suggested unit — verify","பரிந்துரைத்த அலகு — சரிபார்க்கவும்"),
              "multiple":tr("Multiple values — choose column","பல மதிப்புகள் — நெடுவரிசையைத் தேர்ந்தெடுக்கவும்"),
              "column_missing":tr("Column not clear","நெடுவரிசை தெளிவில்லை"),
              "unit_missing":tr("Unit missing — verify manually","அலகு இல்லை — கைமுறையாக சரிபார்க்கவும்"),
              "qualifier":tr("Range or limit — not an exact quantity","வரம்பு — சரியான அளவு அல்ல"),
              "unclear":tr("Unclear OCR — review","தெளிவற்ற OCR — சரிபார்க்கவும்"),
              "no_value":tr("No numeric value","எண் மதிப்பு இல்லை"),
              "conflict":tr("Conflicting values","முரண்பட்ட மதிப்புகள்"),
              "out_of_range":tr("Outside supported input range","உள்ளீட்டு வரம்புக்கு வெளியே")}
            rows=[{tr("Nutrient","ஊட்டச்சத்து"):labels[k],tr("OCR evidence","OCR ஆதாரம்"):line,tr("Candidate","மதிப்பு"):v,tr("Status","நிலை"):status_names[status]} for k in DISPLAY_FIELDS for line,status,v in extraction_details[k]]
            if rows:
                with st.expander(tr("Review OCR extraction evidence","OCR ஆதாரத்தை சரிபார்க்கவும்")):
                    st.dataframe(rows,hide_index=True,width="stretch")
            else:
                st.info(tr("No recognised nutrition rows. Upload the nutrition table (not only the ingredients), or correct the extracted text above.","ஊட்டச்சத்து வரிகள் கண்டறியப்படவில்லை. பொருட்கள் பட்டியல் மட்டும் அல்லாமல் ஊட்டச்சத்து அட்டவணையைப் பதிவேற்றவும் அல்லது மேலே உரையைத் திருத்தவும்."))
        basis_options=["unknown","100g","100ml","serving"]
        basis_names={"unknown":tr("Select label basis","அளவு அடிப்படையைத் தேர்ந்தெடுக்கவும்"),"100g":tr("Per 100 g","100 கிராமுக்கு"),"100ml":tr("Per 100 mL","100 மி.லிக்கு"),"serving":tr("Per serving","ஒரு பரிமாறலுக்கு")}
        basis="unknown"
        if re.search(r"(?i)per\s*100\s*g\b",text): basis="100g"
        if re.search(r"(?i)per\s*100\s*ml\b",text): basis="100ml" if basis=="unknown" else "unknown"
        if re.search(r"(?i)per\s*serving\b",text): basis="serving" if basis=="unknown" else "unknown"
        basis=st.selectbox(tr("Nutrition label basis","ஊட்டச்சத்து அளவு அடிப்படை"),basis_options,index=basis_options.index(basis),format_func=basis_names.get,key=f"basis_{ver}",on_change=lambda: setattr(st.session_state,f"verified_{ver}",False))
        st.caption(tr("Check the original label and use the same basis for all entries. Missing quantities stay blank. For multi-column labels, choose the matching numeric column above or enter the correct values manually. Calories are energy in kcal; kJ is an alternative unit.","அசல் லேபிளைச் சரிபார்த்து அனைத்து மதிப்புகளுக்கும் ஒரே அடிப்படையைப் பயன்படுத்தவும். தெரியாத அளவுகள் காலியாக இருக்கும். பல நெடுவரிசைகள் இருந்தால் சரியான மதிப்புகளை கைமுறையாக உள்ளிடவும். கலோரி என்பது kcal ஆற்றல்; kJ மற்றொரு அலகு."))
        def unverify():
            st.session_state[f"verified_{ver}"]=False
            st.session_state.analysis=None
        cols=st.columns(2)
        values={}
        for i,k in enumerate(DISPLAY_FIELDS):
            with cols[i%2]:
                values[k]=st.number_input(f"{labels[k]} ({DISPLAY_FIELDS[k][1]})",min_value=0.0,max_value=DISPLAY_FIELDS[k][2],value=parsed[k],step=0.1,format="%.2f",key=f"{k}_{ver}",on_change=unverify)
        serving_size=None
        serving_unit="g"
        if basis=="serving":
            st.caption(tr("To calculate a comparable per-100-unit demo score, enter the exact serving size printed on the label. Leave blank if unknown.","100 அலகுக்கான மாதிரி மதிப்பெண்ணுக்கு, லேபிளில் அச்சிடப்பட்ட பரிமாறல் அளவை உள்ளிடவும். தெரியாவிட்டால் காலியாக விடவும்."))
            sc1,sc2=st.columns(2)
            with sc1:
                serving_size=st.number_input(tr("Serving size","பரிமாறல் அளவு"),min_value=0.1,max_value=10000.0,value=None,step=1.0,key=f"size_{ver}",on_change=unverify)
            with sc2:
                serving_unit=st.selectbox(tr("Serving size unit","பரிமாறல் அலகு"),["g","mL"],key=f"size_unit_{ver}",on_change=unverify)
        verified=st.checkbox(tr("I checked the entered quantities and their basis against the original label.","உள்ளிட்ட அளவுகளையும் அவற்றின் அடிப்படையையும் அசல் லேபிளுடன் சரிபார்த்தேன்."),key=f"verified_{ver}")
        if "last_review" not in st.session_state: st.session_state.last_review=None
        signature=(text,basis,serving_size,serving_unit,tuple(values.values()))
        if st.session_state.last_review!=signature:
            st.session_state.last_review=signature
            # A new widget key for analysis ensures new data must be actively analysed.
            st.session_state.analysis=None
        if st.button(tr("Analyse verified values","சரிபார்த்த மதிப்புகளை பகுப்பாய்வு செய்"),type="primary",disabled=not verified or basis=="unknown" or all(v is None for v in values.values())):
            st.session_state.analysis=(signature,profile)
        if all(v is None for v in values.values()):
            st.info(tr("No numerical nutrition data found. Enter values if listed, or switch to Ingredient Analysis.","ஊட்டச்சத்து அளவுகள் கிடைக்கவில்லை. லேபிளில் இருந்தால் உள்ளிடவும் அல்லது பொருட்கள் பகுப்பாய்வைத் தேர்ந்தெடுக்கவும்."))
        st.caption(tr("The illustrative score uses any available verified scoring nutrient: total sugars, saturated fat, sodium or fibre. Missing values are excluded. A single-component result reflects only that nutrient. Per-serving values require the printed serving size for normalization.","சர்க்கரை, நிறைவுற்ற கொழுப்பு, சோடியம், நார்ச்சத்து ஆகியவற்றில் கிடைக்கும் சரிபார்க்கப்பட்ட மதிப்புகளை மட்டும் பயன்படுத்தி மாதிரி மதிப்பெண் கணக்கிடப்படும். ஒரே கூறு இருந்தால் அதன் மதிப்பு மட்டுமே காட்டப்படும். ஒரு பரிமாறலுக்கான மதிப்புகளுக்கு அச்சிடப்பட்ட பரிமாறல் அளவு தேவை."))

    st.subheader(tr("3. Ingredient keyword checks","3. பொருட்களின் சொல் சரிபார்ப்பு"))
    names={"wheat":tr("Wheat","கோதுமை"),"milk":tr("Milk-related word","பால் தொடர்பான சொல்"),"soy":tr("Soy","சோயா"),"nuts":tr("Nut-related word","கொட்டை தொடர்பான சொல்"),"egg":tr("Egg","முட்டை"),"sugar":tr("Sugar-related word","சர்க்கரை தொடர்பான சொல்")}
    flags=ingredient_flags(text)
    if text.strip():
        if flags: st.write(" · ".join(names[k] for k in flags))
        else: st.write(tr("No tracked keyword detected.","கண்காணிக்கப்பட்ட சொல் கிடைக்கவில்லை."))
        st.caption(tr("Literal matches anywhere on the label, including warnings. OCR may miss words. This is not allergen detection or proof of safety; check the original package.","எச்சரிக்கைகள் உட்பட லேபிளில் உள்ள சொற்களின் நேரடி பொருத்தங்கள். OCR சில சொற்களைத் தவறவிடலாம். இது ஒவ்வாமை கண்டறிதல் அல்லது பாதுகாப்புக்கான ஆதாரம் அல்ல; அசல் பொட்டலத்தைச் சரிபார்க்கவும்."))
    else: st.caption(tr("Add label text to check common ingredient keywords.","பொதுவான பொருட்களின் சொற்களைச் சரிபார்க்க லேபிள் உரையைச் சேர்க்கவும்."))
    
    st.subheader(tr("4. Explainable demonstration result","4. விளக்கமான மாதிரி முடிவு"))
    analysis=st.session_state.get("analysis")
    confirmed=verified and analysis==(signature,profile)
    if confirmed:
        st.markdown("**"+tr("Nutrition facts","ஊட்டச்சத்து விவரங்கள்")+" — "+basis_names[basis]+"**")
        report=[]
        for k,(_,unit,_) in DISPLAY_FIELDS.items():
            value=values[k]; note=tr("Verified label / entry","சரிபார்த்த லேபிள் / உள்ளீடு")
            if value is None and k=="energy_kj" and values["energy_kcal"] is not None:
                value=values["energy_kcal"]*4.184
                note=tr("Converted from kcal","kcal இலிருந்து மாற்றப்பட்டது")
            elif value is None and k=="energy_kcal" and values["energy_kj"] is not None:
                value=values["energy_kj"]/4.184
                note=tr("Converted from kJ","kJ இலிருந்து மாற்றப்பட்டது")
            report.append({tr("Nutrient","ஊட்டச்சத்து"):labels[k],tr("Quantity","அளவு"):f"{value:,.2f} {unit}" if value is not None else tr("Not available","கிடைக்கவில்லை"),tr("Source","ஆதாரம்"):note if value is not None else tr("Not reported","குறிப்பிடப்படவில்லை")})
        st.dataframe(report,hide_index=True,width="stretch")
        st.caption(tr("Energy in kcal and kJ describes the same quantity, not two separate nutrients.","kcal மற்றும் kJ இரண்டும் ஒரே ஆற்றலைக் குறிக்கும்; வேறு ஊட்டச்சத்துகள் அல்ல."))
        if basis=="100g" and any(values[k] is not None and values[k]>100 for k in DISPLAY_FIELDS if DISPLAY_FIELDS[k][1]=="g"):
            st.warning(tr("A nutrient exceeds 100 g per 100 g. Check the label or selected column.","100 கிராமுக்கு ஒரு ஊட்டச்சத்து 100 கிராமை விட அதிகமாக உள்ளது. லேபிளைச் சரிபார்க்கவும்."))
        if values["total_fat"] is not None and values["sat_fat"] is not None and values["sat_fat"]>values["total_fat"]:
            st.warning(tr("Saturated fat exceeds total fat. Verify the label entries.","நிறைவுற்ற கொழுப்பு மொத்த கொழுப்பை விட அதிகமாக உள்ளது. மதிப்புகளைச் சரிபார்க்கவும்."))
    result,reason=partial_demo_score(values,profile,basis,serving_size,serving_unit) if confirmed else (None,None)
    if result is not None:
        total,subs,weights,missing,normalized_basis=result
        score_title=tr("Single-component illustrative score","ஒரு கூறு மாதிரி மதிப்பெண்") if len(subs)==1 else (tr("Partial illustrative score","பகுதி மாதிரி மதிப்பெண்") if missing else tr("Illustrative score","மாதிரி மதிப்பெண்"))
        if len(subs)==1:
            st.warning(tr("Only one scoring nutrient is available. This number describes that component only, not the product overall.","ஒரு மதிப்பீட்டு ஊட்டச்சத்து மட்டுமே கிடைக்கிறது. இந்த எண் அந்த கூறை மட்டுமே குறிக்கும்; முழு உணவுப் பொருளை அல்ல."))
        if missing:
            st.warning(tr("Partial score — based on available verified components only. Not comparable with scores that use a different set of components; not a food safety or health rating.","பகுதி மதிப்பெண் — கிடைக்கும் சரிபார்க்கப்பட்ட கூறுகளின் அடிப்படையில் மட்டுமே. வேறு கூறுகளைக் கொண்ட மதிப்பெண்களுடன் ஒப்பிட முடியாது; இது உணவுப் பாதுகாப்பு அல்லது உடல்நல மதிப்பீடு அல்ல."))
        st.caption(tr("Scoring basis: ","மதிப்பீட்டு அடிப்படை: ")+basis_names[normalized_basis]+tr(" · Mass and volume scores are separate."," · எடை மற்றும் கனஅளவு மதிப்பெண்கள் தனித்தனியானவை."))
        if basis=="serving":
            st.caption(tr("Converted from the verified serving size: ","சரிபார்த்த பரிமாறல் அளவிலிருந்து மாற்றப்பட்டது: ")+f"{serving_size:g} {serving_unit}")
        a,b=st.columns([1,2])
        with a:
            with st.container(border=True):
                color,background,band,en,ta=score_band(total)
                st.markdown(f"""<div style="background:{background};border:2px solid {color};border-radius:16px;padding:18px;color:{color}">
                <div style="font-weight:600;font-size:1rem">{score_title}</div>
                <div style="font-size:2.8rem;font-weight:800;line-height:1.2">{total}<span style="font-size:1.15rem;font-weight:600"> / 100</span></div>
                <div style="height:10px;background:#d1d5db;border-radius:10px;overflow:hidden;margin:12px 0">
                <div role="progressbar" aria-valuenow="{total}" aria-valuemin="0" aria-valuemax="100" style="width:{total}%;height:100%;background:{color}"></div></div>
                <div style="font-weight:700">{tr(en,ta)} · {band}</div>
                </div>""",unsafe_allow_html=True)
                st.markdown(f"""<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;font-size:0.9rem;font-weight:600">
                <span style="color:#B91C1C;background:#FDE8E8;padding:3px 9px;border-radius:7px">0–50</span>
                <span style="color:#9A6700;background:#FFF2BF;padding:3px 9px;border-radius:7px">51–75</span>
                <span style="color:#137A42;background:#E1F5E8;padding:3px 9px;border-radius:7px">76–100</span></div>""",unsafe_allow_html=True)
                st.caption(tr("Colour bands are display categories only, not validated health or safety thresholds.","வண்ணப் பிரிவுகள் காட்சி வகைகள் மட்டுமே; சரிபார்க்கப்பட்ட உடல்நலம் அல்லது பாதுகாப்பு வரம்புகள் அல்ல."))
                st.caption(tr("Score coverage: ","மதிப்பெண் தரவு: ")+f"{len(subs)}/4")
                if missing:
                    st.caption(tr("Not included: ","சேர்க்கப்படாதவை: ")+", ".join(labels[k] for k in missing))
                st.caption(profile_labels[profile])
                st.caption(tr("Higher = higher fictional weighted index. Not a recommendation to eat or avoid a product.","அதிக மதிப்பு = கற்பனை எடையிட்ட குறியீட்டின் அதிக மதிப்பு. உணவை உண்ண அல்லது தவிர்க்கும் பரிந்துரை அல்ல."))
        with b:
            with st.container(border=True):
                st.markdown("**"+tr("Component score and weight","கூறு மதிப்பெண் மற்றும் எடை")+"**")
                for k in FIELDS:
                    if k in subs:
                        st.write(f"{labels[k]} · {subs[k]:.1f}/100 · ×{weights[k]}")
                        st.progress(int(subs[k]))
                    else:
                        st.caption(labels[k]+" — "+tr("Not reported; excluded","குறிப்பிடப்படவில்லை; சேர்க்கப்படவில்லை"))
        with st.expander(tr("How the score is calculated","மதிப்பெண் கணக்கிடும் முறை"),expanded=True):
            st.write(tr("Component scores use invented normalization scales, capped at 0–100, on a per-100-g or per-100-mL basis. The weighted average uses only available scoring components. The selected fictional profile changes the weights. These scales are not dietary limits, medical thresholds, or regulatory standards.","100 கிராம் அல்லது 100 மி.லி அடிப்படையில் கற்பனை அளவுகோல்கள் 0–100 வரை உள்ளன. கிடைக்கும் கூறுகள் மட்டுமே எடையிட்ட சராசரியில் சேர்க்கப்படும். இவை உணவு வரம்புகளோ மருத்துவ அளவுகளோ அல்ல."))
            st.code("Sugar: 100 × (1 − min(sugar_g / 40, 1))\nSat. fat: 100 × (1 − min(sat_fat_g / 20, 1))\nSodium: 100 × (1 − min(sodium_mg / 1000, 1))\nFibre: 100 × min(fibre_g / 10, 1)\nTotal = round(sum(available component × weight) / sum(available weights))")
        st.markdown("**"+tr("Suggested next steps","அடுத்த படிகள்")+"**")
        st.write(tr("• Compare illustrative scores only when they use the same basis, components and profile.\n• Review the original label, including serving size and allergen warnings.\n• Ask a qualified healthcare professional about individual dietary requirements.","• ஒரே அடிப்படை, கூறுகள், சுயவிவரம் கொண்ட மாதிரி மதிப்பெண்களை மட்டும் ஒப்பிடுங்கள்.\n• பரிமாறல் அளவு மற்றும் ஒவ்வாமை எச்சரிக்கைகள் உட்பட அசல் லேபிளைப் பாருங்கள்.\n• தனிப்பட்ட உணவுத் தேவைகளுக்கு தகுதியான மருத்துவ நிபுணரிடம் ஆலோசிக்கவும்."))
    elif confirmed:
        explanations={
            "basis":tr("Choose the printed nutrition label basis.","லேபிளில் உள்ள அளவு அடிப்படையைத் தேர்ந்தெடுக்கவும்."),
            "serving":tr("Enter the exact serving size in grams or mL printed on the label; verify the entries and analyse again.","லேபிளில் உள்ள பரிமாறல் அளவை கிராம் அல்லது மி.லி.யில் உள்ளிட்டு, சரிபார்த்து மீண்டும் பகுப்பாய்வு செய்யவும்."),
            "inconsistent":tr("Some nutrition entries appear inconsistent. Check the units, serving size, and nutrient quantities on the original label.","சில அளவுகள் முரண்படுகின்றன. அசல் லேபிளில் அலகு, பரிமாறல் அளவு மற்றும் ஊட்டச்சத்து மதிப்புகளைச் சரிபார்க்கவும்."),
            "coverage":tr("No scoring nutrient is available. Enter any verified quantity for total sugars, saturated fat, sodium or fibre. Other nutrients are shown in the nutrition report.","மதிப்பீட்டு ஊட்டச்சத்து கிடைக்கவில்லை. சர்க்கரை, நிறைவுற்ற கொழுப்பு, சோடியம் அல்லது நார்ச்சத்தில் கிடைக்கும் சரிபார்க்கப்பட்ட அளவை உள்ளிடவும். மற்ற ஊட்டச்சத்துகள் அறிக்கையில் இருக்கும்."),
        }
        st.info(tr("Nutrition report completed. Score not available: ","ஊட்டச்சத்து அறிக்கை முடிந்தது. மதிப்பெண் கிடைக்கவில்லை: ")+explanations.get(reason,""))
    else:
        st.info(tr("Verify the label data and select Analyse to generate the nutrition report.","ஊட்டச்சத்து அறிக்கையை உருவாக்க தரவைச் சரிபார்த்து பகுப்பாய்வு செய்யுங்கள்."))


else:
    st.subheader(tr("3. Ingredient analysis","3. பொருட்கள் பகுப்பாய்வு"))
    # Separate likely ingredient text from warnings and other label content.
    def ingredient_report(raw):
        heading=re.search(r"\b(?:ingredients?|dients?)\s*[:\-]|பொருட்கள்\s*:",raw,re.I)
        source=raw[heading.end():] if heading else raw
        # Label warnings, manufacturing details and nutrition facts are not ingredients.
        stop=re.search(r"(?im)^.*?(?:allergen|zen information|manufactur|factured|shared equipment|(?:may|also) contain|storage conditions|rage conditions|packaging|registration|nutrition facts|ஒவ்வாமை|சேமிப்பு).*?$",source)
        # A heading on the SAME line as a warning should only truncate at that warning.
        boundary=stop.start() if stop else len(source)
        if stop:
            inline=re.search(r"(?i)\b(?:allergen information|allergen advice|may contain|manufactured on|storage conditions|nutrition facts)\b",source[stop.start():stop.end()])
            if inline and source[stop.start():stop.start()+inline.start()].strip().endswith("."):
                boundary=stop.start()+inline.start()
        ingredients=source[:boundary]
        # Match longer phrases first to prevent duplicate matches (e.g., milk solids / milk).
        rules=[
            (r"\bmilk\s+solids?\b|பால்\s+திடப்பொருட்கள்","Milk solids","பால் திடப்பொருட்கள்","Dairy ingredient","பால் சார்ந்த பொருள்"),
            (r"\bcocoa\s+butter\b|கோகோ\s+வெண்ணெய்","Cocoa butter","கோகோ வெண்ணெய்","Cocoa-derived fat","கோகோவிலிருந்து பெறப்படும் கொழுப்பு"),
            (r"\bcocoa\s+solids?\b|கோகோ\s+திடப்பொருட்கள்","Cocoa solids","கோகோ திடப்பொருட்கள்","Cocoa component","கோகோ மூலப்பொருள்"),
            (r"\b(?:sugar|sucrose)\b|சர்க்கரை","Sugar","சர்க்கரை","Sweetening ingredient","இனிப்பு சேர்க்கும் பொருள்"),
            (r"\b(?:wheat\s+flour)\b|கோதுமை\s+மாவு","Wheat flour","கோதுமை மாவு","Grain-based ingredient","தானிய மூலப்பொருள்"),
            (r"\b(?:palm\s+oil)\b|பாமாயில்","Palm oil","பாமாயில்","Oil / fat ingredient","எண்ணெய் / கொழுப்பு"),
            (r"\b(?:cocoa\s+powder)\b|கோகோ\s+தூள்","Cocoa powder","கோகோ தூள்","Cocoa ingredient","கோகோ மூலப்பொருள்"),
            (r"\b(?:rolled\s+oats|oat\s+flakes|oats)\b|ஓட்ஸ்","Oats","ஓட்ஸ்","Grain ingredient","தானிய மூலப்பொருள்"),
            (r"\b(?:salt)\b|உப்பு","Salt","உப்பு","Seasoning","சுவை சேர்க்கும் பொருள்"),
            (r"\b(?:ethyl\s+vanillin)\b|எத்தில்\s+வனிலின்","Ethyl vanillin","எத்தில் வனிலின்","Flavouring substance","மணமூட்டும் சேர்க்கை"),
        ]
        # Common packaged-food ingredients across categories, not product brands.
        rules.extend([
            (r"\b(?:maida|refined wheat flour|all purpose flour)\b|மைதா","Refined flour","மைதா","Flour ingredient","மாவுப் பொருள்"),
            (r"\b(?:rice flour|rice)\b|அரிசி","Rice / rice flour","அரிசி / அரிசி மாவு","Grain ingredient","தானியப் பொருள்"),
            (r"\b(?:corn flour|corn starch|maize starch|cornstarch)\b|சோள மாவு","Corn flour / starch","சோள மாவு","Starch ingredient","மாவுச்சத்து"),
            (r"\b(?:potatoes|potato)\b|உருளைக்கிழங்கு","Potato","உருளைக்கிழங்கு","Vegetable ingredient","காய்கறிப் பொருள்"),
            (r"\b(?:water)\b|தண்ணீர்","Water","தண்ணீர்","Liquid ingredient","திரவப் பொருள்"),
            (r"\b(?:sunflower oil|soybean oil|vegetable oil|canola oil|groundnut oil|rice bran oil)\b|தாவர எண்ணெய்","Listed vegetable oil","தாவர எண்ணெய்","Oil ingredient","எண்ணெய்ப் பொருள்"),
            (r"\b(?:glucose syrup|fructose syrup|invert sugar syrup|corn syrup)\b","Sugar syrup","சர்க்கரை பாகு","Sweetening ingredient","இனிப்பு சேர்க்கும் பொருள்"),
            (r"\b(?:jaggery|honey)\b|வெல்லம்|தேன்","Jaggery / honey","வெல்லம் / தேன்","Sweetening ingredient","இனிப்பு சேர்க்கும் பொருள்"),
            (r"\b(?:milk powder|skimmed milk powder|whole milk powder)\b|பால் தூள்","Milk powder","பால் தூள்","Dairy ingredient","பால் சார்ந்த பொருள்"),
            (r"\b(?:whey|casein|caseinate)\b","Whey / casein term","பால் புரதம் தொடர்பான சொல்","Milk-derived ingredient","பால் சார்ந்த பொருள்"),
            (r"\b(?:yogurt|yoghurt|curd)\b|தயிர்","Yogurt / curd","தயிர்","Dairy ingredient","பால் சார்ந்த பொருள்"),
            (r"\b(?:soy protein|soya protein|soy flour|soya flour)\b|சோயா","Soy ingredient","சோயா","Legume ingredient","பருப்பு வகை"),
            (r"\b(?:peanuts?|almonds?|cashews?|hazelnuts?|walnuts?)\b|வேர்க்கடலை|முந்திரி|பாதாம்","Nut / peanut term","கொட்டை / வேர்க்கடலை","Ingredient to check against allergen declaration","ஒவ்வாமை அறிவிப்பில் சரிபார்க்கவும்"),
            (r"\b(?:egg powder|eggs?)\b|முட்டை","Egg ingredient","முட்டை","Egg-derived ingredient","முட்டை சார்ந்த பொருள்"),
            (r"\b(?:chickpea flour|gram flour|besan|lentils?|chickpeas?)\b|கடலை மாவு|பருப்பு","Pulses / pulse flour","பருப்பு / பருப்பு மாவு","Legume ingredient","பருப்பு வகை"),
            (r"\b(?:tomato paste|tomato puree|tomatoes|tomato)\b|தக்காளி","Tomato ingredient","தக்காளி","Vegetable ingredient","காய்கறிப் பொருள்"),
            (r"\b(?:onion powder|garlic powder|spices|chilli powder|black pepper|turmeric)\b|மசாலா|மஞ்சள்","Spice / seasoning term","மசாலா / சுவையூட்டி","Flavour ingredient","சுவைப் பொருள்"),
            (r"\b(?:fruit juice|fruit pulp|fruit concentrate|fruit puree)\b|பழச்சாறு","Fruit ingredient","பழப் பொருள்","Fruit-derived ingredient","பழத்திலிருந்து பெறப்படும் பொருள்"),
            (r"\b(?:vinegar)\b|வினிகர்","Vinegar","வினிகர்","Acidic flavour ingredient","புளிப்புச் சுவைப் பொருள்"),
            (r"\b(?:yeast|baking powder|baking soda)\b","Leavening ingredient","மாவை உயர்த்தும் பொருள்","Used in raising dough or batter","மாவு அல்லது கலவை உயர உதவும் பொருள்"),
            (r"\b(?:flavouring|flavoring|added flavour|added flavor)\b","Declared flavouring","அறிவிக்கப்பட்ட மணமூட்டி","Flavour category stated on label","லேபிளில் குறிப்பிடப்பட்ட மணமூட்டி"),
            (r"\b(?:preservatives?|stabilisers?|stabilizers?|thickeners?|acidity regulators?|colourings?|colorings?|antioxidants?)\b","Declared additive category","அறிவிக்கப்பட்ட சேர்க்கை வகை","Check exact type and code on label","சரியான வகை மற்றும் குறியீட்டைச் சரிபார்க்கவும்"),
        ])
        rows=[]
        matched=[]
        for pattern,en,ta,role_en,role_ta in rules:
            m=re.search(pattern,ingredients,re.I)
            if m and not (en=="Declared flavouring" and re.search(r"ethyl\s+vanillin",ingredients,re.I)):
                tail=ingredients[m.end():]
                pct=re.match(r"\s*\(\s*(\d+(?:\.\d+)?\s*%)[* ]*\)",tail)
                rows.append((m.start(),tr(en,ta),tr(role_en,role_ta),m.group(0)+(f" ({pct.group(1)})" if pct else "")))
                matched.append(m.group(0))
        # Recognize codes ONLY in a clearly labelled emulsifier, INS or E-number context.
        code_contexts=[]
        for m in re.finditer(r"(?i)(?:emulsifiers?|preservatives?|stabili[sz]ers?|thickeners?|acidity regulators?|colou?rs?|antioxidants?)\s*\(([^)]{1,100})\)|\bINS\s*[:\-]?\s*(\d{3,4})|\bE\s*-?\s*(\d{3,4})\b",ingredients):
            code_contexts.append((m.start(),next(g for g in m.groups() if g is not None)))
        codes={}
        for pos,chunk in code_contexts:
            for code in re.findall(r"\b\d{3,4}\b",chunk): codes.setdefault(code,pos)
        additives={"442":("Ammonium salts of phosphatidic acid","பாஸ்பாடிடிக் அமிலத்தின் அமோனியம் உப்புகள்"),"476":("Polyglycerol esters of interesterified ricinoleic acid (PGPR)","பாலிகிளிசரால் ரிசினோலெயிக் அமில எஸ்டர்கள் (PGPR)")}
        for code,pos in codes.items():
            if code in additives:
                en,ta=additives[code]
                rows.append((pos,f"INS {code} · {tr(en,ta)}",tr("Emulsifier","கலப்பூக்கி"),code))
            else:
                rows.append((pos,f"INS / code {code}",tr("Unknown code — verify on label","தெரியாத குறியீடு — லேபிளில் சரிபார்க்கவும்"),code))
        rows.sort(key=lambda x:x[0])
        # Context snippets rather than inference of confirmed allergies.
        warnings=[]
        for line in raw.splitlines():
            if re.search(r"(?i)allergen|zen information|may contain|equipment|factured|also processes|\b(?:milk|whey|casein|nuts?|peanuts?|almonds?|cashews?|wheat|soy|soya|eggs?|sesame|fish|shellfish)\b|ஒவ்வாமை|பால்|கோதுமை|சோயா|முட்டை|வேர்க்கடலை",line):
                if line.strip(): warnings.append(line.strip())
        # Open-ended inventory: keep every comma/semicolon-separated label entry.
        # Preserve commas inside parentheses (e.g., additive code groups).
        items=[]; token=[]; depth=0
        for char in ingredients:
            if char in "([": depth+=1
            elif char in ")]": depth=max(0,depth-1)
            if char in ",;" and depth==0:
                if "".join(token).strip(): items.append("".join(token).strip())
                token=[]
            else: token.append(char)
        if "".join(token).strip(): items.append("".join(token).strip())
        return ingredients.strip(),rows,warnings,items
    if not text.strip():
        st.info(tr("Upload a photo or enter ingredients above. A nutrition table is not required.","படத்தைப் பதிவேற்றவும் அல்லது பொருட்களை உள்ளிடவும். ஊட்டச்சத்து அட்டவணை தேவையில்லை."))
    else:
        ingredient_text,rows,warnings,items=ingredient_report(text)
        st.caption(tr("Matches are based on editable OCR text. Verify every item on the original label; untranslated/unknown ingredients can be missed.","திருத்தக்கூடிய OCR உரையை அடிப்படையாகக் கொண்ட பொருத்தங்கள். ஒவ்வொரு பொருளையும் அசல் லேபிளில் சரிபார்க்கவும்; சில பொருட்கள் விடுபடலாம்."))
        a,b=st.columns(2)
        a.metric(tr("Known ingredient / additive matches","அடையாளம் காணப்பட்ட பொருட்கள்"),len(rows))
        b.metric(tr("Allergen-related lines","சரிபார்க்க வேண்டிய எச்சரிக்கைகள்"),len(warnings))
        if rows:
            st.dataframe([{tr("Recognised item","அடையாளம் கண்ட பொருள்"):name,tr("Function","பயன்பாடு"):role,tr("Label evidence","லேபிள் ஆதாரம்"):evidence} for _,name,role,evidence in rows],hide_index=True,width="stretch")
        else:
            st.info(tr("No entries in the small built-in dictionary matched. Check the OCR and original package.","சிறிய உள்ளமைந்த அகராதியில் பொருத்தம் இல்லை. OCR உரையையும் அசல் பொட்டலத்தையும் சரிபார்க்கவும்."))
        st.markdown("**"+tr("Full extracted ingredient inventory","முழு பொருட்கள் பட்டியல்")+"**")
        st.caption(tr("Unfamiliar entries are retained as label text; an unmatched or partially matched entry must be reviewed, not assigned an invented function.","அறியாத பொருட்களும் லேபிள் உரையாக வைக்கப்படும்; பொருத்தமில்லாத அல்லது பகுதி பொருத்தமுள்ள உரையைச் சரிபார்க்க வேண்டும். கற்பனையான பயன்பாடு வழங்கப்படாது."))
        for item in items:
            st.text("• "+re.sub(r"\s+"," ",item))
        if not items: st.info(tr("No ingredient inventory detected; correct the label text above.","பொருட்கள் பட்டியல் கண்டறியப்படவில்லை; மேலே உரையைத் திருத்தவும்."))
        with st.expander(tr("Ingredient text to review (including unknown items)","சரிபார்க்க வேண்டிய பொருட்களின் உரை"),expanded=True):
            st.text(ingredient_text or text)
        st.markdown("**"+tr("Allergen and shared-equipment wording to verify","ஒவ்வாமை மற்றும் பகிரப்பட்ட உபகரண எச்சரிக்கைகள்")+"**")
        if warnings:
            for line in warnings: st.text(line)
        else:
            st.info(tr("No tracked warning wording was found. This does not establish that allergens are absent.","கண்காணிக்கப்பட்ட எச்சரிக்கை சொற்கள் கிடைக்கவில்லை. ஒவ்வாமை பொருட்கள் இல்லை என்று இதனால் உறுதி செய்ய முடியாது."))
        st.warning(tr("This report does not establish product safety or suitability for any medical condition. Check the original ingredient and allergen declaration. No numerical health score is generated without verified nutrition quantities.","இது உணவின் பாதுகாப்பையோ மருத்துவ நிலைக்கு ஏற்றதா என்பதையோ உறுதி செய்யாது. அசல் பொருட்கள் மற்றும் ஒவ்வாமை அறிவிப்பைச் சரிபார்க்கவும். சரிபார்க்கப்பட்ட ஊட்டச்சத்து அளவுகள் இல்லாமல் மதிப்பெண் உருவாக்கப்படாது."))
        st.caption(tr("Additive reference: FAO/WHO Codex GSFA (INS 442 and 476). Other codes are preserved for review rather than guessed. The built-in dictionary is not exhaustive.","சேர்க்கை ஆதாரம்: FAO/WHO Codex GSFA (INS 442, 476). மற்ற குறியீடுகள் சரிபார்ப்புக்காக வைக்கப்படும். அகராதி முழுமையானது அல்ல."))
        st.markdown("[Codex GSFA](https://codex.fao.org/codex-texts/codex-online-databases/gsfa/food-additives-list/food-additive-details?additiveId=aae9e6be-249a-f111-b8dc-70a8a5613865)")

st.divider()
st.caption(tr("Prototype: local Tesseract OCR + deterministic text matching + illustrative weighted scoring. No external AI API, database, account, or medical-record form. Uploaded images are processed in app memory, not deliberately saved by the app; a public host may keep operational logs. Use synthetic or non-personal product labels only.","மாதிரி: Tesseract OCR + நேரடி சொல் பொருத்தம் + கற்பனை எடையிட்ட மதிப்பீடு. வெளிப்புற AI API, தரவுத்தளம், கணக்கு அல்லது மருத்துவப் பதிவு படிவம் இல்லை. பதிவேற்றப்பட்ட படங்கள் செயலியின் நினைவகத்தில் செயலாக்கப்படுகின்றன; செயலி அவற்றைச் சேமிப்பதில்லை. பொது ஹோஸ்டில் செயல்பாட்டுப் பதிவுகள் இருக்கலாம். கற்பனை அல்லது தனிப்பட்ட தகவல் இல்லாத லேபிள்களை மட்டும் பயன்படுத்தவும்."))
