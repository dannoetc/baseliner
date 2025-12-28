"""Minimal in-repo Prometheus client shim.

This is a lightweight subset of prometheus_client sufficient for unit tests
and text exposition. It is intentionally tiny to avoid adding a heavyweight
dependency in constrained environments.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Protocol, Tuple, cast

CONTENT_TYPE_LATEST = "text/plain; version=0.0.4; charset=utf-8"

Labels = Tuple[Tuple[str, str], ...]
CounterSample = float
HistogramSample = tuple[float, float]


class Metric(Protocol):
    name: str
    documentation: str
    labelnames: Tuple[str, ...]
    samples: Dict[Labels, Any]

    def labels(self, **kwargs) -> "_BaseLabeledSample": ...


def _format_labels(label_pairs: Labels) -> str:
    if not label_pairs:
        return ""
    inner = ",".join(f'{k}="{v}"' for k, v in label_pairs)
    return f"{{{inner}}}"


class _BaseLabeledSample:
    def __init__(self, labels: Labels):
        self.labels = labels


class _CounterLabeledSample(_BaseLabeledSample):
    def __init__(self, storage: Dict[Labels, CounterSample], labels: Labels):
        super().__init__(labels)
        self.storage = storage

    def inc(self, amount: float = 1.0) -> None:
        current = self.storage.get(self.labels, 0.0)
        base = float(current)
        self.storage[self.labels] = base + float(amount)


class _HistogramLabeledSample(_BaseLabeledSample):
    def __init__(self, storage: Dict[Labels, HistogramSample], labels: Labels):
        super().__init__(labels)
        self.storage = storage

    def observe(self, value: float) -> None:
        # For histograms we treat observe as count+sum only (no buckets).
        count, total = self.storage.get(self.labels, (0.0, 0.0))
        self.storage[self.labels] = (count + 1.0, total + float(value))


class Counter:
    def __init__(self, name: str, documentation: str, labelnames: Iterable[str] | None = None):
        self.name = name
        self.documentation = documentation
        self.labelnames = tuple(labelnames or [])
        self.samples: Dict[Labels, CounterSample] = {}
        _METRICS.append(self)

    def labels(self, **kwargs) -> _CounterLabeledSample:
        labels = tuple((ln, str(kwargs.get(ln, ""))) for ln in self.labelnames)
        return _CounterLabeledSample(self.samples, labels)


class Histogram:
    def __init__(self, name: str, documentation: str, labelnames: Iterable[str] | None = None):
        self.name = name
        self.documentation = documentation
        self.labelnames = tuple(labelnames or [])
        # map labels -> (count, sum)
        self.samples: Dict[Labels, HistogramSample] = {}
        _METRICS.append(self)

    def labels(self, **kwargs) -> _HistogramLabeledSample:
        labels = tuple((ln, str(kwargs.get(ln, ""))) for ln in self.labelnames)
        return _HistogramLabeledSample(self.samples, labels)


_METRICS: list[Counter | Histogram] = []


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
            hist_metric = cast(Histogram, metric)
            for labels, (count, total) in hist_metric.samples.items():
                lines.append(f"{metric.name}_count{_format_labels(labels)} {count}")
                lines.append(f"{metric.name}_sum{_format_labels(labels)} {total}")
        lines.append("")
    return "\n".join(lines).encode("utf-8")
