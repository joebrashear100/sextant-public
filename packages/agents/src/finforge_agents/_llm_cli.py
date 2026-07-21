"""Claude Code CLI LLM client: headless ``claude -p`` transport (ADR-0015).

Implements the same ``complete_typed`` seam as ``LiveLLMClient`` but shells out
to the locally installed, OAuth-authenticated ``claude`` binary instead of the
Anthropic SDK. No ``ANTHROPIC_API_KEY`` is required, and the CLI envelope
carries a real ``total_cost_usd`` (the SDK path leaves ``cost_usd`` as None).

Selected via ``FINFORGE_JUDGE_BACKEND=claude_cli`` (see ``get_llm_client`` in
``_llm.py``); ``FINFORGE_FIXTURE_MODE=1`` always wins, so CI never shells out.

Contract verified against claude 2.1.198 on this host: the child process
prints ONE JSON envelope on stdout::

    {"type": "result", "subtype": "success", "is_error": false,
     "result": "<assistant text>", "total_cost_usd": 0.0842,
     "usage": {"input_tokens": N, "output_tokens": N, ...},
     "modelUsage": {"<model-id>": {...}}, ...}

Two empirically load-bearing details:

- ``is_error`` is authoritative, not ``subtype``: an auth failure still
  reports ``subtype: "success"`` with ``is_error: true`` and
  ``api_error_status: 401`` (probed 2026-07-01).
- The subprocess must inherit the parent environment (``os.environ.copy()``):
  the child resolves the host's Claude Code OAuth credentials from it; a
  scrubbed environment yields 401.

The child is restricted: ``--permission-mode plan`` plus ``--disallowedTools``
(the judge only reasons over facts already in its prompt; it needs no tools),
and never ``--dangerously-skip-permissions``. The user prompt is passed on
stdin to avoid ARG_MAX/escaping issues with large fact lists.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from finforge_core.logging import get_logger
from pydantic import ValidationError

logger = get_logger("agents.llm_cli")

_DEFAULT_TIMEOUT_SEC = 120.0
_DISALLOWED_TOOLS = "Bash,Edit,Write,WebFetch,WebSearch"
_REPAIR_SUFFIX = (
    "\n\nYour previous reply failed schema validation: {error}\n"
    "Return ONLY a JSON object matching the required schema; no prose, no code fences."
)

# (argv, stdin_text, timeout_sec) -> completed process. Injectable so tests
# never spawn a subprocess; the default runner shells out to the real binary.
Runner = Callable[[list[str], str, float], subprocess.CompletedProcess[str]]


class ClaudeCliError(RuntimeError):
    """The ``claude -p`` invocation failed or returned an unusable envelope."""


def _default_runner(
    argv: list[str], stdin_text: str, timeout_sec: float
) -> subprocess.CompletedProcess[str]:
    """Run the claude CLI; ``subprocess.run`` kills the child if the timeout expires."""
    return subprocess.run(  # noqa: S603  # static argv list, shell=False, restricted child (ADR-0015)
        argv,
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=timeout_sec,
        check=False,
        env=os.environ.copy(),  # load-bearing: child inherits host Claude Code OAuth
    )


def _strip_to_json_object(text: str) -> str:
    """Trim prose or code fences around the JSON object: first ``{`` to last ``}``."""
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return text.strip()
    return text[start : end + 1]


def _parse_envelope(proc: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    """Parse and gate the CLI JSON envelope; raise ``ClaudeCliError`` when unusable."""
    stdout = (proc.stdout or "").strip()
    if not stdout:
        stderr_tail = (proc.stderr or "").strip()[-500:]
        raise ClaudeCliError(
            f"claude -p produced no output (exit {proc.returncode}): {stderr_tail}"
        )
    try:
        envelope = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ClaudeCliError(
            f"claude -p stdout is not JSON (exit {proc.returncode}): {stdout[:200]}"
        ) from exc
    if not isinstance(envelope, dict) or envelope.get("type") != "result":
        raise ClaudeCliError(f"unexpected claude -p envelope: {stdout[:200]}")
    if envelope.get("is_error") or envelope.get("subtype") != "success":
        # Verified empirically: an auth failure still reports subtype "success"
        # with is_error true; is_error and api_error_status are authoritative.
        status = envelope.get("api_error_status")
        detail = str(envelope.get("result", ""))[:300]
        raise ClaudeCliError(f"claude -p reported an error (api_error_status={status}): {detail}")
    if proc.returncode != 0:
        raise ClaudeCliError(f"claude -p exited nonzero ({proc.returncode})")
    return envelope


def _usage_from_envelope(envelope: dict[str, Any], *, fallback_model: str) -> dict[str, Any]:
    """Map the CLI envelope onto the seam's usage dict (real cost included)."""
    usage_raw = envelope.get("usage") or {}
    cost_raw = envelope.get("total_cost_usd")
    model_usage = envelope.get("modelUsage")
    resolved_model = fallback_model or "claude-cli"
    if isinstance(model_usage, dict) and model_usage:
        resolved_model = next(iter(model_usage))
    return {
        "input_tokens": int(usage_raw.get("input_tokens") or 0),
        "output_tokens": int(usage_raw.get("output_tokens") or 0),
        "cost_usd": Decimal(str(cost_raw)) if cost_raw is not None else None,
        "model": resolved_model,
        "latency_ms": 0,  # overwritten by the caller from wall-clock
    }


def _merge_usage(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    """Accumulate tokens/cost across the initial attempt and the repair retry."""
    cost_a, cost_b = first.get("cost_usd"), second.get("cost_usd")
    cost: Decimal | None
    if cost_a is None and cost_b is None:
        cost = None
    else:
        cost = (cost_a or Decimal(0)) + (cost_b or Decimal(0))
    return {
        "input_tokens": first["input_tokens"] + second["input_tokens"],
        "output_tokens": first["output_tokens"] + second["output_tokens"],
        "cost_usd": cost,
        "model": second["model"],
        "latency_ms": 0,
    }


class ClaudeCliLLMClient:
    """Calls the local ``claude`` binary in print mode and validates typed output.

    The runner is injectable for hermetic tests; when omitted, the real
    subprocess runner is used and the binary must exist on PATH (or at
    ``FINFORGE_CLAUDE_BIN``). Results are memoized in-process per
    (agent, ticker, prompt+schema digest) so one cycle never re-judges the
    same evidence.
    """

    name = "claude_cli"

    def __init__(
        self,
        *,
        model: str | None = None,
        effort: str | None = None,
        timeout_sec: float | None = None,
        runner: Runner | None = None,
    ) -> None:
        self._model = model if model is not None else os.environ.get("FINFORGE_JUDGE_MODEL", "")
        self._effort = effort if effort is not None else os.environ.get("FINFORGE_JUDGE_EFFORT", "")
        self._timeout_sec = (
            timeout_sec
            if timeout_sec is not None
            else float(os.environ.get("FINFORGE_JUDGE_TIMEOUT_SEC", str(_DEFAULT_TIMEOUT_SEC)))
        )
        self._requires_binary = runner is None
        self._runner: Runner = runner if runner is not None else _default_runner
        self._memo: dict[tuple[str, str, str], tuple[Any, dict[str, Any]]] = {}

    def complete_typed(
        self,
        *,
        system: str,
        user: str,
        agent_name: str,
        ticker: str,
        schema: type[Any],
    ) -> tuple[Any, dict[str, Any]]:
        """Shell out to ``claude -p`` and return (validated response, usage dict)."""
        key = self._cache_key(
            agent_name=agent_name, ticker=ticker, system=system, user=user, schema=schema
        )
        cached = self._memo.get(key)
        if cached is not None:
            response, usage = cached
            logger.info("claude_cli_memo_hit", agent=agent_name, ticker=ticker)
            return response, dict(usage)

        argv = self._build_argv(system=system, schema=schema)
        start = time.monotonic()
        response, usage = self._invoke_with_repair(
            argv, user=user, schema=schema, agent_name=agent_name, ticker=ticker
        )
        usage["latency_ms"] = int((time.monotonic() - start) * 1000)
        self._memo[key] = (response, usage)
        logger.info(
            "claude_cli_complete",
            agent=agent_name,
            ticker=ticker,
            model=usage["model"],
            cost_usd=str(usage["cost_usd"]) if usage["cost_usd"] is not None else None,
            latency_ms=usage["latency_ms"],
        )
        return response, dict(usage)

    # -- internals ---------------------------------------------------------

    def _invoke_with_repair(
        self,
        argv: list[str],
        *,
        user: str,
        schema: type[Any],
        agent_name: str,
        ticker: str,
    ) -> tuple[Any, dict[str, Any]]:
        """One invocation plus at most one repair retry on schema validation failure."""
        envelope = self._run_once(argv, prompt=user)
        totals = _usage_from_envelope(envelope, fallback_model=self._model)
        try:
            response = self._validate_result(envelope, schema)
        except ValidationError as first_err:
            logger.warning(
                "claude_cli_repair_retry", agent=agent_name, ticker=ticker, error=str(first_err)
            )
            repair_prompt = user + _REPAIR_SUFFIX.format(error=first_err)
            envelope = self._run_once(argv, prompt=repair_prompt)
            totals = _merge_usage(
                totals, _usage_from_envelope(envelope, fallback_model=self._model)
            )
            try:
                response = self._validate_result(envelope, schema)
            except ValidationError as second_err:
                raise ClaudeCliError(
                    f"claude -p output failed schema validation after repair retry: {second_err}"
                ) from second_err
        return response, totals

    def _run_once(self, argv: list[str], *, prompt: str) -> dict[str, Any]:
        try:
            proc = self._runner(argv, prompt, self._timeout_sec)
        except subprocess.TimeoutExpired as exc:
            raise ClaudeCliError(
                f"claude -p timed out after {self._timeout_sec:.0f}s (child killed)"
            ) from exc
        return _parse_envelope(proc)

    @staticmethod
    def _validate_result(envelope: dict[str, Any], schema: type[Any]) -> Any:
        text = _strip_to_json_object(str(envelope.get("result", "")))
        return schema.model_validate_json(text)

    def _build_argv(self, *, system: str, schema: type[Any]) -> list[str]:
        schema_json = json.dumps(schema.model_json_schema(), separators=(",", ":"))
        argv = [
            self._resolve_binary(),
            "-p",
            "--output-format",
            "json",
            "--json-schema",
            schema_json,
            "--append-system-prompt",
            system,
            "--permission-mode",
            "plan",
            "--disallowedTools",
            _DISALLOWED_TOOLS,
        ]
        if self._model:
            argv.extend(["--model", self._model])
        if self._effort:
            argv.extend(["--effort", self._effort])
        return argv

    def _resolve_binary(self) -> str:
        name = os.environ.get("FINFORGE_CLAUDE_BIN", "claude")
        if not self._requires_binary:
            return name
        resolved = shutil.which(name)
        if resolved is None:
            raise ClaudeCliError(
                f"claude CLI not found ({name!r}); install Claude Code and log in once "
                "interactively, or set FINFORGE_CLAUDE_BIN"
            )
        return resolved

    @staticmethod
    def _cache_key(
        *, agent_name: str, ticker: str, system: str, user: str, schema: type[Any]
    ) -> tuple[str, str, str]:
        digest = hashlib.sha256(
            "\x00".join((system, user, schema.__name__)).encode("utf-8")
        ).hexdigest()
        return (agent_name, ticker.upper(), digest)
