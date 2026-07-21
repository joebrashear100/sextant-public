"""Hermetic tests for the headless ``claude -p`` LLM client (ADR-0015).

Every test injects a fake runner; nothing here spawns a subprocess. The
success-envelope fixture reproduces the key inventory captured live from
claude 2.1.198 on this host (2026-07-01); the auth-error fixture is the
verbatim envelope from that probe (note: ``subtype`` stays ``"success"``
even on an auth failure, so ``is_error`` is the authoritative check).
"""

from __future__ import annotations

import json
import subprocess
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from finforge_agents._llm import FixtureLLMClient, get_llm_client
from finforge_agents._llm_cli import ClaudeCliError, ClaudeCliLLMClient
from finforge_agents.judge import AsymmetricJudgment

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _proc(
    stdout: str, *, returncode: int = 0, stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=["claude"], returncode=returncode, stdout=stdout, stderr=stderr
    )


def _envelope_with_result(result_text: str) -> str:
    """The recorded success envelope with only the ``result`` payload swapped."""
    envelope = json.loads(_load("claude_cli_envelope_success.json"))
    envelope["result"] = result_text
    return json.dumps(envelope)


class FakeRunner:
    """Scripted runner: returns queued results, or raises queued exceptions."""

    def __init__(self, results: list[subprocess.CompletedProcess[str] | Exception]) -> None:
        self.results = list(results)
        self.calls: list[tuple[list[str], str, float]] = []

    def __call__(
        self, argv: list[str], stdin_text: str, timeout_sec: float
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append((argv, stdin_text, timeout_sec))
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def _client(runner: FakeRunner, **kwargs: Any) -> ClaudeCliLLMClient:
    return ClaudeCliLLMClient(runner=runner, **kwargs)


def _call(
    client: ClaudeCliLLMClient, *, user: str = "usr", ticker: str = "MNKD"
) -> tuple[Any, dict[str, Any]]:
    return client.complete_typed(
        system="sys", user=user, agent_name="judge", ticker=ticker, schema=AsymmetricJudgment
    )


# -- envelope parse happy path (recorded fixture) ---------------------------


def test_happy_path_parses_recorded_envelope() -> None:
    runner = FakeRunner([_proc(_load("claude_cli_envelope_success.json"))])
    response, usage = _call(_client(runner))
    assert isinstance(response, AsymmetricJudgment)
    assert response.ticker == "MNKD"
    assert response.p_favorable == 0.9
    assert response.structural_floor_pct == 0.45
    assert response.mispricing_source == "unrelated"
    # usage maps envelope fields onto the seam contract, with REAL cost.
    assert usage["input_tokens"] == 2411
    assert usage["output_tokens"] == 174
    assert usage["cost_usd"] == Decimal("0.0842")
    assert usage["model"] == "claude-fable-5"  # resolved from modelUsage keys
    assert isinstance(usage["latency_ms"], int)


def test_argv_contract_and_stdin_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FINFORGE_JUDGE_MODEL", raising=False)
    runner = FakeRunner([_proc(_load("claude_cli_envelope_success.json"))])
    _call(_client(runner, timeout_sec=99.0), user="the user prompt")
    argv, stdin_text, timeout_sec = runner.calls[0]
    assert argv[1] == "-p"
    assert argv[argv.index("--output-format") + 1] == "json"
    assert '"p_favorable"' in argv[argv.index("--json-schema") + 1]  # inline pydantic schema
    assert argv[argv.index("--append-system-prompt") + 1] == "sys"
    assert argv[argv.index("--permission-mode") + 1] == "plan"
    assert argv[argv.index("--disallowedTools") + 1] == "Bash,Edit,Write,WebFetch,WebSearch"
    assert "--dangerously-skip-permissions" not in argv
    assert "--model" not in argv  # omitted unless FINFORGE_JUDGE_MODEL is set
    assert stdin_text == "the user prompt"  # prompt travels on stdin, not argv
    assert timeout_sec == 99.0


def test_model_env_passthrough(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_JUDGE_MODEL", "claude-fable-5")
    runner = FakeRunner([_proc(_load("claude_cli_envelope_success.json"))])
    _call(_client(runner))
    argv, _, _ = runner.calls[0]
    assert argv[argv.index("--model") + 1] == "claude-fable-5"


def test_effort_env_passthrough(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_JUDGE_EFFORT", "low")
    runner = FakeRunner([_proc(_load("claude_cli_envelope_success.json"))])
    _call(_client(runner))
    argv, _, _ = runner.calls[0]
    assert argv[argv.index("--effort") + 1] == "low"


def test_effort_omitted_by_default() -> None:
    runner = FakeRunner([_proc(_load("claude_cli_envelope_success.json"))])
    _call(_client(runner))
    argv, _, _ = runner.calls[0]
    assert "--effort" not in argv


def test_fenced_result_is_stripped() -> None:
    judgment = json.loads(_load("claude_cli_envelope_success.json"))["result"]
    fenced = f"```json\n{judgment}\n```"
    runner = FakeRunner([_proc(_envelope_with_result(fenced))])
    response, _ = _call(_client(runner))
    assert isinstance(response, AsymmetricJudgment)


# -- schema-validation repair retry ------------------------------------------


def test_validation_failure_repairs_once_and_succeeds() -> None:
    bad = _envelope_with_result('{"ticker": "MNKD", "p_favorable": 1.7, "p_basis": "x"}')
    good = _load("claude_cli_envelope_success.json")
    runner = FakeRunner([_proc(bad), _proc(good)])
    response, usage = _call(_client(runner))
    assert isinstance(response, AsymmetricJudgment)
    assert len(runner.calls) == 2
    # The repair prompt keeps the original user message and appends the error.
    repair_stdin = runner.calls[1][1]
    assert repair_stdin.startswith("usr")
    assert "failed schema validation" in repair_stdin
    # Tokens and cost accumulate across both attempts (honest cost tracking).
    assert usage["input_tokens"] == 2411 * 2
    assert usage["output_tokens"] == 174 * 2
    assert usage["cost_usd"] == Decimal("0.1684")


def test_validation_failure_after_repair_raises() -> None:
    bad = _envelope_with_result("not json at all")
    runner = FakeRunner([_proc(bad), _proc(bad)])
    with pytest.raises(ClaudeCliError, match="failed schema validation after repair retry"):
        _call(_client(runner))
    assert len(runner.calls) == 2  # exactly one repair, never a loop


# -- subprocess failure modes -------------------------------------------------


def test_timeout_raises_clean_error() -> None:
    runner = FakeRunner([subprocess.TimeoutExpired(cmd=["claude"], timeout=120.0)])
    with pytest.raises(ClaudeCliError, match="timed out"):
        _call(_client(runner))


def test_nonzero_exit_empty_stdout_raises_clean_error() -> None:
    runner = FakeRunner([_proc("", returncode=2, stderr="boom: no such flag")])
    with pytest.raises(ClaudeCliError, match=r"no output \(exit 2\).*boom"):
        _call(_client(runner))


def test_error_envelope_raises_with_api_status() -> None:
    # Verbatim envelope recorded 2026-07-01: exit 1, subtype "success", is_error true.
    runner = FakeRunner([_proc(_load("claude_cli_envelope_auth_error.json"), returncode=1)])
    with pytest.raises(ClaudeCliError, match="api_error_status=401"):
        _call(_client(runner))


def test_non_json_stdout_raises_clean_error() -> None:
    runner = FakeRunner([_proc("Welcome to Claude Code!", returncode=0)])
    with pytest.raises(ClaudeCliError, match="not JSON"):
        _call(_client(runner))


def test_missing_binary_raises_clean_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("finforge_agents._llm_cli.shutil.which", lambda _: None)
    client = ClaudeCliLLMClient()  # real runner path: binary resolution is required
    with pytest.raises(ClaudeCliError, match="claude CLI not found"):
        _call(client)


# -- in-process memo cache ----------------------------------------------------


def test_memo_cache_hits_within_process() -> None:
    success = _load("claude_cli_envelope_success.json")
    runner = FakeRunner([_proc(success), _proc(success)])
    client = _client(runner)
    first, usage_first = _call(client)
    second, usage_second = _call(client)
    assert len(runner.calls) == 1  # identical (agent, ticker, prompts, schema) memoized
    assert second is first
    assert usage_second == usage_first
    _call(client, ticker="OTHER")  # different ticker busts the key
    assert len(runner.calls) == 2


# -- backend selection (the get_llm_client seam) ------------------------------


def test_fixture_mode_always_forces_fixture_client(monkeypatch: pytest.MonkeyPatch) -> None:
    # conftest sets FINFORGE_FIXTURE_MODE=1; even with the CLI backend requested,
    # fixture mode wins so CI can never shell out.
    monkeypatch.setenv("FINFORGE_JUDGE_BACKEND", "claude_cli")
    assert isinstance(get_llm_client(), FixtureLLMClient)


def test_backend_env_selects_claude_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.setenv("FINFORGE_JUDGE_BACKEND", "claude_cli")
    assert isinstance(get_llm_client(), ClaudeCliLLMClient)


def test_backend_env_unset_keeps_live_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.delenv("FINFORGE_JUDGE_BACKEND", raising=False)
    client = get_llm_client()
    assert not isinstance(client, ClaudeCliLLMClient)
    assert client.name == "anthropic"


def test_backend_env_other_value_keeps_live_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.setenv("FINFORGE_JUDGE_BACKEND", "sdk")
    assert get_llm_client().name == "anthropic"


def test_unexpected_envelope_type_raises() -> None:
    runner = FakeRunner([_proc('{"type": "message", "content": "hi"}')])
    with pytest.raises(ClaudeCliError, match="unexpected claude -p envelope"):
        _call(_client(runner))


def test_nonzero_exit_with_clean_envelope_raises() -> None:
    runner = FakeRunner([_proc(_load("claude_cli_envelope_success.json"), returncode=3)])
    with pytest.raises(ClaudeCliError, match="exited nonzero"):
        _call(_client(runner))


def test_missing_cost_and_model_usage_degrade_gracefully(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FINFORGE_JUDGE_MODEL", raising=False)
    envelope = json.loads(_load("claude_cli_envelope_success.json"))
    envelope["total_cost_usd"] = None
    envelope["modelUsage"] = {}
    bad = dict(envelope, result="broken")
    runner = FakeRunner([_proc(json.dumps(bad)), _proc(json.dumps(envelope))])
    response, usage = _call(_client(runner))
    assert isinstance(response, AsymmetricJudgment)
    assert usage["cost_usd"] is None  # both attempts costless: stays None, never fabricated
    assert usage["model"] == "claude-cli"  # no modelUsage and no env: generic fallback


def test_resolve_binary_returns_which_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FINFORGE_CLAUDE_BIN", raising=False)
    monkeypatch.setattr(
        "finforge_agents._llm_cli.shutil.which", lambda _: "/opt/homebrew/bin/claude"
    )
    client = ClaudeCliLLMClient()
    assert client._resolve_binary() == "/opt/homebrew/bin/claude"
