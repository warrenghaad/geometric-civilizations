"""Visual clause data model: <Subject, Predicate[G, M, A, K], Object, Carrier> -> Result."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import List, Optional

FORM_CLASSES = ("primitive", "shape", "pattern", "motif", "module", "field", "volume", "surface")
MATRIX_CLASSES = ("Permutation", "Ornamentation", "Aggregation")

DESIGN_POSSIBILITY = ("possible", "generated", "hypothetical")
RSTA_STATUS = ("unverified", "source_found", "verified", "disputed")
RSTB_STATUS = ("unassigned", "plausible", "sourced", "contested", "unknown")


@dataclass
class FormUnit:
    form_class: str
    name: str
    count: int = 1


@dataclass
class Predicate:
    action: str
    guide_forms: List[str]
    motion_space: str
    affordances: List[str]
    constraints: List[str]
    params: dict = field(default_factory=dict)


@dataclass
class Carrier:
    kind: str
    dimension: str  # flat | curved_surface | volume
    curvature: str = "none"  # none | single (developable) | double


@dataclass
class DimState:
    d_intrinsic: str
    d_carrier: str
    d_embedding: str
    d_represented: str
    d_temporal: str = "static"


@dataclass
class Evidence:
    design_possibility: str = "generated"
    rsta: str = "unverified"
    rstb: str = "unassigned"
    rsta_sources: List[dict] = field(default_factory=list)


@dataclass
class VisualClause:
    subject: FormUnit
    predicate: Predicate
    object: FormUnit
    carrier: Carrier
    result: FormUnit
    dim: DimState
    object_slot: str  # motif | carrier | units -> decides matrix class
    evidence: Evidence = field(default_factory=Evidence)
    matrix_class: Optional[str] = None
    gate_log: List[str] = field(default_factory=list)

    @property
    def id(self) -> str:
        key = json.dumps(
            [asdict(self.subject), asdict(self.predicate), asdict(self.object), asdict(self.carrier)],
            sort_keys=True,
        )
        return hashlib.sha1(key.encode()).hexdigest()[:12]

    def sentence(self) -> str:
        """Semantic-triple reading, e.g. 'circle rotate circle on canvas -> rosette'."""
        return (
            f"{self.subject.name} {self.predicate.action} {self.object.name} "
            f"on {self.carrier.kind} -> {self.result.name}"
        )

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = self.id
        d["sentence"] = self.sentence()
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "VisualClause":
        return cls(
            subject=FormUnit(**d["subject"]),
            predicate=Predicate(**d["predicate"]),
            object=FormUnit(**d["object"]),
            carrier=Carrier(**d["carrier"]),
            result=FormUnit(**d["result"]),
            dim=DimState(**d["dim"]),
            object_slot=d["object_slot"],
            evidence=Evidence(**d["evidence"]),
            matrix_class=d.get("matrix_class"),
            gate_log=list(d.get("gate_log", [])),
        )


def classify(clause: VisualClause) -> str:
    """Object-slot test: class is decided by what the operation acts on, not by the verb."""
    return {
        "motif": "Permutation",
        "carrier": "Ornamentation",
        "units": "Aggregation",
    }[clause.object_slot]
