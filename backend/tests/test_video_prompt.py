import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pipeline import create_video_prompt_guvenli


class VideoPromptTests(unittest.TestCase):
    def test_instructions_preserve_report_geometry_and_keep_cars_in_frame(self):
        client = Mock()
        client.models.generate_content.return_value = SimpleNamespace(
            text="A clear overhead view shows both vehicles approaching the junction."
        )
        accident = {
            "yol_geometrisi": {
                "yol_tipi": "Kavşak / Tali yol katılımı",
                "serit_ve_cevre": "Çift yönlü cadde ve caddeye bağlanan sokak kesişimi",
            },
            "bagil_yon_iliskisi": "karsi_yon",
        }

        with patch("pipeline.genai.Client", return_value=client), patch(
            "pipeline.YEDEK_MODELLER", ["test-model"]
        ):
            prompt = create_video_prompt_guvenli(accident)

        instruction = client.models.generate_content.call_args.kwargs[
            "config"
        ].system_instruction
        self.assertIn("must not override a described junction", instruction)
        self.assertIn("Keep both complete vehicles visible", instruction)
        self.assertIn("Do not invent an exact impact angle", instruction)
        self.assertIn("Do not include timestamps", instruction)
        self.assertNotIn("vertical straight road centered", instruction)
        self.assertEqual(prompt, client.models.generate_content.return_value.text)

    def test_prompt_with_explicit_timing_is_rejected_before_fallback(self):
        client = Mock()
        client.models.generate_content.side_effect = [
            SimpleNamespace(text="At 3.5 seconds, the vehicles collide."),
            SimpleNamespace(text="A blue car turns across the lane and contacts a silver car."),
        ]

        with patch("pipeline.genai.Client", return_value=client), patch(
            "pipeline.YEDEK_MODELLER", ["first-model", "fallback-model"]
        ):
            prompt = create_video_prompt_guvenli({})

        self.assertEqual(
            prompt,
            "A blue car turns across the lane and contacts a silver car.",
        )
        self.assertEqual(client.models.generate_content.call_count, 2)


if __name__ == "__main__":
    unittest.main()
