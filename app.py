"""Local web page for the furniture search. The standard library is enough."""

import html
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from data.make_label_sheet import read_rows
from search import SearchEngine


HOST, PORT, LIMIT = "127.0.0.1", 8000, 10
DATA = Path(__file__).resolve().parent / "data" / "furniture.csv.gz"
MODES = (("rules", "Requirement checks"), ("bm25", "Keyword only (bm25)"))
RANKERS = (("bm25", "BM25"), ("lm", "Query likelihood"), ("rocchio", "Rocchio"))
EXAMPLES = (
    "desk under $200 and less than 48 inches wide with a metal base",
    "sofa at least 75 inches wide with fabric upholstery, preferably under $600",
    "coffee table with a glass top under $150",
    "nightstand at least 24 inches wide",
    "desk at least 55 inches wide and 25 inches deep",
)
STATUSES = {"confirmed", "needs_review", "category_only", "not_checked"}

STYLE = """
body { margin: 2rem auto; max-width: 46rem; padding: 0 1rem;
       font: 1.05rem/1.5 Georgia, "Iowan Old Style", Palatino, serif; color: #1c1917; background: #fafaf9; }
h1 { font-size: 1.7rem; font-weight: 600; margin-bottom: 0.3rem; }
.lede { margin-top: 0; color: #44403c; }
form { display: flex; flex-wrap: wrap; gap: 0.5rem 0.75rem; align-items: end; margin: 1.25rem 0 0.75rem; }
label { display: flex; flex-direction: column; gap: 0.2rem; font-size: 0.85rem; }
label.query { flex: 1 1 18rem; }
input, select, button { font: 1rem/1.3 ui-sans-serif, system-ui, sans-serif; padding: 0.4rem 0.55rem; }
input { width: 100%; box-sizing: border-box; }
button { background: #1c1917; color: #fafaf9; border: 0; cursor: pointer; }
.examples { padding: 0; list-style: none; margin: 0.5rem 0 1.25rem; }
.examples a { color: #1d4ed8; }
.error { background: #fef2f2; color: #991b1b; padding: 0.65rem 0.8rem; margin: 0.5rem 0 1rem; }
.summary { margin: 1rem 0; }
.summary p { margin: 0.25rem 0; }
.result { border-top: 1px solid #e7e5e4; padding: 0.9rem 0; }
.result h2 { font-size: 1.1rem; font-weight: 600; margin: 0 0 0.35rem; }
.result p { margin: 0.15rem 0; }
.badge { font: 600 0.75rem/1 ui-sans-serif, system-ui, sans-serif;
         padding: 0.15rem 0.45rem; border-radius: 999px; vertical-align: 0.15rem; }
.badge.confirmed { background: #dcfce7; color: #166534; }
.badge.needs_review { background: #fef3c7; color: #92400e; }
.badge.category_only { background: #dbeafe; color: #1e40af; }
.badge.not_checked { background: #e7e5e4; color: #44403c; }
"""


def load_engine(path=None):
    """Build one engine from the bundled corpus, or from `path` when given."""
    return SearchEngine(read_rows(str(path or DATA)))


def _text(value):
    return html.escape(str(value), quote=False)


def _select(name, choices, current):
    options = []
    for value, label in choices:
        selected = " selected" if value == current else ""
        options.append(f'<option value="{html.escape(value, quote=True)}"{selected}>{_text(label)}</option>')
    return f'<select id="{name}" name="{name}">{"".join(options)}</select>'


def _examples(mode, ranker):
    items = []
    for query in EXAMPLES:
        href = "/?" + urlencode({"q": query, "mode": mode, "ranker": ranker})
        items.append(f'<li><a href="{html.escape(href, quote=True)}">{_text(query)}</a></li>')
    return '<ul class="examples">' + "".join(items) + "</ul>"


def _summary(result):
    if not result:
        return ""
    lines = []
    parsed = result["parsed"]
    if parsed:
        lines.extend(f"<p>Warning: {_text(warning)}</p>" for warning in parsed["warnings"])
        lines.append(f"<p>Parsed conditions: {_text(json.dumps(parsed['hard_constraints']))}</p>")
        lines.append(f"<p>Preferences: {_text(json.dumps(parsed['preferences']))}</p>")
    lines.append(f"<p>{result['total_matches']} matches from {result['candidate_count']} candidate listings</p>")
    return '<section class="summary">' + "".join(lines) + "</section>"


def _result(row, parsed):
    attrs = row["attributes"]
    status = row["status"]
    kind = status if status in STATUSES else "not_checked"
    parts = [
        f'<article class="result"><h2>{_text(row["title"])} '
        f'<span class="badge {kind}">{_text(status)}</span></h2>',
        f"<p>Price: {_text(attrs['price'])}; W/D/H (in): "
        f"{_text(attrs['width'])}/{_text(attrs['depth'])}/{_text(attrs['height'])}</p>",
        f"<p>Materials: {_text(json.dumps(attrs['materials'], ensure_ascii=True))}</p>",
    ]
    if row["unconfirmed"]:
        parts.append(f"<p>Needs review: {_text(', '.join(row['unconfirmed']))}</p>")
    unmet = row["unmet_preferences"] + row["unconfirmed_preferences"]
    if unmet:
        parts.append(f"<p>Preferences not confirmed: {_text(', '.join(unmet))}</p>")
    if parsed:
        fields = {c["field"] for c in parsed["hard_constraints"] + parsed["preferences"]}
        for field in sorted(fields):
            evidence = row["evidence"].get(field, "No explicit evidence found")
            parts.append(f"<p>{_text(field)}: {_text(evidence)}</p>")
    parts.append("</article>")
    return "".join(parts)


def render_page(query="", mode="rules", ranker="bm25", result=None, error=None):
    """Return the search page. A missing result means the form has not been run."""
    error_html = f'<p class="error">{_text(error)}</p>' if error else ""
    results = ""
    if result and result["results"]:
        parsed = result["parsed"]
        results = "".join(_result(row, parsed) for row in result["results"])
    query_value = html.escape(query, quote=True)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Marketplace Listing Decoder</title>
<style>{STYLE}</style>
</head>
<body>
<h1>Marketplace Listing Decoder</h1>
<p class="lede">Search furniture listings by price, size and materials. A listing that does not state a fact is kept and marked for review.</p>
<form method="get" action="/">
<label class="query" for="q">Query <input id="q" type="text" name="q" value="{query_value}"></label>
<label>Mode {_select("mode", MODES, mode)}</label>
<label>Ranker {_select("ranker", RANKERS, ranker)}</label>
<button type="submit">Search</button>
</form>
{_examples(mode, ranker)}
{error_html}
{_summary(result)}
{results}
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    engine = None

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path != "/":
            self.send_error(404)
            return
        params = parse_qs(parsed.query)
        query = params.get("q", [""])[0]
        mode = params.get("mode", ["rules"])[0]
        ranker = params.get("ranker", ["bm25"])[0]
        result, error = None, None
        if query.strip():
            try:
                result = self.engine.search(query, LIMIT, mode, ranker)
            except ValueError as exc:
                error = str(exc)
        body = render_page(query, mode, ranker, result, error).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


def main():
    print("Loading listings...", flush=True)
    Handler.engine = load_engine()
    server = HTTPServer((HOST, PORT), Handler)
    print(f"Ready at http://{HOST}:{PORT}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
