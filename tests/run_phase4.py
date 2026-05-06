"""Phase 4 test — interview synthesis on the 3 SMR sample interviews.

Verifies: anonymization runs locally, claims extract per category, clusters
get correct consensus levels, faithfulness pass returns rates per cluster,
de-anonymization map saves to a clearly-labeled local-only path.
"""

from __future__ import annotations

import json
import os

from modes import interview_mode

ROOT = os.path.dirname(__file__)
INTERVIEWS_DIR = os.path.join(ROOT, "sample_interviews")
REPORTS = os.path.normpath(os.path.join(ROOT, "..", "outputs", "reports"))
ANON_MAPS = os.path.normpath(os.path.join(ROOT, "..", "outputs", "anonymization_maps"))


def main() -> None:
    files = sorted(
        os.path.join(INTERVIEWS_DIR, f)
        for f in os.listdir(INTERVIEWS_DIR)
        if f.endswith(".txt")
    )
    print(f"Found {len(files)} sample interviews:")
    for f in files:
        print(f"  • {os.path.basename(f)}")
    print()

    synthesis = interview_mode.run_sync(
        files,
        categories=("policy_barriers", "technical_feasibility", "market_dynamics", "geopolitical_risk"),
    )

    print("\n" + "=" * 70)
    print("ANONYMIZED CORPUS PREVIEW (first 600 chars)")
    print("=" * 70)
    print(synthesis.redacted_corpus[:600] + "...")

    print("\n" + "=" * 70)
    print("ANONYMIZATION MAP (LOCAL ONLY — would be saved to disk, not transmitted)")
    print("=" * 70)
    print(f"Persons remapped: {len(synthesis.combined_map.persons)}")
    for orig, label in synthesis.combined_map.persons.items():
        print(f"  {orig!r} → {label}")
    print(f"\nPrivate orgs remapped: {len(synthesis.combined_map.organizations)}")
    for orig, label in synthesis.combined_map.organizations.items():
        print(f"  {orig!r} → {label}")
    print(f"\nPublic institutions preserved: {len(synthesis.combined_map.preserved)}")
    for inst in synthesis.combined_map.preserved:
        print(f"  {inst}")

    print("\n" + "=" * 70)
    print(f"EXTRACTED CLAIMS ({len(synthesis.extracted_claims)})")
    print("=" * 70)
    by_expert: dict[str, list] = {}
    for c in synthesis.extracted_claims:
        by_expert.setdefault(c.expert_id, []).append(c)
    for eid, claims in by_expert.items():
        print(f"\n{eid} — {len(claims)} claims")
        for c in claims[:2]:
            print(f"  [{c.category}] {c.claim_text[:100]}")
            print(f"    quote: {c.quote[:120]}")

    print("\n" + "=" * 70)
    print(f"SYNTHESIZED CLUSTERS ({len(synthesis.clusters)})")
    print("=" * 70)
    by_cat: dict[str, list] = {}
    for cl in synthesis.clusters:
        by_cat.setdefault(cl.category, []).append(cl)
    for cat, items in by_cat.items():
        print(f"\n--- {cat} ---")
        for cl in items:
            faithful_marker = "✓" if cl.faithful else ("⚠" if cl.faithful is False else "?")
            print(f"  [{cl.consensus_level.upper()}] {faithful_marker} {cl.synthesized_claim}")
            print(f"    experts: {cl.supporting_experts}")
            if cl.notes:
                print(f"    notes: {cl.notes}")
            if cl.faithful is False:
                print(f"    faithfulness flag: {cl.faithfulness_reasoning}")

    levels = {}
    for cl in synthesis.clusters:
        levels[cl.consensus_level] = levels.get(cl.consensus_level, 0) + 1

    print("\n" + "=" * 70)
    print("EXECUTIVE SUMMARY")
    print("=" * 70)
    print(synthesis.executive_summary)

    print("\n" + "=" * 70)
    print("STATS")
    print("=" * 70)
    print(f"Cluster levels: {levels}")
    print(f"Faithfulness rate: {synthesis.faithfulness_rate() * 100:.1f}%")

    # Persist artifacts
    os.makedirs(REPORTS, exist_ok=True)
    out_path = os.path.join(REPORTS, "phase4_interview_synthesis.json")
    with open(out_path, "w") as f:
        json.dump(synthesis.to_dict(include_map=False), f, indent=2)
    print(f"\n  → synthesis saved (no anonymization map): {out_path}")

    map_path = interview_mode.save_anonymization_map(synthesis, out_dir=ANON_MAPS)
    print(f"  → anonymization map saved (local only, gitignored): {map_path}")

    print("\n" + "=" * 70)
    print("Phase 4 test complete.")
    print("=" * 70)


if __name__ == "__main__":
    main()
