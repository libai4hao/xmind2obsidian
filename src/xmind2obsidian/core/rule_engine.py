"""Node-type and branching rules.

The default configuration is deliberately conservative: a topic only becomes a
decision diamond when its text ends with ``?`` / ``？``, and a topic only
becomes start/end when the user explicitly lists the keyword. Mind maps are not
flowcharts, so inferring "the first child is a step" or "every leaf is an end"
would silently rewrite the author's meaning.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from .models import NodeType


@dataclass(frozen=True, slots=True)
class RuleSet:
    """User-tunable classification rules (see ``configs/default.toml``)."""

    decision_suffixes: tuple[str, ...] = ("?", "？")
    decision_keywords: tuple[str, ...] = ()
    condition_labels: tuple[str, ...] = (
        "是",
        "否",
        "yes",
        "no",
        "通过",
        "不通过",
        "成功",
        "失败",
        "确认",
        "取消",
        "true",
        "false",
    )
    start_keywords: tuple[str, ...] = ()
    end_keywords: tuple[str, ...] = ()
    marker_type_map: dict[str, str] = field(default_factory=dict)


DEFAULT_RULES = RuleSet()


def clone_rules(rules: RuleSet = DEFAULT_RULES) -> RuleSet:
    return RuleSet(
        decision_suffixes=rules.decision_suffixes,
        decision_keywords=rules.decision_keywords,
        condition_labels=rules.condition_labels,
        start_keywords=rules.start_keywords,
        end_keywords=rules.end_keywords,
        marker_type_map=dict(rules.marker_type_map),
    )


def _normalise(text: str | None) -> str:
    return (text or "").strip()


def _matches(text: str, keywords: Sequence[str]) -> bool:
    """Strict match: keyword equality, case-insensitive for latin text."""
    folded = text.casefold()
    return any(folded == keyword.strip().casefold() for keyword in keywords if keyword.strip())


class RuleEngine:
    """Classifies IR nodes and recognises condition labels."""

    def __init__(self, rules: RuleSet | None = None) -> None:
        self.rules = rules or clone_rules()

    # ------------------------------------------------------------------ types
    def classify(
        self,
        title: str | None,
        *,
        is_root: bool = False,
        markers: Sequence[str] = (),
    ) -> NodeType:
        text = _normalise(title)

        mapped = self._type_from_markers(markers)
        if mapped is not None:
            return mapped

        if self.rules.start_keywords and _matches(text, self.rules.start_keywords):
            return NodeType.START
        if self.rules.end_keywords and _matches(text, self.rules.end_keywords):
            return NodeType.END
        if self._is_decision(text):
            return NodeType.DECISION
        if is_root:
            return NodeType.TOPIC
        return NodeType.STEP

    def _is_decision(self, text: str) -> bool:
        if not text:
            return False
        if any(text.endswith(suffix) for suffix in self.rules.decision_suffixes if suffix):
            return True
        return any(keyword and keyword in text for keyword in self.rules.decision_keywords)

    def _type_from_markers(self, markers: Sequence[str]) -> NodeType | None:
        for marker in markers:
            mapped = self.rules.marker_type_map.get(marker)
            if mapped:
                try:
                    return NodeType(mapped)
                except ValueError:
                    continue
        return None

    # -------------------------------------------------------------- conditions
    def is_condition_label(self, text: str | None) -> bool:
        """True when a topic merely names a branch (是 / 否 / yes / no ...)."""
        candidate = _normalise(text).casefold()
        if not candidate:
            return False
        return any(
            candidate == label.strip().casefold()
            for label in self.rules.condition_labels
            if label.strip()
        )
