from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator

MAX_REGEX_LENGTH = 256


def _is_regex_safe(pattern: str) -> bool:
    if len(pattern) > MAX_REGEX_LENGTH:
        return False
    # Basic guard against nested quantifiers like (.*)+ or (.+){2,}
    nested_quantifier = re.compile(r"\((?:\.[*+]|[^)]*)\)\s*(?:[+*]|\{\d+,?\})")
    if nested_quantifier.search(pattern):
        return False
    return True


ScalarValue = str | int | float | bool


class AndRule(BaseModel):
    op: Literal["and"]
    clauses: list[Rule]


class OrRule(BaseModel):
    op: Literal["or"]
    clauses: list[Rule]


class NotRule(BaseModel):
    op: Literal["not"]
    clause: Rule


class ComparisonRule(BaseModel):
    op: Literal["=", "!=", "<", "<=", ">", ">="]
    field: str
    value: ScalarValue


class StringRule(BaseModel):
    op: Literal["contains", "starts_with", "ends_with"]
    field: str
    value: str


class RegexRule(BaseModel):
    op: Literal["regex"]
    field: str
    value: str

    @field_validator("value")
    @classmethod
    def validate_regex(cls, value: str) -> str:
        if not _is_regex_safe(value):
            raise ValueError("Unsafe regex pattern")
        re.compile(value)
        return value


class SetRule(BaseModel):
    op: Literal["in", "not_in"]
    field: str
    value: list[ScalarValue]

    @field_validator("value")
    @classmethod
    def validate_non_empty(cls, value: list[ScalarValue]) -> list[ScalarValue]:
        if not value:
            raise ValueError("value must be non-empty")
        return value


class ExistsRule(BaseModel):
    op: Literal["exists", "not_exists"]
    field: str


class TemporalRule(BaseModel):
    op: Literal["within_last", "older_than"]
    field: str
    value: str


class SemverRule(BaseModel):
    op: Literal["semver_lt", "semver_lte", "semver_gt", "semver_gte"]
    field: str
    value: str


Rule = Annotated[
    AndRule
    | OrRule
    | NotRule
    | ComparisonRule
    | StringRule
    | RegexRule
    | SetRule
    | ExistsRule
    | TemporalRule
    | SemverRule,
    Field(discriminator="op"),
]


class RuleEnvelope(BaseModel):
    """Wrapper for API payloads that include a rule AST."""

    expression: Rule = Field(..., description="Dynamic group rule expression AST")
    metadata: dict[str, Any] | None = None
