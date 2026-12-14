"""The game: bodies move every tick; minds think between ticks."""
import math
import random
import re
import threading
import time

from dungeon import COLORS, QUESTS, Creature, Dungeon, H, W
from brain import distance_word


class Game:
    def __init__(self, brain, seed=0, n=3, think_every=7.0):
        self.brain = brain
        self.seed = seed
        self.d = Dungeon(seed)
        self.rng = random.Random(seed + 1)
        self.lock = threading.RLock()
        self.t = 0.0
        self.paused = False
        self.speed = 1.0
        self.think_every = think_every
        self.log = []
        self.pending = None
        self.cheers = []
        rooms = list(range(len(self.d.rooms)))
        self.rng.shuffle(rooms)
        quests = QUESTS[:]
        self.rng.shuffle(quests)
        self.creatures = []
        for i in range(n):
            cx, cy = self.d.center(rooms[i % len(rooms)])
            c = Creature(i, cx + 0.5, cy + 0.5, self.rng.randrange(8) * math.pi / 4,
                         quests[i % len(quests)], COLORS[i % len(COLORS)])
            self.creatures.append(c)
        for c, name in zip(self.creatures, brain.names(n)):
            c.name = name
            self.event(f'{name} wakes up. Quest: {c.quest["text"]}', c)

    # ------------------------------------------------------------ helpers
    def event(self, text, c=None):
        self.log.append({'t': round(self.t, 1), 'text': text, 'who': c.id if c else None})
        self.log = self.log[-80:]

    def say(self, c, text, secs=7.0):
        c.speech = text
        c.speech_until = self.t + secs

    def by_id(self, i):
        return self.creatures[i]

    # ------------------------------------------------------------ bodies
    def tick(self, dt):
        with self.lock:
            if self.paused:
                return
            dt *= self.speed
            self.t += dt
            for c in self.creatures:
                if c.busy and self.pending:
                    other = self.pending[1] if self.pending[0] is c else self.pending[0]
                    c.face(other.x, other.y, dt)
                else:
                    c.step(self.d, dt)
                self.look(c)
                self.touch(c)
            self.meet()

    def look(self, c):
        c.visible = []
        for it in self.d.items:
            if it['taken']:
                c.memory.pop(it['id'], None)
                continue
            if c.sees(self.d, it['x'], it['y']):
                c.visible.append(it['id'])
                c.memory[it['id']] = {'name': it['name'], 'x': it['x'], 'y': it['y'], 'seen': self.t,
                                      'told_by': None}
        for o in self.creatures:
            if o is not c and c.sees(self.d, o.x, o.y):
                c.visible.append(f'c{o.id}')

    def touch(self, c):
        goal_item = c.goal.get('item') if c.goal else None
        for it in self.d.items:
            if it['taken'] or c.dist(it['x'], it['y']) > 0.9:
                continue
            k = it['kind']
            if k == 'mushroom' and (c.quest_needs(it) or goal_item == it['id']):
                it['taken'] = True
                c.inventory.append('mushroom')
                c.score += 10
                c.news.append('You picked up a mushroom.')
                self.event(f'{c.name} picks up a mushroom.', c)
            elif k == 'key' and (c.quest_needs(it) or goal_item == it['id']):
                it['taken'] = True
                c.inventory.append('key')
                c.score += 20
                c.news.append('You picked up the key.')
                self.event(f'{c.name} picks up the key!', c)
            elif k == 'chest' and not it['open'] and 'key' in c.inventory and c.dist(it['x'], it['y']) < 0.9:
                it['open'] = True
                c.inventory.remove('key')
                c.score += 50
                c.progress.add('chest')
                c.news.append('You opened the chest with the key.')
                self.event(f'{c.name} opens the chest!', c)
            elif k == 'landmark' and c.quest['kind'] == 'tour' and it['name'] in c.quest['places'] \
                    and it['name'] not in c.progress and c.dist(it['x'], it['y']) < 1.3:
                c.progress.add(it['name'])
                c.score += 15
                c.news.append(f'You reached the {it["name"]}.')
                self.event(f'{c.name} reaches the {it["name"]}.', c)
        if goal_item is not None and self.d.items[goal_item]['taken'] and c.goal.get('type') == 'go':
            if not any(x == self.d.items[goal_item]['name'] for x in c.inventory):
                c.news.append(f'Someone else took the {self.d.items[goal_item]["name"]}.')
            c.goal, c.waypoints = None, []
        if c.goal and not c.waypoints and c.goal.get('type') in ('go', 'explore'):
            c.goal = None
        self.check_quest(c)

    def check_quest(self, c):
        q = c.quest
        done = (q['kind'] == 'chest' and 'chest' in c.progress) or \
               (q['kind'] == 'mushrooms' and c.inventory.count('mushroom') >= q['need']) or \
               (q['kind'] == 'tour' and all(p in c.progress for p in q['places']))
        if not done:
            return
        c.score += 100
        c.quests_done += 1
        self.event(f'{c.name} finishes the quest: {q["text"]}', c)
        self.cheers.append((c, q['text']))
        options = [x for x in QUESTS if x['text'] != q['text']]
        if not any(not it['taken'] for it in self.d.items if it['kind'] == 'mushroom'):
            options = [x for x in options if x['kind'] != 'mushrooms']
        if any(it['open'] for it in self.d.items if it['kind'] == 'chest'):
            options = [x for x in options if x['kind'] != 'chest']
        c.quest = dict(self.rng.choice(options)) if options else {'kind': 'tour', 'text': 'Wander and meet the others.', 'places': []}
        c.progress = set()
        if c.quest['kind'] == 'mushrooms':
            c.inventory = [x for x in c.inventory if x != 'mushroom']
        c.news.append(f'Your new quest: {c.quest["text"]}')

    def meet(self):
        if self.pending:
            return
        for a in self.creatures:
            for b in self.creatures:
                if a.id >= b.id or a.busy or b.busy:
                    continue
                if a.dist(b.x, b.y) > 2.2 or not self.d.clear((a.x, a.y), (b.x, b.y)):
                    continue
                last = max(a.talked.get(b.id, -1e9), b.talked.get(a.id, -1e9))
                wants = (a.goal or {}).get('who') == b.id or (b.goal or {}).get('who') == a.id
                if self.t - last < 45 and not wants:
                    continue
                if b.id not in a.talked or wants or self.rng.random() < 0.02:
                    a.busy = b.busy = True
                    a.waypoints, b.waypoints = [], []
                    self.pending = (a, b)
                    return

    # ------------------------------------------------------------ minds
    def think(self):
        """One round of the brain thread. Returns what it did, for logs and tests."""
        if self.pending:
            self.converse(*self.pending)
            return 'talk'
        if self.cheers:
            c, q = self.cheers.pop(0)
            line = self.brain.cheer(c, q)
            with self.lock:
                self.say(c, line)
                self.event(f'{c.name}: {line}', c)
            return 'cheer'
        with self.lock:
            due = [c for c in self.creatures if not c.busy and
                   (c.goal is None or self.t - c.last_think > self.think_every or c.news)]
            if not due:
                return 'idle'
            jobs = [self.perceive(c) for c in due]
        felt = self.brain.felt([q for job in jobs for q in job['queries']])
        k = 0
        decisions_in = []
        for job in jobs:
            n = len(job['queries'])
            job['senses'] = [f'{f} ({tag})' for f, tag in zip(felt[k:k + n], job['tags'])]
            k += n
            decisions_in.append((job['c'], job['senses'], job['options']))
        out = self.brain.decide(decisions_in)
        with self.lock:
            for job, (thought, choice) in zip(jobs, out):
                self.apply(job, thought, choice)
        return 'decide'

    def perceive(self, c):
        """Things the creature can feel: what it sees, plus remembered things it needs."""
        things = []
        for v in c.visible:
            if isinstance(v, str):
                o = self.by_id(int(v[1:]))
                things.append({'name': o.name, 'x': o.x, 'y': o.y, 'who': o.id, 'tag': 'another creature'})
            else:
                it = self.d.items[v]
                things.append({'name': it['name'], 'x': it['x'], 'y': it['y'], 'item': v, 'tag': None})
        seen_names = {t['name'] for t in things}
        remembered = []
        for iid, m in c.memory.items():
            if iid in c.visible or self.d.items[iid]['taken']:
                continue
            it = self.d.items[iid]
            if c.quest_needs(it) or it['kind'] in ('chest', 'key'):
                remembered.append({'name': m['name'], 'x': m['x'], 'y': m['y'], 'item': iid,
                                   'tag': f'told by {m["told_by"]}' if m['told_by'] else 'remembered'})
        # nearest instance of each name only
        best = {}
        for t in things + remembered:
            d = c.dist(t['x'], t['y'])
            if t['name'] not in best or d < best[t['name']][0]:
                best[t['name']] = (d, t)
        chosen = sorted(best.values(), key=lambda x: x[0])[:6]
        queries, tags, options = [], [], []
        for d, t in chosen:
            queries.append((t['name'], c.ego(t['x'], t['y'])))
            tags.append(', '.join(x for x in [distance_word(d), t['tag']] if x))
            options.append(f'talk to {t["name"]}' if 'who' in t else f'go to the {t["name"]}')
        options.append('explore')
        return {'c': c, 'things': [t for _, t in chosen], 'queries': queries, 'tags': tags,
                'options': options, 'seen': seen_names}

    def apply(self, job, thought, choice):
        c = job['c']
        c.felt = job['senses']
        c.thought = thought
        c.last_think = self.t
        c.news = []
        c.whispers = []
        if c.busy:
            return
        target = None
        if choice and choice != 'explore':
            for t in job['things']:
                if choice.endswith(t['name']):
                    target = t
                    break
        if target is not None:
            if 'who' in target:
                c.goal = {'type': 'talk', 'who': target['who'], 'text': choice}
            else:
                c.goal = {'type': 'go', 'item': target['item'], 'text': choice}
            c.waypoints = self.d.path((c.x, c.y), (target['x'], target['y']))
        else:
            room = self.explore_target(c)
            c.goal = {'type': 'explore', 'text': 'explore' if choice == 'explore' else 'explore (no clear choice)'}
            c.waypoints = self.d.path((c.x, c.y), room)
        if thought:
            self.say(c, thought, 5.0)

    def explore_target(self, c):
        best = None
        for i, (x, y, w, h) in enumerate(self.d.rooms):
            cells = [(a, b) for a in range(x, x + w) for b in range(y, y + h)]
            frac = sum((a, b) in c.visited for a, b in cells) / len(cells)
            cx, cy = self.d.center(i)
            dist = math.hypot(cx + 0.5 - c.x, cy + 0.5 - c.y)
            if dist < 2:
                continue
            score = frac * 10 + dist * 0.1 + self.rng.random()
            if best is None or score < best[0]:
                best = (score, (cx + 0.5, cy + 0.5))
        return best[1] if best else (c.x, c.y)

    def converse(self, a, b):
        brain = self.brain
        with self.lock:
            fa, fb = (b.name, a.ego(b.x, b.y)), (a.name, b.ego(a.x, a.y))
        felt = brain.felt([fa, fb])
        wants, why = brain.want_to_talk([(a, b, felt[0]), (b, a, felt[1])])
        first = not (b.id in a.talked)
        history = []
        if not any(wants):
            with self.lock:
                self.event(f'{a.name} and {b.name} look at each other and walk on.', a)
        else:
            order = [a, b] if wants[0] else [b, a]
            n_lines = 4 if all(wants) else 1
            for k in range(n_lines):
                sp, ls = order[k % 2], order[(k + 1) % 2]
                mem = sorted({m['name'] for m in sp.memory.values()})
                text = brain.line(sp, ls, history, mem, ending=(k >= n_lines - 2 and n_lines > 1))
                history.append((sp.name, text))
                with self.lock:
                    self.say(sp, text, 7.0)
                    self.event(f'{sp.name} to {ls.name}: {text}', sp)
                    self.transfer(sp, ls, text)
                time.sleep(0.4)
            if n_lines == 1:
                with self.lock:
                    self.event(f'{order[1].name} does not answer and walks on.', order[1])
        with self.lock:
            for x, y in ((a, b), (b, a)):
                if first and any(wants):
                    x.score += 5
                    x.news.append(f'You met {y.name}.')
                x.talked[y.id] = self.t
                x.busy = False
                if x.goal and x.goal.get('type') == 'talk':
                    x.goal, x.waypoints = None, []
            self.pending = None

    def transfer(self, sp, ls, text):
        low = text.lower()
        for iid, m in list(sp.memory.items()):
            if re.search(r'\b' + re.escape(m['name']) + r's?\b', low) and iid not in ls.memory \
                    and not self.d.items[iid]['taken']:
                ls.memory[iid] = dict(m, told_by=sp.name)
                ls.news.append(f'{sp.name} told you about the {m["name"]}.')
                self.event(f'{ls.name} learns where the {m["name"]} is from {sp.name}.', ls)
        if re.search(r'\bgive\b|\bhere,? take\b|\btake (it|this|the)\b', low):
            for item in list(dict.fromkeys(sp.inventory)):
                if re.search(r'\b' + item + r's?\b', low):
                    sp.inventory.remove(item)
                    ls.inventory.append(item)
                    ls.news.append(f'{sp.name} gave you the {item}.')
                    self.event(f'{sp.name} gives the {item} to {ls.name}!', sp)
                    break

    # ------------------------------------------------------------ view
    def state(self):
        with self.lock:
            return {
                't': round(self.t, 2), 'paused': self.paused, 'speed': self.speed, 'w': W, 'h': H,
                'grid': self.d.grid.tolist(),
                'items': self.d.items,
                'creatures': [{
                    'id': c.id, 'name': c.name, 'color': c.color, 'x': c.x, 'y': c.y,
                    'heading': c.heading, 'thought': c.thought,
                    'speech': c.speech if c.speech_until > self.t else '',
                    'felt': c.felt, 'quest': c.quest['text'], 'progress': c.progress_text(),
                    'score': c.score, 'inventory': c.inventory, 'quests_done': c.quests_done,
                    'goal': (c.goal or {}).get('text', 'thinking'), 'busy': c.busy,
                    'ring': [round(float(v), 4) for v in c.ring.activity[::2]]} for c in self.creatures],
                'log': self.log[-40:],
            }

    def command(self, cmd):
        with self.lock:
            k = cmd.get('cmd')
            if k == 'pause':
                self.paused = not self.paused
            elif k == 'speed':
                self.speed = max(0.25, min(3.0, float(cmd.get('value', 1))))
            elif k == 'whisper':
                c = self.by_id(int(cmd['who']))
                text = str(cmd.get('text', ''))[:160]
                if text:
                    c.whispers.append(text)
                    c.last_think = -1e9
                    self.event(f'A voice whispers to {c.name}: "{text}"', c)
        return {'ok': True}
