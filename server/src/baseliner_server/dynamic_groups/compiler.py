from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import sqlalchemy as sa
from sqlalchemy import Boolean, Float, Integer, Interval, Text
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.elements import ClauseElement

from baseliner_server.db.models import Device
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

from .utils import parse_duration, parse_semver

FIELD_COLUMN_MAP: dict[str, ClauseElement] = {
    "device.id": Device.id,
    "device.hostname": Device.hostname,
    "device.device_key": Device.device_key,
    "os.name": Device.os,
    "os.version": Device.os_version,
    "device.arch": Device.arch,
    "device.agent_version": Device.agent_version,
    "enrollment_status": Device.status,
    "last_seen_at": Device.last_seen_at,
    "enrolled_at": Device.enrolled_at,
    "tags": Device.tags,
}


def extract_field_paths(rule: Rule) -> set[str]:
    if isinstance(rule, (AndRule, OrRule)):
        paths = set()
        for clause in rule.clauses:
            paths.update(extract_field_paths(clause))
        return paths
    if isinstance(rule, NotRule):
        return extract_field_paths(rule.clause)
    if isinstance(
        rule,
        (
            ComparisonRule,
            StringRule,
            RegexRule,
            SetRule,
            ExistsRule,
            TemporalRule,
            SemverRule,
        ),
    ):
        return {rule.field}
    return set()


def _json_path_expr(column: ClauseElement, field_path: str) -> ClauseElement:
    parts = field_path.split(".")
    expr = column
    for part in parts:
        expr = expr[part]
    return expr


def _column_for_field(field_path: str) -> ClauseElement:
    if field_path in FIELD_COLUMN_MAP:
        return FIELD_COLUMN_MAP[field_path]
    # Fallback to device_attributes JSON for arbitrary fields
    if hasattr(Device, "device_attributes"):
        return _json_path_expr(Device.device_attributes, field_path)
    return _json_path_expr(Device.tags, field_path)


def _as_text(expr: ClauseElement) -> ClauseElement:
    return expr.astext if hasattr(expr, "astext") else expr


def _coerce_json_expr(expr: ClauseElement, value: Any) -> ClauseElement:
    text_expr = _as_text(expr)
    if isinstance(value, bool):
        return sa.cast(text_expr, Boolean)
    if isinstance(value, int):
        return sa.cast(text_expr, Integer)
    if isinstance(value, float):
        return sa.cast(text_expr, Float)
    return text_expr


def _casefolded_text_expr(expr: ClauseElement) -> ClauseElement:
    return sa.func.lower(sa.cast(_as_text(expr), Text))


def _build_comparison(op: str, expr: ClauseElement, value: Any) -> ClauseElement:
    if op == "=":
        return expr == value
    if op == "!=":
        return expr != value
    if op == "<":
        return expr < value
    if op == "<=":
        return expr <= value
    if op == ">":
        return expr > value
    if op == ">=":
        return expr >= value
    raise ValueError(f"Unsupported comparator: {op}")


def _semver_tuple_expr(expr: ClauseElement) -> ClauseElement:
    part1 = sa.cast(sa.func.split_part(expr, ".", 1), Integer)
    part2 = sa.cast(sa.func.split_part(expr, ".", 2), Integer)
    part3 = sa.cast(sa.func.split_part(expr, ".", 3), Integer)
    return sa.tuple_(
        sa.func.coalesce(part1, 0), sa.func.coalesce(part2, 0), sa.func.coalesce(part3, 0)
    )


def compile_rule_to_sql(rule: Rule) -> ClauseElement:
    if isinstance(rule, AndRule):
        return sa.and_(*[compile_rule_to_sql(c) for c in rule.clauses])
    if isinstance(rule, OrRule):
        return sa.or_(*[compile_rule_to_sql(c) for c in rule.clauses])
    if isinstance(rule, NotRule):
        return sa.not_(compile_rule_to_sql(rule.clause))

    expr = _column_for_field(rule.field)

    if isinstance(rule, ComparisonRule):
        if isinstance(expr, sa.Column) and expr.type.python_type in (int, float, bool, str):
            return _build_comparison(rule.op, expr, rule.value)
        coerced = _coerce_json_expr(expr, rule.value)
        return _build_comparison(rule.op, coerced, rule.value)

    if isinstance(rule, StringRule):
        col = _casefolded_text_expr(expr if isinstance(expr, sa.Column) else _as_text(expr))
        needle = rule.value.casefold()
        if rule.op == "contains":
            return col.contains(needle)
        if rule.op == "starts_with":
            return col.startswith(needle)
        if rule.op == "ends_with":
            return col.endswith(needle)

    if isinstance(rule, RegexRule):
        col = expr if isinstance(expr, sa.Column) else _as_text(expr)
        return col.op("~")(rule.value)

    if isinstance(rule, SetRule):
        col = expr if isinstance(expr, sa.Column) else _as_text(expr)
        if rule.op == "in":
            return col.in_(rule.value)
        return sa.not_(col.in_(rule.value))

    if isinstance(rule, ExistsRule):
        if rule.op == "exists":
            return expr.isnot(None)
        return expr.is_(None)

    if isinstance(rule, TemporalRule):
        col = expr if isinstance(expr, sa.Column) else _as_text(expr)
        interval = parse_duration(rule.value)
        bind = sa.bindparam(None, interval, type_=Interval())
        if rule.op == "within_last":
            return col >= sa.func.now() - bind
        return col < sa.func.now() - bind

    if isinstance(rule, SemverRule):
        semver = parse_semver(rule.value)
        col = expr if isinstance(expr, sa.Column) else _as_text(expr)
        tuple_expr = _semver_tuple_expr(col)
        cmp_tuple = (semver.major, semver.minor, semver.patch)
        if rule.op == "semver_lt":
            return tuple_expr < cmp_tuple
        if rule.op == "semver_lte":
            return tuple_expr <= cmp_tuple
        if rule.op == "semver_gt":
            return tuple_expr > cmp_tuple
        if rule.op == "semver_gte":
            return tuple_expr >= cmp_tuple

    raise ValueError("Unsupported rule type")


def compile_where_clause(rule: Rule) -> tuple[str, dict[str, Any]]:
    clause = compile_rule_to_sql(rule)
    compiled = clause.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": False})
    return str(compiled), compiled.params


def flatten_fields(fields: Iterable[str]) -> list[str]:
    return sorted({f for f in fields if f})
