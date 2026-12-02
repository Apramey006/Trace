"""Run rules and models over feature tables. Uses no labels."""
from .models import score
from .postprocess import apply
from .rules import rule_hits, rule_score


def run(features, thresholds, bundles=None, sources=None) -> dict:
    """Per entity type: `table` (index-aligned), `hits` per rule, `scores` and
    `flags` for each detector that applies. IF flags use the post-processing
    stored with the threshold (none for v1/v2 thresholds). "final" is what raises
    alerts, taken from `sources` (config alert_sources); the others are for
    comparison."""
    out = {}
    for kind, table in features.items():
        hits = rule_hits(kind, table, thresholds["rules"])
        flags, scores = {}, {}
        if len(hits.columns):
            flags["rules"] = hits.any(axis=1).to_numpy()
            scores["rules"] = rule_score(kind, table, thresholds["rules"])
        if bundles and kind in bundles:
            t = thresholds["if"][kind]
            scores["if"] = score(bundles[kind], table)
            flags["if"] = apply(table, scores["if"], t["threshold"], t.get("post"))
            flags["combined"] = flags["if"] | flags.get("rules", False)
            if sources and kind in sources:
                flags["final"] = flags[sources[kind]]
        out[kind] = {"table": table, "hits": hits, "flags": flags, "scores": scores}
    return out
