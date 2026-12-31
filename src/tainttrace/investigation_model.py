"""What a model may answer, as it is saved in an investigation record."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Verdict = Literal["TRUE_POSITIVE", "FALSE_POSITIVE", "NEEDS_REVIEW"]
CandidateId = Annotated[str, StringConstraints(pattern=r"^C[1-9][0-9]{0,2}$")]
EvidenceId = Annotated[str, StringConstraints(pattern=r"^E[1-9][0-9]{0,2}$")]
PositiveIndex = Annotated[int, Field(ge=1, le=1_000_000)]
Summary = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Quote = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]


class _ActionModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class ReadSource(_ActionModel):
    kind: Literal["read_source"]
    evidence_id: EvidenceId
    start_line: PositiveIndex
    end_line: PositiveIndex


class SelectHelper(_ActionModel):
    kind: Literal["select_helper"]
    candidate_id: CandidateId


class ResolveHelper(_ActionModel):
    """The line-based lookup used before Checkpoint 2E.1. Kept to load saved review records."""

    kind: Literal["resolve_helper"]
    evidence_id: EvidenceId
    line: PositiveIndex


class InvestigationCitation(_ActionModel):
    evidence_id: EvidenceId
    line: PositiveIndex
    quote: Quote


class VerdictProposal(_ActionModel):
    kind: Literal["propose_verdict"]
    verdict: Verdict
    explanation: Summary
    citations: list[InvestigationCitation] = Field(max_length=4)


ToolRequest = Annotated[ReadSource | SelectHelper | ResolveHelper, Field(discriminator="kind")]


class ModelEvidence(BaseModel):
    evidence_id: EvidenceId
    helper_level: int
    start_line: int
    lines: dict[int, str]
