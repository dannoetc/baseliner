"""Minimal in-repo Prometheus client shim.

This is a lightweight subset of prometheus_client sufficient for unit tests
and text exposition. It is intentionally tiny to avoid adding a heavyweight
dependency in constrained environments.
"""

from __future__ import annotations

from typing import Any, Dict, Generic, Iterable, Protocol, Tuple, TypeVar

CONTENT_TYPE_LATEST = "text/plain; version=0.0.4; charset=utf-8"

Labels = Tuple[Tuple[str, str], ...]
CounterSample = float
HistogramSample = tuple[float, float]
Sample = TypeVar("Sample", CounterSample, HistogramSample)


class Metric(Protocol, Generic[Sample]):
    name: str
    documentation: str
    labelnames: Tuple[str, ...]
    samples: Dict[Labels, Sample]

    def labels(self, **kwargs) -> "_LabeledSample[Sample]":
        ...


_METRICS: list[Metric[Any]] = []


def _format_labels(label_pairs: Labels) -> str:
    if not label_pairs:
        return ""
    inner = ",".join(f'{k}="{v}"' for k, v in label_pairs)
    return f"{{{inner}}}"


class _LabeledSample(Generic[Sample]):
    def __init__(self, storage: Dict[Labels, Sample], labels: Labels):
        self.storage: Dict[Labels, Sample] = storage
        self.labels = labels

    def inc(self, amount: float = 1.0) -> None:
        current = self.storage.get(self.labels, 0.0)
        base = float(current if isinstance(current, (int, float)) else current[0])
        self.storage[self.labels] = base + float(amount)  # type: ignore[assignment]

    def observe(self, value: float) -> None:
        # For histograms we treat observe as count+sum only (no buckets).
        current = self.storage.get(self.labels, (0.0, 0.0))
        count, total = current if isinstance(current, tuple) else (0.0, float(current))
        self.storage[self.labels] = (count + 1.0, total + float(value))  # type: ignore[assignment]


class Counter:
    def __init__(self, name: str, documentation: str, labelnames: Iterable[str] | None = None):
        self.name = name
        self.documentation = documentation
        self.labelnames = tuple(labelnames or [])
        self.samples: Dict[Labels, CounterSample] = {}
        _METRICS.append(self)

    def labels(self, **kwargs) -> _LabeledSample:
        labels = tuple((ln, str(kwargs.get(ln, ""))) for ln in self.labelnames)
        return _LabeledSample(self.samples, labels)


class Histogram:
    def __init__(self, name: str, documentation: str, labelnames: Iterable[str] | None = None):
        self.name = name
        self.documentation = documentation
        self.labelnames = tuple(labelnames or [])
        # map labels -> (count, sum)
        self.samples: Dict[Labels, HistogramSample] = {}
        _METRICS.append(self)

    def labels(self, **kwargs) -> _LabeledSample:
        labels = tuple((ln, str(kwargs.get(ln, ""))) for ln in self.labelnames)
        return _LabeledSample(self.samples, labels)


def generate_latest() -> bytes:
    lines = []
    for metric in _METRICS:
        lines.append(f"# HELP {metric.name} {metric.documentation}")
        metric_type = "counter" if isinstance(metric, Counter) else "histogram"
        lines.append(f"# TYPE {metric.name} {metric_type}")
        if isinstance(metric, Counter):
            for labels, value in metric.samples.items():
                lines.append(f"{metric.name}{_format_labels(labels)} {value}")
        else:  # Histogram
            for labels, value in metric.samples.items():
                count, total = value
                lines.append(f"{metric.name}_count{_format_labels(labels)} {count}")
                lines.append(f"{metric.name}_sum{_format_labels(labels)} {total}")
        lines.append("")
    return "\n".join(lines).encode("utf-8")
