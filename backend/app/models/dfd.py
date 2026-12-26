"""Structured data-flow-diagram output returned by the method stage.

The model returns only this typed data.  Numbering (1, 2, 2.1, D1), the inferred flag and every
rule check are applied by deterministic code in ``interactive/dfd.py``; nothing here is rendered as markup.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class DfdNodeKind(str, Enum):
    EXTERNAL_ENTITY = "external_entity"
    PROCESS = "process"
    DATA_STORE = "data_store"


class DfdNodeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    kind: DfdNodeKind
    label: str = Field(min_length=1)
    description: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    inferred: bool = False


class DfdFlowSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str = Field(min_length=1)
    target: str = Field(min_length=1)
    label: str
    evidence_ids: list[str] = Field(default_factory=list)
    inferred: bool = False


class DfdChildSpec(BaseModel):
    """Level 2 breakdown of one Level 1 process."""

    model_config = ConfigDict(extra="forbid")

    process_id: str = Field(min_length=1)
    nodes: list[DfdNodeSpec] = Field(default_factory=list)
    flows: list[DfdFlowSpec] = Field(default_factory=list)


class DfdSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nodes: list[DfdNodeSpec] = Field(default_factory=list)
    flows: list[DfdFlowSpec] = Field(default_factory=list)
    children: list[DfdChildSpec] = Field(default_factory=list)
