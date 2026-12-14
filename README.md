# QwenDungeon

Three creatures wander a dungeon. Each one is frozen Qwen3-1.7B with a body: a heading ring that does all the turning, and a felt sense of where things are. They pick their own names, chase their quests, and when they meet they decide whether to talk. What they say is what Qwen said. If one of them names something it has seen, the other now knows where it is.

You watch it in 3D in the browser. You can whisper to a creature.

![QwenDungeon, rendered with the tiny test model; real runs have names, thoughts and speech](preview.png)

## Run on Windows

QwenDungeon needs the trained sensation projector from [MotorCircuitLLM2Claude](https://github.com/anttiluode/MotorCircuitLLM2Claude) (`results_sense/sense.pt`, made by `python3.13 sensation.py` there). With both repos side by side in `D:\anttiluode` it is found automatically.

```powershell
cd D:\anttiluode
git clone https://github.com/anttiluode/QwenDungeon
cd QwenDungeon
python3.13 -m pip install -r requirements.txt
python3.13 server.py
```

The browser opens at http://127.0.0.1:8000. The page loads three.js and its fonts from the internet. Use the same CUDA Python as the motor-circuit repos.

Options: `--seed 3` builds another dungeon, `--creatures 4` adds a creature, `--think-every 5` makes them decide more often, `--sense <path>` points at sense.pt elsewhere, `--port`.

## What you can do

* Drag to orbit, scroll to zoom, **Top-down view** to look straight down.
* **Pause**, and half or double speed.
* **Whisper**: pick a creature and type. It hears it as a voice from above in its next decision ("A voice from above whispers to you: …"). Whatever it does with it is up to Qwen.

The side panel shows, for each creature: its quest and progress, what it is doing, its last thought, what it feels right now, and its heading ring (the bump points where the body faces; north is up). Below that is the chronicle of everything that happened.

## Who does what

| Part | Done by |
|---|---|
| Choosing a name | Qwen |
| Felt sense: "The key is behind me and to my left." | The ring computes where each thing is relative to the body; the angle, snapped to 45 degrees, goes into Qwen as the two trained sensation tokens, and Qwen says the sentence |
| Deciding what to do: go to a thing, talk to someone, explore | Qwen, from its felt sentences, quest, news and any whisper. It writes a THOUGHT and an ACTION |
| Whether to talk when two meet, and every line said | Qwen |
| Passing knowledge on | Mechanical, but triggered only by Qwen's words: a thing the speaker names that it has seen goes into the listener's memory, and an item it says it gives changes hands |
| Every turn of the body | The heading ring. Nothing else knows which way the creature faces |
| The route between rooms | Breadth-first search in the body, the way legs follow a decision |
| Picking things up, opening the chest, quest rules, points | The game |

Qwen never sees coordinates, compass words or its own heading. Felt sentences are cached per object and angle, since greedy decoding gives the same sentence each time.

**Why felt sentences, not a top-down map for Qwen.** Qwen is a text model, so a map would have to be text, and the experiments behind this show what that costs: told its heading and a compass direction in words, Qwen gets the side wrong most of the time and mirrors right turns into left (90 of 288 right; MotorCircuitLLM2Claude run 3). Given the felt result instead, it reports where things are almost perfectly (376/384, and 94/96 after secret spins). So the body does the geometry and hands Qwen what a creature would feel.

## Quests and points

Quests: find the key and open the chest; collect three mushrooms; visit the well, the statue and the piano; visit the fountain, the lamp and the well. A finished quest gives 100 points and a new quest. Mushroom +10, key +20, opening the chest +50, each place on a tour +15, meeting someone new and talking +5. There is one key, so two creatures can want it.

## Honest limits

* The sensation token was trained on one question, so Qwen's felt sentence always comes from asking "Where is the X?". Ask it which way to turn and it will usually say left; the ring steers instead.
* Felt directions are coarse, eight of them, because the token was trained at those angles.
* A 1.7B model gets confused. Sometimes it picks a thing it cannot reach yet, wanders, or says odd things. That is what is on screen; nothing is scripted.

## Files

`server.py` threads and web server · `game.py` rules, meetings, the brain loop · `brain.py` every prompt to Qwen · `dungeon.py` map, line of sight, paths, bodies · `ring.py` the heading ring · `sense.py` the sensation token · `qwen.py` loading and replies · `static/index.html` the 3D view · `test_dungeon.py` offline tests (`python3.13 -m unittest -v test_dungeon`, tiny random model, plumbing only)
