"""The brain: triage scoring, dynamic priority queue, ward routing, events.

Data structures used
--------------------
* IndexedMaxHeap : waiting queue (re-prioritised as patients age / worsen)
                   discharge event queue (earliest discharge first)
                   Dijkstra frontier (decrease-key)
* Trie           : symptom extraction from free text
* Graph          : hospital corridors, Dijkstra shortest paths, BFS reachability
* Hash maps      : patients, wards, route cache
* Stack          : undo of the latest bed assignment
* Deque          : bounded event log
"""
from __future__ import annotations

from collections import deque
from typing import Deque, Dict, List, Optional, Tuple

from .graph import HospitalGraph
from .heap import IndexedMaxHeap
from .lexicon import build_default_lexicon
from .models import Patient, Status, Ward, WardType

BASE_SCORE = {1: 1000, 2: 500, 3: 200, 4: 80, 5: 30}
AGING_PER_MIN = {1: 5.0, 2: 3.0, 3: 2.0, 4: 1.5, 5: 1.0}
TREATMENT_MIN = {1: 240, 2: 180, 3: 120, 4: 60, 5: 30}
VULNERABLE_BONUS = 20          # infants and elderly

# if the preferred ward type is full, these are acceptable fall-backs (in order)
LADDER = {
    WardType.ICU: [WardType.ICU, WardType.SURGERY, WardType.GENERAL],
    WardType.SURGERY: [WardType.SURGERY, WardType.ICU, WardType.GENERAL],
    WardType.PEDIATRIC: [WardType.PEDIATRIC, WardType.GENERAL],
    WardType.GENERAL: [WardType.GENERAL, WardType.SURGERY],
    WardType.ISOLATION: [WardType.ISOLATION],          # strict: never mix
}
LADDER_PENALTY = 25      # extra "minutes" for each step down the ladder
LOAD_PENALTY = 10        # prefer emptier wards


class TriageEngine:
    def __init__(self, graph: HospitalGraph, wards: Dict[str, Ward],
                 entrance: str = "TRIAGE") -> None:
        self.graph = graph
        self.wards = wards
        self.entrance = entrance
        self.trie = build_default_lexicon()
        self.now = 0.0
        self.patients: Dict[str, Patient] = {}
        self.waiting = IndexedMaxHeap()
        self.discharges = IndexedMaxHeap()              # priority = -discharge time
        self.log: Deque[str] = deque(maxlen=200)
        self._assign_stack: List[str] = []
        self._seq = 0
        self._cache: Optional[Tuple[int, dict, dict]] = None

    # ------------------------------------------------------------ public API
    def register(self, name: str, age: int, complaint: str,
                 infectious: bool = False) -> Patient:
        """Triage a new arrival, queue them and try to place everyone."""
        self._seq += 1
        found = self.trie.find_symptoms(complaint)
        esi, ward_type, infectious = self._assess(age, found, infectious)
        patient = Patient(
            pid=f"P{self._seq:03d}", name=name, age=age, complaint=complaint,
            symptoms=[s.phrase for s in found], esi=esi, ward_type=ward_type,
            infectious=infectious, arrival=self.now,
        )
        self.patients[patient.pid] = patient
        self.waiting.push(patient.pid, self._priority(patient))
        self._log(f"{patient.pid} {name} registered: ESI{esi}, needs {ward_type.value}")
        self.dispatch()
        return patient

    def advance(self, minutes: float) -> None:
        """Move the clock; discharge patients exactly when they are due."""
        target = self.now + minutes
        while self.discharges:
            pid, neg_time = self.discharges.peek()
            if -neg_time > target:
                break
            self.discharges.pop()
            self.now = max(self.now, -neg_time)
            patient = self.patients[pid]
            self.wards[patient.ward].patients.discard(pid)
            patient.status = Status.DISCHARGED
            self._log(f"{pid} {patient.name} discharged from {patient.ward}")
            self._refresh_priorities()
            self.dispatch()
        self.now = target
        self._update_statuses()
        self._refresh_priorities()
        self.dispatch()

    def escalate(self, pid: str, new_esi: int) -> Patient:
        """Patient condition changed. Re-queue with the new urgency."""
        patient = self.patients[pid]
        if patient.status == Status.DISCHARGED:
            raise ValueError("patient already discharged")
        if not 1 <= new_esi <= 5:
            raise ValueError("ESI must be 1..5")
        old, patient.esi = patient.esi, new_esi
        if (new_esi == 1 and not patient.infectious
                and patient.ward_type in (WardType.GENERAL, WardType.PEDIATRIC)):
            patient.ward_type = WardType.ICU
        self._log(f"{pid} {patient.name} ESI {old} -> {new_esi}")
        self._update_statuses()
        if patient.status in (Status.EN_ROUTE, Status.TREATING) and new_esi < old:
            self._requeue(patient)
        elif patient.status == Status.WAITING:
            self.waiting.update(pid, self._priority(patient))
        self.dispatch()
        return patient

    def close_corridor(self, u: str, v: str) -> Tuple[List[str], List[str]]:
        """Corridor blocked: re-route patients still walking, re-queue the cut-off."""
        self.graph.block(u, v)
        self._cache = None
        self._update_statuses()
        dist, prev = self._shortest()
        rerouted, requeued = [], []
        for ward in self.wards.values():
            for pid in list(ward.patients):
                patient = self.patients[pid]
                if patient.status != Status.EN_ROUTE:
                    continue
                if ward.name in dist:
                    patient.route = self.graph.build_path(prev, ward.name)
                    patient.arrive_at = self.now + dist[ward.name]
                    patient.discharge_at = patient.arrive_at + TREATMENT_MIN[patient.esi]
                    self.discharges.update(pid, -patient.discharge_at)
                    rerouted.append(pid)
                else:
                    self._requeue(patient)
                    requeued.append(pid)
        self._log(f"corridor {u}-{v} CLOSED; rerouted={rerouted} requeued={requeued}")
        self.dispatch()
        return rerouted, requeued

    def open_corridor(self, u: str, v: str) -> None:
        self.graph.unblock(u, v)
        self._cache = None
        self._log(f"corridor {u}-{v} reopened")
        self.dispatch()

    def undo_last_assignment(self) -> Optional[Patient]:
        """Stack-based undo: take back the latest bed assignment (if still walking)."""
        self._update_statuses()
        while self._assign_stack:
            pid = self._assign_stack.pop()
            patient = self.patients[pid]
            if patient.status == Status.EN_ROUTE:
                self._requeue(patient)
                self._log(f"UNDO: {pid} {patient.name} returned to queue")
                return patient
        return None

    def preview(self, age: int, complaint: str, infectious: bool = False) -> Dict[str, object]:
        """Triage result without registering anybody (live preview in the UI)."""
        found = self.trie.find_symptoms(complaint)
        esi, ward_type, infectious = self._assess(age, found, infectious)
        return {"symptoms": [s.phrase for s in found], "esi": esi,
                "ward_type": ward_type.value, "infectious": infectious}

    def sync(self) -> None:
        """Refresh EN_ROUTE -> TREATING statuses for the current clock."""
        self._update_statuses()

    def route_to(self, ward_name: str) -> Optional[Tuple[List[str], float]]:
        dist, prev = self._shortest()
        if ward_name not in dist:
            return None
        return self.graph.build_path(prev, ward_name), dist[ward_name]

    def stats(self) -> Dict[str, object]:
        placed = [p for p in self.patients.values() if p.first_placed is not None]
        by_esi: Dict[int, List[float]] = {}
        for p in placed:
            by_esi.setdefault(p.esi, []).append(p.first_placed - p.arrival)
        return {
            "total": len(self.patients),
            "waiting": len(self.waiting),
            "discharged": sum(p.status == Status.DISCHARGED for p in self.patients.values()),
            "avg_wait_by_esi": {k: round(sum(v) / len(v), 1) for k, v in sorted(by_esi.items())},
        }

    def report(self) -> str:
        lines = [f"=== t = {self.now:.0f} min ===", "WAITING QUEUE (highest priority first):"]
        order = self.waiting.ordered()
        if not order:
            lines.append("  (empty)")
        for rank, (pid, score) in enumerate(order, 1):
            p = self.patients[pid]
            lines.append(f"  {rank}. {pid} {p.name:<8} ESI{p.esi} needs={p.ward_type.value:<9} "
                         f"score={score:7.1f} waited={self.now - p.arrival:4.0f}m")
        lines.append("WARDS:")
        for w in self.wards.values():
            bar = "#" * len(w.patients) + "." * w.free
            who = ", ".join(f"{pid}:{self.patients[pid].name}({self.patients[pid].status.value[:3]})"
                            for pid in sorted(w.patients))
            lines.append(f"  {w.name:<5} {w.wtype.value:<9} {len(w.patients)}/{w.capacity} [{bar}] {who}")
        return "\n".join(lines)

    # ------------------------------------------------------------- dispatch
    def dispatch(self) -> List[Patient]:
        """Serve the queue in priority order; patients with no feasible ward are
        held back (not blocking the ones behind them) and retried next time."""
        placed: List[Patient] = []
        held: List[str] = []
        while self.waiting:
            pid, _ = self.waiting.pop()
            patient = self.patients[pid]
            ward = self._best_ward(patient)
            if patient.esi == 1 and (ward is None or ward.wtype != patient.ward_type):
                if self._preempt(patient):          # free a bed of the preferred type
                    ward = self._best_ward(patient, max_step=0)
            if ward is None:
                held.append(pid)
                continue
            self._place(patient, ward)
            placed.append(patient)
        for pid in held:
            self.waiting.push(pid, self._priority(self.patients[pid]))
        return placed

    # ------------------------------------------------------------ internals
    def _assess(self, age, found, infectious):
        severity = max((s.severity for s in found), default=1)
        esi = 6 - severity
        if len(found) >= 3:                 # many symptoms together
            esi -= 1
        if age <= 2 or age >= 75:           # vulnerable ages
            esi -= 1
        esi = max(1, min(5, esi))
        tags = {s.tag for s in found}
        infectious = infectious or "infectious" in tags
        if infectious:
            ward_type = WardType.ISOLATION
        elif "critical" in tags and esi <= 2:
            ward_type = WardType.ICU
        elif "surgical" in tags:
            ward_type = WardType.SURGERY
        elif age < 15:
            ward_type = WardType.PEDIATRIC
        else:
            ward_type = WardType.GENERAL
        if esi == 1 and ward_type in (WardType.GENERAL, WardType.PEDIATRIC):
            ward_type = WardType.ICU
        return esi, ward_type, infectious

    def _priority(self, p: Patient) -> float:
        score = BASE_SCORE[p.esi] + AGING_PER_MIN[p.esi] * (self.now - p.arrival)
        if p.age <= 2 or p.age >= 75:
            score += VULNERABLE_BONUS
        return score

    def _refresh_priorities(self) -> None:
        for pid in self.waiting.keys():
            self.waiting.update(pid, self._priority(self.patients[pid]))

    def _shortest(self):
        if self._cache is None or self._cache[0] != self.graph.version:
            dist, prev = self.graph.dijkstra(self.entrance)
            self._cache = (self.graph.version, dist, prev)
        return self._cache[1], self._cache[2]

    def _best_ward(self, p: Patient, exclude: Optional[str] = None,
                   max_step: Optional[int] = None) -> Optional[Ward]:
        dist, _ = self._shortest()
        best: Optional[Tuple[Tuple[float, str], Ward]] = None
        for step, wtype in enumerate(LADDER[p.ward_type]):
            if max_step is not None and step > max_step:
                break
            for ward in self.wards.values():
                if (ward.wtype != wtype or ward.free <= 0
                        or ward.name == exclude or ward.name not in dist):
                    continue
                cost = dist[ward.name] + step * LADDER_PENALTY + LOAD_PENALTY * ward.load
                if best is None or (cost, ward.name) < best[0]:
                    best = ((cost, ward.name), ward)
        return best[1] if best else None

    def _place(self, p: Patient, ward: Ward) -> None:
        dist, prev = self._shortest()
        ward.patients.add(p.pid)
        p.ward = ward.name
        p.route = self.graph.build_path(prev, ward.name)
        p.status = Status.EN_ROUTE
        p.arrive_at = self.now + dist[ward.name]
        p.discharge_at = p.arrive_at + TREATMENT_MIN[p.esi]
        if p.first_placed is None:
            p.first_placed = self.now
        self.discharges.push_or_update(p.pid, -p.discharge_at)
        self._assign_stack.append(p.pid)
        self._log(f"{p.pid} {p.name} -> {ward.name} via {'>'.join(p.route)} "
                  f"(arrives t={p.arrive_at:.0f})")

    def _release(self, p: Patient) -> None:
        if p.ward is not None:
            self.wards[p.ward].patients.discard(p.pid)
        if p.pid in self.discharges:
            self.discharges.remove(p.pid)
        p.ward, p.route = None, []

    def _requeue(self, p: Patient) -> None:
        self._release(p)
        p.status = Status.WAITING
        self.waiting.push_or_update(p.pid, self._priority(p))

    def _preempt(self, p: Patient) -> bool:
        """ESI-1 patient without a bed of the right type: transfer a stable (ESI>=3)
        occupant of that ward type to another ward."""
        dist, _ = self._shortest()
        victim: Optional[Tuple[Patient, Ward]] = None
        for ward in self.wards.values():
            if ward.wtype != p.ward_type or ward.name not in dist:
                continue
            for qid in ward.patients:
                q = self.patients[qid]
                if q.esi >= 3 and (victim is None or
                                   (q.esi, q.arrival) > (victim[0].esi, victim[0].arrival)):
                    victim = (q, ward)
        if victim is None:
            return False
        q, ward = victim
        alt = self._best_ward(q, exclude=ward.name)
        if alt is None:
            return False
        self._release(q)
        self._place(q, alt)
        q.transfers += 1
        self._log(f"PREEMPT: {q.pid} {q.name} moved {ward.name} -> {alt.name} for {p.pid}")
        return True

    def _update_statuses(self) -> None:
        for ward in self.wards.values():
            for pid in ward.patients:
                p = self.patients[pid]
                if p.status == Status.EN_ROUTE and self.now >= p.arrive_at:
                    p.status = Status.TREATING

    def _log(self, message: str) -> None:
        self.log.append(f"[t={self.now:5.0f}] {message}")
