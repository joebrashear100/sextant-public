"""Track-aware judge: prompt-file selection + version derivation (T6)."""

from __future__ import annotations

from importlib.resources import files

import pytest
from finforge_agents.judge import JudgmentAnalyst, _load_prompt, _version_of


@pytest.mark.parametrize(
    ("prompt_file", "expected_version"),
    [
        ("judge_v1.md", "v1"),
        ("judge_m_and_a_v1.md", "m_and_a_v1"),
        ("judge_antitrust_v1.md", "antitrust_v1"),
        ("judge_regulatory_v1.md", "regulatory_v1"),
    ],
)
def test_version_of(prompt_file: str, expected_version: str) -> None:
    assert _version_of(prompt_file) == expected_version


def test_judge_uses_selected_prompt_file() -> None:
    j = JudgmentAnalyst(prompt_file="judge_m_and_a_v1.md")
    assert j._prompt_version == "m_and_a_v1"


def test_all_track_prompt_files_exist_and_load() -> None:
    expected = {
        "judge_v1.md",
        "judge_m_and_a_v1.md",
        "judge_antitrust_v1.md",
        "judge_spinoff_v1.md",
        "judge_index_v1.md",
        "judge_special_situation_v1.md",
        "judge_regulatory_v1.md",
    }
    base = files("finforge_agents").joinpath("prompts")
    for name in expected:
        assert base.joinpath(name).is_file()
        assert _load_prompt(name).strip()
