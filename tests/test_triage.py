import random
import unittest

from triage import Status, TriageEngine, WardType, default_hospital
from triage.graph import HospitalGraph
from triage.heap import IndexedMaxHeap
from triage.lexicon import build_default_lexicon


def make_engine():
    graph, wards = default_hospital()
    return TriageEngine(graph, wards)


class HeapTests(unittest.TestCase):
    def test_matches_sorted_order(self):
        rnd = random.Random(1)
        heap, ref = IndexedMaxHeap(), {}
        for i in range(300):
            heap.push(i, rnd.random())
            ref[i] = heap.priority_of(i)
        for k in rnd.sample(range(300), 100):          # updates
            ref[k] = rnd.random()
            heap.update(k, ref[k])
        for k in rnd.sample(range(300), 50):           # removals
            heap.remove(k)
            del ref[k]
        out = [heap.pop() for _ in range(len(heap))]
        self.assertEqual([k for k, _ in out],
                         [k for k, _ in sorted(ref.items(), key=lambda kv: -kv[1])])

    def test_fifo_on_ties(self):
        heap = IndexedMaxHeap()
        for k in "abc":
            heap.push(k, 1)
        self.assertEqual([heap.pop()[0] for _ in range(3)], ["a", "b", "c"])


class TrieTests(unittest.TestCase):
    def test_longest_match_and_autocomplete(self):
        trie = build_default_lexicon()
        found = [s.phrase for s in trie.find_symptoms("Severe BLEEDING, high fever + cough!")]
        self.assertEqual(found, ["severe bleeding", "high fever", "cough"])
        self.assertIn("chest pain", trie.autocomplete("ch"))
        self.assertEqual(trie.find_symptoms("feverish"), [])   # no partial words


class GraphTests(unittest.TestCase):
    def test_dijkstra_block_and_reachable(self):
        g = HospitalGraph()
        g.add_edge("A", "B", 1); g.add_edge("B", "C", 1); g.add_edge("A", "C", 5)
        dist, prev = g.dijkstra("A")
        self.assertEqual(dist["C"], 2)
        self.assertEqual(g.build_path(prev, "C"), ["A", "B", "C"])
        g.block("B", "C")
        dist, _ = g.dijkstra("A")
        self.assertEqual(dist["C"], 5)
        g.block("A", "C")
        self.assertEqual(g.reachable("A"), {"A", "B"})
        with self.assertRaises(KeyError):
            g.block("A", "Z")


class EngineTests(unittest.TestCase):
    def test_assessment_rules(self):
        eng = make_engine()
        self.assertEqual(eng.register("a", 30, "headache").esi, 5)
        self.assertEqual(eng.register("b", 30, "stroke").ward_type, WardType.ICU)
        self.assertEqual(eng.register("c", 8, "cough").ward_type, WardType.PEDIATRIC)
        self.assertEqual(eng.register("d", 30, "covid").ward_type, WardType.ISOLATION)

    def test_priority_order_when_beds_are_scarce(self):
        eng = make_engine()
        for i in range(2):                               # fill isolation
            eng.register(f"iso{i}", 30, "measles")
        low = eng.register("low", 30, "covid")           # waits
        high = eng.register("high", 30, "covid and cardiac arrest")
        self.assertEqual(eng.waiting.peek()[0], high.pid)
        self.assertEqual(low.status, Status.WAITING)

    def test_isolation_never_mixed_and_discharge_frees_bed(self):
        eng = make_engine()
        patients = [eng.register(f"n{i}", 30, "covid") for i in range(3)]
        self.assertEqual(patients[2].status, Status.WAITING)
        eng.advance(500)
        self.assertEqual(patients[2].ward, "ISO")
        self.assertTrue(all(p.ward == "ISO" for p in patients))

    def test_preemption_for_esi1(self):
        eng = make_engine()
        for i in range(5):            # 2 fill SURG, 3 spill into ICU (general still free)
            eng.register(f"s{i}", 30, "fracture")
        self.assertEqual(sum(p.ward == "ICU" for p in eng.patients.values()), 3)
        crit = eng.register("crit", 30, "cardiac arrest")
        self.assertIsNotNone(crit.ward)
        self.assertEqual(crit.ward, "ICU")
        moved = [p for p in eng.patients.values() if p.transfers]
        self.assertEqual(len(moved), 1)
        self.assertEqual(moved[0].ward[:3], "GEN")

    def test_full_hospital_keeps_patient_waiting(self):
        eng = make_engine()
        for i in range(8):
            eng.register(f"g{i}", 30, "fever and vomiting")
        for i in range(5):
            eng.register(f"s{i}", 30, "fracture")
        crit = eng.register("crit", 30, "cardiac arrest")
        self.assertEqual(crit.status, Status.WAITING)   # nowhere to move anyone
        eng.advance(400)
        self.assertIsNotNone(crit.ward)

    def test_corridor_closure_reroutes(self):
        eng = make_engine()
        kid = eng.register("kid", 5, "cough")
        self.assertEqual(kid.route, ["TRIAGE", "HUB", "LIFT", "PED"])
        rerouted, _ = eng.close_corridor("HUB", "LIFT")
        self.assertIn(kid.pid, rerouted)
        self.assertEqual(kid.route, ["TRIAGE", "HUB", "GEN2", "GEN1", "LIFT", "PED"])

    def test_unreachable_ward_requeues(self):
        eng = make_engine()
        eng.register("iso", 30, "covid")
        eng.close_corridor("GEN2", "ISO")
        iso = eng.patients["P001"]
        self.assertEqual(iso.status, Status.WAITING)
        eng.open_corridor("GEN2", "ISO")
        self.assertEqual(iso.ward, "ISO")

    def test_escalate_and_undo(self):
        eng = make_engine()
        for i in range(2):
            eng.register(f"i{i}", 30, "measles")
        waiting = eng.register("w", 30, "covid")
        eng.escalate(waiting.pid, 1)
        self.assertEqual(waiting.esi, 1)
        last = eng.register("x", 30, "rash")
        undone = eng.undo_last_assignment()
        self.assertEqual(undone.pid, last.pid)
        self.assertEqual(undone.status, Status.WAITING)


if __name__ == "__main__":
    unittest.main()
