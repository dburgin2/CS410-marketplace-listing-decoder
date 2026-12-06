# Tutorial: a five-minute tour

A short, copy-and-paste tour of the Marketplace Listing Decoder, in the order used in the
tutorial video. Each step lists the command and what to look for in the output. The
[README](../README.md) has the full reference and [IMPLEMENTATION.md](IMPLEMENTATION.md)
explains how it works.

Run every command from the repository folder. Put queries in **single quotes**, because
`$` has a special meaning in bash, zsh and PowerShell. Use `python3` (macOS/Linux) or
`py` (Windows) if `python` is not found.

## 0. Setup

```sh
git clone https://github.com/dburgin2/CS410-marketplace-listing-decoder.git
cd CS410-marketplace-listing-decoder
python3 --version
```

Python 3.10 or newer is required. There are no packages to install and no API keys.

## 1. Search with requirements

```sh
python3 search.py 'desk under $200 and less than 48 inches wide with a metal base' --limit 3
```

Look for:

- `Parsed conditions`: how the query was understood (price, width, metal base). Anything
  missing here was **not** checked.
- `(confirmed)`: every requirement was found in the listing and satisfied.
- The evidence lines under each result, for example `base_metal: base material: Alloy Steel`
  and the dimensions string the width came from.

The first run takes a few seconds because it indexes 21,408 listings.

## 2. Compare with plain keyword search

```sh
python3 search.py 'desk under $200 and less than 48 inches wide with a metal base' --mode bm25 --limit 3
```

Every result is `not_checked`. The first result is a desk whose dimensions say 48" wide.
That is not *less than* 48, so the checked search above leaves it out.

## 3. Search your own listings

```sh
cat examples/web_listings.jsonl
python3 search.py 'desk under $200 and less than 48 inches wide with a solid wood top' --input examples/web_listings.jsonl
```

Each line is one listing with a `title`, a `url` and a `description`. Look for:

- The first desk is `confirmed`. Its `120 cm` width was converted to inches.
- The second desk is `needs_review`: it never states its width or top material, so it is
  kept and the missing facts are listed instead of guessed.
- The third desk (60 inches wide) breaks a requirement and is not shown.

## 4. Soft preferences and unclear queries

```sh
python3 search.py 'sofa at least 75 inches wide with fabric upholstery, preferably under $600' --limit 2
python3 search.py 'desk under 48'
```

Words after `preferably` only change the order of the results. The second command is
rejected with `Dimensions need an axis and a unit; prices need $ or 'dollars'.` instead of
being guessed.

## 5. Web interface

```sh
python3 app.py
```

Wait for `Ready at http://127.0.0.1:8000/`, then open that address. Click one of the
example queries. Each result shows the price, size, materials and a "Why it matched"
section with the evidence. Use the dropdowns to switch between requirement checks and the
keyword baseline, or between the BM25, query likelihood and Rocchio rankers. Press
Ctrl+C in the terminal to stop the server.

## 6. Evaluation and tests

```sh
python3 evaluate.py --split evaluation
python3 -m unittest discover -s tests
```

`evaluate.py` finishes in about a second. The `bm25 text only` row is the keyword
baseline and `bm25 + rules` is the full system; the table is explained in
[IMPLEMENTATION.md](IMPLEMENTATION.md#10-results). The tests should end with `OK`.
