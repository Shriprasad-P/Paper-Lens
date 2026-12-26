"""Build and check Gane-Sarson data-flow diagrams from the model's structured output.

Rules are enforced here in code, not only in the prompt.  A Level 1 diagram that breaks a rule is
rejected (the method block then keeps its plain flow).  A Level 2 child that breaks a rule, or does
not balance with its parent process, is dropped with a note.  Elements the paper does not support
with evidence are kept and marked ``inferred``; nothing is invented to fill a gap.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..models.dfd import DfdChildSpec, DfdFlowSpec, DfdNodeKind, DfdNodeSpec, DfdSpec
from ..models.interactive_paper import DiagramType, VisualDiagram, VisualEdge, VisualNode

_BANNED_FLOW_LABELS = frozenset({"next", "then", "flow", "data", "output", "input", "result", "results", "->", "→"})
_VERB_STARTS = frozenset({
    "compute", "computes", "computing", "apply", "applies", "applying", "send", "sends", "pass", "passes", "feed", "feeds",
    "produce", "produces", "use", "uses", "using", "get", "gets", "go", "goes", "move", "moves", "calculate", "calculates",
    "generate", "generates", "transform", "transforms", "map", "maps", "convert", "converts", "return", "returns",
})
_NOT_VERBS = frozenset({"the", "a", "an", "data", "input", "output", "model", "layer", "layers", "stack", "block"})
_NUMBER = re.compile(r"^\d+(?:\.\d+)*$")
_STORE_NUMBER = re.compile(r"^D\d+$")


@dataclass
class DfdBuild:
    diagram: VisualDiagram | None
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _norm(label: str) -> str:
    return " ".join(label.lower().split())


def _kind(node: VisualNode) -> DfdNodeKind | None:
    return node.kind


def validate_dfd(diagram: VisualDiagram, parent: tuple[VisualNode, VisualDiagram] | None = None) -> list[str]:
    """Every rule violation in one diagram.  ``parent`` is (the process, its diagram) for a Level 2 child."""

    errors: list[str] = []
    nodes = {node.id: node for node in diagram.nodes}
    if len(nodes) != len(diagram.nodes):
        errors.append("Element ids must be unique.")
    for node in diagram.nodes:
        if node.kind is None:
            errors.append(f"Element '{node.label}' has no kind; only external_entity, process and data_store are allowed.")
        elif node.kind == DfdNodeKind.PROCESS:
            words = node.label.split()
            if len(words) < 2 or words[0].lower() in _NOT_VERBS:
                errors.append(f"Process '{node.label}' must be a verb plus an object, for example 'Embed tokens'.")
            if not node.number or not _NUMBER.match(node.number):
                errors.append(f"Process '{node.label}' needs a hierarchical number such as 1 or 2.1.")
        elif node.kind == DfdNodeKind.DATA_STORE and (not node.number or not _STORE_NUMBER.match(node.number)):
            errors.append(f"Data store '{node.label}' needs a number such as D1.")
    inbound: dict[str, int] = {}
    outbound: dict[str, int] = {}
    for edge in diagram.edges:
        source, target = nodes.get(edge.source), nodes.get(edge.target)
        if source is None or target is None:
            errors.append(f"Flow '{edge.label}' joins an unknown element.")
            continue
        label = (edge.label or "").strip()
        if not label:
            errors.append(f"A flow from '{source.label}' to '{target.label}' has no label; say what data moves.")
        elif _norm(label) in _BANNED_FLOW_LABELS or _norm(label).split()[0] in _VERB_STARTS or len(label) > 70:
            errors.append(f"Flow label '{label}' must be a short noun phrase naming the data, not a verb or 'next'.")
        if source.kind != DfdNodeKind.PROCESS and target.kind != DfdNodeKind.PROCESS:
            errors.append(f"Flow '{label}' must touch a process: {source.label} to {target.label} is not allowed.")
        outbound[edge.source] = outbound.get(edge.source, 0) + 1
        inbound[edge.target] = inbound.get(edge.target, 0) + 1
    for node in diagram.nodes:
        if node.kind == DfdNodeKind.PROCESS:
            if not inbound.get(node.id):
                errors.append(f"Process '{node.label}' has no input flow.")
            if not outbound.get(node.id):
                errors.append(f"Process '{node.label}' has no output flow.")
    if not any(node.kind == DfdNodeKind.PROCESS for node in diagram.nodes):
        errors.append("A data-flow diagram needs at least one process.")
    if not any(node.kind == DfdNodeKind.EXTERNAL_ENTITY for node in diagram.nodes):
        errors.append("A data-flow diagram needs at least one external entity.")
    if parent is not None:
        errors.extend(_balance_errors(diagram, nodes, parent))
    return errors


def _balance_errors(child: VisualDiagram, nodes: dict[str, VisualNode], parent: tuple[VisualNode, VisualDiagram]) -> list[str]:
    process, parent_diagram = parent
    child_in = {_norm(e.label) for e in child.edges if nodes.get(e.source) and nodes[e.source].kind == DfdNodeKind.EXTERNAL_ENTITY}
    child_out = {_norm(e.label) for e in child.edges if nodes.get(e.target) and nodes[e.target].kind == DfdNodeKind.EXTERNAL_ENTITY}
    parent_in = {_norm(e.label) for e in parent_diagram.edges if e.target == process.id}
    parent_out = {_norm(e.label) for e in parent_diagram.edges if e.source == process.id}
    errors: list[str] = []
    if child_in != parent_in:
        errors.append(f"Process {process.number} '{process.label}' does not balance with its parent: inputs {sorted(child_in)} vs {sorted(parent_in)}.")
    if child_out != parent_out:
        errors.append(f"Process {process.number} '{process.label}' does not balance with its parent: outputs {sorted(child_out)} vs {sorted(parent_out)}.")
    return errors


def _diagram(nodes: list[DfdNodeSpec], flows: list[DfdFlowSpec], available_ids: set[str], *, level: int, prefix: str | None) -> VisualDiagram:
    visual_nodes: list[VisualNode] = []
    process_count = store_count = 0
    for spec in nodes:
        evidence = [item for item in spec.evidence_ids if item in available_ids]
        number: str | None = None
        if spec.kind == DfdNodeKind.PROCESS:
            process_count += 1
            number = f"{prefix}.{process_count}" if prefix else str(process_count)
        elif spec.kind == DfdNodeKind.DATA_STORE:
            store_count += 1
            number = f"D{store_count}"
        visual_nodes.append(
            VisualNode(
                id=spec.id, label=spec.label.strip(), description=spec.description, kind=spec.kind, number=number,
                evidence_ids=evidence, inferred=spec.inferred or not evidence,
            )
        )
    edges: list[VisualEdge] = []
    for index, spec in enumerate(flows):
        evidence = [item for item in spec.evidence_ids if item in available_ids]
        edges.append(
            VisualEdge(
                id=f"flow_{level}_{index:03d}", source=spec.source, target=spec.target, label=(spec.label or "").strip() or None,
                evidence_ids=evidence, inferred=spec.inferred or not evidence,
            )
        )
    return VisualDiagram(
        type=DiagramType.DATA_FLOW, title="Data flow" if level == 1 else "Data flow, level 2",
        nodes=visual_nodes, edges=edges, reconstructed=True, level=level,
    )


def build_dfd(spec: DfdSpec, available_ids: set[str]) -> DfdBuild:
    """Level 1 plus any Level 2 children that pass every rule.  ``diagram`` is None when Level 1 fails."""

    level_one = _diagram(spec.nodes, spec.flows, available_ids, level=1, prefix=None)
    errors = validate_dfd(level_one)
    if errors:
        return DfdBuild(diagram=None, errors=errors)
    notes: list[str] = []
    nodes_by_id = {node.id: node for node in level_one.nodes}
    for child in spec.children:
        process = nodes_by_id.get(child.process_id)
        if process is None or process.kind != DfdNodeKind.PROCESS:
            notes.append(f"Level 2 for '{child.process_id}' was left out: it is not a process of Level 1.")
            continue
        diagram = _diagram(child.nodes, child.flows, available_ids, level=2, prefix=process.number)
        child_errors = validate_dfd(diagram, parent=(process, level_one))
        if child_errors:
            reason = next((error for error in child_errors if "balance" in error), child_errors[0])
            notes.append(f"Level 2 for process {process.number} '{process.label}' was left out: {reason}")
            process.children_note = "The paper does not give enough detail to break this process down further."
            continue
        process.children = diagram
    for node in level_one.nodes:
        if node.kind == DfdNodeKind.PROCESS and node.children is None and node.children_note is None:
            node.children_note = "The paper does not give enough detail to break this process down further."
    return DfdBuild(diagram=level_one, notes=notes)
