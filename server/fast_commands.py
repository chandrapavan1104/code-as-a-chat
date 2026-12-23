"""Conservative routing scores choose a bounded executor, never authorize an action.

Scores are policy tiers, not calibrated statistical probabilities. Live catalogs,
permissions, confirmations and operation receipts remain independent gates.
"""
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
import asyncio
import copy
import json
import os
import re
import time

from server.command_grammar import Router, command_text
from server import local_intents

VERSION = 'hassil-fast-v2'
_catalog = None
_catalog_at = 0.0

@dataclass(frozen=True)
class Candidate:
    capability: str
    tool: str
    args: str
    score: float
    reason: str
    source: str = "hassil"


# Only complete, standalone requests for existing read-only views. Never pass
# free text to these skills: several also accept destructive subcommands.
_LOOKUPS = (
    (r"(?:show|list)(?: me)? (?:my |the )?(?:upcoming |pending )?reminders", "reminders", "list"),
    (r"(?:what are|what's on) my (?:upcoming )?reminders", "reminders", "list"),
    (r"(?:show|list)(?: me)? (?:my |the )?(?:night |work )?queue|what's in (?:my |the )?queue", "queue", "list"),
    (r"(?:show |check )?(?:night shift|queue) status", "queue", "status"),
    (r"(?:show|list)(?: me)? (?:my |the )?projects", "projects", "list"),
    (r"(?:what's |what is |show )?(?:my |the )?(?:current|active) project|which project am i in", "projects", "current"),
    (r"(?:show|list)(?: me)? (?:the )?(?:open |listening )?ports(?: on (?:my |the )?mac)?", "ports", "list"),
    (r"(?:check |show |what's |what is )?(?:my |the )?(?:mac|system) (?:status|stats)", "sysmon", ""),
    (r"(?:check |show |what's |what is )?(?:the )?(?:latest )?(?:server )?deployment status"
     r"(?: (?:for|of) (?:the |my )?(?:current|active) project)?", "project.deployment", "{}"),
    (r"(?:what's |what is |show )?(?:the )?(?:last|latest) verified server (?:release|deployment)"
     r"(?: number)?", "project.deployment", "{}"),
)


def _lookup(text):
    text = " ".join(text.lower().replace("’", "'").split()).rstrip(".!?")
    text = re.sub(r"^(?:gajala[, ]+)?(?:(?:can|could) you )?(?:please )?", "", text)
    for pattern, tool, args in _LOOKUPS:
        if re.fullmatch(pattern, text):
            return tool, args
    job = re.fullmatch(
        r"(?:(?:show|check)(?: me)? |(?:what's |what is )?(?:the )?status of )"
        r"(?:queue (?:job |task )?|job |task )#?([1-9][0-9]{0,8})(?: status)?", text)
    if job:
        return "queue", "show " + job[1]
    port = re.fullmatch(r"(?:show |check |what(?:'s| is) (?:running|listening) on )port :?([1-9][0-9]{0,4})", text)
    if port and int(port[1]) <= 65535:
        return "ports", "show " + port[1]
    return None


def lookup_reply(tool, result):
    """Render the recorded project state without implying a fresh health check."""
    if tool != "project.deployment" or not getattr(result, "ok", False):
        return str(result)
    data = result.data
    verified = data.get("last_verified_runtime")
    latest = data.get("latest_attempt")
    lines = [f"{data['project']} · deployment history"]
    if verified and verified.get("runtime_verified"):
        lines.append(f"Last verified server release #{verified['id']} ({verified['deployed_sha'][:8]}).")
        if verified["state"] == "push_failed":
            lines.append("Server verification passed, but the Git push failed.")
    else:
        lines.append("No verified server release recorded.")
    if latest and latest != verified:
        stage = latest["state"].replace("_", " ")
        if not latest["server_touched"]:
            stage = f"{stage} (no server update)"
        lines.append(f"Latest attempt #{latest['id']} · {stage}")
    return "\n".join(lines)

@lru_cache(maxsize=1)
def patterns():
    return json.loads(Path(__file__).with_name('command_patterns.json').read_text())


def requested_kind(prompt):
    """A fan light is a light; a plain fan must not substitute for a light."""
    text = re.sub(r'\bfan lights?\b', 'light', prompt.lower())
    light = bool(re.search(r'\blights?\b', text))
    fan = bool(re.search(r'\bfans?\b', text))
    return 'lights' if light and not fan else 'fans' if fan and not light else None


def setup_for(rows):
    setup = copy.deepcopy(patterns())
    rooms = set()
    for row in rows:
        name = row.get('name', '')
        setup['entities'].append({'id':row['id'],'kind':'devices','name':name,
            'aliases':_device_aliases(name),'dimmable':bool(row.get('dimmable'))})
        if row.get('room'):rooms.add(row['room'])
    for index,room in enumerate(sorted(rooms)):
        aliases = ['main bedroom','master bedroom'] if room.lower()=='mbr' else []
        setup['entities'].append({'id':room,'name':room,'kind':'rooms','aliases':aliases})
    return setup


def _device_aliases(name):
    return [prefix + name[4:] for prefix in ('main bedroom ', 'master bedroom ')] if name.lower().startswith('mbr ') else []


@lru_cache(maxsize=4)
def _compiled(catalog):
    """Only cache grammar inputs. Never cache decisions, permissions or readings."""
    rows = [dict(id=key, name=name, room=room, dimmable=dimmable)
            for key, name, room, dimmable in catalog]
    return Router(setup_for(rows))


def _matcher(rows):
    return _compiled(tuple((r['id'], r.get('name', ''), r.get('room'), bool(r.get('dimmable')))
                           for r in rows))


def warm_up():
    if os.getenv('FAST_COMMANDS_ENABLED', '1').lower() not in ('1', 'true', 'yes'):
        return
    from server.playbook_turn import PlaybookTurn
    PlaybookTurn.prepare("start bedroom fan", [], None)
    _matcher(()).classify("start a five minute timer")


def progress(candidate):
    """Acknowledge intent without claiming the device has already changed."""
    if candidate.tool == 'home':
        action = json.loads(candidate.args)
        target = action.get('target') or f"{action['room']} {action['kind']}"
        name = ' '.join(target.replace('-', ' ').split())[:70]
        if action['action'] == 'switch_state':
            return f"Checking {name}…"
        if 'level' in action:
            return f"Setting {name} to {action['level']}% and checking the result…"
        return f"Turning {name} {'on' if action['state'] else 'off'} and checking the result…"
    if candidate.capability == 'phone.settings':
        return "Opening phone settings…"
    if candidate.tool in {'mac', 'device', 'phone'}:
        # Descriptions are bundled constants. Never echo private slot values.
        title = next((c['name'] for c in patterns()['capabilities']
                      if c['id'] == candidate.capability), 'Device request')
        return f"{title.split(';')[0]} · working…"
    return None


def choose(prompt, rows=(), *, phone_stream=False, reply_context=None, threshold=.8):
    if reply_context or len(prompt)>1000 or '\n' in prompt:
        return None
    if threshold < .97 and (view := _lookup(prompt)):
        tool, args = view
        return Candidate(tool, tool, args, .97, "exact read-only request", "lookup")
    # No commands embedded in questions, quotations, conditions, schedules or plans.
    if re.search(r'[;"`]|\b(?:and|then|when|unless|tomorrow|later|instead|except|without)\b',prompt,re.I):
        return None
    try:
        route=_matcher(rows).classify(prompt)['route']
    except (ValueError,KeyError,TypeError):
        return None
    cap=route.get('capability');p={k:(int(v) if isinstance(v,float) and v.is_integer() else v) for k,v in route.get('parameters',{}).items()}
    if route['category'] not in ('fast_action','fast_read'):
        return None
    tool=None;args=None;score=.97
    if cap in ('home.power','home.brightness','home.room_power','home.state'):
        state=p.get('power')=='on' if cap!='home.brightness' else True
        if cap=='home.room_power':
            body={'action':'room','room':p['room'],'kind':p['kind'],'state':state}
        else:
            matches=[row for row in rows if row['id']==p['target']]
            if len(matches)!=1:return None
            row=matches[0];kind=requested_kind(prompt)
            if kind and (not isinstance(row.get('fan'),bool) or bool(row.get('fan')) != (kind=='fans')):return None
            body={'action':'switch','target':p['target'],'state':state}
            if cap=='home.state':
                body={'action':'switch_state','target':p['target']}
            elif cap=='home.brightness':
                if not row.get('dimmable') or not 1<=p['level']<=99:return None
                body['level']=p['level']
        tool='home';args=json.dumps(body)
    elif cap in ('computer.lock','computer.wake','computer.sleep','computer.screenshot','computer.photo'):
        tool='mac';args={'computer.lock':'lock','computer.wake':'wake','computer.sleep':'sleep',
                        'computer.screenshot':'screenshot','computer.photo':'photo'}[cap]
    elif cap in ('computer.say','computer.notify','computer.open_url'):
        tool='mac';args={'computer.say':'say','computer.notify':'notify','computer.open_url':'open'}[cap]+' '+str(p.get('text',p.get('url','')));score=.88
    elif cap in ('computer.bluetooth','computer.bluetooth_list'):
        tool='mac';args='bluetooth '+(p['power'] if cap=='computer.bluetooth' else 'list')
    elif cap=='computer.volume':
        tool='mac';args='volume '+str(p['level'])
    elif phone_stream and cap=='phone.battery':
        tool='phone';args='status'
    elif phone_stream:
        tool='device'
        simple={'phone.volume':'volume up','phone.volume_down':'volume down',
                'phone.mute':'volume mute','phone.unmute':'volume unmute',
                'phone.media_pause':'media pause','phone.media_resume':'media play',
                'phone.media_next':'media next','phone.media_previous':'media previous',
                'phone.camera':'camera','phone.selfie':'camera selfie','phone.notifications':'notifications'}
        if cap in simple:args=simple[cap]
        elif cap in ('phone.flashlight','phone.dnd'):args=('flashlight' if cap=='phone.flashlight' else 'dnd')+' '+p['power']
        elif cap=='phone.settings':args='settings '+p['panel']
        elif cap=='timer.start':args=f"timer {p['minutes']}m"
        elif cap=='phone.timer_seconds':args=f"timer {p['seconds']}s"
        elif cap in ('phone.alarm','phone.alarm_12h'):
            args=f"alarm {p['hour']}:{p.get('minute',0):02d}"+(' '+p['period'] if 'period' in p else '')
        elif cap=='phone.play':
            players={'music':'youtube music','spotify':'spotify','youtube':'youtube'}
            if p['target'] not in players:return None
            args='play '+p['query']+' on '+players[p['target']];score=.88
        elif cap=='phone.navigate':args='navigate '+p['to'];score=.86
        elif cap=='app.open':
            entity=next((e for e in patterns()['entities'] if e['id']==p['target']),None)
            if entity:args='open '+entity['name']
        # Calls/messages/garage never bypass their existing confirmation flow.
        if args is None:return None
        from server.skills.device import parse, BadCommand
        try:parse(args)
        except (BadCommand,ValueError):return None
    if tool is None or args is None or score<=max(.8,threshold):return None
    return Candidate(cap,tool,args,score,'unique full-command match; bounded parameters; target and executor validated')


def _local_proposal(prompt):
    if os.getenv('GAJALA_PROGRESSIVE_CONTEXT', '1').lower() in ('1', 'true', 'yes'):
        return local_intents.propose(prompt)
    return None


def _validate_proposal(proposal, rows=(), *, phone_stream=False, threshold=.8):
    if proposal.target is not None:
        # The classifier never resolves targets, and substring matching can
        # silently promote a room or choose a different device.
        matches = []
        for row in rows:
            name = row.get('name', '')
            names = (row['id'], name, *_device_aliases(name))
            if proposal.target in {' '.join(value.lower().split()) for value in names}:
                matches.append(row)
        if len(matches) != 1:
            return None

    candidate = choose(proposal.canonical, rows, phone_stream=phone_stream, threshold=threshold)
    if not candidate or candidate.capability != proposal.capability:
        return None
    if proposal.target is not None and json.loads(candidate.args).get('target') != matches[0]['id']:
        return None
    score = min(candidate.score, proposal.score, .95)
    if score <= threshold:
        return None
    return replace(candidate, source='local_intent', score=score,
                   reason=f'Local example similarity {proposal.score:.2f}, margin {proposal.margin:.2f}; exact command and slots validated')


def choose_home(prompt, rows, *, threshold=.8, proposal=None):
    candidate = choose(prompt, rows, threshold=threshold)
    if candidate:
        return candidate if candidate.tool == 'home' else None
    proposal = proposal or _local_proposal(prompt)
    if proposal and proposal.capability == 'home.power':
        return _validate_proposal(proposal, rows, threshold=threshold)
    return None


async def prepare(prompt, *, phone_stream=False, reply_context=None):
    if os.getenv('FAST_COMMANDS_ENABLED','1').lower() not in ('1','true','yes'):return None
    if reply_context or len(prompt)>1000 or '\n' in prompt:return None
    try:threshold=float(os.getenv('FAST_COMMAND_CONFIDENCE','0.80'))
    except ValueError:return None
    if not .8<=threshold<=1:return None
    # Mac and phone commands must not wait for the home service. Catalog
    # entries may have names without "fan" or "light".
    try:
        candidate = choose(prompt,phone_stream=phone_stream,threshold=threshold)
    except Exception:
        return None
    if candidate:
        return candidate
    text = command_text(prompt)
    proposal = _local_proposal(prompt)
    if proposal and proposal.target is None:
        return _validate_proposal(proposal, phone_stream=phone_stream, threshold=threshold)
    if not proposal and not re.match(r'^(?:(?:turn|switch|set|dim|power|start|stop|enable|disable)\b|'
                                     r'is .+ (?:on|off)$|(?:what is )?(?:the )?(?:state|status) of )', text):
        return None
    from server import home_control
    global _catalog, _catalog_at
    try:
        if _catalog is None or time.monotonic() - _catalog_at > 15:
            data = await asyncio.wait_for(home_control.request('/api/switches'), timeout=.75)
            if not data.get('available') or not data.get('loaded'):
                return None
            _catalog = data['switches']
            _catalog_at = time.monotonic()
        return choose_home(prompt, _catalog, threshold=threshold, proposal=proposal)
    except (TimeoutError, home_control.HomeError, KeyError, TypeError, AttributeError, ValueError):
        # Parsing/catalog failure is safe to fall back: no executor has run yet.
        return None
