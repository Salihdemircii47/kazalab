import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from pipeline import tutanagi_sahneye_cevir, tutanak_bolgelerini_kirp

ORNEK = {
    "yollar": [
        {"ad": "Ergenekon Cd.", "eksen": "yatay", "tek_yon": True, "akis_yonu": "sola", "serit_sayisi": 2},
        {"ad": "Kutlubey Sk.", "eksen": "dikey", "tek_yon": False, "akis_yonu": None, "serit_sayisi": 2},
    ],
    "araclar": [
        {"etiket": "A", "marka_model": "Volkswagen Golf", "yol": "Kutlubey Sk.", "yon": "asagi",
         "manevra": "duz", "tutanak_temas": "on_sol"},
        {"etiket": "B", "marka_model": "Opel Astra", "yol": "Ergenekon Cd.", "yon": "sola",
         "manevra": "saga_don", "hatali_serite_giris": True, "tutanak_temas": "on_sag"},
    ],
}

SATIRLAR = [
    {"text": "8-Uygun Kutulara (x) İşareti Koyunuz", "box": [50, 280, 600, 298]},
    {"text": "7 Aracın ilk darbe aldığı yeri", "box": [50, 765, 600, 783]},
    {"text": "9 Çarpışma yerinin ve anının taslağını çiziniz.", "box": [50, 970, 600, 988]},
    {"text": "10 Sürücü görüşleri", "box": [50, 1258, 600, 1276]},
    {"text": "Sürücülerin İmzaları", "box": [50, 1522, 600, 1540]},
]


class TutanakKirpmaTests(unittest.TestCase):
    def test_bolum_basliklarindan_dort_kirpinti_uretir(self):
        with tempfile.TemporaryDirectory() as klasor:
            yol = os.path.join(klasor, "t.png")
            Image.new("RGB", (1153, 1600), "white").save(yol)
            kirpintilar = tutanak_bolgelerini_kirp(yol, SATIRLAR)
        etiketler = [etiket for etiket, _ in kirpintilar]
        self.assertEqual(len(kirpintilar), 4)
        self.assertIn("9. bölüm — kaza krokisi", etiketler)
        kroki = dict(kirpintilar)["9. bölüm — kaza krokisi"]
        self.assertGreaterEqual(kroki.width, 1800)

    def test_baslik_bulunamazsa_kirpinti_yok(self):
        with tempfile.TemporaryDirectory() as klasor:
            yol = os.path.join(klasor, "t.png")
            Image.new("RGB", (800, 1000), "white").save(yol)
            self.assertEqual(tutanak_bolgelerini_kirp(yol, []), [])


class SahneCikarimiTests(unittest.TestCase):
    def test_tutarsiz_cevap_duzeltilir_lite_modele_dusulmez_plaka_maskelenir(self):
        hatali = json.loads(json.dumps(ORNEK))
        hatali["araclar"][1]["yon"] = "saga"
        dogru = dict(ORNEK, kroki_gozlemi="A kutusu 34 LR 183 Kutlubey üst kolunda.")
        client = Mock()
        client.models.generate_content.side_effect = [
            SimpleNamespace(text=json.dumps(hatali)),
            SimpleNamespace(text=json.dumps(dogru)),
        ]
        with tempfile.TemporaryDirectory() as klasor:
            yol = os.path.join(klasor, "t.png")
            Image.new("RGB", (1153, 1600), "white").save(yol)
            with patch("pipeline.genai.Client", return_value=client), patch(
                "pipeline.SAHNE_MODELLERI", ["guclu-model"]
            ):
                sahne, model = tutanagi_sahneye_cevir("ocr", yol, SATIRLAR)

        self.assertEqual(model, "guclu-model")
        self.assertEqual(client.models.generate_content.call_count, 2)
        ikinci = client.models.generate_content.call_args_list[1].kwargs
        self.assertTrue(any("doğrulama hatasını" in str(parca) for parca in ikinci["contents"]))
        self.assertEqual(ikinci["config"].temperature, 0)
        self.assertNotIn("34 LR 183", sahne.kroki_gozlemi)

    def test_sahne_modelleri_lite_icermez(self):
        import pipeline
        self.assertFalse(any("lite" in m for m in pipeline.SAHNE_MODELLERI))


if __name__ == "__main__":
    unittest.main()
