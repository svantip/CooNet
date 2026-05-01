#!/usr/bin/env python3
"""Aggregate per-week subagent summaries into dashboard-ready metrics.

Usage:
    python aggregate.py <weekly.json> <metrics.json>

Reads `weekly.json` (a sorted list of weekly summary objects, one per ISO week,
each containing one entry per politician) and computes everything the dashboard
template expects. Stdlib only.
"""

import json
import statistics
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

PORTAL_BIAS_THRESHOLD = 0.60
# Surprise threshold at the week level — week scores are smoother than article
# scores, so a 0.4 deviation is editorially significant. Lower than the prior
# article-level 0.6 threshold for that reason.
SURPRISE_DELTA = 0.4
SURPRISE_FALLBACK_TOP_N = 3
SURPRISE_FALLBACK_MIN_DELTA = 0.20
HEATMAP_MIN_N = 3   # lower bar than article-level (3 since cells now aggregate over weeks)


def label_for(score):
    if score is None:
        return "Insufficient coverage"
    if score <= -0.6:
        return "Very Negative"
    if score <= -0.2:
        return "Negative"
    if score < 0.2:
        return "Neutral"
    if score < 0.6:
        return "Positive"
    return "Very Positive"


def trend_arrow(m):
    if m is None:
        return "flat"
    if m >= 0.15:
        return "up"
    if m <= -0.15:
        return "down"
    return "flat"


def weighted_mean(pairs):
    """[(value, weight), ...] -> weighted mean, or None if no weight."""
    total_w = sum(w for _, w in pairs if w)
    if total_w == 0:
        return None
    return sum(v * w for v, w in pairs if w) / total_w


def monday_of_iso_week(key):
    iso_year, week_part = key.split("-W")
    return date.fromisocalendar(int(iso_year), int(week_part), 1)


def collect_per_politician(weekly_file):
    """Return {politician_name: [week_entry_with_iso_key, ...]} preserving order."""
    by_pol = defaultdict(list)
    for week in weekly_file["weeks"]:
        wk = week["week"]
        wk_start = week.get("week_start")
        for p in week.get("politicians", []):
            entry = dict(p)
            entry["week"] = wk
            entry["week_start"] = wk_start
            by_pol[p["name"]].append(entry)
    return by_pol


def politician_aggregate(name, week_entries):
    """Compute all per-politician metrics from their list of weekly entries."""
    # Per-week score stream (article-count-weighted average across the period).
    score_pairs = [(e["score"], e.get("n_articles") or 0)
                   for e in week_entries
                   if e.get("score") is not None and (e.get("n_articles") or 0) > 0]
    weighted_avg = weighted_mean(score_pairs)

    # Volatility: population stdev of weekly scores (when ≥ 2 scored weeks).
    scored = [s for s, _ in score_pairs]
    volatility = statistics.pstdev(scored) if len(scored) >= 2 else None

    # Momentum: last scored week vs weighted mean of earlier scored weeks.
    momentum = None
    if len(score_pairs) >= 2:
        last_v, last_w = score_pairs[-1]
        earlier = score_pairs[:-1]
        earlier_mean = weighted_mean(earlier)
        if earlier_mean is not None:
            momentum = last_v - earlier_mean

    # Counts.
    n_articles = sum(e.get("n_articles") or 0 for e in week_entries)
    n_high     = sum(e.get("n_high")     or 0 for e in week_entries)
    n_medium   = sum(e.get("n_medium")   or 0 for e in week_entries)
    n_low      = sum(e.get("n_low")      or 0 for e in week_entries)

    # Portal distribution (sum of counts across weeks).
    portal_counts = defaultdict(int)
    for e in week_entries:
        for portal, cnt in (e.get("portal_distribution") or {}).items():
            portal_counts[portal] += cnt
    total_in_portals = sum(portal_counts.values())
    portal_bias_flag = None
    if total_in_portals:
        dominant_portal, dom_count = max(portal_counts.items(), key=lambda kv: kv[1])
        share = dom_count / total_in_portals
        if share >= PORTAL_BIAS_THRESHOLD:
            portal_bias_flag = {"portal": dominant_portal, "share": share, "count": dom_count}

    # Weekly trend series — one entry per week even if no coverage that week.
    weekly_series = []
    for e in week_entries:
        weekly_series.append({
            "week": e["week"],
            "week_start": e.get("week_start"),
            "score": e.get("score"),
            "n": e.get("n_articles") or 0,
        })

    # Highlights: collect every highlight across weeks, pick top-1 +/- by score
    # (relevance != "low"). Tie-break on recency.
    all_highlights = []
    for e in week_entries:
        for h in e.get("highlights") or []:
            if h.get("relevance") == "low":
                continue
            all_highlights.append(h)
    highlight_positive = max(all_highlights, key=lambda h: (h.get("score") or 0, h.get("published") or ""), default=None)
    highlight_negative = min(all_highlights, key=lambda h: (h.get("score") or 0, h.get("published") or ""), default=None)
    if highlight_positive and (highlight_positive.get("score") or 0) <= 0:
        highlight_positive = None
    if highlight_negative and (highlight_negative.get("score") or 0) >= 0:
        highlight_negative = None

    # Surprise weeks: weeks whose score deviates ≥ SURPRISE_DELTA from the
    # politician's overall weighted_avg. Falls back to top-N most-divergent.
    surprises = compute_surprises(week_entries, weighted_avg)

    return {
        "name": name,
        "weighted_avg": weighted_avg,
        "label": label_for(weighted_avg),
        "n_articles": n_articles,
        "n_high": n_high, "n_medium": n_medium, "n_low": n_low,
        "volatility": volatility,
        "momentum": momentum,
        "trend": trend_arrow(momentum),
        "portal_distribution": dict(portal_counts),
        "portal_bias_flag": portal_bias_flag,
        "weekly": weekly_series,
        "highlight_positive": highlight_positive,
        "highlight_negative": highlight_negative,
        "surprises": surprises,
    }


def compute_surprises(week_entries, weighted_avg):
    if weighted_avg is None:
        return []

    def _entry(e, delta):
        return {
            "week": e["week"],
            "week_start": e.get("week_start"),
            "score": e.get("score"),
            "delta": delta,
            "n_articles": e.get("n_articles") or 0,
            "summary": e.get("summary"),
            "themes":  e.get("themes") or [],
        }

    eligible = [(e, (e["score"] - weighted_avg))
                for e in week_entries
                if e.get("score") is not None]
    over = [_entry(e, d) for e, d in eligible if abs(d) >= SURPRISE_DELTA]
    if over:
        over.sort(key=lambda x: abs(x["delta"]), reverse=True)
        return over

    eligible.sort(key=lambda pair: abs(pair[1]), reverse=True)
    fallback = [_entry(e, d) for e, d in eligible[:SURPRISE_FALLBACK_TOP_N]
                if abs(d) >= SURPRISE_FALLBACK_MIN_DELTA]
    return fallback


def portal_politician_matrix(by_politician):
    """Per (portal, politician) weighted-mean score across weeks; cells with n>=HEATMAP_MIN_N."""
    cells = []
    for politician, weeks in by_politician.items():
        # accumulate (portal, score, weight) tuples across weeks
        per_portal_pairs = defaultdict(list)
        per_portal_count = defaultdict(int)
        for e in weeks:
            scores = e.get("portal_scores") or {}
            counts = e.get("portal_distribution") or {}
            for portal, score in scores.items():
                weight = counts.get(portal, 1)
                per_portal_pairs[portal].append((score, weight))
                per_portal_count[portal] += weight
        for portal, pairs in per_portal_pairs.items():
            n = per_portal_count[portal]
            if n < HEATMAP_MIN_N:
                continue
            avg = weighted_mean(pairs)
            if avg is None:
                continue
            cells.append({"portal": portal, "politician": politician, "avg": avg, "n": n})
    return cells


def topics_rollup(by_politician):
    """Aggregate `themes[]` lists across weeks into per-politician topic frequency + score."""
    out = {}
    for politician, weeks in by_politician.items():
        bucket = defaultdict(lambda: {"n_articles": 0, "score_pairs": []})
        for e in weeks:
            themes = e.get("themes") or []
            n_art  = e.get("n_articles") or 0
            score  = e.get("score")
            if not themes or score is None or n_art == 0:
                continue
            # split the week's article count evenly across its themes
            share = n_art / max(len(themes), 1)
            for t in themes:
                bucket[t]["n_articles"] += share
                bucket[t]["score_pairs"].append((score, share))
        rolled = []
        for theme, info in bucket.items():
            avg = weighted_mean(info["score_pairs"])
            if avg is None:
                continue
            rolled.append({
                "topic": theme,
                "n": round(info["n_articles"]),
                "avg_score": avg,
            })
        rolled.sort(key=lambda t: t["n"], reverse=True)
        out[politician] = rolled[:8]   # cap per-politician to keep dashboard clean
    return out


def weekly_stories(by_politician):
    """A chronological list of week cards per politician, populated for the new
    dashboard section that replaces the old article-level detail panel."""
    out = {}
    for politician, weeks in by_politician.items():
        out[politician] = [
            {
                "week": e["week"],
                "week_start": e.get("week_start"),
                "score": e.get("score"),
                "label": label_for(e.get("score")),
                "n_articles": e.get("n_articles") or 0,
                "n_high":     e.get("n_high")     or 0,
                "n_medium":   e.get("n_medium")   or 0,
                "n_low":      e.get("n_low")      or 0,
                "summary":    e.get("summary") or "",
                "themes":     e.get("themes") or [],
                "highlights": e.get("highlights") or [],
            }
            for e in weeks
        ]
    return out


def build_metrics(weekly):
    by_politician = collect_per_politician(weekly)

    politicians = []
    portals_seen = set()
    total_articles = 0

    for name, weeks in by_politician.items():
        agg = politician_aggregate(name, weeks)
        politicians.append(agg)
        total_articles += agg["n_articles"]
        portals_seen.update(agg["portal_distribution"].keys())

    politicians.sort(key=lambda p: (p["weighted_avg"] is None, p["weighted_avg"] or 0))

    return {
        "summary": {
            "depth": weekly.get("depth", "standard"),
            "date_from": weekly.get("date_from"),
            "date_to":   weekly.get("date_to"),
            "total_articles": total_articles,
            "n_politicians": len(politicians),
            "n_weeks": len(weekly.get("weeks") or []),
            "portals_seen": sorted(portals_seen),
            "stats": weekly.get("stats", {}),
        },
        "politicians": politicians,
        "portal_politician_matrix": portal_politician_matrix(by_politician),
        "topics":        topics_rollup(by_politician),
        "weekly_stories": weekly_stories(by_politician),
        # co_mentions intentionally omitted in this iteration — the new subagent
        # contract doesn't carry them. The dashboard hides empty co-mention sections.
        "co_mentions": {},
    }


def main(argv):
    if len(argv) != 3:
        print("Usage: aggregate.py <weekly.json> <metrics.json>", file=sys.stderr)
        return 2
    weekly_path, metrics_path = Path(argv[1]), Path(argv[2])
    weekly = json.loads(weekly_path.read_text())
    metrics = build_metrics(weekly)
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2))
    print(f"Wrote {metrics_path} ({len(metrics['politicians'])} politicians, "
          f"{metrics['summary']['total_articles']} articles, "
          f"{metrics['summary']['n_weeks']} weeks)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
