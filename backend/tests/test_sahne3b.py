import os
import subprocess
import tempfile
import unittest

from PIL import ImageChops

from sahne import Sahne, _ffmpeg_yolu
from sahne3b import Animasyon3B, Kamera, baslik_metni, render_video_3b, yol_yazisi, zaman_plani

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

ARKADAN = {
    "yollar": [{"ad": "Bağdat Cd.", "eksen": "yatay", "tek_yon": True, "akis_yonu": "saga", "serit_sayisi": 2}],
    "araclar": [
        {"etiket": "A", "marka_model": "Fiat Egea", "yol": "Bağdat Cd.", "yon": "saga", "serit": 1,
         "manevra": "duruyor", "tutanak_temas": "arka_orta"},
        {"etiket": "B", "marka_model": "Renault Clio", "yol": "Bağdat Cd.", "yon": "saga", "serit": 1,
         "manevra": "duz", "tutanak_temas": "on_orta"},
    ],
}


class KameraTests(unittest.TestCase):
    def test_zemin_matrisi_izdusumle_ayni_noktayi_verir(self):
        for k in (Kamera(), Kamera(hedef=(700, 330, 0), mesafe=440, egim_derece=44, yaw_derece=-14)):
            m = k.zemin_matrisi()
            for x, y in ((640, 400), (100, 650), (1100, 50)):
                hx, hy, hw = (m[i][0] * x + m[i][1] * y + m[i][2] for i in range(3))
                sx, sy = k.izdusum((x, y, 0.0))
                self.assertAlmostEqual(hx / hw, sx, places=4)
                self.assertAlmostEqual(hy / hw, sy, places=4)
                gx, gy = k.ekrandan_zemine(sx, sy)
                self.assertAlmostEqual(gx, x, places=3)
                self.assertAlmostEqual(gy, y, places=3)

    def test_yuksek_nokta_ekranda_yukari_cikar(self):
        k = Kamera()
        self.assertLess(k.izdusum((640, 400, 30.0))[1], k.izdusum((640, 400, 0.0))[1])

    def test_hedef_ekranin_ortasina_duser(self):
        k = Kamera(hedef=(500, 300, 0), mesafe=700, egim_derece=60, yaw_derece=20)
        sx, sy = k.izdusum((500, 300, 0.0))
        self.assertAlmostEqual(sx, k.w / 2, places=3)
        self.assertAlmostEqual(sy, k.h / 2, places=3)


class YaziTests(unittest.TestCase):
    def test_kisaltmalar_acilir(self):
        self.assertEqual(yol_yazisi("Ergenekon Cd."), "Ergenekon Caddesi")
        self.assertEqual(yol_yazisi("Kutlubey Sk."), "Kutlubey Sokak")
        self.assertEqual(yol_yazisi("Atatürk Blv."), "Atatürk Bulvarı")
        self.assertEqual(yol_yazisi("E-5"), "E-5")

    def test_maskeli_ad_yazilmaz(self):
        self.assertEqual(yol_yazisi("[ADRES]"), "")

    def test_baslik_iki_yolu_birlestirir(self):
        self.assertEqual(baslik_metni(Sahne.model_validate(ORNEK)),
                         ("Kaza Krokisi:", "Ergenekon Cd. & Kutlubey Sk."))


class ZamanPlaniTests(unittest.TestCase):
    def test_kisa_kaza_en_az_bes_saniye(self):
        giris, toplam = zaman_plani(0.8)
        self.assertEqual((giris, toplam), (1.0, 5.0))

    def test_tam_saniyeye_yuvarlar(self):
        giris, toplam = zaman_plani(3.24)
        self.assertEqual(toplam, 8.0)
        self.assertGreaterEqual(toplam - giris - 3.24, 3.0)

    def test_uzun_yaklasma_on_saniyeyi_gecmez(self):
        giris, toplam = zaman_plani(9.0)
        self.assertEqual(toplam, 10.0)
        self.assertLess(giris, 0)                       # video araçlar yoldayken başlar
        self.assertAlmostEqual(toplam - giris - 9.0, 3.0)


class Video3BTests(unittest.TestCase):
    def test_video_uretilir_tam_saniye_ve_24_fps(self):
        with tempfile.TemporaryDirectory() as klasor:
            yol = os.path.join(klasor, "sahne_3b.mp4")
            sure = render_video_3b(Sahne.model_validate(ORNEK), yol)
            self.assertTrue(os.path.getsize(yol) > 10_000)
            cikti = subprocess.run([_ffmpeg_yolu(), "-i", yol], capture_output=True, text=True).stderr
        self.assertEqual(sure, 8.0)
        self.assertIn("1280x720", cikti)
        self.assertIn("24 fps", cikti)

    def test_tek_yolda_arkadan_carpma_karesi_cizilir(self):
        anim = Animasyon3B(Sahne.model_validate(ARKADAN))
        self.assertLessEqual(anim.sure, 10.0)
        carpisma = anim.giris + anim.zam["t"] + 0.6
        kare = anim.kare(carpisma)
        self.assertEqual(kare.size, (1280, 720))
        # Kırmızı çarpışma halkası/etiketi görünür olmalı
        r, g, b = kare.split()
        maske = ImageChops.multiply(ImageChops.multiply(r.point(lambda v: 255 if v > 200 else 0),
                                                        g.point(lambda v: 255 if v < 70 else 0)),
                                    b.point(lambda v: 255 if v < 70 else 0))
        self.assertGreater(maske.histogram()[255], 300)

    def test_baslik_cubugu_her_karede(self):
        anim = Animasyon3B(Sahne.model_validate(ORNEK))
        for t in (0.0, anim.sure - 0.1):
            kare = anim.kare(t)
            self.assertGreater(sum(kare.getpixel((x, 4))[0] for x in range(600, 700)) / 100, 200)


if __name__ == "__main__":
    unittest.main()
