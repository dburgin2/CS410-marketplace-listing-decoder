# Marketplace Listing Decoder

Constraint-aware furniture search. A query such as
`desk under $200 and less than 48 inches wide with a metal base` is parsed into
explicit requirements. Each candidate listing is read for price, width, depth,
height, component materials and furniture type. Listings that break a requirement
are removed, and listings whose facts cannot be confirmed are kept but marked for
review. Every shown result carries the sentence or field that supports each decision.

Text ranking uses one of three retrieval models: BM25, query likelihood with
Dirichlet smoothing, or BM25 with Rocchio pseudo-relevance feedback.
Python 3.10 or newer is enough. No third-party packages, API keys or network access are needed.

How it is built: [docs/IMPLEMENTATION.md](docs/IMPLEMENTATION.md).
Data and labels: [data/README.md](data/README.md), [data/LABELING.md](data/LABELING.md).

## Quick start

Run from the repository root:

```sh
python search.py 'desk under $200 and less than 48 inches wide' --limit 5
python search.py 'desk under $200 and less than 48 inches wide' --mode bm25 --limit 5
python search.py 'sofa at least 75 inches wide with fabric upholstery, preferably under $600' --ranker rocchio
python evaluate.py --split development
python -m unittest discover -s tests -v
```

Use single quotes around queries containing `$` in PowerShell or a POSIX shell.
The first search reads the 21,408-listing corpus and takes a few seconds.

Example output (shortened):

```text
Parsed conditions: [{"field": "price", "operator": "lt", "value": 200.0}, {"field": "width", "operator": "lt", "value": 48.0}, {"field": "base_metal", "operator": "eq", "value": true}]
Preferences: []
1409 matches from 21408 candidate listings

1. ERGOMORE Double Desktop Electric Standing Desk ... [B0BQ6YZPWN] (confirmed)
   Price: 169.99; W/D/H (in): 47.0/30.0/None
   Materials: {"base_material": "Alloy Steel"}
   base_metal: base material: Alloy Steel
   price: price: 169.99
   width: product dimensions: 30"D x 47"W x 46"H
```

## Command-line options

| Option | Meaning |
| --- | --- |
| `--mode rules` (default) | Parse the query, filter by category and requirements, rank by status, then preferences, then text score |
| `--mode bm25` | Text ranking only; no filtering, every result is `not_checked`. This is the baseline |
| `--ranker bm25` (default) | BM25, `k1 = 1.2`, `b = 0.75` |
| `--ranker lm` | Query likelihood with Dirichlet prior smoothing, `mu = 300` |
| `--ranker rocchio` | BM25, then Rocchio pseudo-relevance feedback from the top 5 documents (20 expansion terms, `beta = 0.25`) |
| `--limit N` | Number of results to show (default 10) |
| `--input FILE` | CSV, CSV.gz or JSONL listings (default `data/furniture.csv.gz`) |
| `--split development\|evaluation` | Restrict candidates to that split's 60 benchmark items before indexing |
| `--json` | Print the parsed query, results, extracted attributes and evidence as JSON |

## Result statuses

| Status | Meaning |
| --- | --- |
| `confirmed` | Every parsed requirement was found in the listing and satisfied |
| `needs_review` | Nothing is known to be broken, but at least one requirement is missing, conflicting or ambiguous in the listing |
| `category_only` | The query had no checkable requirement; only the furniture category was checked |
| `not_checked` | `--mode bm25`: no checks were applied |

Listings that break a requirement are not shown in `rules` mode. Confirmed results
come first, then results with fewer unmet or unconfirmed preferences, then the text score.

## Query syntax

- Categories: desks, tables, chairs, sofas/couches/loveseats, dressers and
  nightstands/bedside tables. Exactly one category per query.
- USD prices: `under $200`, `at most 150 dollars`, `between $50 and $100`.
- Explicit width/depth/height: `less than 48 inches wide`, `depth under 24 inches`,
  `at least 120 cm wide`, `no taller than 30 inches`, `50 to 80 inches wide`.
  Inches, cm, mm and feet are converted to inches. Repeat the unit on each axis.
- Materials: wood, glass or engineered-wood top, solid wood, metal base,
  wood or metal frame, fabric upholstery. Bare `wood` means a wooden top.
- Types: side/end, coffee, console and dining tables; reclining, loveseat,
  office chair and dining chair.
- Condition: `new` or `used`, checked against a condition field or `Condition: new/used` in the text.
- `preferably` starts the preferences: they change the order but never remove a listing.

OR, negative requirements (`not metal`) and numbers without units are rejected
with an error. Other words are used as search keywords and reported as
**keyword-only**; they are not checked.

## Listings from a website

The engine accepts listing objects, not only the bundled CSV. A collector can pass
dicts to `SearchEngine` or write one JSON object per line and use `--input`:

```json
{"url":"https://example.com/listing/desk","title":"Compact desk","description":"Price: $149; Width: 120 cm; 60 cm deep; 75 cm high; solid wood top; metal frame."}
```

`title` and a unique `url` or `parent_asin` are required. `description` and
`features` must be plain visible text; `price`, `category` and `details` are optional.
A missing category is inferred from an unambiguous title.

```sh
python search.py 'desk under $200 and less than 48 inches wide with a solid wood top' --input examples/web_listings.jsonl --json
```

The example file is synthetic. No crawler is included; a collector must supply one
listing per object, without navigation text or other products mixed in.

## Evaluation

`python evaluate.py --split development` (or `evaluation`) prints a retrieval table
and an extraction table. The benchmark is 40 queries and 120 annotated listings
(20 per category). Only same-split pairs are scored, and candidates are limited to
that split's 60 listings before ranking. Relevance grades come from the annotated
listing facts and the rubric in [data/LABELING.md](data/LABELING.md).

- **P@5**: share of the top 5 slots holding a grade 2 or 3 listing (all requirements confirmed).
- **nDCG@10**: linear gain (grade 2 = 2, grade 3 = 3, grade 0 and 1 = 0), log2 discount,
  ideal ranking over all 60 candidates.
- **Viol@5**: share of the top 5 slots holding a listing in the wrong category or breaking a requirement. Lower is better.
- Queries with no grade 2 or 3 candidate are excluded and listed.

Parameters (`mu`, Rocchio settings) and the width/depth rule were set on the
development split. The evaluation split was run once after that.

### Final results: evaluation split (25 queries, 60 listings; 22 queries scored)

| System | P@5 | nDCG@10 | Viol@5 |
| --- | --- | --- | --- |
| BM25 text only (baseline) | 0.227 | 0.381 | 0.673 |
| Query likelihood text only | 0.164 | 0.318 | 0.764 |
| Rocchio text only | 0.227 | 0.395 | 0.673 |
| BM25 + category filter | 0.400 | 0.686 | 0.473 |
| Query likelihood + category filter | 0.409 | 0.679 | 0.464 |
| Rocchio + category filter | 0.409 | 0.687 | 0.455 |
| **BM25 + rules** | **0.655** | **0.974** | **0.082** |
| Query likelihood + rules | 0.645 | 0.971 | 0.082 |
| Rocchio + rules | 0.645 | 0.973 | 0.082 |

Q018, Q024 and Q031 had no confirmed relevant listing among the 60 candidates.

Development split (15 queries), for reference: BM25 text only 0.267 / 0.430 / 0.733;
BM25 + category 0.427 / 0.710 / 0.547; BM25 + rules 0.680 / 0.882 / 0.080;
Rocchio + rules 0.733 / 0.948 / 0.080.

Findings:

- The requirement checks matter most: nDCG@10 goes from 0.381 (BM25) to 0.686 with
  the category filter and 0.974 with all rules, and the share of rule-breaking listings
  in the top 5 drops from 67% to 8%.
- In the evaluation split, 67 of the 69 listings shown as `confirmed` have grade 2 or 3.
  The other 2 have facts the annotation left unknown. None break a requirement.
  Every rule-breaking listing that reaches the top 5 is shown as `needs_review`.
- The choice of text ranker changes little once the rules are applied. Rocchio feedback
  helped on development (0.882 to 0.948 nDCG@10) and in the text-only evaluation run
  (0.381 to 0.395), but not with rules on the evaluation split. Query likelihood was
  weaker than BM25 on these short product texts. BM25 stays the default.

Extraction on the 60 evaluation listings (manual labels as truth):

| Field | Labeled | Correct | Wrong | Not extracted |
| --- | --- | --- | --- | --- |
| Price | 60 | 60 | 0 | 0 |
| Width | 52 | 41 | 0 | 11 |
| Depth | 50 | 41 | 0 | 9 |
| Height | 50 | 44 | 0 | 6 |
| Table type | 20 | 20 | 0 | 0 |
| Wood top | 29 | 26 | 0 | 3 |
| Metal frame | 41 | 38 | 0 | 3 |
| Metal base | 25 | 20 | 0 | 5 |
| Solid wood top | 23 | 18 | 0 | 5 |
| Fabric upholstery | 16 | 7 | 0 | 9 |

The extractor rarely gives a wrong value; when unsure it gives none. The chair and sofa type
flags (reclining, loveseat, office, dining) are set only from the title, so most
"no" labels are left unknown; see `python evaluate.py --split evaluation` for every field.

## Limits

- 120 annotated listings and 40 queries are a small benchmark; differences of a few
  points between rankers are within noise. Scores apply to the 60-item candidate pools,
  not to the full 21,408-listing corpus, which has no relevance labels.
- Extraction reads labeled dimensions (`47"W`, `width: 120 cm`) and named material fields.
  Unlabeled layouts such as `48 x 24 x 30`, package and seat sizes, and size ranges are not used.
- For desks, tables, sofas and dressers, a dimension source whose depth or length exceeds
  its width is treated as possibly swapped and not used. This avoids wrong widths but
  leaves some correct ones unknown.
- Absent information is never treated as "no": a listing that does not mention a metal base is
  `needs_review` for "metal base", not removed.
- English text and USD prices only; no currency conversion.

## Data

Listings come from the Amazon Reviews 2023 dataset (McAuley Lab;
Hou et al., "Bridging Language and Items for Retrieval and Recommendation", 2024),
filtered to six furniture categories by `data/build_corpus.py`.
