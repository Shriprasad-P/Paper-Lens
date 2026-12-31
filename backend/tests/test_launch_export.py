import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from backend.app.explain.excerpts import MAX_EXCERPT_CHARS, best_excerpt, quoted_excerpt
from backend.launch.export import ExportBlocked, export_paper
from backend.app.explain.claims import chapter_claims
from backend.launch.pipeline import build_draft, check_draft, load_draft
from backend.launch.review import approve, write_review
from backend.tests.launch_fakes import LONG, FakeChecker, FakeDatabase, FakeWriter

FIRST = "chapter_00_big_picture"
PROBLEM = "chapter_01_problem"
HOW = "chapter_03_how_it_works"


def cited_ids(data: dict) -> set[str]:
    found: set[str] = set()

    def walk(value) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {"sourceIds", "evidence_ids"}:
                    found.update(item)
                else:
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(data["chapters"])
    return found


class ExportTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "papers"
        self.out = Path(folder.name) / "site" / "attention.json"
        self.db = FakeDatabase()

    def draft(self, reject: tuple[str, ...] = ()) -> None:
        asyncio.run(build_draft("attention", self.db, FakeWriter(), FakeChecker(reject=reject), self.root))

    def approve_all(self, *, skip: str | tuple[str, ...] = ()) -> None:
        write_review("attention", self.db, self.root)
        for chapter in load_draft("attention", self.root).chapters:
            if chapter.id not in skip:
                approve("attention", chapter.id, "Shriprasad", self.root)

    def edit_draft(self, change) -> None:
        path = self.root / "attention" / "draft.json"
        data = json.loads(path.read_text())
        change(data)
        path.write_text(json.dumps(data))

    def write_widgets(self, widgets: dict) -> None:
        (self.root / "attention" / "widgets.json").write_text(json.dumps(widgets))

    def blocked(self) -> list[str]:
        with self.assertRaises(ExportBlocked) as caught:
            export_paper("attention", self.db, self.root, self.out)
        self.assertFalse(self.out.exists())
        return caught.exception.reasons

    def test_export_lists_every_blocker(self) -> None:
        self.draft(reject=("PROBLEM works",))
        self.approve_all(skip=(FIRST, PROBLEM))
        reasons = self.blocked()
        self.assertEqual(len(reasons), 3)
        self.assertIn(FIRST, reasons[0])
        self.assertIn("PROBLEM works without needing too much data.", reasons[1])
        self.assertIn(f"{PROBLEM}: not approved", reasons[2])

    def test_unsupported_chapter_cannot_be_approved(self) -> None:
        self.draft(reject=("PROBLEM works",))
        write_review("attention", self.db, self.root)
        with self.assertRaisesRegex(SystemExit, "PROBLEM works"):
            approve("attention", PROBLEM, "Shriprasad", self.root)

    def test_only_what_the_sheet_showed_can_be_approved(self) -> None:
        self.draft()
        with self.assertRaisesRegex(SystemExit, "review attention"):
            approve("attention", FIRST, "Shriprasad", self.root)
        write_review("attention", self.db, self.root)
        self.edit_draft(lambda data: data["chapters"][0].update(analogy="Never on a sheet."))
        with self.assertRaisesRegex(SystemExit, "review attention"):
            approve("attention", FIRST, "Shriprasad", self.root)

    def test_changed_verdict_cancels_approval(self) -> None:
        self.draft()
        self.approve_all()
        path = self.root / "attention" / "checks.json"
        data = json.loads(path.read_text())
        key = chapter_claims(load_draft("attention", self.root).chapters[0])[0].key
        data["checks"][key]["sources"] = [{"evidence_id": "e2", "quote": "Self-attention relates"}]
        path.write_text(json.dumps(data))
        self.assertIn(FIRST, self.blocked()[0])

    def test_blank_text_is_blocked(self) -> None:
        for field in ("simple_text", "technical_text", "takeaway"):
            with self.subTest(field):
                self.draft()
                self.edit_draft(lambda data: data["chapters"][0].update({field: "  "}))
                self.assertTrue(any(FIRST in reason and "empty" in reason for reason in self.blocked()))
                (self.root / "attention" / "draft.json").unlink()

    def test_unknown_source_on_a_diagram_is_blocked(self) -> None:
        self.draft()
        self.edit_draft(lambda data: data["chapters"][3]["diagram"]["nodes"][0].update(evidence_ids=["made_up"]))
        self.assertTrue(any("made_up" in reason for reason in self.blocked()))

    def test_missing_chapter_is_blocked(self) -> None:
        self.draft()
        self.approve_all()
        self.edit_draft(lambda data: data["chapters"].pop())
        self.assertTrue(any("LIMITS_TAKEAWAYS" in reason for reason in self.blocked()))

    def test_edit_after_approval_blocks_export(self) -> None:
        self.draft()
        self.approve_all()
        self.edit_draft(lambda data: data["chapters"][0].update(analogy="A different analogy."))
        self.assertEqual(len(self.blocked()), 1)
        self.assertIn(FIRST, self.blocked()[0])

    def test_changed_widget_cancels_approval(self) -> None:
        self.draft()
        self.approve_all()
        self.write_widgets({HOW: [{"kind": "attention_demo"}]})
        self.assertEqual(len(self.blocked()), 1)
        self.assertIn(HOW, self.blocked()[0])

    def test_figure_viewer_is_refused(self) -> None:
        self.draft()
        self.write_widgets({HOW: [{"kind": "figure_viewer", "figure_id": "fig_1"}]})
        self.approve_all()
        self.assertTrue(any("figure_viewer" in reason for reason in self.blocked()))

    def test_widget_with_unknown_source_or_chapter_is_refused(self) -> None:
        self.draft()
        self.write_widgets({HOW: [{"kind": "attention_demo", "evidence_ids": ["made_up"]}], "chapter_99_typo": []})
        self.approve_all()
        reasons = " | ".join(self.blocked())
        self.assertIn("made_up", reasons)
        self.assertIn("chapter_99_typo", reasons)

    def test_only_cited_sources_with_short_excerpts(self) -> None:
        self.draft()
        self.write_widgets({HOW: [{"kind": "attention_demo", "evidence_ids": ["e2"]}]})
        self.approve_all()
        path = export_paper("attention", self.db, self.root, self.out)
        data = json.loads(path.read_text())
        self.assertEqual(set(data["sources"]), cited_ids(data))
        self.assertTrue(all(0 < len(item["excerpt"]) <= MAX_EXCERPT_CHARS for item in data["sources"].values()))
        self.assertNotIn(LONG, path.read_text())
        self.assertEqual((data["arxivUrl"], data["writerModel"], data["checkerModel"], data["reviewedBy"]),
                         ("https://arxiv.org/abs/1706.03762", "writer-model", "checker-model", "Shriprasad"))
        self.assertEqual(len(data["chapters"]), 7)

    def test_paragraph_breaks_reach_the_site(self) -> None:
        self.draft()
        self.edit_draft(lambda data: data["chapters"][0].update(simple_text="It reaches 28.4 BLEU. Second.\n\nThird here."))
        asyncio.run(check_draft("attention", self.db, FakeChecker(), self.root))
        self.approve_all()
        data = json.loads(export_paper("attention", self.db, self.root, self.out).read_text())
        self.assertEqual([claim.get("startsParagraph", False) for claim in data["chapters"][0]["simple"]], [False, False, True])

    def test_excerpt_shows_the_passage_that_backs_the_claim(self) -> None:
        self.draft()
        self.approve_all()
        data = json.loads(export_paper("attention", self.db, self.root, self.out).read_text())
        bleu = next(claim for claim in data["chapters"][0]["simple"] if "28.4" in claim["text"])
        source = data["sources"][bleu["sourceIds"][0]]
        self.assertIn("28.4 BLEU", source["excerpt"])
        self.assertEqual(source["page"], 3)

    def test_review_sheet_shows_claims_sources_and_the_human_only_parts(self) -> None:
        self.draft(reject=("PROBLEM works",))
        self.write_widgets({HOW: [{"kind": "attention_demo", "evidence_ids": ["e2"]}]})
        sheet = write_review("attention", self.db, self.root).read_text()
        for expected in ("PROBLEM works without needing too much data.", "UNSUPPORTED", "28.4 BLEU on English",
                         "Check these yourself", "Like a librarian.", "Words", "attention_demo",
                         "relates different positions"):
            self.assertIn(expected, sheet)

    def test_approving_an_unknown_chapter_is_an_error(self) -> None:
        self.draft()
        with self.assertRaisesRegex(SystemExit, "chapter_42"):
            approve("attention", "chapter_42", "Shriprasad", self.root)


class ExcerptTests(unittest.TestCase):
    def test_short_text_is_whole(self) -> None:
        self.assertEqual(best_excerpt("Short and sweet.", "anything"), "Short and sweet.")

    def test_quote_is_always_visible_even_without_shared_words(self) -> None:
        source = "We trained on WMT 2014 batches. " * 20 + "Ours runs on 8 GPUs and is much quicker. " + "More detail follows. " * 20
        excerpt = quoted_excerpt(source, "is much  quicker")
        self.assertIn("is much quicker", excerpt)
        self.assertLessEqual(len(excerpt), MAX_EXCERPT_CHARS)
        self.assertTrue(excerpt.startswith("…") and excerpt.endswith("…"))

    def test_quote_survives_pdf_ligatures_and_punctuation(self) -> None:
        self.assertIn("e\ufb03cient", quoted_excerpt("x " * 200 + "a more e\ufb03cient, simpler model " + "y " * 200, "more efficient simpler model"))

    def test_quote_longer_than_the_limit_is_cut(self) -> None:
        source = "alpha beta gamma " * 60
        self.assertLessEqual(len(quoted_excerpt(source, source)), MAX_EXCERPT_CHARS)

    def test_one_very_long_sentence_is_cut_around_the_match(self) -> None:
        excerpt = best_excerpt("word " * 200 + "the magic number 41.8 appears " + "word " * 200, "It scores 41.8.")
        self.assertIn("41.8", excerpt)
        self.assertLessEqual(len(excerpt), MAX_EXCERPT_CHARS)


if __name__ == "__main__":
    unittest.main()
