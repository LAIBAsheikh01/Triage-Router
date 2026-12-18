"""Default symptom dictionary: (phrase, severity 1-5, tag)."""
from .trie import SymptomTrie

SYMPTOMS = [
    # life threatening
    ("cardiac arrest", 5, "critical"), ("not breathing", 5, "critical"),
    ("unconscious", 5, "critical"), ("stroke", 5, "critical"),
    ("severe bleeding", 5, "surgical"),
    # serious
    ("chest pain", 4, "critical"), ("difficulty breathing", 4, "critical"),
    ("seizure", 4, "critical"), ("head injury", 4, "critical"),
    ("allergic reaction", 4, "critical"), ("appendicitis", 4, "surgical"),
    # moderate
    ("fracture", 3, "surgical"), ("broken arm", 3, "surgical"),
    ("burn", 3, "surgical"), ("abdominal pain", 3, "general"),
    ("high fever", 3, "general"), ("covid", 3, "infectious"),
    ("tuberculosis", 3, "infectious"), ("measles", 3, "infectious"),
    # mild
    ("fever", 2, "general"), ("vomiting", 2, "general"),
    ("diarrhea", 2, "general"), ("stomach pain", 2, "general"),
    ("headache", 1, "general"), ("cough", 1, "general"),
    ("sore throat", 1, "general"), ("rash", 1, "general"),
    ("sprain", 1, "general"), ("cut", 1, "general"),
]


def build_default_lexicon() -> SymptomTrie:
    trie = SymptomTrie()
    for phrase, severity, tag in SYMPTOMS:
        trie.insert(phrase, severity, tag)
    return trie
