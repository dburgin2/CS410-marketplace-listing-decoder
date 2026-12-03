# How the labels get made

1. Use the existing `item_facts.csv` (one row per benchmark listing). `python make_label_sheet.py` creates a new sheet only when that file is absent; back up and rename an existing sheet before intentionally starting over.
2. Review each listing's source text (title, details, features, description) and fill in the annotation columns using the rules below, then save it back as CSV with the same name. Price is copied from the source. Annotate from the listing text only, without looking at search results.
3. `python make_labels.py` writes `attribute_labels.csv` and `relevance_labels.csv`

## Annotation rules

Values: a number or text when the listing states it, `?` when sources conflict or the value is ambiguous, blank when the listing does not say.

- **Width** is the overall left-to-right size seen from the front (the long side of a desk, sofa or dresser). **Depth** is front to back. **Height** is floor to top. For L-shaped and corner pieces, use the overall footprint. All values are inches; convert cm, mm and feet.
- Amazon `Product Dimensions` are written `D x W x H`, but some listings swap width and depth. Use the title and text to decide: "55 inch desk" with `55"D x 23"W` means width 55. If the text cannot settle it, enter `?` for both. Unlabeled sizes such as `21 x 25 x 24.75 inches` are `?`. When sources differ by 1 inch or less, use `Product Dimensions`; larger differences are `?`.
- Use assembled, overall product dimensions. Ignore package, seat, drawer, shelf and tabletop-only sizes. Height-adjustable items get `?` for height. If the listing sells several sizes or a set of separate pieces, enter `?` for the dimensions that differ.
- **Materials**: copy the stated material for each part (`top`, `frame`, `base` or legs, `upholstery`) and the listing's overall `Material` into `general_material`. Detail fields whose names are garbled (for example `Top Material Type Metal` with an empty value) are ignored. A material mentioned only as a finish or color (for example "walnut finish") is not a material.
- **solid_wood_top**: `yes` only when the top is stated to be solid wood (or the whole piece is solid wood with no veneer or board mentioned). `no` when the top is engineered wood, MDF, particleboard, laminate, veneer, glass, metal or stone. Otherwise blank.
- **fabric_upholstery**: `yes` for fabric, linen, polyester, velvet, microfiber or similar; `no` for leather, faux leather, vinyl, or no upholstery.
- **reclining, loveseat, office_chair, dining_chair**: for chairs and sofas, `yes` when the listing presents the item as that type and `no` when it is clearly another type. Leave blank for other categories.
- **table_type**: for tables, `side` (side, end or accent table), `coffee`, `console` or `dining`; `other` for anything else. Nightstands are treated as side tables automatically.
- **also_counts_as**: another benchmark category the item is sold as (for example `tables` for a desk sold as a "writing table"), separated by `;`. Leave blank in most cases.

The 120 listings are 20 random picks per category. They're in `benchmark_ids.csv`.

Each query is graded against every one of the 120 listings:

- **0**: wrong category, or breaks a requirement
- **1**: nothing broken, but a requirement can't be confirmed (that fact is blank or `?`)
- **2**: all requirements confirmed, but a "preferably" isn't met or can't be confirmed
- **3**: everything confirmed

## Development and evaluation splits

Keep the existing assignments in `queries.csv` and `benchmark_ids.csv`. The `split` in `item_facts.csv` must match `benchmark_ids.csv` for each `parent_asin`.

| Purpose | Queries | Candidate items | Query/item pairs |
| --- | --- | --- | --- |
| Development and tuning | 15 `development` | 60 `development` | 900 |
| Final retrieval evaluation | 25 `evaluation` | 60 `evaluation` | 1,500 |
| Search demo | User input | All 21,408 corpus items | Not a benchmark score |

- Each item split has 10 items per category. Tune extraction, query parsing, ranking and thresholds using development data only. Freeze the implementation and scoring policy before final evaluation; do not tune against evaluation labels or results.
- For attribute extraction, use the 300 attribute labels from development items for development, and the 300 from evaluation items for final reporting.
- `make_labels.py` still generates all 4,800 query/item pairs. Its relevance `split` column identifies the **query** split only. Join `benchmark_ids.csv` by `parent_asin` to obtain the **item** split. Keep a pair only when both splits equal the split being evaluated. Exclude the 2,400 cross-split pairs from development and final scoring.
- Run both the baseline and improved retrieval system against the same 60 candidate items for the selected split. Restrict the candidate pool before ranking, not after taking the top results from the full corpus.
- The remaining corpus items have no relevance judgments. Do not treat them as irrelevant or claim full-corpus benchmark scores from this 120-item annotation set.
- Review all 120 sheets before final scoring. Record queries with no confirmed relevant candidate (grade 2 or 3), and define how they are handled before looking at system results. Grade 1 means unconfirmed, not confirmed relevance; document its metric treatment separately.

Generate the labels, then join the files and apply these filters in the evaluation code. The label generator does not enforce this evaluation policy by itself.
