"""One-shot routing decisions through the user's Codex CLI login."""
import asyncio
import json
import os
import signal
import tempfile
import time
from pathlib import Path

from server import config, run_usage, usage_limits


def _object(properties):
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


# Codex requires an object at the root of a strict output schema. Unwrap the
# variant before handing the decision to Gajala's existing validator.
_ROUTING_SCHEMA = _object({"decision": {"anyOf": [
    _object({"action": {"type": "string", "enum": ["call"]}, "tool": {"type": "string"},
             "args": {"type": "string"}, "final": {"type": "boolean"}}),
    _object({"action": {"type": "string", "enum": ["done"]},
             "response_kind": {"type": "string", "enum": ["explanation", "proposal", "execution_report"]},
             "reply": {"type": "string"}})
]}})


def _error(detail: str) -> RuntimeError:
    # CLI output can contain prompt fragments. Only expose a failure category.
    text = detail.lower()
    if usage_limits.is_usage_limit(text) or "quota" in text or "429" in text:
        return RuntimeError("Codex routing quota or rate limit reached")
    if any(word in text for word in ("401", "oauth", "authentication", "login", "log in", "sign in")):
        return RuntimeError("Codex CLI authentication failed")
    if "model" in text and any(word in text for word in ("unsupported", "not supported", "not found", "unavailable")):
        return RuntimeError("Configured Codex routing model unavailable")
    return RuntimeError("Codex CLI routing request failed")


def _reply(stdout: bytes, stderr: bytes, exit_code: int, model: str,
           elapsed_ms: int | None = None) -> str:
    answer = ""
    completed = False
    error = ""
    failed = False
    for line in stdout.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        kind = event.get("type")
        if kind == "item.completed":
            item = event.get("item") or {}
            if item.get("type") == "agent_message":
                answer = (item.get("text") or "").strip()
        elif kind == "turn.completed":
            completed = True
            usage = event.get("usage") or {}
            kwargs = {"input_tokens": usage.get("input_tokens", 0),
                      "output_tokens": usage.get("output_tokens", 0)}
            if "cached_input_tokens" in usage:
                kwargs["cached_input_tokens"] = usage["cached_input_tokens"]
            if elapsed_ms is not None:
                kwargs["elapsed_ms"] = elapsed_ms
            run_usage.add("router", model, **kwargs)
        elif kind in ("error", "turn.failed"):
            error = str(event.get("message") or event.get("error") or "")
            failed |= kind == "turn.failed"
    if exit_code or failed or not completed or not answer:
        raise _error(error or stderr.decode(errors="replace"))
    return answer


async def decide(system_prompt: str, message: str, timeout: int, *, routing_decision: bool = False) -> str:
    model = config.CODEX_SHELL_MODEL
    with tempfile.TemporaryDirectory(prefix="gajala-router-") as scratch:
        instructions = Path(scratch) / "instructions.txt"
        if routing_decision:
            system_prompt += ("\nPut the routing decision inside the decision field of the supplied schema. "
                              "User formatting instructions apply only to reply. For a call, use final=false "
                              "unless the tool result should be returned directly.")
        instructions.write_text(system_prompt, encoding="utf-8")
        cmd = ["codex", "exec", "--ignore-user-config", "--ephemeral", "--skip-git-repo-check",
               "--sandbox", "read-only", "--json", "--model", model,
               "-c", f"model_instructions_file={json.dumps(str(instructions))}",
               "-c", 'model_reasoning_effort="low"', "-c", 'web_search="disabled"',
               "-c", 'approval_policy="never"', "-c", "project_doc_max_bytes=0",
               "--enable", "skip_host_skill_discovery"]
        for feature in ("shell_tool", "unified_exec", "apps", "plugins", "hooks", "multi_agent",
                        "browser_use", "image_generation"):
            cmd.extend(("--disable", feature))
        if routing_decision:
            schema = Path(scratch) / "decision.schema.json"
            schema.write_text(json.dumps(_ROUTING_SCHEMA), encoding="utf-8")
            cmd.extend(("--output-schema", str(schema)))
        proc = await asyncio.create_subprocess_exec(
            *cmd, "-", cwd=scratch, start_new_session=True, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        started = time.perf_counter()
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(message.encode()), timeout)
        except (TimeoutError, asyncio.CancelledError) as exc:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
            if isinstance(exc, TimeoutError):
                raise TimeoutError(f"Codex routing call timed out after {timeout}s") from exc
            raise
        answer = _reply(stdout, stderr, proc.returncode, model,
                        elapsed_ms=round((time.perf_counter() - started) * 1000))
        if routing_decision:
            return json.dumps(json.loads(answer)["decision"], ensure_ascii=False)
        return answer
