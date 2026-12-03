"""Regression checks for the chat router, separate from coding-session dispatch."""
import asyncio
import json

import pytest

from server import brain_health, codex_router, config, run_usage
from server.skills import shell


def test_router_is_scoped_and_keeps_fallback(monkeypatch):
    monkeypatch.setattr(config, 'SHELL_LLM_PROVIDER', 'auto')
    monkeypatch.setattr(config, 'QWEN_TASKS', '')
    monkeypatch.setattr(config, 'OPENAI_API_KEY', 'test')
    assert shell._provider_chain('shell') == ['codex', 'openai', 'qwen']
    assert shell._provider_chain('diary') == ['claude', 'openai', 'qwen']
    monkeypatch.setattr(config, 'OPENAI_API_KEY', '')
    assert shell._provider_chain('shell') == ['codex', 'qwen']


def test_cli_result_requires_final_turn_and_reports_usage(monkeypatch):
    calls = []
    monkeypatch.setattr(run_usage, 'add', lambda *args, **kw: calls.append((args, kw)))
    message = {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'decision'}}
    done = {'type': 'turn.completed', 'usage': {'input_tokens': 15, 'output_tokens': 3}}
    def output(*events):
        return '\n'.join(map(json.dumps, events)).encode()
    assert codex_router._reply(output(message, done), b'', 0, 'luna') == 'decision'
    assert calls == [(('router', 'luna'), {'input_tokens': 15, 'output_tokens': 3})]
    with pytest.raises(RuntimeError, match='authentication'):
        codex_router._reply(output(message, {'type': 'turn.failed', 'error': {'message': '401'}}), b'', 0, 'luna')
    with pytest.raises(RuntimeError):
        codex_router._reply(output(message), b'', 0, 'luna')


def test_bad_codex_output_falls_through_and_names_model(monkeypatch):
    monkeypatch.setattr(brain_health, '_failures', {})
    monkeypatch.setattr(shell, '_provider_chain', lambda task: ['codex', 'openai'])
    monkeypatch.setattr(config, 'CODEX_SHELL_MODEL', 'test-luna')
    async def codex(*args, routing_decision):
        assert routing_decision
        return 'invalid'
    async def openai(*args): return '{"action":"done","reply":"ok"}'
    monkeypatch.setattr(codex_router, 'decide', codex)
    monkeypatch.setattr(shell, '_openai_chat', openai)
    token = shell._brains_var.set([])
    try:
        answer = asyncio.run(shell._haiku('system', 'user', validate=shell._is_usable_decision))
        assert json.loads(answer)['reply'] == 'ok'
        assert shell._brains.summary() == f'codex:test-luna:rejected -> openai:{config.OPENAI_SHELL_MODEL}'
    finally:
        shell._brains_var.reset(token)
