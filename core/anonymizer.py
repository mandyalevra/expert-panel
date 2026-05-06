"""Local-only PII anonymization for interview transcripts.

Anonymization MUST run before any API call in interview mode. We use
spaCy's en_core_web_sm pipeline for entity detection — no LLM, no
network. The original-to-pseudonym mapping is the de-anonymization key
and is treated as sensitive: callers persist it locally only.

Behavior:
- PERSON entities → Expert_A, Expert_B, ... (grouped: "Dr. Chen" and
  "Sarah Chen" resolve to the same Expert if they share a non-title
  token).
- ORG entities — checked against a public-institution allow-list of
  common US agencies, multilateral bodies, and other public entities.
  Allowed → kept verbatim. Otherwise → Organization_A, Organization_B...
- Personal email addresses and phone numbers are also redacted.
- Mapping is returned alongside the redacted text; never logged here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Iterable

import spacy
from spacy.language import Language

# US federal agencies, departments, multilateral and other public bodies
# we keep verbatim. Match is case-insensitive substring against the
# entity surface form.
PUBLIC_INSTITUTIONS_ALLOWLIST: tuple[str, ...] = (
    "department of energy", "doe",
    "department of defense", "dod", "pentagon",
    "department of state", "state department",
    "department of commerce", "doc",
    "department of homeland security", "dhs",
    "department of justice", "doj",
    "department of the interior", "doi",
    "department of transportation", "dot",
    "department of the treasury", "treasury",
    "department of veterans affairs",
    "department of agriculture", "usda",
    "department of education",
    "department of health and human services", "hhs",
    "department of housing and urban development", "hud",
    "department of labor",
    "white house", "executive office of the president",
    "national security council", "nsc",
    "office of management and budget", "omb",
    "office of science and technology policy", "ostp",
    "national economic council", "nec",
    "council of economic advisers",
    "office of the director of national intelligence", "odni",
    "central intelligence agency", "cia",
    "federal bureau of investigation", "fbi",
    "national security agency", "nsa",
    "defense intelligence agency", "dia",
    "national reconnaissance office", "nro",
    "national geospatial-intelligence agency", "nga",
    "nasa",
    "nuclear regulatory commission", "nrc",
    "environmental protection agency", "epa",
    "u.s. geological survey", "usgs",
    "national oceanic and atmospheric administration", "noaa",
    "national institutes of health", "nih",
    "national science foundation", "nsf",
    "centers for disease control and prevention", "cdc",
    "food and drug administration", "fda",
    "federal trade commission", "ftc",
    "federal communications commission", "fcc",
    "securities and exchange commission", "sec",
    "consumer financial protection bureau", "cfpb",
    "internal revenue service", "irs",
    "general services administration", "gsa",
    "government accountability office", "gao",
    "congressional budget office", "cbo",
    "congress", "senate", "house of representatives", "u.s. senate", "u.s. house",
    "supreme court",
    "tennessee valley authority", "tva",
    "argonne national laboratory", "idaho national laboratory",
    "oak ridge national laboratory", "lawrence livermore national laboratory",
    "los alamos national laboratory", "sandia national laboratories",
    "pacific northwest national laboratory", "national renewable energy laboratory",
    "european union", "european commission",
    "united nations", "un security council",
    "international atomic energy agency", "iaea",
    "world bank", "international monetary fund", "imf",
    "world trade organization", "wto",
    "north atlantic treaty organization", "nato",
    "organisation for economic co-operation and development", "oecd",
)

_TITLE_TOKENS = {
    "dr", "dr.", "prof", "prof.", "professor",
    "mr", "mr.", "mrs", "mrs.", "ms", "ms.",
    "sir", "madam", "madame", "miss",
}

# Letter labels A..Z, AA..ZZ for >26 entities.
def _letter_label(i: int) -> str:
    if i < 26:
        return chr(ord("A") + i)
    return chr(ord("A") + (i // 26) - 1) + chr(ord("A") + (i % 26))


@dataclass
class AnonymizationMap:
    persons: dict[str, str] = field(default_factory=dict)         # surface form -> Expert_X
    organizations: dict[str, str] = field(default_factory=dict)   # surface form -> Organization_X
    preserved: list[str] = field(default_factory=list)            # public institutions left in
    redacted_emails: list[str] = field(default_factory=list)
    redacted_phones: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "persons": self.persons,
            "organizations": self.organizations,
            "preserved": self.preserved,
            "redacted_emails": self.redacted_emails,
            "redacted_phones": self.redacted_phones,
        }


@lru_cache(maxsize=1)
def _nlp() -> Language:
    return spacy.load("en_core_web_sm")


def _is_public_institution(name: str) -> bool:
    n = re.sub(r"^(the\s+)", "", name.strip().lower())
    return any(n == allowed or n.startswith(allowed + " ") or allowed == n.rstrip(".")
               for allowed in PUBLIC_INSTITUTIONS_ALLOWLIST) or n in PUBLIC_INSTITUTIONS_ALLOWLIST


def _strip_title_prefix(name: str) -> str:
    parts = name.split()
    while parts and parts[0].lower().rstrip(".") in {t.rstrip(".") for t in _TITLE_TOKENS}:
        parts = parts[1:]
    return " ".join(parts)


def _person_tokens(name: str) -> set[str]:
    bare = _strip_title_prefix(name).lower()
    return {tok.strip(".,") for tok in bare.split() if tok.strip(".,")}


def _group_persons(names: Iterable[str]) -> list[list[str]]:
    """Cluster person surface forms that share any non-title token."""
    groups: list[dict] = []  # each: {"tokens": set, "names": list}
    for name in names:
        tokens = _person_tokens(name)
        if not tokens:
            continue
        merged = False
        for g in groups:
            if g["tokens"] & tokens:
                g["tokens"] |= tokens
                g["names"].append(name)
                merged = True
                break
        if not merged:
            groups.append({"tokens": set(tokens), "names": [name]})
    return [g["names"] for g in groups]


def _group_orgs(names: Iterable[str]) -> list[list[str]]:
    """Cluster org surface forms that are case-insensitive duplicates."""
    by_lower: dict[str, list[str]] = {}
    for name in names:
        key = re.sub(r"^(the\s+)", "", name.strip().lower())
        by_lower.setdefault(key, []).append(name)
    return list(by_lower.values())


_EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}(?!\d)"
)


def anonymize(
    text: str,
    *,
    starting_expert_index: int = 0,
    starting_org_index: int = 0,
) -> tuple[str, AnonymizationMap]:
    """Anonymize a single document.

    starting_*_index: pass the running counter when anonymizing multiple
    interviews so Expert_A/B/C are unique across the whole corpus.
    """
    nlp = _nlp()
    doc = nlp(text)

    person_surface = [e.text for e in doc.ents if e.label_ == "PERSON"]
    org_surface = [e.text for e in doc.ents if e.label_ == "ORG"]

    mapping = AnonymizationMap()

    # ORG: split allowed vs not, then cluster the not-allowed.
    not_allowed_orgs: list[str] = []
    for org in org_surface:
        if _is_public_institution(org):
            if org not in mapping.preserved:
                mapping.preserved.append(org)
        else:
            not_allowed_orgs.append(org)

    org_groups = _group_orgs(not_allowed_orgs)
    for i, group in enumerate(org_groups):
        label = f"Organization_{_letter_label(starting_org_index + i)}"
        for name in group:
            mapping.organizations[name] = label

    # PERSON: cluster, then assign Expert_X.
    person_groups = _group_persons(person_surface)
    for i, group in enumerate(person_groups):
        label = f"Expert_{_letter_label(starting_expert_index + i)}"
        for name in group:
            mapping.persons[name] = label

    # Email and phone redaction (regex, no NER needed).
    for m in _EMAIL_RE.finditer(text):
        if m.group(0) not in mapping.redacted_emails:
            mapping.redacted_emails.append(m.group(0))
    for m in _PHONE_RE.finditer(text):
        if m.group(0) not in mapping.redacted_phones:
            mapping.redacted_phones.append(m.group(0))

    # Replace longest first so substrings don't get partially replaced.
    redacted = text
    replacements: list[tuple[str, str]] = []
    replacements.extend(mapping.persons.items())
    replacements.extend(mapping.organizations.items())
    replacements.sort(key=lambda x: len(x[0]), reverse=True)
    for surface, label in replacements:
        redacted = re.sub(rf"\b{re.escape(surface)}\b", label, redacted)

    redacted = _EMAIL_RE.sub("[REDACTED_EMAIL]", redacted)
    redacted = _PHONE_RE.sub("[REDACTED_PHONE]", redacted)

    return redacted, mapping


def anonymize_corpus(
    documents: list[str],
) -> tuple[list[str], list[AnonymizationMap], AnonymizationMap]:
    """Anonymize multiple documents with shared, monotonically-increasing IDs.

    Returns (redacted_docs, per_doc_maps, combined_map).
    """
    redacted_docs: list[str] = []
    per_doc: list[AnonymizationMap] = []
    combined = AnonymizationMap()

    expert_idx = 0
    org_idx = 0
    for text in documents:
        redacted, m = anonymize(
            text,
            starting_expert_index=expert_idx,
            starting_org_index=org_idx,
        )
        redacted_docs.append(redacted)
        per_doc.append(m)

        for orig, label in m.persons.items():
            combined.persons.setdefault(orig, label)
        for orig, label in m.organizations.items():
            combined.organizations.setdefault(orig, label)
        for inst in m.preserved:
            if inst not in combined.preserved:
                combined.preserved.append(inst)
        combined.redacted_emails.extend(m.redacted_emails)
        combined.redacted_phones.extend(m.redacted_phones)

        # Advance counters by groups added in this doc.
        expert_idx += len({lbl for lbl in m.persons.values()})
        org_idx += len({lbl for lbl in m.organizations.values()})

    return redacted_docs, per_doc, combined
