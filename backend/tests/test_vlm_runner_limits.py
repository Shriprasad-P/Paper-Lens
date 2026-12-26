from __future__ import annotations

import unittest

from backend.app.extraction import vlm_runner


class OutputBudgetTests(unittest.TestCase):
    def test_structured_text_answers_get_room_for_long_lists(self) -> None:
        # Equation, result and chapter answers are long JSON; 1400 tokens cut them off mid-string.
        self.assertGreaterEqual(vlm_runner.max_tokens_for(has_image=False), 4096)

    def test_image_answers_get_room_for_a_full_workflow(self) -> None:
        # The method workflow (steps, relations, evidence ids) is read from a page image; at 700 tokens
        # it was cut off mid-list ("Expecting ',' delimiter") and the "How it works" chapter vanished.
        self.assertGreaterEqual(vlm_runner.max_tokens_for(has_image=True), 2048)


if __name__ == "__main__":
    unittest.main()
