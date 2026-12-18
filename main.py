"""Dynamic Emergency Triage and Ward Router - demo + interactive console.

    python main.py            -> scripted demo
    python main.py interactive
"""
import sys

from triage import TriageEngine, default_hospital


def build_engine() -> TriageEngine:
    graph, wards = default_hospital()
    return TriageEngine(graph, wards)


def show(eng, name, age, text):
    p = eng.register(name, age, text)
    print(f"{p.pid} {name:<7} ESI{p.esi} needs {p.ward_type.value:<9} -> {p.ward or 'WAITING'}   {p.symptoms}")
    return p


def demo() -> None:
    eng = build_engine()
    print("--- Wave 1: first arrivals ---")
    show(eng, "Ali", 67, "severe chest pain and difficulty breathing")
    show(eng, "Sara", 4, "high fever and cough")
    show(eng, "Bilal", 30, "fracture in leg")
    show(eng, "Imran", 41, "burn on arm")
    show(eng, "Nida", 22, "broken arm")            # SURG is full -> spills into ICU
    show(eng, "Hina", 25, "headache")
    show(eng, "Zara", 9, "covid with cough and fever")
    print(eng.report())

    eng.advance(15)
    print("\n--- Wave 2: ICU full, isolation full, cardiac arrest arrives ---")
    show(eng, "Usman", 80, "unconscious after fall")
    show(eng, "Ayesha", 33, "cardiac arrest")      # ESI1 -> bumps stable Nida out of ICU
    show(eng, "Rashid", 28, "tuberculosis")
    show(eng, "Mina", 31, "measles")               # isolation full -> waits
    print(eng.report())

    print("\n--- Hina (headache) gets worse: escalate ESI 5 -> 2 ---")
    p = eng.escalate("P006", 2)
    print(f"{p.pid} {p.name}: ESI{p.esi}, ward={p.ward}")

    print("\n--- Corridor HUB-LIFT collapses while patients are walking ---")
    show(eng, "Fahad", 40, "vomiting and sprain")
    rerouted, requeued = eng.close_corridor("HUB", "LIFT")
    print("rerouted:", rerouted, "requeued:", requeued)
    print("Route to PED now:", eng.route_to("PED"))

    eng.advance(100)
    print("\n--- t=115: Mina has been waiting for an isolation bed ---")
    print(eng.report())

    eng.open_corridor("HUB", "LIFT")
    eng.advance(700)
    print("\n--- End of simulation ---")
    print(eng.report())
    print("stats:", eng.stats())
    print("\nImportant events:")
    for line in eng.log:
        if any(k in line for k in ("PREEMPT", "CLOSED", "ESI 5", "Mina")):
            print(" ", line)


HELP = """commands:
  add <name> | <age> | <complaint> [| infectious]
  tick <minutes>          advance clock
  status                  queue + wards
  route <ward>            shortest path from TRIAGE
  close <A> <B> / open <A> <B>   corridor
  escalate <pid> <esi>    patient got worse/better
  undo                    undo latest bed assignment
  suggest <prefix>        symptom autocomplete
  stats | log | help | quit"""


def interactive() -> None:
    eng = build_engine()
    print(HELP)
    while True:
        try:
            line = input("\ntriage> ").strip()
        except EOFError:
            break
        if not line:
            continue
        cmd, _, rest = line.partition(" ")
        try:
            if cmd == "add":
                parts = [x.strip() for x in rest.split("|")]
                p = eng.register(parts[0], int(parts[1]), parts[2],
                                 infectious=len(parts) > 3 and parts[3] == "infectious")
                print(f"{p.pid}: ESI{p.esi}, needs {p.ward_type.value}, "
                      f"status={p.status.value}, ward={p.ward}, route={'>'.join(p.route)}")
            elif cmd == "tick":
                eng.advance(float(rest))
                print(eng.report())
            elif cmd == "status":
                print(eng.report())
            elif cmd == "route":
                print(eng.route_to(rest.strip().upper()) or "unreachable")
            elif cmd in ("close", "open"):
                a, b = rest.upper().split()
                if cmd == "close":
                    print("rerouted/requeued:", eng.close_corridor(a, b))
                else:
                    eng.open_corridor(a, b)
                    print("reopened")
            elif cmd == "escalate":
                pid, esi = rest.split()
                p = eng.escalate(pid.upper(), int(esi))
                print(f"{p.pid} now ESI{p.esi}, status={p.status.value}, ward={p.ward}")
            elif cmd == "undo":
                p = eng.undo_last_assignment()
                print(f"undone: {p.pid} {p.name}" if p else "nothing to undo")
            elif cmd == "suggest":
                print(eng.trie.autocomplete(rest))
            elif cmd == "stats":
                print(eng.stats())
            elif cmd == "log":
                print("\n".join(list(eng.log)[-15:]))
            elif cmd == "help":
                print(HELP)
            elif cmd in ("quit", "exit"):
                break
            else:
                print("unknown command, type 'help'")
        except (ValueError, IndexError, KeyError) as exc:
            print("error:", exc)


if __name__ == "__main__":
    interactive() if len(sys.argv) > 1 and sys.argv[1] == "interactive" else demo()
