"""Select historical context for an answer-only draft without changing its sources."""
from __future__ import annotations

import json
import re


_RECENT_OPEN = '<recent_conversation>\n'
_RECENT_CLOSE = '\n</recent_conversation>'
_STATE_OPEN = '\n<conversation_state>\n'
_STATE_CLOSE = '\n</conversation_state>'
_ROLE = re.compile(r'^(USER|ASSISTANT): ', re.M)
_RECENT_TURNS = 2
_STATE_KEYS = {
    'version', 'watermark', 'summary_watermark', 'summary_kind', 'summary_omitted',
    'omitted_user_messages', 'sources', 'observations',
}
_SOURCE_LABELS = {'summary', 'requirements', 'corrections', 'decisions'}
_DIRECT_REFERENCE = re.compile(
    r"\b(?:it|that|this|these|those|they|them|above|below|earlier|previous|last|"
    r"before|afterward|same|again|remember|recall|continue|retry|follow.up|"
    r"my|mine|our|ours|your|yours|we|us|you said|we discussed|as discussed|"
    r"the (?:difference|issue|answer|result|example|report|question|plan|recommendation)|"
    r"in (?:detail|short|full))\b", re.I,
)
_CONSTRAINT = re.compile(
    r"\b(?:actually|instead|correction|wrong|use|choose|chosen|keep|go with|"
    r"want|need|require\w*|prefer\w*|always|never|must|should|only|avoid|"
    r"don't|do not|cannot|please|remember|without|stick to|limit|"
    r"include|exclude|make sure|be sure|going forward|from now on|"
    r"in (?:english|telugu|hindi|plain language|bullet points)|step.by.step)\b", re.I,
)
_SIMPLE_QUESTION = re.compile(
    r"^(?:what (?:is|are|causes|makes|does|do)|why (?:is|are|does|do|can)|"
    r"how (?:does|do|is|are|many|much|far|long|old|fast)|"
    r"who (?:was|invented|discovered|wrote)|where (?:is|are)|when (?:was|did|does)|"
    r"explain|define|describe|tell me about)\s+(?:\S.*\S|\S)$", re.I,
)
_SOCIAL = re.compile(
    r'(?:(?:hi|hello|hey|yo|good morning|good night)(?:[, ]+(?:gajala|mava|mowa|bro))?|'
    r'how are you|thanks|thank you)[.!?]*', re.I,
)
_COMPLEX = re.compile(r'[\n\r\[\]{}<>/$`@;]|https?:', re.I)
_TOPIC_STOP = set('''about after also answer another are can cause causes could describe does doing
    explain from help here how information know like make makes many more most much some
    tell than the there thing things want was were what when where which who why with work works
    brief briefly short long one sentence sentences paragraph paragraphs'''.split())


def _ordinary(text: str) -> bool:
    return bool(
        text and len(text) <= 400 and not _COMPLEX.search(text)
        and (_SOCIAL.fullmatch(text) or (
            _SIMPLE_QUESTION.match(text) and not _DIRECT_REFERENCE.search(text)
            and not _CONSTRAINT.search(text) and text.count('?') <= 1
        ))
    )


def _topics(text: str) -> set[str]:
    return {word for word in re.findall(r'[^\W\d_]{3,}', text.casefold())
            if word not in _TOPIC_STOP}


def _fresh_work(tail: str, prompt: str) -> bool:
    """The API adds a new work envelope even when a question has no prior work."""
    lines = tail.strip('\n').splitlines()
    if not lines:
        return True
    if (len(lines) < 4 or lines[0] != '<DURABLE_WORK>' or lines[-1] != '</DURABLE_WORK>'
            or not re.fullmatch(r'WORK PACKAGE id=\S+ revision=1', lines[1])
            or lines[2] != 'ORIGINAL REQUEST: [current request below]'):
        return False
    extra = lines[3:-1]
    if extra and re.fullmatch(r'ACCEPTED REVISION 1 REQUEST \([^\n]+\): \[current request below\]', extra[0]):
        extra = extra[1:]
    summary = ' '.join(prompt.split())
    if len(summary) > 120:
        summary = summary[:119].rstrip() + '…'
    return not extra or extra in ([f'PREVIOUS SUMMARY: {summary}'],
                                  ['PREVIOUS SUMMARY: [current request below]'])


def _recent_turns(section: str) -> tuple[str, list[tuple[str, str]]] | None:
    if not section:
        return '', []
    if not section.startswith(_RECENT_OPEN) or not section.endswith(_RECENT_CLOSE):
        return None
    body = section[len(_RECENT_OPEN):-len(_RECENT_CLOSE)]
    starts = list(_ROLE.finditer(body))
    if not starts or starts[0].start() != 0:
        return None
    rows = []
    for index, start in enumerate(starts):
        # Preserve every message byte and strip only the separator inserted by the formatter.
        end = starts[index + 1].start() - 1 if index + 1 < len(starts) else len(body)
        rows.append((start[1], body[start.end():end]))
    # The recent row limit can cut a pair after its user message, so retain
    # an initial assistant reply even when the request it answers is absent.
    head = f'ASSISTANT: {rows.pop(0)[1]}\n' if rows[0][0] == 'ASSISTANT' else ''
    if [row[0] for row in rows] != ['USER', 'ASSISTANT'] * (len(rows) // 2):
        return None
    return head, [(user[1], assistant[1]) for user, assistant in zip(rows[::2], rows[1::2])]


def _valid_source(row: object) -> bool:
    return (isinstance(row, dict) and type(row.get('message_id')) is int
            and isinstance(row.get('text'), str) and isinstance(row.get('truncated'), bool)
            and isinstance(row.get('labels'), list) and bool(row['labels'])
            and all(isinstance(label, str) and label in _SOURCE_LABELS for label in row['labels']))


def _valid_observation(row: object) -> bool:
    return (isinstance(row, dict) and isinstance(row.get('run_id'), str) and bool(row['run_id'])
            and isinstance(row.get('tools'), list) and all(isinstance(tool, dict) for tool in row['tools']))


def select(text: str, prompt: str) -> str:
    """Return a smaller view for an ordinary question, or the original package."""
    if (not _ordinary(prompt.strip()) or '<resolved_context>' in text
            or 'CONTINUITY HINT:' in text or '[Context excerpt;' in text
            or '[Excerpt only;' in text or text.count(_STATE_OPEN) != 1
            or text.count(_STATE_CLOSE) != 1):
        return text
    recent, _, state_and_tail = text.partition(_STATE_OPEN)
    state_text, _, tail = state_and_tail.partition(_STATE_CLOSE)
    heading, separator, state_json = state_text.partition('\n')
    if not separator or not heading.startswith('Historical user-source extracts;') or not _fresh_work(tail, prompt):
        return text
    history = _recent_turns(recent)
    if history is None:
        return text
    head, turns = history
    try:
        state = json.loads(state_json)
    except (ValueError, RecursionError):
        return text
    if (not isinstance(state, dict) or state.keys() - _STATE_KEYS
            or state.get('summary_kind') != 'user_source_extracts'):
        return text
    sources, observations = state.get('sources'), state.get('observations')
    if (not isinstance(sources, list) or not all(_valid_source(row) for row in sources)
            or not isinstance(observations, list) or not all(_valid_observation(row) for row in observations)):
        return text
    if any(row.get('status') in ('accepted', 'working', 'recovering', 'waiting_for_user') for row in observations):
        return text

    topics = _topics(prompt)
    if not topics:
        return text
    older, latest = turns[:-_RECENT_TURNS], turns[-_RECENT_TURNS:]
    kept = [(user, assistant) for user, assistant in older
            if not _ordinary(user) or topics & _topics(user + '\n' + assistant)] + latest
    state['sources'] = [row for row in sources
                        if row['truncated'] or {'corrections', 'decisions'}.intersection(row['labels'])
                        or not _ordinary(row['text']) or topics & _topics(row['text'])]
    state['observations'] = [row for row in observations if any(
        topics & _topics(' '.join(str(tool.get(key) or '') for key in ('tool', 'summary', 'structured')))
        for tool in row['tools']
    )]
    if (len(kept) == len(turns) and len(state['sources']) == len(sources)
            and len(state['observations']) == len(observations)):
        return text

    if len(kept) != len(turns):
        recent = (_RECENT_OPEN + head
                  + '\n'.join(f'USER: {user}\nASSISTANT: {assistant}' for user, assistant in kept)
                  + _RECENT_CLOSE)
    selected = (recent + _STATE_OPEN + heading + '\n'
                + json.dumps(state, ensure_ascii=False, separators=(',', ':')) + _STATE_CLOSE + tail)
    return selected if len(selected) < len(text) else text
