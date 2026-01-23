from __future__ import annotations

import re
from datetime import timedelta
from functools import total_ordering

_DURATION_RE = re.compile(r"^(?P<value>\d+)(?P<unit>[smhdw])$")


class DurationParseError(ValueError):
    pass


def parse_duration(value: str) -> timedelta:
    match = _DURATION_RE.match(value.strip())
    if not match:
        raise DurationParseError("Duration must be in the form '<int><unit>', e.g. '7d' or '4h'")
    amount = int(match.group("value"))
    unit = match.group("unit")
    if unit == "s":
        return timedelta(seconds=amount)
    if unit == "m":
        return timedelta(minutes=amount)
    if unit == "h":
        return timedelta(hours=amount)
    if unit == "d":
        return timedelta(days=amount)
    if unit == "w":
        return timedelta(weeks=amount)
    raise DurationParseError("Unsupported duration unit")


@total_ordering
class Semver:
    def __init__(self, major: int, minor: int, patch: int, prerelease: str | None = None):
        self.major = major
        self.minor = minor
        self.patch = patch
        self.prerelease = prerelease

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Semver):
            return NotImplemented
        return (
            self.major,
            self.minor,
            self.patch,
            self._prerelease_weight(),
            self.prerelease or "",
        ) == (
            other.major,
            other.minor,
            other.patch,
            other._prerelease_weight(),
            other.prerelease or "",
        )

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Semver):
            return NotImplemented
        if (self.major, self.minor, self.patch) != (other.major, other.minor, other.patch):
            return (self.major, self.minor, self.patch) < (other.major, other.minor, other.patch)
        return self._prerelease_weight() < other._prerelease_weight()

    def _prerelease_weight(self) -> int:
        if self.prerelease is None:
            return 1
        return 0


_SEMVER_RE = re.compile(
    r"^(?P<major>\d+)(?:\.(?P<minor>\d+))?(?:\.(?P<patch>\d+))?(?:-(?P<pre>[0-9A-Za-z.-]+))?$"
)


class SemverParseError(ValueError):
    pass


def parse_semver(value: str) -> Semver:
    match = _SEMVER_RE.match(value.strip())
    if not match:
        raise SemverParseError("Invalid semantic version")
    major = int(match.group("major"))
    minor = int(match.group("minor") or 0)
    patch = int(match.group("patch") or 0)
    pre = match.group("pre")
    return Semver(major, minor, patch, pre)
