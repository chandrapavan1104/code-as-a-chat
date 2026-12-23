"""Preserve source authority while reducing ordinary draft context."""
import json

import pytest

from server import conversation
from server.db import assistant_tasks_store, store
from server.progressive_context import select


SID = 'app:synthetic:progressive'
PROMPT = 'Explain photosynthesis in one sentence.'


@pytest.fixture
def package():
    for n in range(18):
        store.append_turn(SID, 'user', f'Describe a landscape numbered {n} in a sentence.')
        store.append_turn(SID, 'assistant', f'The distant landscape has a hill labeled {n}.')
    protected = {}
    for text in ('Actually, never invent the result.', 'Use a warm tone.',
                 'My first language is Telugu.', 'What makes photosynthesis possible?'):
        protected[text] = store.append_turn(SID, 'user', text)
        store.append_turn(SID, 'assistant', 'Understood.')
    for n in range(18, 30):
        store.append_turn(SID, 'user', f'Describe a landscape numbered {n} in a sentence.')
        store.append_turn(SID, 'assistant', f'The distant landscape has a hill labeled {n}.')
    for run_id, topic in [('relevant-observation', 'Photosynthesis'), ('irrelevant-observation', 'quartz')]:
        conversation.observe(SID, run_id, 'completed', [
            {'tool': 'notes', 'status': 'succeeded', 'structured': {'title': topic}, 'result': 'Retrieved note'},
        ])
    with store.turn_context(SID):
        store.append_turn(SID, 'user', PROMPT)
        work, _ = assistant_tasks_store.accept(request_id='fresh', session_id=SID, command='shell', prompt=PROMPT)
        recent = store.get_recent(SID, 12)
        result = conversation.compile_context(SID, PROMPT, recent, work_context=assistant_tasks_store.context_for(work['id']))
    return result['text'], protected


def test_selects_older_sources_and_observations_and_retains_recent_turns(package):
    full, protected = package
    compact = select(full, PROMPT)
    assert len(compact) < len(full) * 0.65
    assert 'USER: Describe a landscape numbered 19' not in compact
    assert 'USER: Describe a landscape numbered 27' not in compact
    assert 'ASSISTANT: The distant landscape has a hill labeled 18.' in compact
    for n in [28, 29]:
        assert f'USER: Describe a landscape numbered {n}' in compact
        assert f'ASSISTANT: The distant landscape has a hill labeled {n}' in compact
    state = json.loads(compact.split('<conversation_state>\n')[1].splitlines()[1])
    assert {row['text']: row['message_id'] for row in state['sources']} == protected
    assert [row['run_id'] for row in state['observations']] == ['relevant-observation']
    assert state['observations'][0]['tools'][0]['structured']['title'] == 'Photosynthesis'
    assert compact.split('<DURABLE_WORK>')[1] == full.split('<DURABLE_WORK>')[1]
    assert 'irrelevant-observation' in full and 'irrelevant-observation' not in compact


def test_keeps_relevant_raw_pair_and_older_explicit_preference():
    past = [
        ('Describe an unrelated landscape.', 'It has a mountain.'),
        ('Explain photosynthesis.', 'Plants capture light.'),
        ('What is a good way to say this? Please avoid technical language.', 'Try a simpler sentence.'),
        ('Describe a garden.', 'It has herbs.'),
        ('What is rain?', 'Water drops from clouds.'),
    ]
    for user, assistant in past:
        store.append_turn(SID, 'user', user)
        store.append_turn(SID, 'assistant', assistant)
    full = conversation.compile_context(SID, PROMPT, store.get_recent(SID, 5))['text']
    compact = select(full, PROMPT)
    assert 'unrelated landscape' not in compact
    assert 'Plants capture light.' in compact
    assert 'Please avoid technical language.' in compact


@pytest.mark.parametrize('prompt', [
    'Why does that happen?', 'What is my preference?', 'Explain again.',
    'How does photosynthesis work?\nNow make a plan.', 'I changed my mind about photosynthesis.',
])
def test_reference_or_complex_request_uses_full_context(package, prompt):
    full, _ = package
    assert select(full, prompt) == full


@pytest.mark.parametrize('transform', [
    lambda text: text.replace('<conversation_state>', '<unknown_section>'),
    lambda text: text.replace('"sources":[', '"sources":{"bad":['),
    lambda text: text.replace('revision=1', 'revision=2'),
    lambda text: text.replace('</DURABLE_WORK>', 'PREVIOUS BLOCKER: Waiting for source\n</DURABLE_WORK>'),
    lambda text: text.replace('</DURABLE_WORK>', 'PREVIOUS NEXT_ACTION: Review the previous result\n</DURABLE_WORK>'),
    lambda text: text.replace('</conversation_state>', '</conversation_state>\n<resolved_context>\nExact source\n</resolved_context>'),
    lambda text: text.replace('</conversation_state>', '</conversation_state>\nCONTINUITY HINT: likely retry'),
    lambda text: text.replace('"status":"completed"', '"status":"waiting_for_user"', 1),
    lambda text: text.replace('USER: Describe a landscape numbered 19', 'ASSISTANT: Describe a landscape numbered 19'),
])
def test_uncertain_package_uses_full_context(package, transform):
    original, _ = package
    full = transform(original)
    assert full != original
    assert select(full, PROMPT) == full
