# Marketplace Listing Decoder

Search furniture listings by what you actually need, not just by keywords.
Type a request such as `desk under $200 and less than 48 inches wide with a metal base`.
The program reads each listing's price, size and materials, removes listings that
break a requirement, and shows the sentence or field behind every decision.
A listing that does not state a fact is not thrown away. It is shown after the
confirmed matches and marked for review.

```text
1. ERGOMORE Double Desktop Electric Standing Desk ... [B0BQ6YZPWN] (confirmed)
   Price: 169.99; W/D/H (in): 47.0/30.0/None
   base_metal: base material: Alloy Steel
   width: product dimensions: 30"D x 47"W x 46"H
```

How it works inside: [docs/IMPLEMENTATION.md](docs/IMPLEMENTATION.md).
A short copy-and-paste tour: [docs/TUTORIAL.md](docs/TUTORIAL.md).

## 1. Install

You need Python 3.10 or newer. Nothing else: no packages, API keys or internet access
after cloning.

```sh
git clone https://github.com/dburgin2/CS410-marketplace-listing-decoder.git
cd CS410-marketplace-listing-decoder
python --version
```

If `python` is not found or is older than 3.10, try `python3` (macOS/Linux) or `py` (Windows)
and use that name in every command below.

Run all commands from the repository folder. Put queries in **single quotes**,
because `$` has a special meaning in PowerShell, bash and zsh.

## 2. Walkthrough

### Step 1: Search with requirements

```sh
python search.py 'desk under $200 and less than 48 inches wide with a metal base' --limit 3
```

The search covers 21,408 Amazon furniture listings and takes a few seconds. Output:

```text
Parsed conditions: [{"field": "price", "operator": "lt", "value": 200.0}, {"field": "width", "operator": "lt", "value": 48.0}, {"field": "base_metal", "operator": "eq", "value": true}]
Preferences: []
1405 matches from 21408 candidate listings

1. ERGOMORE Double Desktop Electric Standing Desk with 4 Memory Presets ... [B0BQ6YZPWN] (confirmed)
   Price: 169.99; W/D/H (in): 47.0/30.0/None
   Materials: {"base_material": "Alloy Steel"}
   base_metal: base material: Alloy Steel
   price: price: 169.99
   width: product dimensions: 30"D x 47"W x 46"H
```

### Step 2: Read the output

| Line | Meaning |
| --- | --- |
| `Parsed conditions` | How your query was understood. Check this first: anything missing here was not checked |
| `Preferences` | Wishes after the word `preferably`. They change the order but never remove a listing |
| `1405 matches` | Listings that passed: no requirement is known to be broken |
| `(confirmed)` | Every requirement was found in the listing and satisfied |
| `(needs_review)` | Nothing is broken, but the listing does not state something you asked for. The `Needs review:` line names it |
| `(category_only)` | Your query had no checkable requirement, so only the furniture type was checked |
| `W/D/H (in)` | Width, depth and height in inches. `None` means the listing did not state it clearly |
| `width: product dimensions: ...` | The evidence: the field or sentence each decision is based on |

Confirmed listings come first, then listings that need review. Within each group the
text relevance score decides the order.

### Step 3: Compare with plain keyword search

```sh
python search.py 'desk under $200 and less than 48 inches wide with a metal base' --mode bm25 --limit 3
```

`--mode bm25` is the baseline: standard BM25 keyword ranking with no checks.
Every result is `not_checked`, and listings that break the requirements still appear.
Here the second result is a 55-inch desk:

```text
15501 matches from 21408 candidate listings

2. OFM Table Computer Desk, 55, Cherry [B07H95GZ51] (not_checked)
   Price: 113.52; W/D/H (in): None/23.62/None
```

### Step 4: Search your own listings

The program can read listings collected from any website. Write one JSON object per line:

```json
{"url":"https://example.com/listing/desk","title":"Compact desk","description":"Price: $149; Width: 120 cm; 60 cm deep; 75 cm high; solid wood top; metal frame."}
```

A three-listing example file is included:

```sh
python search.py 'desk under $200 and less than 48 inches wide with a solid wood top' --input examples/web_listings.jsonl
```

```text
2 matches from 3 candidate listings

1. Compact writing desk [https://example.com/listings/compact-desk] (confirmed)
   Price: 149.99; W/D/H (in): 47.244094/23.622047/29.527559
   width: Width: 120 cm

2. Desk for a home office [https://example.com/listings/unknown-desk] (needs_review)
   Needs review: width, solid_top
```

The 120 cm width was converted to inches. The second desk does not state its width or
top material, so it is kept for review instead of being removed. The third listing in
the file breaks a requirement and is not shown.

Each line needs a `title` and a unique `url` (or `parent_asin`). `description` and
`features` are plain text. `price`, `category` and `details` are optional; a missing
category is guessed from the title. The example URLs are made up.

## 3. Web interface

```sh
python app.py
```

Open http://127.0.0.1:8000. The program loads the bundled listings once and answers
from that copy. The first start takes a few seconds.

Type a query and press Search. Requirement checks is the default: listings that break
a requirement are removed, and listings that leave a fact unstated stay up for review.
Keyword only (bm25) is the baseline and does not apply those checks. The ranker
dropdown chooses BM25, query likelihood, or Rocchio feedback. After a search, the box
and both dropdowns still show what you submitted.

The page lists the parsed conditions, preferences, warnings, and how many listings
matched. Each result shows the title, price, width, depth and height, materials, and
the field or sentence behind every check. A query the parser rejects is shown as a
message on the page. The links under the box run the example queries.

## 4. Writing queries

Every query needs **one** furniture type: desk, table, chair, sofa (couch, loveseat),
dresser or nightstand (bedside table).

| You can ask for | Examples |
| --- | --- |
| Price (USD) | `under $200`, `at most 150 dollars`, `between $50 and $100` |
| Width, depth, height | `less than 48 inches wide`, `at least 120 cm wide`, `depth under 24 inches`, `no taller than 30 inches`, `50 to 80 inches wide` |
| Materials | `wood top`, `glass top`, `solid wood top`, `engineered wood`, `metal base`, `metal frame`, `wood frame`, `fabric upholstery` |
| Types | `coffee table`, `side table`, `console table`, `dining table`, `office chair`, `dining chair`, `reclining`, `loveseat` |
| Condition | `new`, `used` |
| Soft wishes | `..., preferably under $600` (everything after `preferably`) |

More query examples:

```text
sofa at least 75 inches wide with fabric upholstery, preferably under $600
coffee table with a glass top under $150
nightstand at least 24 inches wide
desk at least 55 inches wide and 25 inches deep
```

Common messages:

| You typed | Message | Fix |
| --- | --- | --- |
| `desk under 48` | `Dimensions need an axis and a unit; prices need $ or 'dollars'.` | `desk under $48` or `desk less than 48 inches wide` |
| `desk or table under $100` | `OR and negative conditions are not supported ...` | Search one type at a time |
| `desk not metal` | `OR and negative conditions are not supported ...` | Ask for what you want: `desk with a wood frame` |
| `cheap furniture` | `Specify one category: desk, table, chair, sofa, dresser or nightstand.` | Name the type: `cheap desk` |
| `red desk under $100` | `Warning: Keyword-only terms, not verified as constraints: red` | Not an error: `red` is used for ranking but not checked |

## 5. Options

| Option | Meaning |
| --- | --- |
| `--limit N` | How many results to show (default 10) |
| `--mode bm25` | Plain keyword ranking without checks (the baseline) |
| `--input FILE` | Search your own listings: `.jsonl`, `.csv` or `.csv.gz` (default: the bundled Amazon data) |
| `--json` | Machine-readable output with all extracted facts and evidence |
| `--ranker bm25\|lm\|rocchio` | Text ranking model: BM25 (default), query likelihood, or BM25 with Rocchio feedback. See [IMPLEMENTATION.md](docs/IMPLEMENTATION.md#5-text-ranking-searchpy) |
| `--split development\|evaluation` | Search only one benchmark split's 60 listings (used for evaluation) |

## 6. Evaluation

```sh
python evaluate.py --split evaluation
python -m unittest discover -s tests
```

`evaluate.py` compares the baseline with the full system on a benchmark of 40 queries
and 120 manually annotated listings. It prints a retrieval table and per-field
extraction accuracy. The tests (38) should end with `OK`.

Result on the evaluation split (25 queries, 60 listings), measured once after all tuning
on the development split:

| System | P@5 | nDCG@10 | Rule-breaking listings in top 5 |
| --- | --- | --- | --- |
| BM25 keyword search (baseline) | 0.227 | 0.381 | 67% |
| BM25 + furniture type filter | 0.400 | 0.686 | 47% |
| **BM25 + all requirement checks** | **0.655** | **0.974** | **8%** |

In that run, 67 of the 69 listings marked `confirmed` were judged relevant, and none of
them broke a requirement. The metric definitions, the query-likelihood and Rocchio results
and the extraction table are in [IMPLEMENTATION.md](docs/IMPLEMENTATION.md#10-results).
The benchmark files and annotation rules are in [data/README.md](data/README.md) and
[data/LABELING.md](data/LABELING.md).

## 7. Limits

- English listings and US dollars only.
- Sizes are read only when the axis is labeled (`47"W`, `30 inches deep`).
  Unlabeled sizes such as `48 x 24 x 30`, package or seat sizes and size ranges are ignored.
- For desks, tables, sofas and dressers, a size that reads deeper than wide is treated as
  possibly mislabeled and left unknown.
- OR, negation, colors and styles are not checked.
- The benchmark is small (40 queries, 120 listings), so small score differences are not meaningful.

## Data

Listings come from the Amazon Reviews 2023 dataset (McAuley Lab;
Hou et al., "Bridging Language and Items for Retrieval and Recommendation", 2024),
filtered to six furniture categories by `data/build_corpus.py`.
