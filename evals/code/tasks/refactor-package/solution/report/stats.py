def summarize(rows):
    scores = [float(r["score"]) for r in rows if r.get("score")]
    if not scores:
        return {"count": len(rows), "mean": 0.0, "best": "-"}
    best = max(rows, key=lambda r: float(r["score"] or 0))["name"]
    return {"count": len(rows), "mean": sum(scores) / len(scores), "best": best}
