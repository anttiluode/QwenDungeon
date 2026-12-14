"""What frozen Qwen does for each creature.

Felt:     for each thing near or remembered, the ring gives an egocentric angle,
          snapped to the nearest 45 degrees (the token was trained there), and
          the sensation token makes Qwen say where it is: "The key is behind me
          and to my left." Greedy, so each (name, angle) pair is computed once.
Decide:   Qwen reads its felt sentences, quest and news, writes THOUGHT and ACTION.
Talk:     when two creatures meet, each decides whether to talk; then they take
          turns. A thing a speaker names that it remembers passes to the listener's
          memory; an item it says it gives passes to the listener.
Qwen never sees coordinates, compass words or its heading. Paths between rooms
come from a breadth-first search in the body; every turn of the body is a turn
of its heading ring.
"""
import math
import re
import numpy as np

import qwen
import sense as S

STEP = math.pi / 4


def snap(angle):
    deg = int(round(math.degrees(angle) / 45.0)) * 45
    deg = ((deg + 180) % 360) - 180
    return 180 if deg == -180 else deg


def distance_word(d):
    return 'very close' if d < 1.8 else 'nearby' if d < 4.5 else 'far away'


def first_sentences(text, n=2, limit=180):
    text = text.replace('*', '').replace('\n', ' ').strip()
    parts = re.split(r'(?<=[.!?])\s+', text)
    out = ' '.join(parts[:n]).strip()
    return out[:limit]


class Brain:
    def __init__(self, model, tok, proj, batch=16):
        self.model, self.tok, self.proj, self.batch = model, tok, proj, batch
        self.cache = {}

    # ------------------------------------------------------------ felt senses
    def felt(self, queries):
        """queries: list of (name, angle in radians). Returns felt sentences."""
        keys = [(n, snap(a)) for n, a in queries]
        todo = sorted({k for k in keys if k not in self.cache})
        if todo:
            items = [(S.QUESTIONS['where'].format(obj=n), math.radians(d)) for n, d in todo]
            outs = S.answer(self.model, self.tok, self.proj, items, batch=self.batch, max_new_tokens=20)
            for k, o in zip(todo, outs):
                self.cache[k] = first_sentences(o, 1, 90) or f'I cannot feel the {k[0]}.'
        return [self.cache[k] for k in keys]

    def reply(self, prompts, max_new_tokens=60):
        return [r.strip() for r in qwen.reply(self.model, self.tok, prompts,
                                              max_new_tokens=max_new_tokens, batch=self.batch)]

    # ------------------------------------------------------------ naming
    def names(self, n):
        prompts = [f'You are a small creature waking up in a dark dungeon, creature number {i + 1}. '
                   f'Choose a short, unusual name for yourself. Reply with only the name.' for i in range(n)]
        out, seen = [], set()
        for i, r in enumerate(self.reply(prompts, 8)):
            w = re.findall(r"[A-Za-z][A-Za-z'-]{1,13}", r)
            name = w[0].capitalize() if w else f'Creature{i + 1}'
            if name.lower() in seen or name.lower() in ('name', 'my', 'i', 'the'):
                name = f'{name}{i + 1}'
            seen.add(name.lower())
            out.append(name)
        return out

    # ------------------------------------------------------------ decisions
    def decision_prompt(self, c, senses, options, others_here):
        lines = '\n'.join(f'- {s}' for s in senses) or '- Nothing. It is quiet and dark.'
        news = ' '.join(c.news[-3:])
        whisper = f' A voice from above whispers to you: "{c.whispers[-1]}"' if c.whispers else ''
        carry = ', '.join(c.inventory) if c.inventory else 'nothing'
        return (f'You are {c.name}, a small creature exploring a dungeon. Your quest: {c.quest["text"]} '
                f'{c.progress_text()} You carry: {carry}.{(" " + news) if news else ""}{whisper}\n'
                f'What your body senses right now:\n{lines}\n'
                f'You can choose one of these: {", ".join(options)}.\n'
                f'Reply with exactly two lines:\nTHOUGHT: <one short sentence>\nACTION: <one of the choices>')

    def decide(self, jobs):
        """jobs: list of (creature, senses, options). Returns list of (thought, option or None)."""
        prompts = [self.decision_prompt(c, s, o, None) for c, s, o in jobs]
        outs = self.reply(prompts, 56)
        res = []
        for (c, s, opts), r in zip(jobs, outs):
            thought = ''
            m = re.search(r'thought\s*:\s*(.+)', r, re.I)
            if m:
                thought = first_sentences(m.group(1), 1, 140)
            act_text = r
            m = re.search(r'action\s*:\s*(.+)', r, re.I)
            if m:
                act_text = m.group(1)
            res.append((thought or first_sentences(r, 1, 140), match_option(act_text, opts)))
        return res

    # ------------------------------------------------------------ meetings
    def want_to_talk(self, pairs):
        """pairs: list of (creature, other, felt sentence about other). Returns booleans."""
        prompts = []
        for c, o, f in pairs:
            prompts.append(f'You are {c.name}, a small creature exploring a dungeon. Your quest: {c.quest["text"]} '
                           f'You meet another creature called {o.name}. {f} '
                           f'{"You have met before." if o.id in c.talked else "You have never met."} '
                           f'Do you want to stop and talk to {o.name}? Reply YES or NO, then a few words why.')
        outs = self.reply(prompts, 20)
        return [(not re.search(r'\bno\b', r.lower()[:12])) and bool(re.search(r'\byes\b', r.lower())) for r in outs], outs

    def line(self, c, o, history, memory_names, ending=False):
        hist = '\n'.join(f'{n}: {t}' for n, t in history[-6:]) or '(nothing yet)'
        met = 'You have met before.' if o.id in c.talked else 'You have never met, so introduce yourself.'
        know = (' Things you have seen: ' + ', '.join(f'the {n}' for n in memory_names) + '.') if memory_names else ''
        carry = (' You carry: ' + ', '.join(c.inventory) + '.') if c.inventory else ''
        end = ' This is your last line, so say goodbye.' if ending else ''
        prompt = (f'You are {c.name}, a small creature in a dungeon. Your quest: {c.quest["text"]} '
                  f'{c.progress_text()}{carry}{know} You are talking with {o.name}. {met}{end}\n'
                  f'Conversation so far:\n{hist}\n'
                  f'Say your next line to {o.name}, one or two short sentences, in your own voice.')
        return first_sentences(self.reply([prompt], 48)[0], 2, 200)

    def cheer(self, c, quest_text):
        p = (f'You are {c.name}, a small creature in a dungeon. You just finished your quest: {quest_text} '
             f'Say one short, happy sentence.')
        return first_sentences(self.reply([p], 24)[0], 1, 120)


def match_option(text, options):
    """The option whose words best match the reply; None if nothing matches."""
    t = text.lower()
    best, score = None, 0
    for o in options:
        words = [w for w in re.findall(r'[a-z]+', o.lower()) if w not in ('go', 'to', 'the', 'a')]
        s = sum(1 for w in words if re.search(r'\b' + w + r'\b', t))
        if o.lower() in t:
            s += 3
        if s > score:
            best, score = o, s
    return best
