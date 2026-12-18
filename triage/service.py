"""Service layer: validation, thread-safety and JSON-ready snapshots.

The HTTP server only talks to this class, never to the engine directly.
"""
from __future__ import annotations

import threading
from typing import Any, Dict, List

from .engine import TriageEngine
from .hospital import default_hospital
from .models import Patient, Status

DEMO_PATIENTS = [
    ("Ali Raza", 67, "severe chest pain and difficulty breathing", False),
    ("Sara Khan", 4, "high fever and cough", False),
    ("Bilal Ahmed", 30, "fracture in leg", False),
    ("Imran Shah", 41, "burn on arm", False),
    ("Nida Malik", 22, "broken arm", False),
    ("Hina Tariq", 25, "headache", False),
    ("Zara Ali", 9, "covid with cough and fever", False),
    ("Usman Ghani", 80, "unconscious after fall", False),
    ("Ayesha Noor", 33, "cardiac arrest", False),
    ("Rashid Mehmood", 28, "tuberculosis", False),
    ("Mina Qureshi", 31, "measles", False),
]


def _text(data: Dict[str, Any], key: str, max_len: int, required: bool = True) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ValueError(f"'{key}' must be text")
    value = value.strip()
    if required and not value:
        raise ValueError(f"'{key}' is required")
    if len(value) > max_len:
        raise ValueError(f"'{key}' is too long (max {max_len})")
    return value


def _int(data: Dict[str, Any], key: str, low: int, high: int) -> int:
    try:
        value = int(data.get(key))
    except (TypeError, ValueError):
        raise ValueError(f"'{key}' must be a whole number") from None
    if not low <= value <= high:
        raise ValueError(f"'{key}' must be between {low} and {high}")
    return value


class TriageService:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._engine = self._new_engine()

    @staticmethod
    def _new_engine() -> TriageEngine:
        graph, wards = default_hospital()
        return TriageEngine(graph, wards)

    # ---------------------------------------------------------- read side
    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            eng = self._engine
            eng.sync()
            patients = list(eng.patients.values())
            active = [p for p in patients if p.status != Status.DISCHARGED]
            done = sorted((p for p in patients if p.status == Status.DISCHARGED),
                          key=lambda p: p.discharge_at, reverse=True)[:10]
            capacity = sum(w.capacity for w in eng.wards.values())
            occupied = sum(len(w.patients) for w in eng.wards.values())
            stats = eng.stats()
            placed = [p.first_placed - p.arrival for p in patients if p.first_placed is not None]
            return {
                "now": eng.now,
                "wards": [{"name": w.name, "type": w.wtype.value, "capacity": w.capacity,
                           "patients": sorted(w.patients)} for w in eng.wards.values()],
                "patients": {p.pid: self._patient(p) for p in active + done},
                "queue": [{"pid": pid, "score": round(score, 1)} for pid, score in eng.waiting.ordered()],
                "graph": {"nodes": eng.graph.nodes(),
                          "edges": [{"u": u, "v": v, "minutes": w, "blocked": b}
                                    for u, v, w, b in eng.graph.edges()]},
                "stats": {
                    "total": stats["total"], "waiting": stats["waiting"],
                    "discharged": stats["discharged"],
                    "en_route": sum(p.status == Status.EN_ROUTE for p in patients),
                    "treating": sum(p.status == Status.TREATING for p in patients),
                    "occupied": occupied, "capacity": capacity,
                    "avg_wait": round(sum(placed) / len(placed), 1) if placed else 0.0,
                    "avg_wait_by_esi": stats["avg_wait_by_esi"],
                },
                "log": list(eng.log)[-60:][::-1],
            }

    def suggest(self, query: str) -> List[Dict[str, Any]]:
        with self._lock:
            trie = self._engine.trie
            out = []
            for phrase in trie.autocomplete(query[:60], limit=8):
                info = trie.get(phrase)
                out.append({"phrase": phrase, "severity": info.severity, "tag": info.tag})
            return out

    def assess(self, age: int, complaint: str, infectious: bool) -> Dict[str, Any]:
        with self._lock:
            return self._engine.preview(age, complaint[:300], infectious)

    # --------------------------------------------------------- write side
    def register(self, data: Dict[str, Any]) -> Dict[str, Any]:
        name = _text(data, "name", 40)
        age = _int(data, "age", 0, 120)
        complaint = _text(data, "complaint", 300, required=False)
        infectious = bool(data.get("infectious", False))
        with self._lock:
            p = self._engine.register(name, age, complaint, infectious)
            where = f"sent to {p.ward}" if p.ward else "waiting for a bed"
            return self._done(f"{p.pid} {p.name}: ESI {p.esi}, {where}")

    def tick(self, data: Dict[str, Any]) -> Dict[str, Any]:
        minutes = _int(data, "minutes", 1, 1440)
        with self._lock:
            self._engine.advance(minutes)
            return self._done(f"Clock advanced by {minutes} min")

    def escalate(self, data: Dict[str, Any]) -> Dict[str, Any]:
        pid = _text(data, "pid", 10).upper()
        esi = _int(data, "esi", 1, 5)
        with self._lock:
            if pid not in self._engine.patients:
                raise ValueError(f"unknown patient {pid}")
            p = self._engine.escalate(pid, esi)
            return self._done(f"{p.pid} {p.name} is now ESI {p.esi}")

    def corridor(self, data: Dict[str, Any]) -> Dict[str, Any]:
        a, b = _text(data, "a", 20).upper(), _text(data, "b", 20).upper()
        action = _text(data, "action", 10)
        if action not in ("close", "open"):
            raise ValueError("action must be 'close' or 'open'")
        with self._lock:
            try:
                if action == "close":
                    rerouted, requeued = self._engine.close_corridor(a, b)
                    msg = (f"Corridor {a}-{b} closed: {len(rerouted)} rerouted, "
                           f"{len(requeued)} back in queue")
                else:
                    self._engine.open_corridor(a, b)
                    msg = f"Corridor {a}-{b} reopened"
            except KeyError:
                raise ValueError(f"no corridor between {a} and {b}") from None
            return self._done(msg)

    def undo(self) -> Dict[str, Any]:
        with self._lock:
            p = self._engine.undo_last_assignment()
            return self._done(f"Undo: {p.pid} {p.name} returned to the queue" if p
                              else "Nothing to undo")

    def load_demo(self) -> Dict[str, Any]:
        with self._lock:
            for name, age, text, inf in DEMO_PATIENTS:
                self._engine.register(name, age, text, inf)
                self._engine.advance(2)
            return self._done(f"Loaded {len(DEMO_PATIENTS)} demo patients")

    def reset(self) -> Dict[str, Any]:
        with self._lock:
            self._engine = self._new_engine()
            return self._done("Simulation reset")

    # ------------------------------------------------------------ helpers
    def _done(self, message: str) -> Dict[str, Any]:
        return {"message": message, "state": self.snapshot()}

    def _patient(self, p: Patient) -> Dict[str, Any]:
        now = self._engine.now
        waited = (p.first_placed if p.first_placed is not None else now) - p.arrival
        return {
            "pid": p.pid, "name": p.name, "age": p.age, "complaint": p.complaint,
            "symptoms": p.symptoms, "esi": p.esi, "ward_type": p.ward_type.value,
            "infectious": p.infectious, "status": p.status.value, "ward": p.ward,
            "route": p.route, "arrival": p.arrival, "waited": round(waited, 1),
            "arrive_at": p.arrive_at if p.ward else None,
            "discharge_at": p.discharge_at if p.ward else None,
            "transfers": p.transfers,
        }
