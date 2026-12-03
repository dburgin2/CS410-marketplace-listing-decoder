"""Furniture search: BM25, query-likelihood or Rocchio text ranking plus rule-based checks. No labels are read."""

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
import sys

from attributes import extract_attributes
from data.make_label_sheet import read_rows
from data.make_labels import check, counts_for
from query import CATEGORIES, infer_category, parse_query


DATA = Path(__file__).resolve().parent / "data"
ALIASES = {"desks": "desk", "tables": "table", "chairs": "chair", "sofas": "sofa",
           "couch": "sofa", "couches": "sofa", "dressers": "dresser", "nightstands": "nightstand"}
RANKERS = ("bm25", "lm", "rocchio")
MU = 300  # tuned on the development split
FEEDBACK_DOCS, FEEDBACK_TERMS, BETA = 5, 20, 0.25  # tuned on the development split
STOP = {"a", "an", "the", "and", "with", "of", "for", "to", "is", "in"}


def tokenize(text):
    return [ALIASES.get(w, w) for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP]


class BM25:
    """Inverted index with three rankers: BM25, Dirichlet query likelihood and BM25 with Rocchio feedback."""

    def __init__(self, documents):
        self.documents = list(documents)
        self.postings = defaultdict(list)
        self.lengths = []
        for index, document in enumerate(self.documents):
            terms = Counter(tokenize(document))
            self.lengths.append(sum(terms.values()))
            for term, frequency in terms.items():
                self.postings[term].append((index, frequency))
        self.total = sum(self.lengths)
        self.average = self.total / len(self.lengths) if self.lengths else 0

    def idf(self, term):
        df = len(self.postings.get(term, ()))
        return math.log(1 + (len(self.lengths) - df + 0.5) / (df + 0.5))

    def scores(self, query, weights=None):
        """BM25 (k1=1.2, b=0.75). `weights` maps terms to query weights; default 1 per distinct term."""
        scores = defaultdict(float)
        if not self.average:
            return scores
        weights = weights or dict.fromkeys(tokenize(query), 1.0)
        for term in sorted(weights):
            idf = self.idf(term)
            for index, frequency in self.postings.get(term, []):
                denominator = frequency + 1.2 * (0.25 + 0.75 * self.lengths[index] / self.average)
                scores[index] += weights[term] * idf * frequency * 2.2 / denominator
        return scores

    def lm_scores(self, query, mu=MU):
        """Query likelihood with Dirichlet prior smoothing, in the rank-equivalent form
        sum_{w in q and d} c(w,q) log(1 + c(w,d) / (mu p(w|C))) + |q| log(mu / (|d| + mu)).
        Only documents that contain a query term are scored, as with BM25."""
        scores = {}
        if not self.total:
            return scores
        query_terms = Counter(tokenize(query))
        for term, count in sorted(query_terms.items()):
            postings = self.postings.get(term, [])
            collection = sum(f for _, f in postings) / self.total
            for index, frequency in postings:
                scores[index] = scores.get(index, 0.0) + count * math.log(1 + frequency / (mu * collection))
        size = sum(query_terms.values())
        return {i: s + size * math.log(mu / (self.lengths[i] + mu)) for i, s in scores.items()}

    def rocchio_scores(self, query, docs=FEEDBACK_DOCS, terms=FEEDBACK_TERMS, beta=BETA):
        """Pseudo-relevance feedback: treat the top BM25 documents as relevant, add the
        Rocchio centroid (tf-idf, normalized by length) of the strongest terms to the query
        (alpha = 1, no negative documents), then score again with BM25."""
        first = self.scores(query)
        top = sorted(first, key=lambda i: (-first[i], i))[:docs]
        if not top:
            return first
        centroid = Counter()
        for index in top:
            counts = Counter(tokenize(self.documents[index]))
            for term, frequency in counts.items():
                centroid[term] += frequency / self.lengths[index] * self.idf(term) / len(top)
        weights = dict.fromkeys(tokenize(query), 1.0)
        best = centroid.most_common(terms)
        for term, value in best:
            weights[term] = weights.get(term, 0.0) + beta * value / best[0][1]
        return self.scores(query, weights)


class SearchEngine:
    def __init__(self, rows):
        self.rows = []
        seen = set()
        for source in rows:
            if not isinstance(source, dict):
                raise ValueError("Each listing must be an object.")
            row = dict(source)
            for key in ("title", "description", "features"):
                row[key] = "" if row.get(key) is None else row[key]
                if not isinstance(row[key], str):
                    raise ValueError(f"{key} must be plain text.")
            row["parent_asin"] = row.get("parent_asin") or row.get("url")
            if not isinstance(row["parent_asin"], str) or not row["parent_asin"] or not row["title"].strip() or row["parent_asin"] in seen:
                raise ValueError("Each listing needs a unique parent_asin or URL and a nonempty title.")
            seen.add(row["parent_asin"])
            if not isinstance(row.get("category"), str) or row["category"] not in CATEGORIES:
                row["category"] = infer_category(row["title"])
            self.rows.append(row)
        self.index = BM25(" ".join(r[k] for k in ("title", "features", "description")) for r in self.rows)
        self.attributes = {}

    def search(self, query, limit=10, mode="rules", ranker="bm25"):
        if mode not in ("bm25", "rules") or ranker not in RANKERS or limit < 1 or not query.strip():
            raise ValueError("Use a nonempty query, a positive limit, mode bm25 or rules, and ranker bm25, lm or rocchio.")
        parsed = parse_query(query) if mode == "rules" else None
        results = []
        scores = {"bm25": self.index.scores, "lm": self.index.lm_scores, "rocchio": self.index.rocchio_scores}[ranker](query)
        candidates = scores if parsed else sorted(scores, key=lambda i: (-scores[i], self.rows[i]["parent_asin"]))[:limit]
        for index in candidates:
            score = scores[index]
            row = self.rows[index]
            if parsed and row["category"] and not counts_for({**row, "also_counts_as": ""}, parsed["category"]):
                continue
            if index not in self.attributes:
                self.attributes[index] = extract_attributes(row)
            attrs, evidence = self.attributes[index]
            unknown, pref_violated, pref_unknown = [], [], []
            if parsed:
                violated, unknown = check(parsed["hard_constraints"], attrs)
                if violated:
                    continue
                if not row["category"]:
                    unknown.append("category")
                pref_violated, pref_unknown = check(parsed["preferences"], attrs)
            results.append({"parent_asin": row["parent_asin"], "title": row["title"],
                            "url": row.get("url"),
                            "category": row["category"], "score": score,
                            "status": "not_checked" if not parsed else "needs_review" if unknown
                            else "confirmed" if parsed["hard_constraints"] else "category_only",
                            "unconfirmed": unknown, "unmet_preferences": pref_violated,
                            "unconfirmed_preferences": pref_unknown, "attributes": attrs, "evidence": evidence})
        results.sort(key=lambda r: (bool(r["unconfirmed"]),
                                   len(r["unmet_preferences"]) + len(r["unconfirmed_preferences"]),
                                   -r["score"], r["parent_asin"]))
        return {"query": query, "mode": mode, "ranker": ranker, "parsed": parsed, "total_matches": len(results) if parsed else len(scores),
                "candidate_count": len(self.rows), "results": results[:limit]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--input", type=Path, default=DATA / "furniture.csv.gz",
                        help="CSV/CSV.gz corpus or JSONL listings containing title, description and URL.")
    parser.add_argument("--mode", choices=("bm25", "rules"), default="rules")
    parser.add_argument("--ranker", choices=RANKERS, default="bm25",
                        help="Text ranking: BM25, Dirichlet query likelihood (lm) or BM25 with Rocchio pseudo-relevance feedback.")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--split", choices=("development", "evaluation"),
                        help="Restrict candidates before indexing; does not read annotation labels.")
    parser.add_argument("--json", action="store_true", help="Print parsed conditions, results and evidence as JSON.")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")  # titles may contain characters the console encoding lacks
    try:
        if args.limit < 1 or not args.query.strip():
            raise ValueError("Enter a nonempty query and a positive limit.")
        if args.mode == "rules":
            parse_query(args.query)
        if args.input.suffix.lower() == ".jsonl":
            with args.input.open(encoding="utf-8-sig") as f:
                rows = [json.loads(line) for line in f if line.strip()]
            if any(not isinstance(row, dict) for row in rows):
                raise ValueError("Each JSONL line must contain a listing object.")
        else:
            rows = read_rows(str(args.input))
        if args.split:
            ids = {r["parent_asin"] for r in read_rows(str(DATA / "benchmark_ids.csv")) if r["split"] == args.split}
            rows = [r for r in rows if r.get("parent_asin") in ids]
            if not rows:
                raise ValueError("No benchmark IDs from the selected split are present in this input.")
        result = SearchEngine(rows).search(args.query, args.limit, args.mode, args.ranker)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    if args.json:
        print(json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False))
        return
    if result["parsed"]:
        for warning in result["parsed"]["warnings"]:
            print("Warning:", warning)
        print("Parsed conditions:", json.dumps(result["parsed"]["hard_constraints"]))
        print("Preferences:", json.dumps(result["parsed"]["preferences"]))
    print(f"{result['total_matches']} matches from {result['candidate_count']} candidate listings")
    for rank, row in enumerate(result["results"], 1):
        attrs = row["attributes"]
        print(f"\n{rank}. {row['title']} [{row['parent_asin']}] ({row['status']})")
        if row["url"]:
            print("   URL:", row["url"])
        print(f"   Price: {attrs['price']}; W/D/H (in): {attrs['width']}/{attrs['depth']}/{attrs['height']}")
        print("   Materials:", json.dumps(attrs["materials"], ensure_ascii=True))
        if row["unconfirmed"]:
            print("   Needs review:", ", ".join(row["unconfirmed"]))
        if row["unmet_preferences"] or row["unconfirmed_preferences"]:
            print("   Preferences not confirmed:", ", ".join(row["unmet_preferences"] + row["unconfirmed_preferences"]))
        if result["parsed"]:
            fields = {c["field"] for c in result["parsed"]["hard_constraints"] + result["parsed"]["preferences"]}
            for field in sorted(fields):
                print(f"   {field}: {row['evidence'].get(field, 'No explicit evidence found')}")


if __name__ == "__main__":
    main()
