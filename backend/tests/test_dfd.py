"""Gane-Sarson data-flow diagram: structure, rules, balancing, inferred marking."""

from __future__ import annotations

import unittest

from backend.app.interactive.dfd import build_dfd, validate_dfd
from backend.app.models.dfd import DfdChildSpec, DfdFlowSpec, DfdNodeSpec, DfdSpec
from backend.app.models.interactive_paper import DiagramType, VisualDiagram

AVAILABLE = {"ev_1", "ev_2", "ev_3", "ev_4"}


def node(node_id: str, kind: str, label: str, evidence: list[str] | None = None, description: str | None = None) -> DfdNodeSpec:
    return DfdNodeSpec(id=node_id, kind=kind, label=label, evidence_ids=["ev_1"] if evidence is None else evidence, description=description)


def flow(source: str, target: str, label: str, evidence: list[str] | None = None) -> DfdFlowSpec:
    return DfdFlowSpec(source=source, target=target, label=label, evidence_ids=["ev_2"] if evidence is None else evidence)


def valid_spec() -> DfdSpec:
    return DfdSpec(
        nodes=[
            node("src", "external_entity", "Source sequence"),
            node("out", "external_entity", "Translated sequence"),
            node("embed", "process", "Embed tokens"),
            node("attend", "process", "Apply self-attention", description="Each word looks at every other word."),
            node("decode", "process", "Decode output tokens"),
            node("weights", "data_store", "Learned weights"),
        ],
        flows=[
            flow("src", "embed", "source token ids"),
            flow("embed", "attend", "token vectors"),
            flow("weights", "attend", "attention weight matrices"),
            flow("attend", "decode", "attended vectors"),
            flow("decode", "out", "output token probabilities"),
        ],
    )


class ValidDfdTests(unittest.TestCase):
    def test_a_valid_dfd_is_accepted_and_numbered(self) -> None:
        built = build_dfd(valid_spec(), AVAILABLE)
        self.assertEqual(built.errors, [])
        assert built.diagram is not None
        self.assertEqual(built.diagram.type, DiagramType.DATA_FLOW)
        self.assertEqual(built.diagram.level, 1)
        numbers = {item.label: item.number for item in built.diagram.nodes}
        self.assertEqual(numbers["Embed tokens"], "1")
        self.assertEqual(numbers["Apply self-attention"], "2")
        self.assertEqual(numbers["Decode output tokens"], "3")
        self.assertEqual(numbers["Learned weights"], "D1")
        self.assertIsNone(numbers["Source sequence"])
        self.assertTrue(all(item.label for item in built.diagram.edges))
        self.assertEqual(validate_dfd(built.diagram), [])

    def test_elements_without_evidence_are_kept_but_marked_inferred(self) -> None:
        spec = valid_spec()
        spec.nodes[2] = node("embed", "process", "Embed tokens", evidence=[])
        spec.flows[1] = flow("embed", "attend", "token vectors", evidence=["ev_unknown"])
        built = build_dfd(spec, AVAILABLE)
        assert built.diagram is not None
        by_label = {item.label: item for item in built.diagram.nodes}
        self.assertTrue(by_label["Embed tokens"].inferred)
        self.assertFalse(by_label["Apply self-attention"].inferred)
        self.assertTrue(next(edge for edge in built.diagram.edges if edge.label == "token vectors").inferred)
        self.assertEqual(next(edge for edge in built.diagram.edges if edge.label == "token vectors").evidence_ids, [])


class RejectedDfdTests(unittest.TestCase):
    def rejected(self, spec: DfdSpec, fragment: str) -> None:
        built = build_dfd(spec, AVAILABLE)
        self.assertIsNone(built.diagram)
        self.assertTrue(any(fragment in error for error in built.errors), built.errors)

    def test_a_flow_with_no_label_is_rejected(self) -> None:
        spec = valid_spec()
        spec.flows[1] = flow("embed", "attend", "  ")
        self.rejected(spec, "label")

    def test_a_verb_or_next_label_is_rejected(self) -> None:
        spec = valid_spec()
        spec.flows[1] = flow("embed", "attend", "next")
        self.rejected(spec, "label")
        spec = valid_spec()
        spec.flows[1] = flow("embed", "attend", "computes the vectors")
        self.rejected(spec, "label")

    def test_an_entity_to_store_flow_is_rejected(self) -> None:
        spec = valid_spec()
        spec.flows.append(flow("src", "weights", "training signal"))
        self.rejected(spec, "must touch a process")

    def test_an_entity_to_entity_flow_is_rejected(self) -> None:
        spec = valid_spec()
        spec.flows.append(flow("src", "out", "raw text"))
        self.rejected(spec, "must touch a process")

    def test_a_store_to_store_flow_is_rejected(self) -> None:
        spec = valid_spec()
        spec.nodes.append(node("pos", "data_store", "Positional table"))
        spec.flows.append(flow("weights", "pos", "copied values"))
        self.rejected(spec, "must touch a process")

    def test_a_process_with_no_output_is_rejected(self) -> None:
        spec = valid_spec()
        spec.flows = [item for item in spec.flows if not (item.source == "decode")]
        self.rejected(spec, "Decode output tokens")

    def test_a_process_with_no_input_is_rejected(self) -> None:
        spec = valid_spec()
        spec.flows = [item for item in spec.flows if item.target != "embed"]
        self.rejected(spec, "Embed tokens")

    def test_a_process_label_must_be_verb_plus_object(self) -> None:
        spec = valid_spec()
        spec.nodes[2] = node("embed", "process", "Embedding")
        self.rejected(spec, "verb")

    def test_a_flow_to_an_unknown_node_is_rejected(self) -> None:
        spec = valid_spec()
        spec.flows.append(flow("attend", "ghost", "extra data"))
        self.rejected(spec, "unknown")


def child_for_attend(*, outputs: str = "attended vectors") -> DfdChildSpec:
    return DfdChildSpec(
        process_id="attend",
        nodes=[
            node("c_in", "external_entity", "Token vectors source"),
            node("c_w", "external_entity", "Weights source"),
            node("c_out", "external_entity", "Next layer"),
            node("score", "process", "Score query-key pairs"),
            node("mix", "process", "Mix value vectors"),
        ],
        flows=[
            flow("c_in", "score", "token vectors"),
            flow("c_w", "score", "attention weight matrices"),
            flow("score", "mix", "attention scores"),
            flow("mix", "c_out", outputs),
        ],
    )


class BalancingTests(unittest.TestCase):
    def test_a_balanced_child_is_attached_with_hierarchical_numbers(self) -> None:
        spec = valid_spec()
        spec.children = [child_for_attend()]
        built = build_dfd(spec, AVAILABLE)
        self.assertEqual(built.errors, [])
        assert built.diagram is not None
        attend = next(item for item in built.diagram.nodes if item.label == "Apply self-attention")
        assert attend.children is not None
        self.assertEqual(attend.children.level, 2)
        self.assertEqual([item.number for item in attend.children.nodes if item.kind == "process"], ["2.1", "2.2"])

    def test_a_child_that_does_not_balance_is_dropped_with_a_note(self) -> None:
        spec = valid_spec()
        spec.children = [child_for_attend(outputs="something else")]
        built = build_dfd(spec, AVAILABLE)
        assert built.diagram is not None  # Level 1 is still good
        attend = next(item for item in built.diagram.nodes if item.label == "Apply self-attention")
        self.assertIsNone(attend.children)
        self.assertTrue(any("balance" in note for note in built.notes), built.notes)

    def test_validate_dfd_reports_the_balance_mismatch(self) -> None:
        built = build_dfd(valid_spec(), AVAILABLE)
        assert built.diagram is not None
        parent = next(item for item in built.diagram.nodes if item.label == "Apply self-attention")
        child_spec = valid_spec()
        child_spec.children = [child_for_attend(outputs="something else")]
        errors = validate_dfd(
            build_dfd(DfdSpec(nodes=child_for_attend(outputs="something else").nodes, flows=child_for_attend(outputs="something else").flows), AVAILABLE).diagram or VisualDiagram(type=DiagramType.DATA_FLOW, title="x", nodes=[]),
            parent=(parent, built.diagram),
        )
        self.assertTrue(any("balance" in error for error in errors), errors)


class OldDiagramsTests(unittest.TestCase):
    def test_a_diagram_saved_before_the_dfd_fields_still_loads(self) -> None:
        old = {
            "type": "pipeline",
            "title": "How the proposed method works",
            "nodes": [{"id": "a", "label": "Encode", "evidence_ids": ["ev_1"], "inferred": False, "related_equation_ids": [], "related_figure_ids": []}],
            "edges": [{"id": "e", "source": "a", "target": "a", "label": "next", "evidence_ids": [], "inferred": True}],
            "reconstructed": True,
        }
        diagram = VisualDiagram.model_validate(old)
        self.assertIsNone(diagram.nodes[0].kind)
        self.assertIsNone(diagram.nodes[0].children)
        self.assertIsNone(diagram.level)


# ───────── pipeline integration ─────────
import json

from backend.app.core.config import Settings
from backend.app.extraction.classifier import SectionClassifier
from backend.app.extraction.extractors import DfdExtractor
from backend.app.extraction.selector import EvidenceSelector
from backend.app.extraction.service import ResearchExtractionService
from backend.app.interactive.assembler import assemble_interactive_paper
from backend.app.models.document import Evidence, EvidenceType
from backend.app.models.interactive_paper import BlockType
from backend.tests.test_extraction import FakeProvider, _document_fixture


def _spec_citing(evidence_id: str) -> DfdSpec:
    spec = valid_spec()
    for item in spec.nodes:
        item.evidence_ids = [evidence_id]
    for item in spec.flows:
        item.evidence_ids = [evidence_id]
    return spec


class DfdProvider(FakeProvider):
    """Answers the DFD extractor with a valid diagram citing the first alias it was offered."""

    def __init__(self, *, fail: bool = False) -> None:
        super().__init__()
        self.fail = fail
        self.dfd_prompts: list[str] = []

    async def generate_structured(self, prompt: str, schema):
        if schema is DfdSpec:
            self.dfd_prompts.append(prompt)
            if self.fail:
                raise ValueError("model returned nothing usable")
            return _spec_citing("E1")
        return await super().generate_structured(prompt, schema)


class PipelineIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def analysed(self, provider: FakeProvider | None = None):
        database, paper_id = _document_fixture()
        settings = Settings(ai_provider="mock", ai_model="fixture-model")
        analysis = await ResearchExtractionService(database, provider or FakeProvider(), settings=settings).extract(paper_id)
        document = database.get_document(paper_id)
        evidence = {item.id for item in database.get_evidence_for_document(paper_id, document.id)}
        return database, paper_id, analysis, document, evidence

    def assemble(self, analysis, document, evidence):
        paper = assemble_interactive_paper(document, analysis, available_ids=evidence, cache_key="k", provider="mock", model="fixture-model")
        return next(block for block in paper.blocks if block.type == BlockType.METHOD)

    async def test_a_valid_dfd_replaces_the_step_flow_in_the_method_block(self) -> None:
        _db, _pid, analysis, document, evidence = await self.analysed()
        analysis.method.dfd = _spec_citing("ev_0003")
        method = self.assemble(analysis, document, evidence)
        self.assertEqual(method.visual.type, DiagramType.DATA_FLOW)
        self.assertEqual(method.visual.level, 1)
        self.assertFalse(any(node.inferred for node in method.visual.nodes))

    async def test_an_invalid_dfd_falls_back_to_the_step_flow_with_a_note(self) -> None:
        _db, _pid, analysis, document, evidence = await self.analysed()
        spec = _spec_citing("ev_0003")
        spec.flows[1] = flow("embed", "attend", "next", evidence=["ev_0003"])
        analysis.method.dfd = spec
        method = self.assemble(analysis, document, evidence)
        self.assertEqual(method.visual.type, DiagramType.PIPELINE)
        self.assertIn("data-flow", method.visual.note or "")
        self.assertIsNotNone(method.archify_ir)

    async def test_no_dfd_keeps_the_step_flow_and_says_the_paper_gave_too_little(self) -> None:
        _db, _pid, analysis, document, evidence = await self.analysed()
        self.assertIsNone(analysis.method.dfd)
        method = self.assemble(analysis, document, evidence)
        self.assertEqual(method.visual.type, DiagramType.PIPELINE)
        self.assertIn("does not give enough detail", method.visual.note or "")

    async def test_the_method_stage_stores_a_dfd_with_aliases_mapped_back(self) -> None:
        provider = DfdProvider()
        _db, _pid, analysis, _doc, evidence = await self.analysed(provider)
        self.assertIsNotNone(analysis.method.dfd)
        self.assertTrue(all(item in evidence for node_ in analysis.method.dfd.nodes for item in node_.evidence_ids))
        offered = json.loads(provider.dfd_prompts[0].split("SOURCE EVIDENCE JSON\n", 1)[1])
        self.assertEqual(offered[0]["evidence_id"], "E1")

    async def test_a_failing_dfd_call_does_not_fail_the_method_stage(self) -> None:
        _db, _pid, analysis, _doc, _ev = await self.analysed(DfdProvider(fail=True))
        self.assertEqual(analysis.extraction["method"].status.value, "COMPLETED")
        self.assertIsNone(analysis.method.dfd)

    async def test_dfd_evidence_comes_from_method_architecture_and_training_sections(self) -> None:
        database, paper_id, _analysis, document, _ev = await self.analysed()
        classifications = await SectionClassifier().classify(document)
        texts = " | ".join(item.source_text for item in EvidenceSelector().select(document, classifications, "dfd"))
        self.assertIn("We encode inputs and decode outputs.", texts)  # Method
        self.assertIn("Dataset A", texts)  # Experiments (training setup)
        self.assertNotIn("The problem is important.", texts)  # Abstract is not method evidence

    async def test_sanitising_keeps_dfd_fields_and_children(self) -> None:
        from backend.app.interactive.validator import sanitize_diagram

        spec = _spec_citing("ev_1")
        spec.children = [child_for_attend()]
        for item in spec.children[0].nodes:
            item.evidence_ids = ["ev_1"]
        for item in spec.children[0].flows:
            item.evidence_ids = ["ev_1"]
        built = build_dfd(spec, AVAILABLE)
        assert built.diagram is not None
        kept = sanitize_diagram(built.diagram, AVAILABLE)
        assert kept is not None
        attend = next(item for item in kept.nodes if item.label == "Apply self-attention")
        self.assertEqual(attend.number, "2")
        self.assertIsNotNone(attend.children)


if __name__ == "__main__":
    unittest.main()
