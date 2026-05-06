"""Interview Synthesizer mode — bulk synthesis of expert interviews.

Pipeline (per spec, safety order is non-negotiable):
1. ANONYMIZE all interview files locally before any API call.
2. For each anonymized interview, extract structured claims by category
   (categories defined by the user upfront).
3. Aggregate claims across interviews into clusters with consensus tier:
   consensus (3+ experts), majority (2), minority (1), contested.
4. Generate executive summary.
5. Faithfulness pass: every synthesized cluster must trace to ≥1 quote
   from at least one anonymized interview.

The original-to-pseudonym mapping never leaves the host machine.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from anthropic import APIStatusError, Anthropic, RateLimitError
from dotenv import load_dotenv
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from agents.base import _extract_json
from core.anonymizer import AnonymizationMap, anonymize_corpus
from evals.faithfulness import check_claim

load_dotenv(override=True)

MODEL = "claude-sonnet-4-5"

DEFAULT_CATEGORIES = (
    "policy_barriers",
    "technical_feasibility",
    "market_dynamics",
    "geopolitical_risk",
)

EXTRACTION_SYSTEM = """\
You are extracting structured factual claims from a single anonymized expert \
interview. The interviewee is identified only as their pseudonym (e.g. \
'Expert_A'); never invent or restore real names.

For each provided category, extract claims that the interviewee actually \
asserts in this transcript. Each claim needs:
- claim_text: a concise restatement of the assertion
- quote: a verbatim substring of the interview supporting the claim
- confidence: high | medium | low — the interviewee's apparent confidence
- category: one of the provided categories

Rules:
- Use ONLY the provided transcript. If a category has no claims, return [].
- The 'quote' field must be a verbatim substring of the transcript. Do not paraphrase.
- Do not invent attributions, dates, or numbers not present in the transcript.

Return ONLY this JSON object:
{
  "expert_id": "<the provided pseudonym>",
  "claims": [
    {
      "category": "<category>",
      "claim_text": "<concise claim>",
      "quote": "<verbatim transcript substring>",
      "confidence": "high" | "medium" | "low"
    }
  ]
}"""


AGGREGATION_SYSTEM = """\
You are aggregating claims from multiple anonymized expert interviews into a \
synthesis briefing.

Given claims tagged by expert_id and category, produce clusters of related \
claims within each category. For each cluster, assign a consensus level:
- consensus: 3 or more experts assert this (or substantively the same point)
- majority: 2 experts assert this
- minority: only 1 expert asserts this
- contested: experts directly contradict on the underlying fact

Rules:
- A cluster is a set of claims that make substantively the same assertion or \
directly contradict on the same fact.
- For 'contested' clusters, include the conflicting claims and identify which \
experts are on each side.
- Synthesize the cluster's content faithfully — do not add facts not present \
in any of the underlying claims.
- supporting_quotes must each be one of the verbatim quotes from the input.
- Preserve disagreement; do not smooth it over.

Return ONLY this JSON object:
{
  "categories": {
    "<category_name>": [
      {
        "synthesized_claim": "<concise synthesized point>",
        "consensus_level": "consensus" | "majority" | "minority" | "contested",
        "supporting_experts": ["Expert_A", "Expert_B", ...],
        "supporting_quotes": ["<verbatim quote>", ...],
        "notes": "<for 'contested' clusters: describe the disagreement>"
      }
    ]
  }
}"""


SUMMARY_SYSTEM = """\
You are writing a 3-sentence executive summary of an interview synthesis for \
a senior decision-maker. Summarize what the experts agree on, what they \
contest, and the most important uncertainty. Use only material in the \
provided synthesis. Return ONLY the summary text, no JSON, no headers."""


@dataclass
class ExtractedClaim:
    expert_id: str
    category: str
    claim_text: str
    quote: str
    confidence: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SynthesizedCluster:
    category: str
    synthesized_claim: str
    consensus_level: str  # consensus | majority | minority | contested
    supporting_experts: list[str]
    supporting_quotes: list[str]
    notes: str = ""
    faithful: bool | None = None
    faithfulness_reasoning: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _client() -> Anthropic:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY missing. Add it to .env.")
    return Anthropic(api_key=api_key)


@retry(
    retry=retry_if_exception_type((RateLimitError, APIStatusError)),
    wait=wait_exponential(multiplier=2, min=4, max=60),
    stop=stop_after_attempt(6),
    reraise=True,
)
def _llm_json_call(system: str, user_block: str, *, max_tokens: int = 3000) -> str:
    client = _client()
    msg = client.messages.create(
        model=MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user_block}],
    )
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


def _extract_claims_one(
    expert_id: str,
    transcript: str,
    categories: tuple[str, ...],
) -> list[ExtractedClaim]:
    user_block = (
        f"Pseudonym: {expert_id}\n"
        f"Categories: {list(categories)}\n\n"
        f"Anonymized interview transcript:\n---\n{transcript}\n---"
    )
    raw = _llm_json_call(EXTRACTION_SYSTEM, user_block, max_tokens=3000)
    data = _extract_json(raw)
    out: list[ExtractedClaim] = []
    for c in data.get("claims", []):
        out.append(
            ExtractedClaim(
                expert_id=data.get("expert_id", expert_id),
                category=c.get("category", ""),
                claim_text=c.get("claim_text", ""),
                quote=c.get("quote", ""),
                confidence=c.get("confidence", "low"),
            )
        )
    return out


async def _extract_all_async(
    transcripts: list[tuple[str, str]],
    categories: tuple[str, ...],
    *,
    max_concurrency: int = 3,
) -> list[ExtractedClaim]:
    sem = asyncio.Semaphore(max_concurrency)

    async def _one(expert_id: str, transcript: str) -> list[ExtractedClaim]:
        async with sem:
            return await asyncio.to_thread(
                _extract_claims_one, expert_id, transcript, categories
            )

    results = await asyncio.gather(
        *[_one(expert_id, t) for expert_id, t in transcripts]
    )
    flat: list[ExtractedClaim] = []
    for batch in results:
        flat.extend(batch)
    return flat


def _aggregate(
    claims: list[ExtractedClaim],
    categories: tuple[str, ...],
) -> list[SynthesizedCluster]:
    payload = {
        "categories": list(categories),
        "claims": [c.to_dict() for c in claims],
    }
    raw = _llm_json_call(
        AGGREGATION_SYSTEM,
        "Aggregate the following extracted claims:\n\n" + json.dumps(payload, indent=2),
        max_tokens=4000,
    )
    data = _extract_json(raw)
    clusters: list[SynthesizedCluster] = []
    for cat, items in data.get("categories", {}).items():
        for item in items:
            clusters.append(
                SynthesizedCluster(
                    category=cat,
                    synthesized_claim=item.get("synthesized_claim", ""),
                    consensus_level=item.get("consensus_level", "minority"),
                    supporting_experts=item.get("supporting_experts", []),
                    supporting_quotes=item.get("supporting_quotes", []),
                    notes=item.get("notes", ""),
                )
            )
    return clusters


def _exec_summary(clusters: list[SynthesizedCluster]) -> str:
    payload = [c.to_dict() for c in clusters]
    raw = _llm_json_call(
        SUMMARY_SYSTEM,
        "Synthesis clusters:\n\n" + json.dumps(payload, indent=2),
        max_tokens=600,
    )
    return raw.strip().strip("`").strip()


async def _faithfulness_pass_async(
    clusters: list[SynthesizedCluster],
    redacted_corpus: str,
    *,
    max_concurrency: int = 3,
) -> None:
    """Verify each cluster's synthesized_claim has at least one supporting quote
    that appears verbatim in the corpus, and that the source corpus actually
    supports the synthesized claim."""
    sem = asyncio.Semaphore(max_concurrency)

    async def _one(cluster: SynthesizedCluster) -> None:
        # Cheap first check: at least one supporting quote must be a verbatim
        # substring of the redacted corpus (no LLM call needed).
        verbatim_ok = any(q.strip() and q.strip() in redacted_corpus
                          for q in cluster.supporting_quotes)
        if not verbatim_ok:
            cluster.faithful = False
            cluster.faithfulness_reasoning = (
                "No supporting_quote appears verbatim in the anonymized corpus."
            )
            return
        # Stricter LLM-judge check on the synthesized claim itself.
        async with sem:
            joined_quotes = " | ".join(
                q for q in cluster.supporting_quotes if q.strip()
            )
            res = await asyncio.to_thread(
                check_claim,
                cluster.synthesized_claim,
                joined_quotes,
                redacted_corpus,
            )
        cluster.faithful = res.faithful
        cluster.faithfulness_reasoning = res.reasoning

    await asyncio.gather(*[_one(c) for c in clusters])


# ----------------------------------------------------------------------
# Public entry point
# ----------------------------------------------------------------------

@dataclass
class InterviewSynthesis:
    categories: tuple[str, ...]
    expert_ids: list[str]
    extracted_claims: list[ExtractedClaim]
    clusters: list[SynthesizedCluster]
    executive_summary: str
    redacted_corpus: str
    combined_map: AnonymizationMap
    per_doc_maps: list[AnonymizationMap]
    source_files: list[str]

    def faithfulness_rate(self) -> float:
        graded = [c for c in self.clusters if c.faithful is not None]
        if not graded:
            return 0.0
        return round(sum(1 for c in graded if c.faithful) / len(graded), 3)

    def to_dict(self, *, include_map: bool = False) -> dict[str, Any]:
        out = {
            "categories": list(self.categories),
            "expert_ids": self.expert_ids,
            "extracted_claims": [c.to_dict() for c in self.extracted_claims],
            "clusters": [c.to_dict() for c in self.clusters],
            "executive_summary": self.executive_summary,
            "source_files": self.source_files,
            "faithfulness_rate": self.faithfulness_rate(),
        }
        if include_map:
            # The de-anonymization key. Caller decides whether to persist this.
            out["anonymization_map"] = self.combined_map.to_dict()
        return out


def _read_interview(path: str) -> str:
    p = Path(path)
    if p.suffix.lower() == ".pdf":
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            return "\n\n".join((page.extract_text() or "") for page in pdf.pages)
    return p.read_text(encoding="utf-8")


async def run_async(
    file_paths: list[str],
    *,
    categories: tuple[str, ...] = DEFAULT_CATEGORIES,
    anonymize: bool = True,
    verbose: bool = True,
) -> InterviewSynthesis:
    if not file_paths:
        raise ValueError("interview_mode.run requires at least one file")

    raw_docs = [_read_interview(p) for p in file_paths]

    # SAFETY: anonymize before any API call. anonymize=False is supported only
    # for an explicit user opt-out (toggle off in UI); default stays on.
    if anonymize:
        redacted_docs, per_doc_maps, combined = anonymize_corpus(raw_docs)
    else:
        redacted_docs = raw_docs
        per_doc_maps = [AnonymizationMap() for _ in raw_docs]
        combined = AnonymizationMap()

    expert_ids: list[str] = []
    for m in per_doc_maps:
        # First Expert_X label assigned per file (in order of appearance).
        labels = list({label for label in m.persons.values()})
        labels.sort()
        expert_ids.append(labels[0] if labels else f"Expert_unknown_{len(expert_ids)}")

    if verbose:
        print(f"Anonymized {len(file_paths)} interviews "
              f"({sum(len(m.persons) for m in per_doc_maps)} person mentions, "
              f"{sum(len(m.organizations) for m in per_doc_maps)} private-org mentions, "
              f"{sum(len(m.preserved) for m in per_doc_maps)} public-institution mentions preserved)")
        for i, fp in enumerate(file_paths):
            print(f"  {os.path.basename(fp)} → primary expert: {expert_ids[i]}")
        print()

    transcripts = list(zip(expert_ids, redacted_docs))

    if verbose:
        print(f"Extracting claims across {len(categories)} categories: {list(categories)}")
    extracted = await _extract_all_async(transcripts, categories)
    if verbose:
        print(f"  → {len(extracted)} total claims extracted across all interviews")

    if verbose:
        print("\nAggregating claims into consensus/majority/minority/contested clusters...")
    clusters = _aggregate(extracted, categories)
    if verbose:
        by_level = {}
        for c in clusters:
            by_level[c.consensus_level] = by_level.get(c.consensus_level, 0) + 1
        print(f"  → {len(clusters)} clusters: {by_level}")

    redacted_corpus = "\n\n".join(redacted_docs)

    if verbose:
        print("\nFaithfulness pass on synthesized clusters...")
    await _faithfulness_pass_async(clusters, redacted_corpus)

    if verbose:
        print("\nGenerating executive summary...")
    summary = _exec_summary(clusters)

    return InterviewSynthesis(
        categories=tuple(categories),
        expert_ids=expert_ids,
        extracted_claims=extracted,
        clusters=clusters,
        executive_summary=summary,
        redacted_corpus=redacted_corpus,
        combined_map=combined,
        per_doc_maps=per_doc_maps,
        source_files=list(file_paths),
    )


def run_sync(file_paths: list[str], **kwargs: Any) -> InterviewSynthesis:
    return asyncio.run(run_async(file_paths, **kwargs))


def save_anonymization_map(synthesis: InterviewSynthesis, *, out_dir: str) -> str:
    """Persist the de-anonymization key locally only.

    The map is sensitive — it's the inverse function for restoring real
    identities. Caller is responsible for keeping the directory off any
    API/upload path. Path is returned so the UI can show it.
    """
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "anonymization_map.json")
    with open(path, "w") as f:
        json.dump(
            {
                "WARNING": "This file contains the de-anonymization mapping. Store locally only. Never transmit.",
                "source_files": synthesis.source_files,
                "combined_map": synthesis.combined_map.to_dict(),
                "per_doc_maps": [m.to_dict() for m in synthesis.per_doc_maps],
            },
            f,
            indent=2,
        )
    return path
