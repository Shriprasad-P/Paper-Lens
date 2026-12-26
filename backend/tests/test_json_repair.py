from __future__ import annotations

import json
import unittest

from backend.app.ai.provider import _decode_json


class JsonRepairTests(unittest.TestCase):
    def test_a_missing_comma_between_objects_is_repaired(self) -> None:
        raw = '{"steps": [{"label": "Encode"}\n  {"label": "Decode"}]}'
        self.assertEqual(_decode_json(raw), {"steps": [{"label": "Encode"}, {"label": "Decode"}]})

    def test_a_missing_comma_between_array_strings_is_repaired(self) -> None:
        raw = '{"evidence_ids": [\n  "E1"\n  "E2"\n]}'
        self.assertEqual(_decode_json(raw), {"evidence_ids": ["E1", "E2"]})

    def test_a_missing_comma_after_a_value_before_the_next_key_is_repaired(self) -> None:
        raw = '{"summary": "Encode then decode."\n "origin": "AUTHOR_EXPLICIT"}'
        self.assertEqual(_decode_json(raw), {"summary": "Encode then decode.", "origin": "AUTHOR_EXPLICIT"})

    def test_valid_json_is_never_changed(self) -> None:
        raw = '{"text": "a } { b", "list": ["x", "y"]}'
        self.assertEqual(_decode_json(raw), json.loads(raw))

    def test_text_inside_strings_is_not_touched_by_the_repair(self) -> None:
        raw = '{"a": "keep } { this"\n "b": 1}'
        self.assertEqual(_decode_json(raw), {"a": "keep } { this", "b": 1})

    def test_unrepairable_text_still_raises(self) -> None:
        with self.assertRaises(json.JSONDecodeError):
            _decode_json("not json at all")


class VlmJsonObjectTests(unittest.TestCase):
    def test_the_vlm_object_parser_repairs_a_missing_comma_too(self) -> None:
        from backend.app.extraction.vlm import _json_object

        raw = 'Here is the result:\n{"summary": "Encode.", "steps": [{"label": "A"}\n {"label": "B"}]}\nDone.'
        self.assertEqual(_json_object(raw), {"summary": "Encode.", "steps": [{"label": "A"}, {"label": "B"}]})


if __name__ == "__main__":
    unittest.main()
