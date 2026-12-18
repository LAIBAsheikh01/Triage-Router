# Dynamic Emergency Triage and Ward Router

Pure Python 3.9+ (standard library only). Works on Windows, no installation needed.

## Run the web app (backend + frontend)

    python server.py
    :: opens http://127.0.0.1:8000   (options: --port 9000  --no-browser)

## Other ways to run

    python main.py                 :: console demo
    python main.py interactive     :: console commands
    python -m unittest discover -s tests -t .

## Architecture

    Browser (static/index.html, style.css, app.js)
        |  JSON over HTTP
    server.py            REST API + static files (http.server)
        |
    triage/service.py    validation, locking, JSON snapshots
        |
    triage/engine.py     triage rules, dynamic priority queue, ward routing, events
        |
    heap.py  trie.py  graph.py  models.py  hospital.py  lexicon.py

## REST API

| Method | Path | Body / query |
|---|---|---|
| GET | /api/state | full snapshot |
| GET | /api/suggest?q=ch | symptom autocomplete (Trie) |
| GET | /api/assess?age=&complaint= | triage preview |
| POST | /api/register | name, age, complaint, infectious |
| POST | /api/tick | minutes |
| POST | /api/escalate | pid, esi |
| POST | /api/corridor | a, b, action = close / open |
| POST | /api/undo, /api/demo, /api/reset | - |

## Data structures / algorithms

Indexed max-heap (queue, events, Dijkstra), Trie (symptom matching), weighted graph
with Dijkstra + BFS, hash maps, undo stack, bounded deque log.
