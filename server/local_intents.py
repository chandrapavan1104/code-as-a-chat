"""Nearest examples propose a command family. Exact words supply every slot."""
from dataclasses import dataclass
from difflib import SequenceMatcher
import re

from server.command_grammar import command_text

_MARKERS = frozenset({
    'chey', 'cheyy', 'cheyi', 'cheyyi', 'cheyu', 'cheyyu', 'cheyandi', 'cheyyandi',
    'చేయి', 'చెయ్యి', 'చేయు', 'చెయ్యు', 'చేయండి', 'చెయ్యండి',
    'karo', 'kar', 'kijiye', 'करो', 'कर', 'कीजिए',
})
_UP = frozenset({'up', 'penchu', 'penchandi', 'పెంచు', 'పెంచండి', 'badhao', 'badao', 'बढ़ाओ'})
_DOWN = frozenset({'down', 'tagginchu', 'tagginchandi', 'తగ్గించు', 'తగ్గించండి', 'ghatao', 'घटाओ'})
_RESUME = frozenset({'play', 'start', 'resume'})
_PAUSE = frozenset({'pause', 'stop'})
_MUSIC = frozenset({'music', 'song', 'songs', 'playback'})
_FLASHLIGHT = frozenset({'flashlight', 'torch'})
_POWER = frozenset({'on', 'off'})
_ACTIVATION = {'activate': 'on', 'deactivate': 'off'}
_UNSAFE = re.compile(
    r'(?:^|[ -])(?:no|not|never|dont|cannot|avoid|if|unless|and|or|then|when|while|instead|without|'
    r'after|before|at|later|tomorrow|tonight|today|every|daily|schedule|remind|'
    r'all|both|everything|it|this|that|garage|gate|door|alarm|security|unlock|call|dial|'
    r'message|sms|whatsapp|thermostat|timer|cancel|except|only|'
    r'kaadu|kadu|vaddu|vaddhu|cheyaku|cheyyaku|cheyoddu|cheyyoddu|cheyakandi|'
    r'kaani|tarvata|repu|mariyu|inka|mari|avuna|mat|nahi|nahin|lekin|aur|kal|baad|'
    r'వద్దు|కాదు|చేయకు|చెయ్యకు|రేపు|తర్వాత|మరియు|मत|नहीं|और|कल)(?=$|[ -])'
)
# The feature encoder drops catalog-specific words. Examples contain no home
# names, so adding a device never requires classifier retraining.
_EXAMPLES = {
    'home': ('ceiling fan on cheyyu', 'lights off chey', 'on hall light karo',
             'off lamp cheyyandi', 'desk lamp on చేయి', 'study main off करो',
             'activate kitchen fan', 'deactivate entry light'),
    'mac': ('mac lock cheyyi', 'lock mac mini karo', 'my mac wake cheyyu',
            'wake computer చేయి', 'mac sleep chey', 'sleep mac karo'),
    'media': ('songs play chey', 'play music cheyyandi', 'music resume करो',
              'resume songs karo', 'songs pause చేయి', 'pause playback chey',
              'music stop cheyyu', 'stop song karo'),
    'volume': ('volume penchu', 'volume tagginchu', 'volume badhao',
               'penchu volume', 'tagginchu volume', 'volume up chey', 'down volume karo'),
    'flashlight': ('torch on cheyyu', 'torch off karo', 'on flashlight cheyyi',
                   'off flashlight చేయి'),
}
_FEATURE_WORDS = _POWER | {'mac', 'mini', 'computer', 'lock', 'wake', 'sleep', 'volume'}


def _features(text):
    features = []
    for token in text.split():
        if token in {'the', 'my'}:
            continue
        if token in _MARKERS:
            token = 'imperative'
        elif token in _UP:
            token = 'up'
        elif token in _DOWN:
            token = 'down'
        elif token in _RESUME:
            token = 'play'
        elif token in _PAUSE:
            token = 'pause'
        elif token in _MUSIC:
            token = 'music'
        elif token in _FLASHLIGHT:
            token = 'flashlight'
        elif token in _ACTIVATION:
            token = _ACTIVATION[token]
        elif token not in _FEATURE_WORDS:
            token = 'device'
            if features and features[-1] == token:
                continue
        features.append(token)
    return features


_TRAINING = {family: tuple(_features(example) for example in examples)
             for family, examples in _EXAMPLES.items()}


def _classify(words):
    scores = sorted(
        (max(SequenceMatcher(None, words, example, autojunk=False).ratio()
             for example in examples), family)
        for family, examples in _TRAINING.items()
    )
    (score, family), (runner_up, _) = scores[-1], scores[-2]
    return family, score, score - runner_up


@dataclass(frozen=True)
class Proposal:
    capability: str
    canonical: str
    score: float
    margin: float
    target: str | None = None


def _pair(words, left, right):
    """Extract one complete subject/action pair in either word order."""
    for subject, action in (words, words[::-1]):
        if subject in left and action in right:
            return subject, action
    return None


def _home_power(words, imperative, score, margin):
    if not imperative and words[0] in _ACTIVATION:
        state, target_words = _ACTIVATION[words[0]], words[1:]
        if not re.search(r'\b(?:fans?|lights?)\b', ' '.join(target_words)):
            return None
    elif imperative and sum(word in _POWER for word in words) == 1:
        if words[0] in _POWER:
            state, target_words = words[0], words[1:]
        elif words[-1] in _POWER:
            state, target_words = words[-1], words[:-1]
        else:
            return None
    else:
        return None
    target = ' '.join(target_words).removeprefix('the ')
    if _features(target) == ['device']:
        return Proposal('home.power', f'turn {state} {target}', score, margin, target)
    return None


def propose(prompt):
    # No punctuation that can quote, join, hedge or embed another instruction.
    # A full stop or exclamation may end an imperative.
    text = command_text(prompt)
    if (len(prompt) > 160 or '?' in prompt or '\n' in prompt or '\r' in prompt
            or not re.fullmatch(r'[a-z0-9 \-\u0900-\u097f\u0c00-\u0c7f]+', text)
            or _UNSAFE.search(text)):
        return None
    words = text.split()
    if len(words) < 2:
        return None
    imperative = words[-1] in _MARKERS
    if imperative:
        words.pop()
    if len(words) < 2 or any(word in _MARKERS for word in words):
        return None
    family, score, margin = _classify(_features(text))
    if score < .84 or margin < .15:
        return None

    if family == 'home':
        return _home_power(words, imperative, score, margin)
    if family == 'volume' and len(words) == 2 and (pair := _pair(words, {'volume'}, _UP | _DOWN)):
        _, direction = pair
        if imperative or direction not in {'up', 'down'}:
            up = direction in _UP
            return Proposal('phone.volume' if up else 'phone.volume_down',
                            'volume up' if up else 'volume down', score, margin)
    if not imperative:
        return None
    if family == 'mac':
        for action, target in ((words[0], ' '.join(words[1:])), (words[-1], ' '.join(words[:-1]))):
            if action in {'lock', 'sleep', 'wake'} and target in {
                    'mac', 'mac mini', 'computer', 'my mac', 'my mac mini', 'my computer'}:
                canonical = 'put my mac to sleep' if action == 'sleep' else f'{action} my mac'
                return Proposal('computer.' + action, canonical, score, margin)
    if family == 'media' and len(words) == 2 and (pair := _pair(words, _MUSIC, _RESUME | _PAUSE)):
        resume = pair[1] in _RESUME
        return Proposal('phone.media_resume' if resume else 'phone.media_pause',
                        'resume music' if resume else 'pause music', score, margin)
    if family == 'flashlight' and len(words) == 2 and (pair := _pair(words, _FLASHLIGHT, _POWER)):
        return Proposal('phone.flashlight', 'turn ' + pair[1] + ' flashlight', score, margin)
    return None
