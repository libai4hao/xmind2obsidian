"""Rule-engine tests: node classification and condition-label recognition.

The defaults are deliberately conservative, so most of these cases pin down what
must *not* be inferred (a leaf is not an end, a root is not a start) and how the
explicit escape hatches (keywords, marker map) behave.
"""

from __future__ import annotations

import pytest

from xmind2obsidian.core.models import NodeType
from xmind2obsidian.core.rule_engine import DEFAULT_RULES, RuleEngine, RuleSet, clone_rules


def test_defaults_only_mark_question_marks_as_decisions() -> None:
    engine = RuleEngine()

    assert engine.classify("是否通过？") is NodeType.DECISION
    assert engine.classify("Ready?") is NodeType.DECISION
    assert engine.classify("需求分析") is NodeType.STEP
    assert engine.classify("需求分析", is_root=True) is NodeType.TOPIC
    assert engine.classify("") is NodeType.STEP


def test_keywords_are_matched_exactly_and_case_insensitively() -> None:
    rules = RuleSet(decision_keywords=("是否",), start_keywords=("Start",), end_keywords=("完成",))
    engine = RuleEngine(rules)

    assert engine.classify("是否可用") is NodeType.DECISION
    assert engine.classify("start") is NodeType.START
    assert engine.classify("完成") is NodeType.END
    # Strict equality: a longer title that merely contains the word is not a start.
    assert engine.classify("先 Start 再说") is NodeType.STEP


def test_marker_map_wins_over_every_other_rule() -> None:
    rules = RuleSet(marker_type_map={"priority-1": "decision", "flag": "io"})
    engine = RuleEngine(rules)

    assert engine.classify("开始", markers=["priority-1"]) is NodeType.DECISION
    assert engine.classify("随便", is_root=True, markers=["flag"]) is NodeType.IO


def test_unknown_marker_types_are_skipped_without_raising() -> None:
    rules = RuleSet(marker_type_map={"bad": "not-a-type", "good": "end"})
    engine = RuleEngine(rules)

    assert engine.classify("甲", markers=["bad"]) is NodeType.STEP
    assert engine.classify("甲", markers=["bad", "good"]) is NodeType.END


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("是", True),
        ("否", True),
        ("YES", True),
        ("no", True),
        ("确认", True),
        (" 是 ", True),
        ("", False),
        ("是否通过？", False),
        ("是（附带说明）", False),
    ],
)
def test_condition_labels_are_exact_matches(title: str, expected: bool) -> None:
    assert RuleEngine().is_condition_label(title) is expected


def test_clone_keeps_the_defaults_independent() -> None:
    cloned = clone_rules()
    cloned.marker_type_map["custom"] = "start"

    assert cloned.decision_suffixes == DEFAULT_RULES.decision_suffixes
    assert "custom" not in DEFAULT_RULES.marker_type_map
    assert RuleSet() == DEFAULT_RULES
