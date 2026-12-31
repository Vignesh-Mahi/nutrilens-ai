import streamlit as st
from io import BytesIO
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

labels={
    "sugar":tr("Total sugars","மொத்த சர்க்கரை"),
    "sat_fat":tr("Saturated fat","நிறைவுற்ற கொழுப்பு"),
    "sodium":tr("Sodium","சோடியம்"),
    "fiber":tr("Dietary fibre","நார்ச்சத்து"),
}
profile_labels={
    "general":tr("General demo","பொது மாதிரி"),
    "sugar":tr("Simulated sugar focus","சர்க்கரை கவன மாதிரி"),
    "fat":tr("Simulated saturated-fat focus","கொழுப்பு கவன மாதிரி"),
    "sodium":tr("Simulated sodium focus","சோடியம் கவன மாதிரி"),
}
st.sidebar.subheader(tr("Demo settings","மாதிரி அமைப்புகள்"))
profile=st.sidebar.selectbox(tr("Fictional comparison profile","கற்பனை ஒப்பீட்டு சுயவிவரம்"),list(PROFILES),format_func=profile_labels.get)
st.sidebar.caption(tr("Changes only the mathematical example weights; not personalised medical advice.","கணித மாதிரியின் எடைகளை மட்டுமே மாற்றும்; தனிப்பட்ட மருத்துவ ஆலோசனை அல்ல."))
st.sidebar.divider()
st.sidebar.markdown("**Pollachi Institute of Engineering and Technology**")
st.sidebar.caption("NutriLens AI • Project prototype")
st.markdown(f"""<div class="hero"><div class="eyebrow">NUTRILENS AI / PIETECH</div><h1>{tr('Understand what is on your food label.','உணவுப் பொட்டலத் தகவலைப் புரிந்துகொள்ளுங்கள்.')}</h1><p>{tr('Scan a label, verify the extracted values, and explore an explainable demonstration score.','உணவுப் பொட்டலத்தை ஸ்கேன் செய்து, மதிப்புகளைச் சரிபார்த்து, விளக்கமான மாதிரி மதிப்பெண்ணைப் பாருங்கள்.')}</p></div>""",unsafe_allow_html=True)
st.warning(tr("Educational prototype only. Scores are fictional, not clinically validated, not a food safety rating or treatment advice. Do not upload medical records or personal information.","கல்வி மாதிரி மட்டுமே. மதிப்பெண்கள் கற்பனையானவை; மருத்துவ ரீதியாகச் சரிபார்க்கப்படவில்லை. உணவுப் பாதுகாப்பு மதிப்பீடோ சிகிச்சை ஆலோசனையோ அல்ல. மருத்துவப் பதிவுகள் அல்லது தனிப்பட்ட தகவலைப் பதிவேற்ற வேண்டாம்."))

if "label_text" not in st.session_state: st.session_state.label_text=""
if "reset_counter" not in st.session_state: st.session_state.reset_counter=0
if "field_version" not in st.session_state: st.session_state.field_version=0

def set_text(value):
    st.session_state.label_text=value
    st.session_state.field_version+=1
def use_sample(sample): set_text(SAMPLES[sample])
def clear():
    set_text("")
    st.session_state.reset_counter+=1

st.subheader(tr("1. Scan or try a sample","1. ஸ்கேன் அல்லது மாதிரி"))
scan,example=st.columns([1.2,1])
with scan:
    with st.container(border=True):
        st.markdown("**"+tr("Upload food label","உணவுப் பொட்டலத்தைப் பதிவேற்று")+"**")
        upload=st.file_uploader(tr("Photo of ingredients and nutrition facts (no personal data)","பொருட்கள் மற்றும் ஊட்டச்சத்து அட்டவணையின் படம் (தனிப்பட்ட தகவல் வேண்டாம்)"),type=["png","jpg","jpeg","webp"],key=f"upload_{st.session_state.reset_counter}")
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
        st.write(tr("Try two sample labels to show how the score changes. No uploaded photo required.","மதிப்பெண் மாற்றத்தை விளக்க இரண்டு மாதிரி லேபிள்களை முயற்சிக்கவும். படம் தேவையில்லை."))
        st.button(tr("Cocoa crunch biscuits","கோகோ பிஸ்கட்"),on_click=use_sample,args=("biscuit",),use_container_width=True)
        st.button(tr("Plain oat flakes","சாதாரண ஓட்ஸ்"),on_click=use_sample,args=("oats",),use_container_width=True)
        st.button(tr("Clear session inputs","உள்ளீடுகளை அழி"),on_click=clear,use_container_width=True)
        st.caption(tr("Sample data is invented for the presentation. OCR and manual entry work without any paid AI API.","மாதிரித் தரவு விளக்கக்காட்சிக்காக உருவாக்கப்பட்டது. OCR மற்றும் கைமுறை உள்ளீட்டிற்கு கட்டண AI API தேவையில்லை."))

st.subheader(tr("2. Review extracted data","2. எடுக்கப்பட்ட தரவைச் சரிபார்"))
with st.container(border=True):
    text=st.text_area(tr("Editable label text","திருத்தக்கூடிய லேபிள் உரை"),key="label_text",on_change=lambda: setattr(st.session_state,"field_version",st.session_state.field_version+1),height=160,placeholder=tr("OCR output appears here. You can also type the label text.","OCR உரை இங்கு வரும். உரையை நீங்களும் உள்ளிடலாம்."))
    st.button(tr("Read values from text","உரையிலிருந்து மதிப்புகளை எடு"),on_click=lambda: setattr(st.session_state,"field_version",st.session_state.field_version+1))
    parsed=parse_label(text)
    ver=st.session_state.field_version
    st.caption(tr("Enter per 100 g values only. Check the original label, especially if it has multiple columns or quantities per serving. Blank is unknown, never zero.","100 கிராமுக்கான மதிப்புகளை மட்டும் உள்ளிடுங்கள். பல நெடுவரிசைகள் அல்லது ஒரு பரிமாறலுக்கான அளவுகள் இருந்தால் அசல் லேபிளைச் சரிபார்க்கவும். காலியானது தெரியாத மதிப்பு; பூஜ்யம் அல்ல."))
    def unverify():
        st.session_state[f"verified_{ver}"]=False
        st.session_state.analysis=None
    cols=st.columns(2)
    values={}
    for i,k in enumerate(FIELDS):
        with cols[i%2]:
            values[k]=st.number_input(f"{labels[k]} ({FIELDS[k][1]} / 100 g)",min_value=0.0,max_value=100000.0 if k=="sodium" else 100.0,value=parsed[k],step=0.1,format="%.2f",key=f"{k}_{ver}",on_change=unverify)
    verified=st.checkbox(tr("I verified all four numbers and confirm they are per 100 g.","நான்கு மதிப்புகளையும் சரிபார்த்தேன்; அவை 100 கிராமுக்கானவை."),key=f"verified_{ver}")
    if "last_review" not in st.session_state: st.session_state.last_review=None
    signature=(text,tuple(values.values()))
    if st.session_state.last_review!=signature:
        st.session_state.last_review=signature
        # A new widget key for analysis ensures new data must be actively analysed.
        st.session_state.analysis=None
    if st.button(tr("Analyse verified values","சரிபார்த்த மதிப்புகளை பகுப்பாய்வு செய்"),type="primary",disabled=not verified or any(v is None for v in values.values())):
        st.session_state.analysis=(signature,profile)
    if any(v is None for v in values.values()):
        st.info(tr("All four values are required for a score. Edit or enter missing data.","மதிப்பெண்ணுக்கு நான்கு மதிப்புகளும் தேவை. விடுபட்ட தரவை உள்ளிடவும்."))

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
if verified and analysis==(signature,profile):
    total,subs,weights=score(values,profile)
    a,b=st.columns([1,2])
    with a:
        with st.container(border=True):
            st.metric(tr("Illustrative score","மாதிரி மதிப்பெண்"),f"{total} / 100")
            st.progress(total)
            st.caption(profile_labels[profile])
            st.caption(tr("Higher = higher fictional weighted index. Not a recommendation to eat or avoid a product.","அதிக மதிப்பு = கற்பனை எடையிட்ட குறியீட்டின் அதிக மதிப்பு. உணவை உண்ண அல்லது தவிர்க்கும் பரிந்துரை அல்ல."))
    with b:
        with st.container(border=True):
            st.markdown("**"+tr("Component score and weight","கூறு மதிப்பெண் மற்றும் எடை")+"**")
            for k in FIELDS:
                st.write(f"{labels[k]} · {subs[k]:.1f}/100 · ×{weights[k]}")
                st.progress(int(subs[k]))
    with st.expander(tr("How the score is calculated","மதிப்பெண் கணக்கிடும் முறை"),expanded=True):
        st.write(tr("The four component scores use invented normalization scales, capped at 0–100. The selected fictional profile changes the weights. The scales are not dietary limits, medical thresholds, or regulatory standards.","நான்கு கூறுகளுக்கான கற்பனை அளவுகோல்கள் 0–100 வரை வரையறுக்கப்படுகின்றன. தேர்ந்தெடுத்த கற்பனை சுயவிவரம் எடைகளை மாற்றுகிறது. இவை உணவு வரம்புகளோ மருத்துவ அளவுகளோ ஒழுங்குமுறைத் தரங்களோ அல்ல."))
        st.code("Sugar: 100 × (1 − min(sugar_g / 40, 1))\nSat. fat: 100 × (1 − min(sat_fat_g / 20, 1))\nSodium: 100 × (1 − min(sodium_mg / 1000, 1))\nFibre: 100 × min(fibre_g / 10, 1)\nTotal = round(sum(component × weight) / sum(weights))")
    st.markdown("**"+tr("Suggested next steps","அடுத்த படிகள்")+"**")
    st.write(tr("• Compare two products using the same per-100-g basis.\n• Review the original label, including serving size and allergen warnings.\n• Ask a qualified healthcare professional about individual dietary requirements.","• ஒரே 100 கிராம் அடிப்படையில் இரண்டு பொருட்களை ஒப்பிடுங்கள்.\n• பரிமாறல் அளவு மற்றும் ஒவ்வாமை எச்சரிக்கைகள் உட்பட அசல் லேபிளைப் பாருங்கள்.\n• தனிப்பட்ட உணவுத் தேவைகளுக்கு தகுதியான மருத்துவ நிபுணரிடம் ஆலோசிக்கவும்."))
else:
    st.info(tr("Verify the label data and select Analyse to generate a result for the current profile.","தற்போதைய சுயவிவரத்துக்கான முடிவைப் பெற தரவைச் சரிபார்த்து பகுப்பாய்வு செய்யுங்கள்."))

st.divider()
st.caption(tr("Prototype: local Tesseract OCR + deterministic text matching + illustrative weighted scoring. No external AI API, database, account, or medical-record form. Uploaded images are processed in app memory, not deliberately saved by the app; a public host may keep operational logs. Use synthetic or non-personal product labels only.","மாதிரி: Tesseract OCR + நேரடி சொல் பொருத்தம் + கற்பனை எடையிட்ட மதிப்பீடு. வெளிப்புற AI API, தரவுத்தளம், கணக்கு அல்லது மருத்துவப் பதிவு படிவம் இல்லை. பதிவேற்றப்பட்ட படங்கள் செயலியின் நினைவகத்தில் செயலாக்கப்படுகின்றன; செயலி அவற்றைச் சேமிப்பதில்லை. பொது ஹோஸ்டில் செயல்பாட்டுப் பதிவுகள் இருக்கலாம். கற்பனை அல்லது தனிப்பட்ட தகவல் இல்லாத லேபிள்களை மட்டும் பயன்படுத்தவும்."))
