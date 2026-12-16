"""RSTa: match generated clauses to recorded historical instantiations.

Matching never deletes a clause. Unmatched clauses stay `unverified` design
possibilities. RSTb (meaning) is never filled here.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import List

from .clause import VisualClause

SEED = Path(__file__).resolve().parents[2] / "data" / "rfg" / "rsta_seed.csv"


def _parse_params(text: str) -> dict:
    out = {}
    for part in filter(None, (text or "").split(";")):
        k, v = part.split("=")
        try:
            out[k] = int(v)
        except ValueError:
            out[k] = v
    return out


def load_seed(path: Path = SEED) -> List[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["params"] = _parse_params(r["params"])
        r["carriers"] = r["carriers"].split("|") if r["carriers"] else []
        r["confidence"] = float(r["confidence"])
    return rows


def matches(clause: VisualClause, row: dict) -> bool:
    if row["subject"] != clause.subject.name or row["action"] != clause.predicate.action:
        return False
    if row["carriers"] and clause.carrier.kind not in row["carriers"]:
        return False
    p = clause.predicate.params
    return all(p.get(k) == v for k, v in row["params"].items())


def annotate(clause: VisualClause, rows: List[dict]) -> VisualClause:
    hits = [r for r in rows if matches(clause, r)]
    clause.evidence.rsta_sources = [
        {k: r[k] for k in ("id", "culture", "period", "object_type", "source", "confidence", "status", "note")}
        for r in hits
    ]
    statuses = {r["status"] for r in hits}
    if "source_found" in statuses:
        clause.evidence.rsta = "source_found"
    elif "disputed" in statuses:
        clause.evidence.rsta = "disputed"
    else:
        clause.evidence.rsta = "unverified"
    return clause
