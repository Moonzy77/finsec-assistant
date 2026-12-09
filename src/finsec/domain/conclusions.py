from typing import Annotated, Literal
from unicodedata import category
from pydantic import AfterValidator, Field, model_validator
from .types import Digest, Model

REJECT = ("http", "www.", "javascript:", "data:", "ignore previous", "игнорируй инструкц",
          "доказано мошенничество", "является мошенником", "виновен", "виновна", "признан виновным")


def narrative_issue(s: str) -> str | None:
    """Stable diagnostic categories; never return generated text or numbers."""
    if not s or s != s.strip():
        return "empty_or_whitespace"
    if any(c.isnumeric() for c in s):
        return "numeric_literal"
    if any(category(c) in {"Cc", "Cf", "Cs"} for c in s):
        return "control_character"
    if any(c in "<>`*[]{}" for c in s):
        return "markup_character"
    if any(x in s.casefold() for x in REJECT):
        return "forbidden_phrase"
    return None


def narrative(s: str) -> str:
    if narrative_issue(s):
        raise ValueError("Недопустимый текст заключения")
    return s


Text = Annotated[str, Field(min_length=1, max_length=400), AfterValidator(narrative)]
FactRef = Annotated[str, Field(pattern=r"^K[0-9]{3}$")]
FindingRef = Annotated[str, Field(pattern=r"^F[0-9]{3}$")]
FactRefs = Annotated[list[FactRef], Field(max_length=8)]
FindingRefs = Annotated[list[FindingRef], Field(max_length=6)]


class Explanation(Model):
    finding_ref: FindingRef
    fact_refs: FactRefs
    text: Text


class Interpretation(Model):
    fact_refs: FactRefs
    finding_refs: FindingRefs
    text: Text


class Hypothesis(Interpretation):
    caveat: Text


class Recommendation(Interpretation):
    rationale: Text


class Limitation(Model):
    text: Text
    fact_refs: FactRefs


class Conclusion(Model):
    schema_version: Literal["1.0"]
    explanations: Annotated[list[Explanation], Field(max_length=6)]
    summary: Interpretation
    hypotheses: Annotated[list[Hypothesis], Field(max_length=4)]
    alternatives: Annotated[list[Hypothesis], Field(max_length=4)]
    missing_information: Annotated[list[Interpretation], Field(max_length=5)]
    recommendations: Annotated[list[Recommendation], Field(min_length=1, max_length=5)]
    limitations: Annotated[list[Limitation], Field(max_length=5)]


class ConclusionState(Model):
    status: Literal["not_requested", "running", "valid", "failed", "stale"] = "not_requested"
    materials_digest: Digest | None = None
    context_digest: Digest | None = None
    context_version: str | None = None
    schema_version: str | None = None
    prompt_version: str | None = None
    attempt_count: Annotated[int, Field(ge=0, le=2)] = 0
    attempt_outcomes: list[str] = Field(default_factory=list, max_length=2)
    elapsed_ms: Annotated[int, Field(ge=0)] | None = None
    error_code: str | None = None
    generated_at: str | None = None
    backend: Literal["llama.cpp-loopback"] | None = None
    payload: Conclusion | None = None

    @model_validator(mode="after")
    def valid(self):
        if self.attempt_count != len(self.attempt_outcomes):
            raise ValueError("Некорректные попытки")
        if self.status == "valid":
            if not all((self.payload, self.materials_digest, self.context_digest, self.context_version,
                        self.schema_version, self.prompt_version, self.generated_at, self.backend)):
                raise ValueError("Не хватает метаданных заключения")
            if self.error_code is not None or not self.attempt_outcomes or self.attempt_outcomes[-1] != "accepted":
                raise ValueError("Заключение не прошло проверку")
        elif self.payload is not None:
            raise ValueError("Неактуальное заключение не может содержать действующий текст")
        return self
