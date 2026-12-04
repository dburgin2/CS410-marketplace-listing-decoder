# Implementation

This document explains how the Marketplace Listing Decoder works. For usage, see the
[README](../README.md).

## 1. Problem and approach

Keyword search does not understand requirements such as "under $200" or "less than
48 inches wide". A listing that mentions "48 inches" ranks high whether it is 47 or
55 inches wide, and a sofa can outrank a desk because it shares a word with the query.
Marketplace listings also state their facts inconsistently: in structured fields, in
free text, in different units, sometimes with width and depth swapped, and often not at all.

The system combines a standard text retrieval model with an explicit, explainable
constraint layer:

1. Parse the query into a category, hard requirements and soft preferences.
2. Rank listings with a text retrieval model (BM25, query likelihood or Rocchio feedback).
3. Extract each candidate's facts from its fields and text, keeping the evidence.
4. Remove listings that break a requirement. Keep listings with unknown facts, marked `needs_review`.
5. Order by status, then by preferences, then by the text score.

The main design rule is that **missing or conflicting information is unknown, not false**.
A listing that never mentions its base material is not removed from "metal base" results.
It is shown after the confirmed listings and labeled with what could not be verified.

## 2. Pipeline

```text
query ──► parse_query (query.py)
            category, hard_constraints, preferences, keyword warnings
listings ──► SearchEngine (search.py)
               validate rows, infer missing category from title
               build inverted index over title + features + description
query text ──► ranker: BM25.scores | BM25.lm_scores | BM25.rocchio_scores
               (every listing sharing at least one query term is a candidate)
for each candidate:
   category check        counts_for (data/make_labels.py)
   extract_attributes    (attributes.py) -> facts + evidence, cached per listing
   check requirements    check (data/make_labels.py) -> violated, unknown
     violated -> dropped
     unknown  -> needs_review
     none     -> confirmed (or category_only if the query had no requirement)
   check preferences     -> unmet / unconfirmed preferences
sort: confirmed first, fewer unmet preferences, higher text score, parent_asin
output: parsed query, results with status, attributes and evidence (text or --json)
```

The checking code is shared with the label generator: `search.py` imports `check` and
`counts_for` from `data/make_labels.py`, and `attributes.py` builds its fact dictionary
with the same `facts` function. The system and the annotations therefore use the same
definition of every field (for example, what counts as "engineered wood" or a "metal base").

## 3. Files

| File | Role |
| --- | --- |
| `app.py` | Local web page: one `SearchEngine`, search form, results and parser errors |
| `search.py` | Inverted index and the three rankers (`BM25` class), `SearchEngine`, command-line interface |
| `query.py` | `parse_query`: query grammar, unit conversion, error messages; `infer_category` |
| `attributes.py` | `extract_attributes`: price, dimensions, materials, types and condition with evidence |
| `evaluate.py` | P@5, nDCG@10 and Viol@5 for nine system variants; per-field extraction accuracy |
| `data/build_corpus.py` | Rebuilds `furniture.csv.gz` from the Amazon Reviews 2023 metadata |
| `data/make_label_sheet.py` | Creates the blank annotation sheet; `read_rows` CSV reader used everywhere |
| `data/make_labels.py` | Field definitions (`facts`), requirement checking (`check`), the 0-3 grading rubric |
| `data/LABELING.md` | Annotation rules and the development/evaluation split policy |
| `tests/` | Unit tests for parsing, extraction, ranking, search behavior, the web page, labels and metrics |

## 4. Query parsing (`query.py`)

The grammar is intentionally small and strict. An unclear requirement is reported
as an error, not guessed.

- **Category**: exactly one of desks, tables, chairs, sofas (couch, loveseat), dressers,
  nightstands (bedside table). Zero or several categories is an error.
- **Preferences**: text after `preferably` is parsed with the same rules but goes into
  `preferences`, which only affect ordering.
- **Numbers**: one regular expression finds an optional comparison (`under`, `at least`,
  `no taller than`, ...), a value or range (`50 to 80`), a unit and an axis word before
  or after (`width`, `wide`, `deep`, `tall`, ...). A `$`, `dollars` or `usd` marks a price.
  Dimensions without an axis or a unit are errors, so `desk under 48` is rejected
  instead of being read as a price or a width. Lengths are converted to inches
  (cm, mm, feet). A comparison word carries over to the next dimension in
  `at least 55 inches wide and 25 inches deep`.
- **Words**: ordered patterns map phrases to boolean or categorical fields
  (`solid wood top` → `solid_top`, `metal base` → `base_metal`,
  `fabric upholstery` → `fabric`, `coffee table` → `table_type = coffee`, ...).
  More specific patterns run first and remove their text, so `solid wood top`
  does not also produce `top_wood`.
- **Rejected input**: OR, negation (`not`, `without`, `-free`), negative numbers and
  comparison words that were not consumed by a full numeric condition.
- **Keywords**: remaining words (minus stop words) are returned as a warning. They
  still influence the text ranking, but they are not checked.

## 5. Text ranking (`search.py`)

All three rankers share one inverted index. Documents are the title, features and
description joined together. Tokens are lowercase alphanumeric runs, a few stop
words are removed, and plural category words are mapped to their singular form
(`desks` → `desk`, `couch` → `sofa`). The ranker receives the full query text.
Only listings that contain at least one query term become candidates.

### 5.1 BM25 (baseline)

```text
score(q, d) = Σ_{t ∈ q} w_t · idf(t) · tf(t,d) · (k1 + 1) / (tf(t,d) + k1 · (1 − b + b · |d| / avgdl))
idf(t)      = ln(1 + (N − df(t) + 0.5) / (df(t) + 0.5))
k1 = 1.2, b = 0.75, w_t = 1 for each distinct query term
```

This is the Lucene form of BM25 with a non-negative IDF. The query weight `w_t` is
1 unless Rocchio feedback changes it.

### 5.2 Query likelihood with Dirichlet prior smoothing (`--ranker lm`)

Each listing is a unigram language model, smoothed with the collection model:

```text
p(w | d) = (c(w,d) + μ · p(w | C)) / (|d| + μ)
log p(q | d) = Σ_{w ∈ q} c(w,q) · log p(w | d)
```

The implementation uses the rank-equivalent form, which only needs the terms that
appear in both the query and the document:

```text
score(q, d) = Σ_{w ∈ q ∩ d} c(w,q) · log(1 + c(w,d) / (μ · p(w | C)))  +  |q| · log(μ / (|d| + μ))
```

The second term is the document-length penalty that comes from smoothing. A unit test
checks that the scores equal `log p(q|d) − Σ log p(w|C)` computed directly. `μ = 300`
was chosen on the development split from {50, 100, 300, 1000, 2000, 5000}. Results
barely changed across that range.

### 5.3 Rocchio pseudo-relevance feedback (`--ranker rocchio`)

Without relevance judgments at query time, the top-ranked documents are assumed
relevant (pseudo-relevance feedback), and the query vector is moved toward their centroid:

```text
q' = α · q + β · (1 / |D_r|) · Σ_{d ∈ D_r} d          (α = 1, no non-relevant term)
d[t] = tf(t,d) / |d| · idf(t)
```

1. Score with BM25 and take the top `|D_r| = 5` listings.
2. Compute the centroid of their length-normalized tf-idf vectors.
3. Add the 20 strongest centroid terms to the query, each with weight
   `β · centroid[t] / max centroid`, `β = 0.25`. Original query terms keep weight 1
   plus any centroid weight.
4. Score again with BM25 using the weighted query.

The negative part of Rocchio is omitted because there is no set of known
non-relevant documents. The settings were chosen on the development split from
`|D_r|` ∈ {3, 5, 10}, terms ∈ {5, 10, 20} and β ∈ {0.25, 0.5, 1.0}, using nDCG@10
of the full system. Expansion lets a listing that uses different words ("oak" instead
of "wood desk") enter the candidate set.

## 6. Attribute extraction (`attributes.py`)

`extract_attributes(row)` returns `(attributes, evidence)`. Every attribute is a number,
a boolean, a category value or `None` (unknown). Every known value has an evidence
string: the field or sentence it came from.

Sources, in this order:

1. **Structured fields** in `details` (JSON): `Product Dimensions`, `Item Width`,
   `Top Material Type`, `Frame Material`, `Base Material`, `Material`, `Condition`, ...
2. **Text**: title, features and description, split into sentences.

Rules:

- **Price**: the `price` field. Otherwise `$` amounts in the text, skipping sentences about
  shipping, coupons or discounts. Several different amounts make the price unknown.
- **Dimensions**: only labeled readings count: `47"W`, `30 inches deep`,
  `width: 120 cm`. Package, shipping, seat, arm and interior sizes are skipped, as are
  ranges (`35.4-39.4"H`, typical for adjustable items). If the sources disagree, the
  value is unknown. The evidence lists every source.
- **Swapped axes**: many sellers write `55"D x 29"W` for a 55-inch-wide desk. For desks,
  tables, sofas and dressers, which are wider than deep, a source whose depth (or
  "long"/"length" value) exceeds its width is not used for width or depth. The evidence
  says why. This rule was added after the development data showed it was the only
  source of wrong widths. It also removed a known error where a 55-inch desk was
  `confirmed` for "less than 48 inches wide".
- **Materials**: named material fields first. Otherwise phrases such as
  `metal base`, `solid wood top`, `frame made of steel`, skipping sentences with
  negation. Field values that say "not", "unknown" or "n/a" become unknown.
  Booleans (`top_wood`, `base_metal`, `solid_top`, ...) are derived from these texts
  by `facts()` in `data/make_labels.py`. For example, `solid_top` is false for an
  engineered, veneer or non-wood top and unknown for a top that only says "wood".
- **Types**: table type from a `Table Design` field or the title (`coffee table`, ...);
  nightstands count as side tables. Chair and sofa types (`office chair`, `recliner`,
  `loveseat`, `dining chair`) are set to "yes" from the title only. They are never set
  to "no", because a title that does not say "dining chair" does not prove a chair is
  not one.
- **Fabric**: from the upholstery text: fabric, polyester, cotton, linen, velvet or
  microfiber means yes; leather or vinyl means no.
- **Condition**: a `Condition` field or `Condition: new/used` in the text.

## 7. Checking and ordering

`check(conditions, attributes)` compares each condition with `<`, `<=`, `>`, `>=`, `==`
or `between`, and returns the violated fields and the unknown fields.

| Outcome | Status |
| --- | --- |
| Wrong category or any violated requirement | removed |
| Some requirement unknown, or category unknown | `needs_review` (lists the unknown fields) |
| All requirements known and satisfied | `confirmed` |
| No requirements in the query | `category_only` |
| `--mode bm25` | `not_checked`, no filtering |

Results are sorted by: confirmed before needs_review; then the number of unmet or
unconfirmed preferences; then the text score; then `parent_asin` for a stable order.
Because of the stable tie-break and the sorted term loop, the same input gives the
same output regardless of row order (tested).

## 8. Benchmark and labels

- **Corpus**: 21,408 Amazon furniture listings in six categories.
- **Queries**: 40 constraint queries in `data/queries.csv`, each with its requirements
  written as JSON: 15 development, 25 evaluation.
- **Items**: 120 listings (20 random per category): 60 development, 60 evaluation.
- **Annotation**: for every item, `data/item_facts.csv` records overall width, depth and
  height, part materials, table type and the yes/no type flags, from the listing text
  only, without looking at system output. Conflicting or unclear values are `?`.
  The rules are in `data/LABELING.md`.
- **Grades**: `data/make_labels.py` grades each query/item pair:
  0 wrong category or breaks a requirement, 1 a requirement is unknown,
  2 requirements confirmed but a preference is not, 3 everything confirmed.
  It writes `attribute_labels.csv` (600 rows) and `relevance_labels.csv` (4,800 pairs).

Grading is computed from the annotated facts instead of being assigned per pair. This
keeps 4,800 judgments consistent with one rubric, and an annotation fix updates every
affected pair.

## 9. Evaluation protocol (`evaluate.py`)

- A pair is scored only if the query split and the item split both equal the chosen
  split (900 development pairs, 1,500 evaluation pairs). Cross-split pairs are ignored.
- The candidate pool is restricted to the split's 60 items **before** ranking, for
  every system.
- Systems: each ranker (BM25, LM, Rocchio) × {text only, + category filter, + all rules}.
  The middle row separates the effect of the category filter from the requirement checks.
- **P@5**: share of the 5 slots holding grade ≥ 2; an empty slot counts as a miss.
- **nDCG@10**: gain = grade for grade ≥ 2, else 0. Grade 1 means "unconfirmed", so it
  earns nothing. Ideal DCG uses all 60 judged candidates.
- **Viol@5**: share of the 5 slots holding a grade 0 listing.
- Queries with no grade ≥ 2 candidate are excluded and printed (3 of 25 in evaluation).
- **Extraction**: for every field, extracted value vs. annotated value over the
  listings where the annotation is known: correct, wrong (different value) and none
  (not extracted). Numbers match within 0.5 inch (0.01 for price). Claims made where
  the annotation is `?` or blank are counted separately.
- **Procedure**: all tuning (μ, Rocchio settings, the swapped-axes rule, the query and
  status fixes) used the development split. The evaluation split was run once after that.

## 10. Results

Output of `python evaluate.py --split evaluation`, run once after tuning was finished.

### Retrieval (25 evaluation queries, 60 listings; 22 queries scored)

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

Q018, Q024 and Q031 had no grade 2 or 3 listing among the 60 candidates and are excluded.

Development split (15 queries), where the parameters were chosen:

| System | P@5 | nDCG@10 | Viol@5 |
| --- | --- | --- | --- |
| BM25 text only | 0.267 | 0.430 | 0.733 |
| Query likelihood text only | 0.227 | 0.342 | 0.773 |
| Rocchio text only | 0.267 | 0.397 | 0.733 |
| BM25 + category filter | 0.427 | 0.710 | 0.547 |
| Query likelihood + category filter | 0.453 | 0.693 | 0.520 |
| Rocchio + category filter | 0.413 | 0.734 | 0.560 |
| BM25 + rules | 0.680 | 0.882 | 0.080 |
| Query likelihood + rules | 0.680 | 0.889 | 0.067 |
| Rocchio + rules | 0.733 | 0.948 | 0.080 |

Findings:

- The requirement checks matter most. On the evaluation split, nDCG@10 rises from 0.381
  (BM25) to 0.686 with the category filter and 0.974 with all rules, and the share of
  rule-breaking listings in the top 5 drops from 67% to 8%.
- `confirmed` is reliable. On the evaluation split, 67 of the 69 listings returned as
  `confirmed` have grade 2 or 3. The other 2 depend on facts the annotation left unknown.
  None break a requirement. Every rule-breaking listing that reaches the top 5 is shown
  as `needs_review`, because the listing did not state the fact that rules it out
  (for example, chairs that never say whether they recline).
- The text ranker matters little once the rules are applied. Rocchio feedback helped on
  the development split (nDCG@10 0.882 to 0.948 with rules) and slightly in the text-only
  evaluation run (0.381 to 0.395), but not with rules on the evaluation split
  (0.973 vs 0.974). Query likelihood was weaker than BM25 in text-only ranking, possibly
  because product texts are short and repeat keywords. BM25 remains the default.
- With only 22 scored queries, differences of one or two hundredths are within noise.

### Extraction (60 evaluation listings)

| Field | Labeled | Correct | Wrong | Not extracted | Claims on `?`/blank |
| --- | --- | --- | --- | --- | --- |
| price | 60 | 60 | 0 | 0 | 0 |
| width | 52 | 41 | 0 | 11 | 4 |
| depth | 50 | 41 | 0 | 9 | 7 |
| height | 50 | 44 | 0 | 6 | 7 |
| table_type | 20 | 20 | 0 | 0 | 0 |
| top_wood | 29 | 26 | 0 | 3 | 2 |
| top_glass | 29 | 26 | 0 | 3 | 2 |
| top_engineered | 19 | 16 | 0 | 3 | 2 |
| frame_wood | 41 | 38 | 0 | 3 | 3 |
| frame_metal | 41 | 38 | 0 | 3 | 3 |
| base_metal | 25 | 20 | 0 | 5 | 3 |
| general_engineered | 44 | 29 | 2 | 13 | 0 |
| solid_top | 23 | 18 | 0 | 5 | 0 |
| fabric | 16 | 7 | 0 | 9 | 1 |
| reclining | 20 | 0 | 0 | 20 | 0 |
| loveseat | 20 | 2 | 0 | 18 | 0 |
| office_chair | 20 | 2 | 0 | 18 | 0 |
| dining_chair | 20 | 2 | 0 | 18 | 0 |

The extractor gave 2 wrong values out of 579 labeled facts. Its errors are almost all
abstentions. The chair and sofa type flags are only set to "yes" from the title, so
annotated "no" values stay unknown; this is the largest source of `needs_review` results.
"Claims on `?`/blank" counts values extracted where the annotator found the listing
unclear or silent. They are not scored as right or wrong.

## 11. Tests

`python -m unittest discover -s tests` runs 37 tests:

- **Extraction**: unit conversion, labeled axes, package and seat sizes ignored,
  conflicting values, swapped desk axes (but not chair axes), negated material sentences.
- **Parsing**: development queries parse to their recorded requirements;
  ambiguous input is rejected; keyword warnings.
- **Ranking**: BM25 value on a toy corpus; the query-likelihood formula; Rocchio
  expansion adds a document that has no query term; every ranker runs end to end.
- **Search behavior**: violations removed, unknowns kept and ranked last, preferences
  reorder without filtering, row order does not change results, `category_only` status,
  invalid input, JSON output from the CLI.
- **Web page**: the form, result facts and evidence, mode and ranker choices, parser
  errors, example links, and escaped titles. The page tests use the example listings.
- **Labels**: existing annotations are never overwritten; the generated labels cover the 120 benchmark items with the documented splits.
- **Metrics**: P@5, Viol@5 and nDCG@10 on hand-computed cases.

## 12. Design choices

- **Rules instead of a learned extractor.** With 60 development listings there is not
  enough data to train an extractor. Rules can be read and debugged, and they come with
  evidence. The cost is coverage: phrasings the rules do not know stay unknown.
- **Unknown over guessed.** A wrong "confirmed" misleads the user. An extra
  `needs_review` only costs them a look. The extraction tables show the result:
  almost no wrong values, at the price of some unknown ones.
- **Shared field definitions** between the system and the label generator, so that a
  disagreement between them is an extraction error, not a definition mismatch.
- **Standard library only**, so graders and users can run everything with a plain
  Python install.

## 13. Limitations and possible extensions

- Unlabeled dimension layouts (`48 x 24 x 30`), multi-size listings and size ranges
  are not interpreted.
- Chair and sofa types come from the title only.
- The grammar does not cover OR, negation, colors or styles; those words become
  unchecked keywords.
- The benchmark is small (40 queries, 120 listings). Ranker differences of a few points
  are not reliable.
- Possible extensions: learn the axis-order and type decisions from more labeled data;
  use the WANDS dataset (Wayfair, with product attributes and human relevance labels)
  as a second test set; add a web form for pasting a listing.
