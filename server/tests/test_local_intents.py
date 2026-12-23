"""Exercise the multilingual fallback without talking to real devices."""
import asyncio
import json
import time
from unittest.mock import AsyncMock

import pytest

from server import fast_commands, home_control
from server.skills.base import SkillResult


ROWS = [
    dict(id='mbr-fan', name='Mbr Fan', room='Mbr', fan=True),
    dict(id='entry-light', name='Light', room='Entry', fan=False),
    dict(id='study-light', name='Study Light', room='Study', fan=False),
]


@pytest.fixture(autouse=True)
def local_only(monkeypatch):
    monkeypatch.setenv('FAST_COMMANDS_ENABLED', '1')
    monkeypatch.setenv('FAST_COMMAND_CONFIDENCE', '0.8')
    monkeypatch.setenv('GAJALA_PROGRESSIVE_CONTEXT', '1')
    monkeypatch.setattr(fast_commands, '_catalog', None)
    monkeypatch.setattr(fast_commands, '_catalog_at', 0)
    monkeypatch.setattr(home_control, 'request', AsyncMock(return_value={
        'available': True, 'loaded': True, 'switches': ROWS,
    }))


@pytest.mark.parametrize('prompt,target,state', [
    ('mbr fan on cheyyu', 'mbr-fan', True),
    ('Light off chey', 'entry-light', False),
    ('off master bedroom fan karo', 'mbr-fan', False),
    ('Study Light on చేయి', 'study-light', True),
    ('mbr fan off करो', 'mbr-fan', False),
    ('activate mbr fan', 'mbr-fan', True),
    ('Please activate the MBR fan', 'mbr-fan', True),
    ('deactivate study light', 'study-light', False),
])
def test_home_paraphrase_requires_exact_target_and_polarity(prompt, target, state):
    assert fast_commands.choose(prompt, ROWS) is None
    candidate = asyncio.run(fast_commands.prepare(prompt))
    assert candidate.source == 'local_intent'
    assert (candidate.tool, candidate.capability) == ('home', 'home.power')
    assert json.loads(candidate.args) == {'action': 'switch', 'target': target, 'state': state}
    home_control.request.assert_awaited_once_with('/api/switches')


@pytest.mark.parametrize('prompt,tool,args', [
    ('Mac lock cheyyi', 'mac', 'lock'),
    ('Mac Mini wake cheyyu', 'mac', 'wake'),
    ('Songs play chey', 'device', 'media play'),
    ('music pause karo', 'device', 'media pause'),
    ('volume penchu', 'device', 'volume up'),
    ('volume తగ్గించు', 'device', 'volume down'),
    ('torch off करो', 'device', 'flashlight off'),
])
def test_mac_and_phone_paraphrases_use_existing_validators(prompt, tool, args):
    candidate = asyncio.run(fast_commands.prepare(prompt, phone_stream=True))
    assert (candidate.source, candidate.tool, candidate.args) == ('local_intent', tool, args)
    assert .8 < candidate.score < .97
    assert 'margin' in candidate.reason
    home_control.request.assert_not_awaited()
    if tool == 'device':
        assert asyncio.run(fast_commands.prepare(prompt)) is None


@pytest.mark.parametrize('prompt', [
    '', 'cheyyu', 'off chey', 'on and off chey', 'mbr fan off on cheyyu',
    "don't switch mbr fan on cheyyu", 'not mbr fan on cheyyu', 'no fan on cheyyu',
    'mbr fan on cheyyaku', 'mbr fan on cheyyu వద్దు', 'mbr fan on చేయకు',
    '"mbr fan on cheyyu"', '“mac lock cheyyi”', 'mbr fan on cheyyu?',
    'mbr fan on cheyyu and songs play chey', 'mbr fan on cheyyu; mac lock cheyyi',
    'mbr fan on cheyyu\nvolume penchu', 'mbr fan on at 7 chey',
    'tomorrow mbr fan on cheyyu', 'all lights off chey', 'mbr on chey',
    'garage open cheyyu', 'alarm off cheyyu', 'contact call cheyyu',
    'mac unlock cheyyi', 'songs volume penchu', 'torch light on chey',
    'deactivate security light', 'activate it', 'activate all fans',
    'lights off chey', 'fan off chey', 'mrb fan off chey', 'mbr light on chey',
])
def test_unsafe_ambiguous_and_unknown_slots_fall_through(prompt):
    assert asyncio.run(fast_commands.prepare(prompt, phone_stream=True)) is None


def test_best_example_requires_clear_margin_and_keeps_direct_grammar():
    # These features are close to both the flashlight and home examples.
    from server.local_intents import _classify, _features, propose
    prompt = 'torch lamp on chey'
    _, score, margin = _classify(_features(prompt))
    assert score > .84 and margin < .15
    assert propose(prompt) is None
    candidate = asyncio.run(fast_commands.prepare('lock my mac'))
    assert candidate.source == 'hassil'


def test_feature_gate_threshold_and_reply_context(monkeypatch):
    assert asyncio.run(fast_commands.prepare('Mac lock cheyyi', reply_context={'id': 1})) is None
    monkeypatch.setenv('FAST_COMMAND_CONFIDENCE', '0.95')
    assert asyncio.run(fast_commands.prepare('Mac lock cheyyi')) is None
    monkeypatch.setenv('FAST_COMMAND_CONFIDENCE', '0.8')
    monkeypatch.setenv('GAJALA_PROGRESSIVE_CONTEXT', '0')
    assert asyncio.run(fast_commands.prepare('Mac lock cheyyi')) is None
    assert asyncio.run(fast_commands.prepare('lock my mac')).source == 'hassil'


@pytest.mark.parametrize('live_rows,may_write', [
    (ROWS, True),
    ([dict(ROWS[0], id='replacement')], False),
    ([*ROWS, dict(ROWS[0], id='duplicate')], False),
    ([dict(ROWS[0], fan=False)], False),
])
def test_cached_home_paraphrase_is_validated_before_writing(monkeypatch, live_rows, may_write):
    candidate = asyncio.run(fast_commands.prepare('mbr fan on cheyyu'))
    body = home_control.HomeAction.model_validate_json(candidate.args)
    home_control.request.side_effect = [
        {'connected': True, 'updated_at': time.time()},
        {'available': True, 'loaded': True, 'switches': live_rows},
    ]
    write = AsyncMock(return_value=SkillResult('succeeded', 'verified'))
    monkeypatch.setattr(home_control, 'set_switch', write)
    result = asyncio.run(home_control.perform(body, direct_prompt='mbr fan on cheyyu'))
    assert result.ok is may_write
    if may_write:
        write.assert_awaited_once_with(ROWS[0], True, None)
    else:
        write.assert_not_awaited()
