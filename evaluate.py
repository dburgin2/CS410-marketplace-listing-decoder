"""Evaluate retrieval (P@5, nDCG@10) and attribute extraction on one benchmark split.

Only pairs whose query split and item split both equal --split are scored, and the
candidate pool is restricted to that split's 60 items before ranking (data/LABELING.md).
"""

import argparse
import math
from pathlib import Path

from attributes import extract_attributes
from data.make_label_sheet import read_rows
from data.make_labels import counts_for, facts, read_csv
from query import parse_query
from search import RANKERS, SearchEngine


DATA = Path(__file__).resolve().parent / "data"
RELEVANT = 2  # grade 2 or 3: every requirement confirmed. Grade 1 (unconfirmed) earns no gain.
TOLERANCE = {"price": 0.01}  # numeric match tolerance; dimensions use 0.5 inch


def precision_at(grades, k=5):
    """Share of the top k slots holding a relevant item; empty slots count as misses."""
    return sum(g >= RELEVANT for g in grades[:k]) / k


def ndcg_at(grades, judged, k=10):
    """nDCG with linear gain (grade 2 -> 2, grade 3 -> 3, grades 0-1 -> 0) and log2 discount."""
    def dcg(values):
        return sum((g if g >= RELEVANT else 0) / math.log2(rank + 2) for rank, g in enumerate(values[:k]))
    ideal = dcg(sorted(judged, reverse=True))
    return dcg(grades) / ideal if ideal else None


def violations_at(grades, k=5):
    """Share of the top k slots holding an item that is in the wrong category or breaks a requirement."""
    return sum(g == 0 for g in grades[:k]) / k


def run(engine, query, system, ranker):
    """Return ranked parent_asins for one system: bm25 (no filter), category (filter only) or rules."""
    if system == "rules":
        try:
            return [r["parent_asin"] for r in engine.search(query, 10, "rules", ranker)["results"]]
        except ValueError:
            return []
    results = engine.search(query, len(engine.rows), "bm25", ranker)["results"]
    if system == "category":
        try:
            category = parse_query(query)["category"]
        except ValueError:
            return []
        results = [r for r in results if not r["category"] or counts_for({**r, "also_counts_as": ""}, category)]
    return [r["parent_asin"] for r in results[:10]]


def retrieval(split, rows):
    queries = [q for q in read_csv(DATA / "queries.csv") if q["split"] == split]
    items = {r["parent_asin"] for r in read_csv(DATA / "benchmark_ids.csv") if r["split"] == split}
    grades = {}
    for label in read_csv(DATA / "relevance_labels.csv"):
        if label["split"] == split and label["parent_asin"] in items:
            grades.setdefault(label["query_id"], {})[label["parent_asin"]] = int(label["relevance"])
    scored = [q for q in queries if any(g >= RELEVANT for g in grades[q["query_id"]].values())]
    skipped = [q["query_id"] for q in queries if q not in scored]
    engine = SearchEngine([r for r in rows if r["parent_asin"] in items])
    print(f"Retrieval, {split}: {len(scored)} of {len(queries)} queries have a relevant candidate"
          f" among {len(engine.rows)} items" + (f" (no relevant item: {', '.join(skipped)})" if skipped else ""))
    print(f"{'system':<26}{'P@5':>7}{'nDCG@10':>9}{'Viol@5':>8}")
    for system in ("bm25", "category", "rules"):
        for ranker in RANKERS:
            p, n, v = [], [], []
            for q in scored:
                judged = grades[q["query_id"]]
                ranked = [judged[a] for a in run(engine, q["query"], system, ranker)]
                p.append(precision_at(ranked))
                n.append(ndcg_at(ranked, list(judged.values())))
                v.append(violations_at(ranked))
            name = {"bm25": "text only", "category": "+ category filter", "rules": "+ rules"}[system]
            print(f"{ranker + ' ' + name:<26}{sum(p) / len(p):>7.3f}{sum(n) / len(n):>9.3f}{sum(v) / len(v):>8.3f}")


def extraction(split, rows):
    """Compare extract_attributes with the facts derived from the manual item labels."""
    labeled = {r["parent_asin"]: r for r in read_csv(DATA / "item_facts.csv") if r["split"] == split}
    counts = {}
    for row in rows:
        if row["parent_asin"] not in labeled:
            continue
        gold = facts(labeled[row["parent_asin"]])
        if row["category"] == "nightstands" and gold["table_type"] is None:
            gold["table_type"] = "side"
        predicted = extract_attributes(row)[0]
        for field, truth in gold.items():
            guess = predicted.get(field)
            c = counts.setdefault(field, dict.fromkeys(("known", "correct", "wrong", "abstained", "unlabeled_claims"), 0))
            if truth is None:
                c["unlabeled_claims"] += guess is not None
                continue
            c["known"] += 1
            if guess is None:
                c["abstained"] += 1
            elif guess == truth if isinstance(truth, (bool, str)) else abs(guess - truth) <= TOLERANCE.get(field, 0.5):
                c["correct"] += 1
            else:
                c["wrong"] += 1
    print(f"\nExtraction, {split}: {len(labeled)} labeled items")
    print(f"{'field':<20}{'labeled':>8}{'correct':>8}{'wrong':>6}{'none':>6}{'accuracy':>9}{'precision':>10}{'claims on ?/blank':>18}")
    for field, c in counts.items():
        answered = c["correct"] + c["wrong"]
        accuracy = f"{c['correct'] / c['known']:.3f}" if c["known"] else "-"
        precision = f"{c['correct'] / answered:.3f}" if answered else "-"
        print(f"{field:<20}{c['known']:>8}{c['correct']:>8}{c['wrong']:>6}{c['abstained']:>6}{accuracy:>9}{precision:>10}{c['unlabeled_claims']:>18}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development", "evaluation"), default="development",
                        help="Tune on development only; run evaluation once after freezing the system.")
    args = parser.parse_args()
    ids = {r["parent_asin"] for r in read_csv(DATA / "benchmark_ids.csv")}
    rows = [r for r in read_rows(str(DATA / "furniture.csv.gz")) if r.get("parent_asin") in ids]
    retrieval(args.split, rows)
    extraction(args.split, rows)


if __name__ == "__main__":
    main()
