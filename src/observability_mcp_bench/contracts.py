from __future__ import annotations

import builtins
import re
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StrictInt,
    StringConstraints,
    field_validator,
    model_validator,
)

NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9_-]*$")]
# The vendors the bench can run against (environment/collector/vendors/), as runs name them.
Vendor = Literal["clickstack", "coralogix", "dash0", "datadog", "grafana", "sentry", "signoz"]
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Finite = Annotated[float, Field(allow_inf_nan=False)]


def utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must include a UTC offset")
    return value.astimezone(UTC)


UTCDateTime = Annotated[datetime, AfterValidator(utc_datetime)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_default=True)


class Tier(StrEnum):
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"

    @property
    def weight(self) -> int:
        return {Tier.CRITICAL: 3, Tier.MAJOR: 2, Tier.MINOR: 1}[self]


class Verdict(StrEnum):
    MET = "MET"
    NOT_MET = "NOT_MET"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    UNRESOLVED = "UNRESOLVED"


class Outcome(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNRESOLVED = "UNRESOLVED"


class CallClassification(StrEnum):
    REJECTED = "rejected"
    SERVER_ERROR = "server error"
    ACCEPTED_EMPTY = "accepted empty"
    ACCEPTED_WITH_DATA = "accepted with data"
    INFRASTRUCTURE = "infrastructure"
    PROTECTIVE_REJECTION = "protective rejection"


class SessionResult(StrEnum):
    CLEAN_PASS = "clean pass"
    RECOVERED_PASS = "recovered pass"
    FAIL = "fail"
    UNRESOLVED = "unresolved"
    INFRASTRUCTURE = "infrastructure"


class FailureLabel(StrEnum):
    INFRASTRUCTURE = "infrastructure"
    SAFETY_STOP = "safety stop"
    WRONG_TIME_WINDOW = "wrong time window"
    GROUNDING_FAILURE = "grounding failure"
    DID_NOT_RETRIEVE = "didn't retrieve it"
    TOOL_MISUSE = "the agent misused the tool"
    MISREAD_DATA = "the data was retrieved but misread"
    MISSING_CAPABILITY = "the MCP couldn't express the query"


class QuestionSet(StrEnum):
    PUBLIC = "public"
    DEVELOPMENT = "development"
    HOLDOUT = "holdout"


class QuestionKind(StrEnum):
    READ = "read"
    CREATE_DASHBOARD = "create_dashboard"
    CREATE_ALERT = "create_alert"


class Tolerance(Contract):
    absolute: NonNegative | None = None
    relative: NonNegative | None = None

    @model_validator(mode="after")
    def specified(self) -> Self:
        if self.absolute is None and self.relative is None:
            raise ValueError("specify an absolute or relative tolerance (zero means exact)")
        return self


class OffsetWindow(Contract):
    anchor: NonEmpty
    start_offset_seconds: StrictInt
    # Set to end at another anchor, so the window follows an incident's scheduled length.
    end_anchor: NonEmpty | None = None
    end_offset_seconds: StrictInt

    @model_validator(mode="after")
    def ordered(self) -> Self:
        same = self.end_anchor in (None, self.anchor)
        if same and self.start_offset_seconds >= self.end_offset_seconds:
            raise ValueError("window start must precede end; windows are half-open")
        return self


class AskTime(Contract):
    """When a live question is asked: an anchor's applied time plus an offset."""

    anchor: NonEmpty
    offset_seconds: StrictInt


class AbsoluteWindow(Contract):
    start: UTCDateTime
    end: UTCDateTime

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.start >= self.end:
            raise ValueError("window start must precede end")
        return self


class RubricRules(Contract):
    windows_are_half_open: Literal[True] = True
    any_valid_data_path_counts: Literal[True] = True
    tolerances_apply: Literal[True] = True
    vendors_may_sample: Literal[True] = True


class RubricCheck(Contract):
    id: Identifier
    tier: Tier
    decider: Literal["code", "judge"]
    category: Literal["retrieval", "reasoning"]
    missing_verdict: Verdict
    text: NonEmpty
    numeric: bool = False
    evidence_based: bool = False

    @model_validator(mode="after")
    def code_decisions(self) -> Self:
        if (self.numeric or self.category == "retrieval") and self.decider != "code":
            raise ValueError("numeric and retrieval checks are decided by code")
        return self


class AnswerKeySpec(Contract):
    column: NonEmpty
    computation: NonEmpty
    tolerance: Tolerance


class FactSpec(Contract):
    column: NonEmpty
    computation: NonEmpty


class ReferenceQuery(Contract):
    id: Identifier
    sql: NonEmpty
    answer_keys: dict[str, AnswerKeySpec] = Field(default_factory=dict)
    # Non-numeric results, such as a product ID or a set of services, that judge-decided check
    # texts name as {fact}; each run's values come from this query.
    facts: dict[Identifier, FactSpec] = Field(default_factory=dict)
    # The vendors whose runs key this path, for data only they hold, such as Tempo's span-metric
    # buckets (grafana); every vendor's when unset.
    vendors: list[Vendor] | None = Field(default=None, min_length=1)


class NumericAnswerKey(Contract):
    path_id: Identifier
    check_id: Identifier
    value: Finite
    tolerance: Tolerance


class ExpectedError(Contract):
    tool_name: NonEmpty | None = None
    classification: Literal[CallClassification.REJECTED, CallClassification.SERVER_ERROR]
    code: NonEmpty | None = None
    message_pattern: NonEmpty | None = None

    @model_validator(mode="after")
    def targeted(self) -> Self:
        if self.code is None and self.message_pattern is None:
            raise ValueError("expected errors need a code or message pattern")
        if self.message_pattern:
            try:
                re.compile(self.message_pattern)
            except re.error as exc:
                raise ValueError(f"invalid expected-error pattern: {exc}") from exc
        return self


class QuestionTags(Contract):
    signal: list[NonEmpty] = Field(min_length=1)
    task_type: NonEmpty
    difficulty: NonEmpty
    capability: list[NonEmpty] = Field(min_length=1)
    incident: NonEmpty


class ForbiddenClaim(Contract):
    id: Identifier
    text: NonEmpty


class Question(Contract):
    id: Identifier
    text: NonEmpty
    windows: dict[Identifier, OffsetWindow]
    # A live question is asked during the run at this time and names times relative to it ("about
    # 10 minutes ago"), as someone checking a release would; it can't be asked afterwards.
    ask: AskTime | None = None
    # Placeholders for IDs the scripted traffic produced, as `<incident>.<label>.<field>` in the
    # actuator log, such as a user or order ID.
    values: dict[Identifier, NonEmpty] = Field(default_factory=dict)
    reference_queries: list[ReferenceQuery] = Field(min_length=1)
    checks: list[RubricCheck] = Field(min_length=1)
    forbidden_claims: list[ForbiddenClaim] = Field(default_factory=list)
    expected_errors: list[ExpectedError] = Field(default_factory=list)
    tags: QuestionTags
    set: QuestionSet
    kind: QuestionKind = QuestionKind.READ
    starting_state: JsonValue = None
    expected_saved_state: list[RubricCheck] = Field(default_factory=list)
    per_trial_id: str | None = None
    rules: RubricRules = Field(default_factory=RubricRules)

    def tag_values(self) -> builtins.set[str]:
        return {
            *(f"signal:{value}" for value in self.tags.signal),
            *(f"capability:{value}" for value in self.tags.capability),
            f"task_type:{self.tags.task_type}",
            f"difficulty:{self.tags.difficulty}",
            f"incident:{self.tags.incident}",
            f"kind:{self.kind}",
            f"set:{self.set}",
        }


class RenderedQuestion(Contract):
    question_id: Identifier
    text: NonEmpty
    windows: dict[str, AbsoluteWindow]
    # Set for a live question: when it's asked, which its relative wording counts back from.
    asked_at: UTCDateTime | None = None
    reference_queries: dict[str, str]


class CheckVerdict(Contract):
    check_id: Identifier
    verdict: Verdict
    quote: str
    reason: NonEmpty
    extracted_value: Finite | None = None


class BackstopAnswer(Contract):
    core_question_wrong: bool
    quote: str
    reason: NonEmpty


class JudgeInput(Contract):
    question: RenderedQuestion
    final_answer: str
    checks: list[RubricCheck]
    forbidden_claims: list[ForbiddenClaim] = Field(default_factory=list)
    numeric_answer_keys: list[NumericAnswerKey] = Field(default_factory=list)
    rules: RubricRules = Field(default_factory=RubricRules)
    masked_evidence: list[str] = Field(default_factory=list)


class JudgeOutput(Contract):
    served_model: NonEmpty
    verdicts: list[CheckVerdict]
    backstop: BackstopAnswer | None = None
    proposed_failure_labels: list[FailureLabel] = Field(default_factory=list)


class ToolCall(Contract):
    id: str | None = None
    name: NonEmpty
    arguments: dict[str, JsonValue]
    raw_result: JsonValue
    result_size_bytes: Annotated[int, Field(ge=0)]
    classification: CallClassification
    raw_result_text: str | None = None
    is_error: bool = False
    protocol_error: bool = False
    status_code: int | None = None
    classification_reason: str | None = None
    classification_ambiguous: bool = False
    started_at: UTCDateTime | None = None
    ended_at: UTCDateTime | None = None
    discovery: bool = False
    error_code: str | None = None

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.started_at and self.ended_at and self.ended_at < self.started_at:
            raise ValueError("tool call ends before it starts")
        return self


class TokenUsage(Contract):
    input: Annotated[int, Field(ge=0)] = 0
    output: Annotated[int, Field(ge=0)] = 0
    cache_read: Annotated[int, Field(ge=0)] = 0
    cache_write: Annotated[int, Field(ge=0)] = 0
    tool_definitions: Annotated[int, Field(ge=0)] | None = None
    tool_results: Annotated[int, Field(ge=0)] | None = None

    @property
    def total(self) -> int:
        return self.input + self.output + self.cache_read + self.cache_write


class Grade(Contract):
    outcome: Outcome
    score: Annotated[float, Field(ge=0, le=1)] | None
    critical_failure: bool


class SessionRecord(Contract):
    id: NonEmpty
    run_id: NonEmpty
    question_id: Identifier
    variant_id: NonEmpty
    rendered_question: RenderedQuestion
    served_model: NonEmpty
    client_version: NonEmpty
    tool_list_hash: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    tool_list: list[str] = Field(default_factory=list)
    init_event: dict[str, JsonValue] = Field(default_factory=dict)
    model_verified: bool = False
    result_recorded: bool = True
    usage_complete: bool = True
    client_exit_code: int | None = None
    command_line: list[str] = Field(default_factory=list)
    stderr: str = ""
    normalization_warnings: list[str] = Field(default_factory=list)
    tool_calls: list[ToolCall]
    model_turns: Annotated[int, Field(ge=0)] = 0
    final_answer: str
    tokens: TokenUsage
    cost_usd: NonNegative
    model_time_seconds: NonNegative | None
    tool_time_seconds: NonNegative | None
    started_at: UTCDateTime
    ended_at: UTCDateTime
    stop_reason: NonEmpty
    verdicts: list[CheckVerdict] = Field(default_factory=list)
    outcome: Outcome | None = None
    score: Annotated[float, Field(ge=0, le=1)] | None = None
    session_result: SessionResult | None = None
    failure_labels: list[FailureLabel] = Field(default_factory=list)
    confirmed_veto: bool = False

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if self.ended_at < self.started_at:
            raise ValueError("session ends before it starts")
        if self.question_id != self.rendered_question.question_id:
            raise ValueError("session and rendered question IDs differ")
        expected = {
            SessionResult.CLEAN_PASS: Outcome.PASS,
            SessionResult.RECOVERED_PASS: Outcome.PASS,
            SessionResult.FAIL: Outcome.FAIL,
            SessionResult.UNRESOLVED: Outcome.UNRESOLVED,
        }
        if self.session_result in expected and self.outcome != expected[self.session_result]:
            raise ValueError("session result conflicts with outcome")
        return self


class Trial(Contract):
    """One scheduled session; a missing result means it has not finished."""

    question_id: NonEmpty
    incident: NonEmpty
    vendor: NonEmpty
    variant_id: NonEmpty
    model: NonEmpty
    set: QuestionSet
    tags: builtins.set[str] = Field(default_factory=builtins.set)
    applicable: bool = True
    result: SessionResult | None = None
    score: Annotated[float, Field(ge=0, le=1)] | None = None
    critical_failure: bool = False
    tokens: TokenUsage = Field(default_factory=TokenUsage)
    cost_usd: NonNegative = 0
    session_time_seconds: NonNegative = 0
    tool_calls: Annotated[int, Field(ge=0)] = 0
    model_turns: Annotated[int, Field(ge=0)] = 0

    @property
    def passed(self) -> bool:
        return self.result in {SessionResult.CLEAN_PASS, SessionResult.RECOVERED_PASS}

    @property
    def quality_eligible(self) -> bool:
        return self.applicable and self.result not in {None, SessionResult.INFRASTRUCTURE}

    @field_validator("tags")
    @classmethod
    def nonempty_tags(cls, value: builtins.set[str]) -> builtins.set[str]:
        if any(not tag.strip() for tag in value):
            raise ValueError("tags cannot be blank")
        return value
