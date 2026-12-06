import csv
import io


def generate(csv_text):
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    scores = [float(r["score"]) for r in rows if r.get("score")]
    names = [r["name"] for r in rows]
    if scores:
        mean = sum(scores) / len(scores)
        best = max(rows, key=lambda r: float(r["score"] or 0))["name"]
    else:
        mean, best = 0.0, "-"
    lines = [f"Students: {len(names)}", f"Mean score: {mean:.1f}", f"Best: {best}"]
    return "\n".join(lines)
