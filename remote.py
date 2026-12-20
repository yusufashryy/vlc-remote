import asyncio
import base64
import hashlib
import json
import re
import time
from dataclasses import dataclass
from http.client import HTTPConnection
from urllib.parse import unquote, urlencode, urlsplit

EP = re.compile(r'(?:s(?:eason)?[ ._-]*)?(\d{1,3})[ ._-]*(?:e(?:pisode)?|x)[ ._-]*(\d{1,4})(?!\d)', re.I)


class Refused(Exception):
    pass


def code(match):
    return f'S{int(match[1]):02}E{int(match[2]):02}' if match else ''


@dataclass(frozen=True)
class Item:
    id: str
    name: str
    episode: str
    key: str

    @property
    def label(self):
        return f'#{self.id} {self.episode} {self.name}'[:100]


def playlist(root, port):
    def walk(node):
        for child in node.get('children', []):
            yield from walk(child)
        uri = node.get('uri', '')
        if node.get('type') != 'leaf' or not uri.startswith('file:///'):
            return
        ident = str(node['id'])
        if not ident.isdecimal():
            return
        name = unquote(urlsplit(uri).path.split('/')[-1])
        key = hashlib.sha256(f'{port}/{ident}/{uri}'.encode()).hexdigest()[:24]
        yield Item(ident, name, code(EP.search(name)), '@'+key)
    return sorted(walk(root), key=lambda i: (not i.episode, i.episode, i.name))


def suggest(items, query):
    q = query.strip().lower()
    season = re.fullmatch(r's(?:eason)?\s*(\d{1,3})e?', q)
    if season:
        q = f's{int(season[1]):02}e'
    exact = code(EP.fullmatch(q))
    matches = [i for i in items if (exact and i.episode == exact)
               or q in i.episode.lower() or q in i.name.lower() or q == '#'+i.id]
    return sorted(matches, key=lambda i: i.episode != exact)[:25]


def resolve(items, query):
    q = query.strip()
    exact = code(EP.fullmatch(q))
    found = [i for i in items if i.key == q or (exact and i.episode == exact)]
    if len(found) > 1:
        raise Refused('Multiple files match. Pick a specific file from autocomplete.')
    if not found:
        raise Refused('No current match. Type S01E03 or choose a fresh suggestion.')
    return found[0]


class Stream:
    def __init__(self, port, password):
        self.port = port
        self.auth = 'Basic '+base64.b64encode((':'+password).encode()).decode()
        self.lock = asyncio.Lock()
        self.refresh = asyncio.Lock()
        self.cache = []
        self.expires = self.ready = 0
        self.users = {}
        self.queue = []
        self.last = None

    def request(self, endpoint, params):
        conn = HTTPConnection('127.0.0.1', self.port, timeout=2)
        try:
            conn.request('GET', '/requests/'+endpoint+'.json?'+urlencode(params),
                         headers={'Authorization': self.auth})
            response = conn.getresponse()
            if response.status != 200:
                raise Refused(f'VLC returned HTTP {response.status}. Check the web password.')
            return json.load(response)
        finally:
            conn.close()

    async def get(self, endpoint='status', **params):
        return await asyncio.to_thread(self.request, endpoint, params)

    async def items(self, fresh=False):
        async with self.refresh:
            if fresh or time.monotonic() >= self.expires:
                self.cache = playlist(await self.get('playlist'), self.port)
                self.expires = time.monotonic()+8
            return self.cache

    async def start(self, item):
        await self.get(command='pl_play', id=item.id)
        self.last = item.id

    async def advance(self, items):
        by_key = {i.key:i for i in items}
        while self.queue:
            item = by_key.get(self.queue[0])
            if item:
                await self.start(item)
                self.queue.pop(0)
                return item.label
            self.queue.pop(0)
        return None

    async def tick(self):
        if not self.queue:
            return
        async with self.lock:
            if not self.queue:
                return
            state = await self.get()
            current = str(state.get('currentplid', -1))
            if state.get('state') == 'playing' and current != '-1' and current != self.last:
                items = await self.items(True)
                if self.queue and any(i.id == current and i.key == self.queue[0] for i in items):
                    self.queue.pop(0)
                    self.last = current
                elif not await self.advance(items):
                    self.last = current

    async def run(self, check, user, action, query='', restart=False):
        async with self.lock:
            check()
            now = time.monotonic()
            if action != 'nowplaying':
                if now < max(self.ready, self.users.get(user, 0)):
                    raise Refused('Please wait a few seconds before changing playback.')
                self.users = {k:v for k,v in self.users.items() if v > now}
                self.users[user] = now+5
            state = await self.get()
            current = str(state.get('currentplid', -1))
            items = await self.items(True)
            playing = next((i for i in items if i.id == current), None)
            check()
            if action == 'nowplaying':
                return f"{playing.label if playing else 'No local episode'} · {state['state']} · {state.get('time',0)}s / {state.get('length',0)}s · {len(self.queue)} queued"
            if action in ('play', 'queue'):
                item = resolve(items, query)
                if item == playing and not restart:
                    raise Refused('Already playing. Use /play with restart enabled to start over.')
                if action == 'queue':
                    if not playing or state['state'] == 'stopped':
                        raise Refused('Start a local episode first.')
                    if len(self.queue) >= 20 or item.key in self.queue:
                        raise Refused('Already queued or queue full.')
                    if not self.queue:
                        self.last = current
                    self.queue.append(item.key)
                    return f'Queued #{len(self.queue)} · {item.label}'
                self.ready = time.monotonic()+3
                if item == playing:
                    await self.get(command='seek', val='0')
                else:
                    await self.start(item)
                if item.key in self.queue:
                    self.queue.remove(item.key)
                return 'Requested '+item.label
            self.ready = time.monotonic()+3
            if action == 'previous' and self.queue:
                raise Refused('Previous is unavailable while requests are queued.')
            if action == 'skip' and self.queue:
                chosen = await self.advance(items)
                if chosen:
                    return 'Requested '+chosen
            command = {'skip':'pl_next', 'previous':'pl_previous', 'pause':'pl_pause',
                       'skipintro':'seek'}[action]
            await self.get(command=command, **({'val':'+90'} if command == 'seek' else {}))
            return 'Sent /'+action+' to VLC.'
