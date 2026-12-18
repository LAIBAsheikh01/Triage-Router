"""Default hospital layout (nodes = places, edge weight = walking minutes)."""
from typing import Dict, Tuple

from .graph import HospitalGraph
from .models import Ward, WardType

CORRIDORS = [
    ("TRIAGE", "HUB", 2), ("HUB", "ICU", 3), ("HUB", "SURG", 4),
    ("ICU", "SURG", 2), ("HUB", "LIFT", 2), ("LIFT", "PED", 3),
    ("LIFT", "GEN1", 4), ("GEN1", "GEN2", 2), ("HUB", "GEN2", 5),
    ("GEN2", "ISO", 3),
]


def default_hospital() -> Tuple[HospitalGraph, Dict[str, Ward]]:
    graph = HospitalGraph()
    for u, v, w in CORRIDORS:
        graph.add_edge(u, v, w)
    wards = {w.name: w for w in [
        Ward("ICU", WardType.ICU, 3),
        Ward("SURG", WardType.SURGERY, 2),
        Ward("PED", WardType.PEDIATRIC, 3),
        Ward("GEN1", WardType.GENERAL, 4),
        Ward("GEN2", WardType.GENERAL, 4),
        Ward("ISO", WardType.ISOLATION, 2),
    ]}
    return graph, wards
