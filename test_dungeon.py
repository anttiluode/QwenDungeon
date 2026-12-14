"""Offline checks with a tiny random Qwen3. They test the plumbing, not the minds."""
import math
import unittest
import numpy as np

import brain
from dungeon import Creature, Dungeon, QUESTS
from ring import HeadingRing


class DungeonTests(unittest.TestCase):
    def test_all_rooms_connected(self):
        for seed in range(5):
            d = Dungeon(seed)
            a = d.center(0)
            for i in range(1, len(d.rooms)):
                b = d.center(i)
                self.assertTrue(d.path((a[0] + .5, a[1] + .5), (b[0] + .5, b[1] + .5)), (seed, i))

    def test_paths_stay_on_floor(self):
        d = Dungeon(3)
        a, b = d.center(0), d.center(len(d.rooms) - 1)
        pts = [(a[0] + .5, a[1] + .5)] + d.path((a[0] + .5, a[1] + .5), (b[0] + .5, b[1] + .5))
        for p, q in zip(pts, pts[1:]):
            self.assertTrue(d.clear(p, q))

    def test_body_walks_with_its_ring(self):
        d = Dungeon(1)
        cx, cy = d.center(0)
        tx, ty = d.center(1)
        c = Creature(0, cx + .5, cy + .5, 0.0, QUESTS[0], '#fff')
        c.waypoints = d.path((c.x, c.y), (tx + .5, ty + .5))
        for _ in range(4000):
            c.step(d, 0.05)
            if not c.waypoints:
                break
        self.assertLess(math.hypot(c.x - tx - .5, c.y - ty - .5), 0.5)

    def test_ring_survives_small_turns(self):
        r = HeadingRing(heading=0.3)
        total = 0.3
        rng = np.random.default_rng(0)
        for _ in range(5000):
            x = rng.uniform(-.17, .17)
            r.turn(x)
            total += x
        self.assertLess(abs(np.angle(np.exp(1j * (r.heading - total)))), 1e-6)


class BrainTests(unittest.TestCase):
    def test_snap(self):
        self.assertEqual(brain.snap(math.radians(100)), 90)
        self.assertEqual(brain.snap(math.radians(-170)), 180)
        self.assertEqual(brain.snap(math.radians(-30)), -45)

    def test_match_option(self):
        opts = ['go to the key', 'talk to Pip', 'explore']
        self.assertEqual(brain.match_option('I will go to the key now', opts), 'go to the key')
        self.assertEqual(brain.match_option('Talk to Pip.', opts), 'talk to Pip')
        self.assertEqual(brain.match_option('explore', opts), 'explore')
        self.assertIsNone(brain.match_option('dance', opts))


class GameTests(unittest.TestCase):
    def test_tiny_world_runs(self):
        import server
        from types import SimpleNamespace
        args = SimpleNamespace(tiny=True, seed=7, creatures=3, think_every=2.0, batch=16,
                               sense='', model='', revision='', device='cpu')
        g = server.build(args)
        did = set()
        for step in range(120):
            for _ in range(4):
                g.tick(0.05)
            if step % 2 == 0:
                did.add(g.think())
        self.assertIn('decide', did)
        s = g.state()
        self.assertEqual(len(s['creatures']), 3)
        self.assertTrue(all(c.walked > 0 for c in g.creatures))
        g.command({'cmd': 'whisper', 'who': 0, 'text': 'Look for the key.'})
        self.assertTrue(g.creatures[0].whispers)


if __name__ == '__main__':
    unittest.main()
