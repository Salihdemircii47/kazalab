import os
import tempfile
import unittest

from sahne import Sahne, onizleme_ciz, render_video

ORNEK = {
    "kavsak_kollari": ["ust", "alt", "sol", "sag"],
    "yollar": [
        {"ad": "Ergenekon Cd.", "eksen": "yatay", "tek_yon": True, "akis_yonu": "sola", "serit_sayisi": 2},
        {"ad": "Kutlubey Sk.", "eksen": "dikey", "tek_yon": False, "akis_yonu": None, "serit_sayisi": 2},
    ],
    "araclar": [
        {"etiket": "A", "marka_model": "Volkswagen Golf", "yol": "Kutlubey Sk.", "yon": "asagi", "serit": 0,
         "manevra": "duz", "hatali_serite_giris": False, "tutanak_temas": "on_sol"},
        {"etiket": "B", "marka_model": "Opel Astra", "yol": "Ergenekon Cd.", "yon": "sola", "serit": 0,
         "manevra": "saga_don", "hatali_serite_giris": True, "tutanak_temas": "on_sag"},
    ],
}


def _kopya(**degisiklik):
    import copy
    veri = copy.deepcopy(ORNEK)
    for yol, deger in degisiklik.items():
        hedef = veri
        parcalar = yol.split("__")
        for parca in parcalar[:-1]:
            hedef = hedef[int(parca)] if parca.isdigit() else hedef[parca]
        hedef[parcalar[-1]] = deger
    return veri


class SahneDogrulamaTests(unittest.TestCase):
    def test_tek_yonlu_yolda_ters_yon_reddedilir(self):
        with self.assertRaisesRegex(ValueError, "ters yönde"):
            Sahne.model_validate(_kopya(araclar__1__yon="saga"))

    def test_dikey_yolda_yatay_yon_reddedilir(self):
        with self.assertRaisesRegex(ValueError, "çelişiyor"):
            Sahne.model_validate(_kopya(araclar__0__yon="sola"))

    def test_t_kavsakta_olmayan_kola_gidis_reddedilir(self):
        with self.assertRaisesRegex(ValueError, "yol kolu"):
            Sahne.model_validate(_kopya(kavsak_kollari=["ust", "sol", "sag"]))

    def test_renk_kodla_atanir(self):
        sahne = Sahne.model_validate(_kopya(araclar__0__renk_hex="kirmizi"))
        self.assertEqual(sahne.araclar[0].renk_hex, "#d64545")


class SahneVideoTests(unittest.TestCase):
    def test_ornek_tutanak_videosu_tutanakla_uyumlu(self):
        sahne = Sahne.model_validate(ORNEK)
        with tempfile.TemporaryDirectory() as klasor:
            onizleme = os.path.join(klasor, "onizleme.png")
            video = os.path.join(klasor, "output.mp4")
            onizleme_ciz(sahne, onizleme)
            rapor = render_video(sahne, video)
            self.assertTrue(os.path.getsize(onizleme) > 10_000)
            self.assertTrue(os.path.getsize(video) > 50_000)
        self.assertEqual(rapor["hesaplanan_temas"], {"A": "on_sol", "B": "on_sag"})
        self.assertEqual(rapor["uyum"], "uyumlu")


if __name__ == "__main__":
    unittest.main()
