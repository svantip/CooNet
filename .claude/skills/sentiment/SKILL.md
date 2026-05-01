---
name: sentiment
description: Build a sentiment analysis dashboard for Croatian political figures using the CooNet MCP server. Use this skill whenever the user wants sentiment analysis, public perception tracking, media tone analysis, or political figure comparison based on Croatian news coverage — even if they don't say "dashboard" explicitly.
---

Build an interactive sentiment dashboard for Croatian political figures from CooNet's NER-tagged news corpus. The skill achieves **full coverage of every article in the date range** by fanning out to per-week subagents that page through the database, score articles privately, and return small structured summaries — so the main agent's context never sees raw article text and can analyse months of dense coverage cheaply.

The skill is split into a thin orchestration layer (this file) plus bundled assets:

- `references/scoring_rubric.md` — the -1..+1 article-scoring rubric **and** the weekly summary schema. The subagents read this; the main agent does not.
- `scripts/combine_weeks.py` — merges per-week files into `weekly.json`.
- `scripts/aggregate.py` — turns `weekly.json` into `metrics.json` (weighted averages, volatility, momentum, portal heatmap, surprise weeks, topic rollup, weekly stories).
- `scripts/render.py` — substitutes JSON into `assets/dashboard_template.html`.

## Usage

```
/sentiment Milanović, Plenković
/sentiment                              # auto-discover top politicians
/sentiment Kekin, Tomašević --days 14   # custom time window
```

`$ARGUMENTS` may contain a comma-separated list of names and/or `--days N` (default 30).

## Step 1 — Orient

Call `get_stats()`. Capture the result — it gets passed through to `combine_weeks.py` so the dashboard header can show DB-wide totals. Save it temporarily:

```bash
mkdir -p dashboard/data
# Write the get_stats result to dashboard/data/_stats.json
```

## Step 2 — Identify politicians

If `$ARGUMENTS` named politicians, use those. Otherwise:

1. `get_entity_mentions(entity_type="PER", limit=30)`.
2. Filter to Croatian politicians (exclude athletes, foreign leaders, celebrities, non-political figures).
3. Pick top 5-6 by mention count.

## Step 3 — Ask the user for analysis depth

Use `AskUserQuestion` to offer three tiers. The tier is passed verbatim to every subagent.

| Tier | What you get | Cost |
|---|---|---|
| **Quick** | 2 highlight quotes per week per politician, no themes | Fastest |
| **Standard** *(recommended)* | 3 highlights + per-politician themes per week, full heatmap | Default |
| **Deep** | 5 highlights, more thorough theme inference, larger deep-read article budget per week | Most thorough |

## Step 4 — Compute the ISO-week list

Convert the date range into Mon–Sun ISO weeks. Run this inline:

```bash
python3 -c "
import json, sys
from datetime import date, timedelta
days = $DAYS_BACK   # int from --days flag, default 30
end = date.today()
start = end - timedelta(days=days)
# walk Mondays
cursor = start - timedelta(days=start.weekday())
weeks = []
while cursor <= end:
    iy, iw, _ = cursor.isocalendar()
    weeks.append({
        'week': f'{iy}-W{iw:02d}',
        'week_start': cursor.isoformat(),
        'week_end':   (cursor + timedelta(days=6)).isoformat(),
    })
    cursor += timedelta(days=7)
print(json.dumps(weeks))
"
```

Save the resulting list. Each entry becomes one subagent dispatch.

## Step 5 — Fan out subagents in batches of 5

For each chunk of 5 weeks (or fewer for the last batch), dispatch 5 `Agent` tool calls **in a single message** so they run in parallel. Wait for all 5 to finish before starting the next chunk.

The subagent prompt template (substitute `<<...>>` placeholders):

```
You are a sentiment-analysis subagent for one ISO week of Croatian political news.

INPUTS:
- Week: <<WEEK_KEY>>  (e.g. 2026-W17)
- Window: <<WEEK_START>> → <<WEEK_END>>  (ISO dates, inclusive)
- Politicians: <<COMMA_SEPARATED_NAMES>>
- Depth tier: <<DEPTH>>   (quick | standard | deep)
- Read this rubric file ONCE at the start: .claude/skills/sentiment/references/scoring_rubric.md
  It defines: the -1..+1 article-scoring scale, the relevance weights, AND the exact weekly summary JSON schema you must emit.
- Output path: dashboard/data/weeks/<<WEEK_KEY>>.json

PROCEDURE — full-coverage paginated fetch:
For EACH politician:
  1. Discovery pass — paginate cheaply with summaries only:
       page = 1
       loop:
         r = get_articles_by_entity(
             entity_text=<name>, entity_type="PER",
             date_from="<<WEEK_START>>", date_to="<<WEEK_END>>",
             include_content=False, deduplicate=True,
             limit=20, page=page,
         )
         accumulate r["items"] into a list, deduping by article id
         if len(accumulated) >= r["total"]: break
         if page >= 25: STOP and warn (safety cap)
         page += 1
  2. Triage relevance from title + summary. The politician's name in the title or
     repeated in the summary → high-relevance candidate. Pick the top 20 (Quick),
     30 (Standard), or 50 (Deep) for full content.
  3. For those top-N, call get_article(article_id) and read the full body.
  4. Score every article (full-content for the deep-read top-N, title+summary
     scoring for the rest) per the rubric. Apply relevance tags.
  5. Aggregate into ONE weekly summary object per the schema in the rubric file.
     CRITICAL: n_articles must be the FULL paginated count, not just the deep-read N.
     The score is a relevance-weighted average (high=1.0, medium=0.5, low excluded).
     Compute portal_distribution (counts) AND portal_scores (weighted avg per portal).
  6. If a politician has zero articles for the week, still emit them with
     n_articles=0, score=null, label="No coverage".

OUTPUT:
Write a JSON file to dashboard/data/weeks/<<WEEK_KEY>>.json containing the week
shell ({ week, week_start, week_end, depth, politicians: [...] }) per the schema.

Return only a one-line confirmation: "Wrote <path> — <politician>: <n_articles> articles (deep-read <n_deep>); …".
Do NOT echo article content back. The orchestrator does not need it.
```

After each batch, sanity-check that all 5 expected files exist in `dashboard/data/weeks/` before launching the next batch.

## Step 6 — Combine

```bash
python .claude/skills/sentiment/scripts/combine_weeks.py \
    dashboard/data/weeks \
    dashboard/data/weekly.json \
    --depth=<<DEPTH>> \
    --date-from=<<FIRST_WEEK_MONDAY>> \
    --date-to=<<LAST_WEEK_SUNDAY>> \
    --stats=dashboard/data/_stats.json
```

## Step 7 — Aggregate

```bash
python .claude/skills/sentiment/scripts/aggregate.py \
    dashboard/data/weekly.json \
    dashboard/data/metrics.json
```

## Step 8 — Render

```bash
python .claude/skills/sentiment/scripts/render.py \
    dashboard/data/weekly.json \
    dashboard/data/metrics.json \
    .claude/skills/sentiment/assets/dashboard_template.html \
    dashboard/sentiment.html
```

After rendering, point the user at `dashboard/sentiment.html` and stop.

Keep your final user-facing reply short — a few sentences with the headline finding (e.g. "Plenković trends down across the period, mostly driven by Constitutional Court coverage on net.hr; momentum has begun reversing in the last week"). The dashboard is the deliverable.

## Edge cases

- **All politicians have zero coverage one week**: subagents still emit them with `n_articles: 0`. The trend chart will show a gap; the dashboard's "No coverage" label appears in the weekly stories.
- **Politician with no coverage anywhere in the window**: handled the same way — every weekly summary marks them empty. The card shows "Insufficient coverage".
- **One subagent fails mid-batch**: re-dispatch only that week's subagent. `combine_weeks.py` will pick up whatever's in the directory, so a re-run is idempotent.
- **Coverage cap hit (>500 articles in one politician×week)**: the subagent should warn in its return message. Note this in your final reply so the user knows that week was capped.
