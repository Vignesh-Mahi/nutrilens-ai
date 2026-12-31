# NutriLens AI | PIETech
**Project demonstration prototype** — Pollachi Institute of Engineering and Technology

A free, bilingual Streamlit website for scanning a food label, reviewing OCR output, and demonstrating an explainable fictional score. No paid API, accounts, database or medical records are required.

## Quick demo
1. Choose English or தமிழ் in the sidebar.
2. Click **Cocoa crunch biscuits** or **Plain oat flakes**, or upload a sample image from the samples folder.
3. Confirm all four values are correct and per 100 g. Click **Analyse verified values**.
4. Show the mathematical score, component breakdown and literal ingredient keyword matches.
5. Choose a different fictional comparison profile in the sidebar, then analyse again to show the effect of weights.
6. Clear session inputs before the next demo.

The invented biscuit and oat sample scores for the general profile are 40/100 and 97/100 respectively. These scores are not real-world health evaluations.

## Free public hosting (recommended)
1. Download the ZIP and extract it. Open the nutrilens_ai folder.
2. Sign in to https://github.com and create a new **public** repository called nutrilens-ai. Do not upload personal records or product images containing personal data.
3. Upload app.py, engine.py, requirements.txt, packages.txt, README.md, and the samples folder. Include .streamlit/config.toml (create that file using GitHub's Add file > Create new file if hidden folders were omitted). Tests are optional.
4. Sign in at https://share.streamlit.io with your GitHub account.
5. Click Create app, choose the option for an existing GitHub app, select the repository, main branch (or your actual branch name), and app.py as the entrypoint. Use Python 3.12 in advanced settings if available.
6. Optionally choose nutrilensai as the app subdomain, subject to availability. Click Deploy.
7. Wait for installation, then open the actual URL Streamlit displays. The proposed URL is https://nutrilensai.streamlit.app only if that subdomain is available and selected successfully.
8. Test the sample buttons, upload samples/biscuit_label.png, and switch language. Use your actual public URL for the evaluation panel or QR code.

Hosting is subject to Streamlit Community Cloud limits and its terms. The host may sleep when idle; wake and test the app before presenting. No credit card or AI API key is needed by this source code.

Official docs:
- https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy
- https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies
- https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/file-organization

## Run offline on a laptop (Windows)
Install Python 3.12 from https://www.python.org (enable PATH), open the extracted project folder in Command Prompt, and run:

    py -3.12 -m venv .venv
    .venv\Scripts\activate.bat
    python -m pip install -r requirements.txt
    python -m streamlit run app.py

Open the URL printed in the terminal (normally http://localhost:8501). You may use the sample buttons immediately without Tesseract.

For image OCR, install Tesseract OCR via the official project installation guidance at https://tesseract-ocr.github.io/tessdoc/Installation.html and put the directory containing tesseract.exe in Windows PATH. Install English and Tamil language data. Check using:

    tesseract --list-langs

Look for eng and tam. Restart Command Prompt if needed. For Ubuntu/Debian: sudo apt install tesseract-ocr tesseract-ocr-eng tesseract-ocr-tam. The hosted Linux app automatically installs these via packages.txt.

For local tests:

    python -m unittest -v

## Architecture
Streamlit interface → uploaded image → Tesseract OCR → editable text → simple labelled nutrient parsing → confirmed per-100-g data → four-component weighted index → transparent component scores and next steps.

## Limits and safeguards
- "AI" is the project name: the prototype uses local OCR, deterministic text and numeric rules, not an LLM or trained nutrition model.
- Four manually verified values are required. Unknown values remain blank. Multi-column, low-quality, or per-serving labels require correction. No automatic serving-size conversion.
- The fictional scoring scales and weights are arbitrary teaching choices, not dietary recommendations, medical thresholds, regulatory grades or clinically validated outputs.
- Fictional profile choices demonstrate weighting only. The app never asks for diagnoses, medical records, names, ages, weight, or other personal details.
- Keyword matches are not allergen detection, absence checks or safety clearance.
- The app does not deliberately persist upload images, but a hosting provider may keep operational logs. Do not upload personal records.
- Tamil UI and English OCR were checked in development; Tamil OCR needs the installed Tamil language pack and should be separately verified on the deployed service.
- The app has been tested in Python 3.12 / Streamlit 1.69.0 with English sample OCR and simulated UI interactions; public hosting is not yet configured.
