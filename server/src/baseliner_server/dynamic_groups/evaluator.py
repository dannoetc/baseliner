from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from baseliner_server.schemas.device_group_rules import (
    AndRule,
    ComparisonRule,
    ExistsRule,
    NotRule,
    OrRule,
    RegexRule,
    Rule,
    SemverRule,
    SetRule,
    StringRule,
    TemporalRule,
)

from .utils import DurationParseError, SemverParseError, parse_duration, parse_semver


class EvaluationError(ValueError):
    pass


def _get_field_value(device: dict[str, Any], field_path: str) -> Any:
    parts = field_path.split(".")
    current: Any = device
    for part in parts:
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


def _parse_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise EvaluationError("Invalid datetime format") from exc
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed
    return None


def evaluate_rule(
    rule: Rule, device: dict[str, Any], now: datetime | None = None
) -> tuple[bool, dict[str, Any]]:
    now = now or datetime.now(timezone.utc)

    if isinstance(rule, AndRule):
        children = [evaluate_rule(c, device, now) for c in rule.clauses]
        matched = all(result for result, _ in children)
        return matched, {
            "op": rule.op,
            "matched": matched,
            "children": [reason for _, reason in children],
        }

    if isinstance(rule, OrRule):
        children = [evaluate_rule(c, device, now) for c in rule.clauses]
        matched = any(result for result, _ in children)
        return matched, {
            "op": rule.op,
            "matched": matched,
            "children": [reason for _, reason in children],
        }

    if isinstance(rule, NotRule):
        child_matched, child_reason = evaluate_rule(rule.clause, device, now)
        matched = not child_matched
        return matched, {
            "op": rule.op,
            "matched": matched,
            "child": child_reason,
        }

    field_value = _get_field_value(device, rule.field)

    if isinstance(rule, ComparisonRule):
        matched = False
        if field_value is not None:
            if rule.op == "=":
                matched = field_value == rule.value
            elif rule.op == "!=":
                matched = field_value != rule.value
            elif rule.op == "<":
                matched = field_value < rule.value
            elif rule.op == "<=":
                matched = field_value <= rule.value
            elif rule.op == ">":
                matched = field_value > rule.value
            elif rule.op == ">=":
                matched = field_value >= rule.value
        return matched, {
            "op": rule.op,
            "field": rule.field,
            "value": rule.value,
            "device_value": field_value,
            "matched": matched,
        }

    if isinstance(rule, StringRule):
        matched = False
        needle = rule.value.casefold()
        if isinstance(field_value, str):
            haystack = field_value.casefold()
            if rule.op == "contains":
                matched = needle in haystack
            elif rule.op == "starts_with":
                matched = haystack.startswith(needle)
            elif rule.op == "ends_with":
                matched = haystack.endswith(needle)
        elif isinstance(field_value, list) and rule.op == "contains":
            matched = any(
                item.casefold() == needle if isinstance(item, str) else item == rule.value
                for item in field_value
            )
        return matched, {
            "op": rule.op,
            "field": rule.field,
            "value": rule.value,
            "device_value": field_value,
            "matched": matched,
        }

    if isinstance(rule, RegexRule):
        matched = False
        if isinstance(field_value, str):
            matched = re.search(rule.value, field_value) is not None
        return matched, {
            "op": rule.op,
            "field": rule.field,
            "value": rule.value,
            "device_value": field_value,
            "matched": matched,
        }

    if isinstance(rule, SetRule):
        matched = False
        if field_value is not None:
            if isinstance(field_value, list):
                matched = any(item in rule.value for item in field_value)
            else:
                matched = field_value in rule.value
        if rule.op == "not_in":
            matched = not matched if field_value is not None else False
        return matched, {
            "op": rule.op,
            "field": rule.field,
            "value": rule.value,
            "device_value": field_value,
            "matched": matched,
        }

    if isinstance(rule, ExistsRule):
        exists = field_value is not None
        matched = exists if rule.op == "exists" else not exists
        return matched, {
            "op": rule.op,
            "field": rule.field,
            "device_value": field_value,
            "matched": matched,
        }

    if isinstance(rule, TemporalRule):
        matched = False
        device_time = _parse_datetime(field_value)
        try:
            window = parse_duration(rule.value)
        except DurationParseError as exc:
            raise EvaluationError(str(exc)) from exc
        if device_time is not None:
            cutoff = now - window
            if rule.op == "within_last":
                matched = device_time >= cutoff
            else:
                matched = device_time < cutoff
        return matched, {
            "op": rule.op,
            "field": rule.field,
            "value": rule.value,
            "device_value": field_value,
            "matched": matched,
        }

    if isinstance(rule, SemverRule):
        matched = False
        if field_value:
            try:
                left = parse_semver(str(field_value))
                right = parse_semver(rule.value)
            except SemverParseError as exc:
                raise EvaluationError(str(exc)) from exc
            if rule.op == "semver_lt":
                matched = left < right
            elif rule.op == "semver_lte":
                matched = left <= right
            elif rule.op == "semver_gt":
                matched = left > right
            elif rule.op == "semver_gte":
                matched = left >= right
        return matched, {
            "op": rule.op,
            "field": rule.field,
            "value": rule.value,
            "device_value": field_value,
            "matched": matched,
        }

    raise EvaluationError("Unsupported rule type")
