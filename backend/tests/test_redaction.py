import unittest

from redaction import find_redaction_candidates, mask_sensitive_text


class RedactionCandidateTests(unittest.TestCase):
    def test_labelled_value_masks_value_without_covering_label(self):
        lines = [
            {"text": "4. Sürücü Bilgileri", "box": [40, 100, 260, 120]},
            {"text": "T.C. Kimlik No", "box": [60, 200, 190, 220]},
            {"text": "12345678901", "box": [205, 200, 330, 220]},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1400)

        self.assertEqual(len(candidates), 1)
        candidate = candidates[0]
        self.assertEqual(candidate["field"], "T.C. kimlik numarası")
        self.assertEqual(candidate["section"], "Sürücü Bilgileri")
        self.assertEqual(candidate["source"], "ocr_label_value")
        self.assertGreaterEqual(candidate["box"][0], 190)
        self.assertGreaterEqual(candidate["box"][2], 330)

    def test_witness_name_detection_is_scale_independent(self):
        lines = [
            {"text": "3. Görgü Tanıkları", "box": [40, 100, 250, 120]},
            {"text": "Adı Soyadı", "box": [55, 200, 105, 220]},
            {"text": "Örnek Kişi", "box": [110, 200, 155, 220]},
        ]
        doubled_lines = [
            {
                **line,
                "box": [coordinate * 2 for coordinate in line["box"]],
            }
            for line in lines
        ]

        original = find_redaction_candidates(lines, 1000, 1400)[0]
        doubled = find_redaction_candidates(doubled_lines, 2000, 2800)[0]

        self.assertEqual(original["field"], "Tanık adı-soyadı")
        self.assertEqual(original["source"], "ocr_label_value")
        original_sizes = (1000, 1400, 1000, 1400)
        doubled_sizes = (2000, 2800, 2000, 2800)
        for original_coordinate, doubled_coordinate, original_size, doubled_size in zip(
            original["box"], doubled["box"], original_sizes, doubled_sizes
        ):
            self.assertAlmostEqual(
                original_coordinate / original_size,
                doubled_coordinate / doubled_size,
                places=3,
            )

    def test_chassis_identifier_is_found_from_form_label(self):
        lines = [
            {"text": "5. Araç Bilgileri", "box": [40, 100, 240, 120]},
            {"text": "Şasi No", "box": [60, 200, 125, 220]},
            {"text": "ABC123XYZ", "box": [145, 200, 240, 220]},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1400)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["field"], "Şasi numarası")
        self.assertEqual(candidates[0]["source"], "ocr_label_value")

    def test_green_card_label_without_a_space_is_detected(self):
        lines = [
            {"text": "8. Araç Yeşilkart (Green Card)", "box": [340, 100, 720, 120]},
            {"text": "Yeşilkart No", "box": [360, 200, 430, 220]},
            {"text": "111111", "box": [440, 200, 500, 220]},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1400)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["field"], "Yeşil kart/pasaport numarası")
        self.assertEqual(candidates[0]["section"], "Yeşil Kart")

    def test_complete_sections_are_grouped_and_vehicle_model_rows_stay_clear(self):
        lines = [
            {"text": "3. Görgü Tanıkları", "box": [40, 50, 250, 70]},
            {"text": "4. Sürücü Bilgileri", "box": [40, 150, 260, 170]},
            {"text": "4. Sürücü Bilgileri", "box": [680, 150, 920, 170]},
            {"text": "5. Araç Bilgileri", "box": [40, 320, 240, 340]},
            {"text": "5. Araç Bilgileri", "box": [680, 320, 880, 340]},
            {"text": "Şasi No", "box": [50, 340, 110, 355]},
            {"text": "Şasi No", "box": [690, 340, 750, 355]},
            {"text": "Marka ve Model", "box": [50, 370, 145, 385]},
            {"text": "Marka ve Model", "box": [690, 370, 785, 385]},
            {"text": "Plaka", "box": [50, 400, 95, 415]},
            {"text": "Plaka", "box": [690, 400, 735, 415]},
            {"text": "6. Trafik Sigortası Poliçe Bilgileri", "box": [40, 470, 300, 490]},
            {"text": "6. Trafik Sigortası Poliçe Bilgileri", "box": [680, 470, 950, 490]},
            {"text": "Sigortalının Adı Soyadı", "box": [50, 500, 200, 515]},
            {"text": "Sigortalının Adı Soyadı", "box": [690, 500, 840, 515]},
            {"text": "T.C. Kimlik/Vergi No", "box": [50, 525, 180, 540]},
            {"text": "T.C. Kimlik/Vergi No", "box": [690, 525, 820, 540]},
            {"text": "Acente No", "box": [50, 550, 120, 565]},
            {"text": "Acente No", "box": [690, 550, 760, 565]},
            {"text": "Poliçe No", "box": [50, 575, 120, 590]},
            {"text": "Poliçe No", "box": [690, 575, 760, 590]},
            {"text": "TRAMER No", "box": [50, 600, 130, 615]},
            {"text": "TRAMER No", "box": [690, 600, 770, 615]},
            {"text": "Poliçenin Başlangıç-Bitiş Tarihi", "box": [50, 625, 250, 640]},
            {"text": "Poliçenin Başlangıç-Bitiş Tarihi", "box": [690, 625, 890, 640]},
            {
                "text": "8. Araç Yeşilkart (Green Card) Belgesine Sahipse Doldurulacak Bölüm",
                "box": [340, 700, 690, 720],
            },
            {"text": "Yeşilkart No", "box": [350, 740, 430, 755]},
            {"text": "Ülke", "box": [530, 765, 570, 780]},
            {"text": "Pasaport No", "box": [350, 790, 430, 805]},
            {"text": "Pasaport No", "box": [530, 790, 610, 805]},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1000)
        section_candidates = [
            candidate for candidate in candidates
            if candidate["source"] == "form_section"
        ]
        candidates_by_section = {}
        for candidate in section_candidates:
            candidates_by_section.setdefault(candidate["section"], []).append(candidate)

        self.assertEqual(
            {section: len(items) for section, items in candidates_by_section.items()},
            {
                "Görgü Tanıkları": 1,
                "Sürücü Bilgileri": 2,
                "Araç Bilgileri": 2,
                "Trafik Sigortası": 2,
                "Yeşil Kart": 2,
            },
        )
        witness_box = candidates_by_section["Görgü Tanıkları"][0]["box"]
        self.assertGreaterEqual(witness_box[2], 940)
        self.assertGreaterEqual(witness_box[1], 50)
        self.assertLess(witness_box[3], 150)
        self.assertLess(candidates_by_section["Sürücü Bilgileri"][0]["box"][2], 340)
        self.assertGreaterEqual(candidates_by_section["Sürücü Bilgileri"][1]["box"][0], 665)
        self.assertLess(candidates_by_section["Trafik Sigortası"][0]["box"][2], 340)
        self.assertGreaterEqual(candidates_by_section["Trafik Sigortası"][1]["box"][0], 665)
        for candidate in candidates_by_section["Araç Bilgileri"]:
            self.assertEqual(len(candidate["boxes"]), 2)
            for box in candidate["boxes"]:
                self.assertTrue(box[3] < 362 or box[1] > 392)
        for candidate in candidates_by_section["Yeşil Kart"]:
            self.assertGreaterEqual(candidate["box"][0], 335)
            self.assertLessEqual(candidate["box"][2], 695)
            self.assertGreaterEqual(candidate["box"][3], 800)

    def test_portrait_witness_mask_stops_before_central_control_heading(self):
        lines = [
            {"text": "3. Görgü Tanıkları", "box": [40, 193, 240, 210]},
            {"text": "7. Uygun Kutulara (x) İşareti Koyunuz", "box": [240, 239, 500, 256]},
            {"text": "4. Sürücü Bilgileri", "box": [40, 276, 220, 294]},
            {"text": "4. Sürücü Bilgileri", "box": [520, 276, 720, 294]},
            {"text": "5. Araç Bilgileri", "box": [40, 394, 220, 412]},
            {"text": "5. Araç Bilgileri", "box": [520, 394, 720, 412]},
        ]

        candidates = find_redaction_candidates(lines, 768, 1087)
        witness = next(
            candidate for candidate in candidates
            if candidate["source"] == "form_section"
            and candidate["section"] == "Görgü Tanıkları"
        )

        self.assertGreaterEqual(witness["box"][1], 193)
        self.assertLess(witness["box"][3], 239)

    def test_driver_and_witness_sections_can_be_inferred_from_field_rows(self):
        lines = [
            {"text": "Adı Soyadı", "box": [50, 50, 120, 65]},
            {"text": "Adresi", "box": [205, 50, 260, 65]},
            {"text": "Tel No", "box": [850, 50, 900, 65]},
            {"text": "Adı Soyadı", "box": [50, 250, 120, 265]},
            {"text": "Adı Soyadı", "box": [680, 250, 750, 265]},
            {"text": "T.C. Kimlik No", "box": [50, 275, 160, 290]},
            {"text": "T.C. Kimlik No", "box": [680, 275, 790, 290]},
            {"text": "Sürücü Belge No", "box": [50, 300, 180, 315]},
            {"text": "Sürücü Belge No", "box": [680, 300, 810, 315]},
            {"text": "Doğum Yeri", "box": [50, 325, 130, 340]},
            {"text": "Doğum Yeri", "box": [680, 325, 760, 340]},
            {"text": "Adres", "box": [50, 350, 100, 365]},
            {"text": "Adres", "box": [680, 350, 730, 365]},
            {"text": "Tel No", "box": [50, 375, 100, 390]},
            {"text": "Tel No", "box": [680, 375, 730, 390]},
            {"text": "5. Araç Bilgileri", "box": [50, 430, 240, 450]},
            {"text": "5. Araç Bilgileri", "box": [680, 430, 870, 450]},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1000)
        section_candidates = [
            candidate for candidate in candidates
            if candidate["source"] == "form_section"
        ]
        candidates_by_section = {}
        for candidate in section_candidates:
            candidates_by_section.setdefault(candidate["section"], []).append(candidate)

        self.assertEqual(len(candidates_by_section["Görgü Tanıkları"]), 1)
        self.assertEqual(len(candidates_by_section["Sürücü Bilgileri"]), 2)

    def test_driver_and_witness_sections_use_value_anchors_without_headings(self):
        lines = [
            {"text": "Adı Soyadı", "box": [60, 28, 145, 42]},
            {"text": "Adresi", "box": [260, 28, 315, 42]},
            {"text": "Tel No", "box": [860, 28, 910, 42]},
            {"text": "T.C. Kimlik No", "box": [100, 169, 230, 186]},
            {"text": "12345678901", "box": [245, 169, 360, 186]},
            {"text": "T.C. Kimlik No", "box": [790, 195, 920, 212]},
            {"text": "10987654321", "box": [935, 195, 1050, 212]},
            {"text": "Plaka", "box": [100, 347, 145, 362]},
            {"text": "34 ABC 123", "box": [160, 347, 270, 362]},
            {"text": "Plaka", "box": [790, 378, 835, 393]},
            {"text": "06 XYZ 456", "box": [850, 378, 960, 393]},
        ]

        candidates = find_redaction_candidates(lines, 1156, 588)
        section_candidates = [
            candidate for candidate in candidates
            if candidate["source"] == "form_section"
        ]
        drivers = [
            candidate for candidate in section_candidates
            if candidate["section"] == "Sürücü Bilgileri"
        ]
        witnesses = [
            candidate for candidate in section_candidates
            if candidate["section"] == "Görgü Tanıkları"
        ]

        self.assertEqual(len(drivers), 2)
        self.assertEqual(len(witnesses), 1)
        self.assertEqual(drivers[0]["box"][1], drivers[1]["box"][1])
        self.assertLess(witnesses[0]["box"][3], drivers[0]["box"][1])
        self.assertLess(witnesses[0]["box"][3], 100)
        self.assertLess(drivers[0]["box"][3], 347)

    def test_portrait_sections_are_inferred_when_vehicle_and_driver_headings_are_missing(self):
        lines = [
            {"text": "3. Görgü Tanıkları", "box": [50, 200, 250, 220]},
            {"text": "Adı Soyadı", "box": [51, 222, 130, 236]},
            {"text": "Örnek Kişi", "box": [132, 239, 195, 253]},
            {"text": "Adresi", "box": [205, 222, 260, 236]},
            {"text": "Örnek Mahalle", "box": [265, 239, 360, 253]},
            {"text": "Tel No", "box": [950, 222, 1010, 236]},
            {"text": "Örnek Telefon", "box": [1015, 239, 1100, 253]},
            {
                "text": "8. Uygun Kutulara (x) İşareti Koyunuz",
                "box": [400, 277, 700, 295],
            },
            {"text": "T.C. Kimlik No", "box": [51, 351, 160, 367]},
            {"text": "10000000146", "box": [165, 351, 250, 367]},
            {"text": "T.C. Kimlik No", "box": [766, 356, 875, 372]},
            {"text": "10000000146", "box": [880, 356, 965, 372]},
            {"text": "Sürücü Belge No", "box": [51, 373, 180, 389]},
            {"text": "12345-B", "box": [185, 373, 240, 389]},
            {"text": "Sürücü Belge No", "box": [766, 378, 895, 394]},
            {"text": "12345-B", "box": [900, 378, 955, 394]},
            {
                "text": "6. Trafik Sigortası Poliçe Bilgileri",
                "box": [50, 587, 360, 608],
            },
            {
                "text": "6. Trafik Sigortası Poliçe Bilgileri",
                "box": [766, 587, 1085, 608],
            },
        ]

        candidates = find_redaction_candidates(lines, 1153, 1600)
        section_candidates = [
            candidate for candidate in candidates
            if candidate["source"] == "form_section"
        ]
        drivers = [
            candidate for candidate in section_candidates
            if candidate["section"] == "Sürücü Bilgileri"
        ]
        witnesses = [
            candidate for candidate in section_candidates
            if candidate["section"] == "Görgü Tanıkları"
        ]

        self.assertEqual(len(drivers), 2)
        self.assertEqual(len(witnesses), 1)
        self.assertEqual(drivers[0]["box"][1], drivers[1]["box"][1])
        self.assertGreaterEqual(drivers[0]["box"][1], 290)
        self.assertLess(drivers[0]["box"][3], 587)
        self.assertGreaterEqual(witnesses[0]["box"][1], 200)
        self.assertLess(witnesses[0]["box"][3], 277)

    def test_driver_section_top_is_shared_when_column_rows_are_misaligned(self):
        lines = [
            {"text": "Adı Soyadı", "box": [60, 28, 145, 42]},
            {"text": "Adresi", "box": [260, 28, 315, 42]},
            {"text": "Tel No", "box": [860, 28, 910, 42]},
            {"text": "Adı Soyadı", "box": [50, 165, 120, 180]},
            {"text": "T.C. Kimlik No", "box": [50, 185, 160, 200]},
            {"text": "Sürücü Belge No", "box": [50, 205, 180, 220]},
            {"text": "Doğum Yeri", "box": [50, 225, 130, 240]},
            {"text": "Adı Soyadı", "box": [680, 193, 750, 208]},
            {"text": "T.C. Kimlik No", "box": [680, 213, 790, 228]},
            {"text": "Sürücü Belge No", "box": [680, 233, 810, 248]},
            {"text": "Doğum Yeri", "box": [680, 253, 760, 268]},
            {"text": "5. Araç Bilgileri", "box": [50, 320, 240, 340]},
            {"text": "5. Araç Bilgileri", "box": [680, 348, 870, 368]},
        ]

        candidates = find_redaction_candidates(lines, 1144, 588)
        drivers = [
            candidate for candidate in candidates
            if candidate["source"] == "form_section"
            and candidate["section"] == "Sürücü Bilgileri"
        ]

        self.assertEqual(len(drivers), 2)
        self.assertEqual(drivers[0]["box"][1], drivers[1]["box"][1])
        self.assertLess(drivers[0]["box"][1], 170)

    def test_low_confidence_section_heading_does_not_create_a_wide_mask(self):
        lines = [
            {"text": "3. Görgü Tanıkları", "box": [40, 50, 250, 70], "score": 0.1},
            {"text": "4. Sürücü Bilgileri", "box": [40, 150, 260, 170], "score": 0.9},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1000)

        self.assertFalse(any(candidate["source"] == "form_section" for candidate in candidates))

    def test_section_heading_at_pipeline_ocr_threshold_can_be_used(self):
        lines = [
            {"text": "3. Görgü Tanıkları", "box": [40, 50, 250, 70], "score": 0.25},
            {"text": "4. Sürücü Bilgileri", "box": [40, 150, 260, 170], "score": 0.9},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1000)

        self.assertTrue(
            any(
                candidate["source"] == "form_section"
                and candidate["section"] == "Görgü Tanıkları"
                for candidate in candidates
            )
        )

    def test_unique_field_anchor_recovers_a_missing_section_heading(self):
        lines = [
            {"text": "3. Görgü Tanıkları", "box": [40, 100, 250, 120]},
            {"text": "Adı Soyadı", "box": [60, 200, 145, 220]},
            {"text": "Örnek Kişi", "box": [160, 200, 250, 220]},
            {"text": "T.C. Kimlik No", "box": [60, 240, 190, 260]},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1400)
        name_candidate = next(item for item in candidates if item["field"] == "Sürücü adı-soyadı")

        self.assertEqual(name_candidate["section"], "Sürücü Bilgileri")

    def test_driver_field_does_not_match_text_in_the_center_rule_column(self):
        lines = [
            {"text": "4. Sürücü Bilgileri", "box": [40, 100, 260, 120]},
            {"text": "Adı Soyadı", "box": [50, 200, 120, 220]},
            {"text": "arkadan çarpmak", "box": [410, 200, 700, 220]},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1400)
        candidate = next(item for item in candidates if item["field"] == "Sürücü adı-soyadı")

        self.assertEqual(candidate["source"], "form_layout_estimate")
        self.assertLessEqual(candidate["box"][2], 340)

    def test_witness_name_address_and_phone_stay_in_their_own_cells(self):
        lines = [
            {"text": "3. Görgü Tanıkları", "box": [40, 100, 250, 120]},
            {"text": "Adı Soyadı", "box": [50, 200, 105, 215]},
            {"text": "Örnek Kişi", "box": [60, 225, 150, 240]},
            {"text": "Adresi", "box": [175, 200, 225, 215]},
            {"text": "Örnek Mahalle", "box": [235, 225, 800, 240]},
            {"text": "Tel No", "box": [850, 200, 900, 215]},
            {"text": "Örnek Telefon", "box": [910, 225, 980, 240]},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1400)
        candidates_by_field = {candidate["field"]: candidate for candidate in candidates}

        self.assertEqual(
            set(candidates_by_field),
            {"Tanık adı-soyadı", "Tanık adresi", "Tanık telefonu"},
        )
        self.assertLessEqual(candidates_by_field["Tanık adı-soyadı"]["box"][2], 160)
        self.assertLessEqual(candidates_by_field["Tanık adresi"]["box"][2], 840)
        self.assertGreaterEqual(candidates_by_field["Tanık telefonu"]["box"][0], 840)

    def test_unrecognized_layout_does_not_guess_generic_personal_fields(self):
        lines = [
            {"text": "Adres", "box": [80, 200, 130, 220]},
            {"text": "Örnek Sokak", "box": [140, 200, 250, 220]},
        ]

        self.assertEqual(find_redaction_candidates(lines, 1000, 1400), [])

    def test_unknown_value_cell_is_a_low_confidence_manual_review_candidate(self):
        lines = [
            {"text": "4. Sürücü Bilgileri", "box": [40, 100, 260, 120]},
            {"text": "T.C. Kimlik No", "box": [60, 200, 190, 220]},
            {"text": "Ehliyet No", "box": [470, 200, 550, 220]},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1400)
        candidate = next(item for item in candidates if item["field"] == "T.C. kimlik numarası")

        self.assertEqual(candidate["source"], "form_layout_estimate")
        self.assertLess(candidate["confidence"], 0.65)
        self.assertLess(candidate["box"][2], 470)

    def test_accident_date_and_narrative_are_not_redacted_without_pii(self):
        lines = [
            {"text": "Kaza tarihi: 12.03.2024", "box": [40, 100, 250, 120]},
            {"text": "Araç A kuzey yönünde ilerliyordu.", "box": [40, 150, 300, 170]},
        ]

        self.assertEqual(find_redaction_candidates(lines, 1000, 1400), [])

    def test_pii_pattern_in_free_text_remains_a_candidate(self):
        lines = [
            {"text": "İletişim için example@example.invalid", "box": [40, 100, 300, 120]},
        ]

        candidates = find_redaction_candidates(lines, 1000, 1400)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["field"], "E-posta")
        self.assertEqual(candidates[0]["section"], "Metin içi")
        self.assertGreater(candidates[0]["box"][0], 40)
        self.assertLess(candidates[0]["box"][2] - candidates[0]["box"][0], 260)

    def test_ocr_text_keeps_narrative_and_section_titles(self):
        source = (
            "4. Sürücü Bilgileri\n"
            "Adı Soyadı: Örnek Kişi\n"
            "Araç doğuya ilerledi; telefon numarası 0500 000 00 00."
        )

        cleaned = mask_sensitive_text(source, preserve_narrative=True)

        self.assertIn("4. Sürücü Bilgileri", cleaned)
        self.assertIn("Araç doğuya ilerledi", cleaned)
        self.assertNotIn("0500 000 00 00", cleaned)
        self.assertIn("[KİŞİSEL BİLGİ SATIRI MASKELENDİ]", cleaned)


if __name__ == "__main__":
    unittest.main()
