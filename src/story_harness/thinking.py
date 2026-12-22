from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

DESCRIPTION = (
    "Think step by step before a hard choice: a plot turn, a location change, a critic verdict, a fix plan. "
    "Each call records one thought. Revise earlier thoughts with isRevision/revisesThought, branch with "
    "branchFromThought/branchId, raise totalThoughts when you need more. Set nextThoughtNeeded=false when done."
)


class ThoughtInput(BaseModel):
    thought: str = Field(description="Your current thinking step")
    nextThoughtNeeded: bool = Field(description="Whether another thought step is needed")
    thoughtNumber: int = Field(ge=1, description="Current thought number")
    totalThoughts: int = Field(ge=1, description="Estimated total thoughts needed")
    isRevision: bool | None = Field(default=None, description="Whether this revises previous thinking")
    revisesThought: int | None = Field(default=None, ge=1, description="Which thought is being reconsidered")
    branchFromThought: int | None = Field(default=None, ge=1, description="Branching point thought number")
    branchId: str | None = Field(default=None, description="Branch identifier")
    needsMoreThoughts: bool | None = Field(default=None, description="If more thoughts are needed")


@dataclass
class ThinkingSession:
    history: list[dict[str, Any]] = field(default_factory=list)
    branches: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def process(self, **data: Any) -> str:
        entry = ThoughtInput(**data).model_dump()
        if not entry["thought"].strip():
            raise ValueError("thought must not be empty")
        entry["totalThoughts"] = max(entry["totalThoughts"], entry["thoughtNumber"])
        self.history.append(entry)
        if entry["branchFromThought"] and entry["branchId"]:
            self.branches.setdefault(entry["branchId"], []).append(entry)
        return json.dumps(
            {
                "thoughtNumber": entry["thoughtNumber"],
                "totalThoughts": entry["totalThoughts"],
                "nextThoughtNeeded": entry["nextThoughtNeeded"],
                "branches": sorted(self.branches),
                "thoughtHistoryLength": len(self.history),
            },
            ensure_ascii=False,
        )
