"""The dungeon and the bodies that walk in it.

Coordinates: x is the column (east is +x), y is the row (south is +y).
Compass angles are clockwise from north, as in ring.py.
"""
import math
import random
from collections import deque
import numpy as np

from ring import HeadingRing, egocentric

W, H = 38, 26
LANDMARKS = ['well', 'piano', 'statue', 'fountain', 'lamp']
COLORS = ['#7fc8a9', '#e58a9a', '#93a9f2', '#f0c25a', '#c59af0', '#7fd6e6']
QUESTS = [
    {'kind': 'chest', 'text': 'Find the key, then open the chest.'},
    {'kind': 'mushrooms', 'text': 'Collect three mushrooms.', 'need': 3},
    {'kind': 'tour', 'text': 'Visit the well, the statue and the piano.', 'places': ['well', 'statue', 'piano']},
    {'kind': 'tour', 'text': 'Visit the fountain, the lamp and the well.', 'places': ['fountain', 'lamp', 'well']},
]


def bearing(src, dst):
    """Compass bearing from src to dst, clockwise from north (north is -y)."""
    return math.atan2(dst[0] - src[0], -(dst[1] - src[1])) % (2 * math.pi)


class Dungeon:
    def __init__(self, seed=0):
        self.rng = random.Random(seed)
        self.grid = np.zeros((H, W), dtype=int)
        self.rooms = []
        for _ in range(600):
            if len(self.rooms) >= 8:
                break
            w, h = self.rng.randint(5, 9), self.rng.randint(4, 7)
            x, y = self.rng.randint(1, W - w - 1), self.rng.randint(1, H - h - 1)
            if any(x < rx + rw + 1 and rx < x + w + 1 and y < ry + rh + 1 and ry < y + h + 1
                   for rx, ry, rw, rh in self.rooms):
                continue
            self.rooms.append((x, y, w, h))
            self.grid[y:y + h, x:x + w] = 1
        centers = [self.center(i) for i in range(len(self.rooms))]
        order = sorted(range(len(self.rooms)), key=lambda i: centers[i][0])
        for a, b in zip(order, order[1:]):
            self.corridor(centers[a], centers[b])
        if len(order) > 4:
            self.corridor(centers[order[1]], centers[order[-2]])  # one loop
        self.items = []
        self.place_items()

    def center(self, i):
        x, y, w, h = self.rooms[i]
        return x + w // 2, y + h // 2

    def corridor(self, a, b):
        (x1, y1), (x2, y2) = a, b
        if self.rng.random() < 0.5:
            self.grid[y1, min(x1, x2):max(x1, x2) + 1] = 1
            self.grid[min(y1, y2):max(y1, y2) + 1, x2] = 1
        else:
            self.grid[min(y1, y2):max(y1, y2) + 1, x1] = 1
            self.grid[y2, min(x1, x2):max(x1, x2) + 1] = 1

    def room_cell(self, i):
        x, y, w, h = self.rooms[i]
        return self.rng.randint(x + 1, x + w - 2), self.rng.randint(y + 1, y + h - 2)

    def place_items(self):
        used = set()
        rooms = list(range(len(self.rooms)))
        self.rng.shuffle(rooms)

        def put(kind, name, room):
            for _ in range(50):
                c = self.room_cell(room)
                if c not in used:
                    used.add(c)
                    self.items.append({'id': len(self.items), 'kind': kind, 'name': name,
                                       'x': c[0] + 0.5, 'y': c[1] + 0.5, 'taken': False, 'open': False})
                    return

        for k, name in enumerate(LANDMARKS):
            put('landmark', name, rooms[k % len(rooms)])
        put('key', 'key', rooms[-1])
        put('chest', 'chest', rooms[len(rooms) // 2])
        for k in range(7):
            put('mushroom', 'mushroom', rooms[(k * 3 + 1) % len(rooms)])

    # ------------------------------------------------------------ geometry
    def floor(self, x, y):
        cx, cy = int(math.floor(x)), int(math.floor(y))
        return 0 <= cx < W and 0 <= cy < H and self.grid[cy, cx] == 1

    def clear(self, a, b, step=0.2):
        d = math.dist(a, b)
        n = max(1, int(d / step))
        return all(self.floor(a[0] + (b[0] - a[0]) * t / n, a[1] + (b[1] - a[1]) * t / n) for t in range(n + 1))

    def path(self, a, b):
        """Cell path from a to b (breadth-first), then shortcut where the line is clear."""
        sa = (int(a[0]), int(a[1]))
        sb = (int(b[0]), int(b[1]))
        prev = {sa: None}
        q = deque([sa])
        while q:
            c = q.popleft()
            if c == sb:
                break
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0] + dx, c[1] + dy)
                if n not in prev and 0 <= n[0] < W and 0 <= n[1] < H and self.grid[n[1], n[0]]:
                    prev[n] = c
                    q.append(n)
        if sb not in prev:
            return []
        cells = []
        c = sb
        while c is not None:
            cells.append((c[0] + 0.5, c[1] + 0.5))
            c = prev[c]
        cells.reverse()
        cells[-1] = (b[0], b[1])
        out, i = [], 0
        cur = (a[0], a[1])
        while i < len(cells):
            j = len(cells) - 1
            while j > i and not self.clear(cur, cells[j]):
                j -= 1
            out.append(cells[j])
            cur = cells[j]
            i = j + 1
        return out

    def floor_cells(self):
        ys, xs = np.nonzero(self.grid)
        return list(zip(xs.tolist(), ys.tolist()))


class Creature:
    SPEED = 2.2           # cells per second
    TURN = math.radians(200)  # degrees per second the ring may turn
    SIGHT = 8.0
    FOV = math.radians(80)    # half-angle of the view cone

    def __init__(self, cid, x, y, heading, quest, color):
        self.id = cid
        self.name = f'Creature {cid + 1}'
        self.color = color
        self.x, self.y = x, y
        self.ring = HeadingRing(heading=heading)  # the body's only sense of where it faces
        self.quest = dict(quest)
        self.progress = set()
        self.inventory = []
        self.score = 0
        self.memory = {}       # item id or 'c<id>' -> {'name', 'x', 'y', 'seen', 'told_by'}
        self.visible = []
        self.visited = set()
        self.goal = None       # {'type': 'go'|'explore'|'talk', ...}
        self.waypoints = []
        self.thought = ''
        self.speech = ''
        self.speech_until = 0.0
        self.felt = []
        self.busy = False      # in a conversation
        self.last_think = -1e9
        self.talked = {}       # other id -> time
        self.whispers = []
        self.news = []         # things that happened since the last decision
        self.quests_done = 0
        self.walked = 0.0

    @property
    def heading(self):
        return self.ring.heading

    def ego(self, x, y):
        """Where a point lies relative to the body, through the ring: positive is right."""
        return egocentric(bearing((self.x, self.y), (x, y)), self.ring.z)

    def dist(self, x, y):
        return math.hypot(x - self.x, y - self.y)

    def quest_needs(self, item):
        q = self.quest
        if q['kind'] == 'chest':
            return item['kind'] == 'key' if 'key' not in self.inventory else item['kind'] == 'chest'
        if q['kind'] == 'mushrooms':
            return item['kind'] == 'mushroom'
        if q['kind'] == 'tour':
            return item['kind'] == 'landmark' and item['name'] in q['places'] and item['name'] not in self.progress
        return False

    def progress_text(self):
        q = self.quest
        if q['kind'] == 'chest':
            return 'You have the key.' if 'key' in self.inventory else 'You do not have the key yet.'
        if q['kind'] == 'mushrooms':
            return f'You have collected {self.inventory.count("mushroom")} of {q["need"]} mushrooms.'
        done = [p for p in q['places'] if p in self.progress]
        return ('You have visited ' + ', '.join(f'the {p}' for p in done) + '.') if done else 'You have not visited any of them yet.'

    def step(self, dungeon, dt):
        """Walk along the waypoints. The ring does every turn; nothing else knows the heading."""
        if self.busy or not self.waypoints:
            return
        wx, wy = self.waypoints[0]
        if self.dist(wx, wy) < 0.25:
            self.waypoints.pop(0)
            return
        e = self.ego(wx, wy)
        turn = max(-self.TURN * dt, min(self.TURN * dt, e))
        self.ring.turn(turn)
        if abs(e) < math.radians(35):
            h = self.heading
            nx = self.x + math.sin(h) * self.SPEED * dt
            ny = self.y - math.cos(h) * self.SPEED * dt
            # slide along a wall corner rather than stopping
            for px, py in ((nx, ny), (nx, self.y), (self.x, ny)):
                if dungeon.floor(px, py):
                    self.walked += math.hypot(px - self.x, py - self.y)
                    self.x, self.y = px, py
                    break
            else:
                self.waypoints.pop(0)
        self.visited.add((int(self.x), int(self.y)))

    def face(self, x, y, dt):
        e = self.ego(x, y)
        self.ring.turn(max(-self.TURN * dt, min(self.TURN * dt, e)))

    def sees(self, dungeon, x, y):
        return (self.dist(x, y) <= self.SIGHT and abs(self.ego(x, y)) <= self.FOV
                and dungeon.clear((self.x, self.y), (x, y)))
