import unittest
from pathlib import Path
from engine import SAMPLES, parse_label, score, extract_image, ingredient_flags, get_ocr_languages
class TestEngine(unittest.TestCase):
    def test_samples(self):
        self.assertEqual(score(parse_label(SAMPLES["biscuit"]),"general")[0],40)
        self.assertEqual(score(parse_label(SAMPLES["oats"]),"general")[0],97)
    def test_profile(self):
        a=parse_label(SAMPLES["biscuit"])
        self.assertLess(score(a,"sugar")[0],score(a,"general")[0])
    def test_missing(self):
        a=parse_label("Total sugars 5 g")
        self.assertIsNone(a["fiber"])
        with self.assertRaises(ValueError): score(a,"general")
    def test_units(self):
        self.assertEqual(parse_label("Sodium 0.3 g")["sodium"],300)
        self.assertEqual(parse_label("Total sugars 500 mg")["sugar"],0.5)
    def test_invalid(self):
        self.assertIsNone(parse_label("Total sugars 180 g")["sugar"])
        self.assertIsNone(parse_label("Total sugars 15 g\nTotal sugars 19 g")["sugar"])
    def test_flags(self):
        self.assertIn("wheat",ingredient_flags(SAMPLES["biscuit"]))
    def test_ocr(self):
        if "eng" not in get_ocr_languages(): self.skipTest("Tesseract English missing")
        for sample in SAMPLES:
            raw=(Path(__file__).parent/"samples"/f"{sample}_label.png").read_bytes()
            self.assertEqual(parse_label(extract_image(raw)),parse_label(SAMPLES[sample]))
if __name__=="__main__": unittest.main()
