# Sentiment scoring rubric & output schema

Read this file once before scoring. It defines (a) how to assign a score, and (b) the exact JSON shape `aggregate.py` expects.

## What you're measuring

For each article, score the sentiment **toward the specific politician** — not the article's general tone. An article can be doom-and-gloom about the economy while still treating the politician sympathetically (or vice versa). Anchor on what the article says (or implies) about *this person*.

Articles are in Croatian. Read the original text — translation artifacts can flip tone.

## 5-point scale

| Score range | Label | What this looks like in Croatian political news |
|---|---|---|
| -1.0 … -0.6 | Very Negative | Corruption allegations, criminal investigations, harsh editorial condemnation, calls for resignation |
| -0.6 … -0.2 | Negative | Criticism of policy decisions, unfavorable polling coverage, opposition attacks reported sympathetically |
| -0.2 … +0.2 | Neutral | Factual reporting on official actions, procedural coverage, the politician is mentioned but not the focus |
| +0.2 … +0.6 | Positive | Favorable policy outcomes, allies' praise reported prominently, successful initiatives |
| +0.6 … +1.0 | Very Positive | Major achievements, glowing profiles, election victories, broad public praise |

Pick the granular value (e.g. `-0.45`), not just the band edge. The label is for human-readability; `aggregate.py` uses the numeric score.

## Relevance

Each article also gets a relevance tag — this controls how much weight it carries in the aggregate:

- **high** — politician is a main subject of the piece (named in headline, focus of multiple paragraphs, or quoted at length). Weight 1.0.
- **medium** — politician is discussed substantially but isn't the headline. Weight 0.5.
- **low** — passing mention only (one-line reference, name in a list, quoted in a different context). Weight 0.0 — *excluded from the average entirely*.

If a politician's coverage is *all* low-relevance, mark their `weighted_avg` as `null` and the dashboard will show "Insufficient focused coverage" rather than a misleading neutral score.

For low-relevance articles, set `score: 0.0` — they don't influence the average anyway, but keeping it neutral avoids weird outliers in the article list view.

## What to capture per article

```json
{
  "article_id": 12345,
  "title": "Plenković najavio nove mjere...",
  "url": "https://...",
  "portal": "index.hr",
  "published": "2026-04-21T14:30:00",
  "score": -0.4,
  "label": "Negative",
  "relevance": "high",
  "reasoning": "One sentence — why this score.",
  "quote": "1-2 sentences from the article that best capture the tone toward this politician."
}
```

Quotes should be lifted **verbatim** from the article (not paraphrased). They show up in the dashboard's quote highlight reel.

## Weekly summary output schema

You are scoring **one ISO week at a time** as a subagent. After scoring articles individually per the rubric above, aggregate them into one summary object **per politician** for that week, then write the file.

Output path: `dashboard/data/weeks/<ISO-week>.json` (e.g. `dashboard/data/weeks/2026-W17.json`).

```json
{
  "week": "2026-W17",
  "week_start": "2026-04-20",
  "week_end":   "2026-04-26",
  "depth": "quick" | "standard" | "deep",
  "politicians": [
    {
      "name": "Andrej Plenković",
      "n_articles": 187,        // FULL paginated count, NOT just the deep-read N
      "n_high":   42,
      "n_medium": 88,
      "n_low":    57,
      "n_deep_read": 18,        // how many got full-content scoring; the rest were summary-only
      "score": -0.43,           // weighted average per the relevance weights above
      "label": "Negative",
      "summary": "Coverage dominated by the Ustavni sud blockade narrative; SDP framing of Plenković as 'balkanski Trump' set the tone across left-leaning portals.",
      "themes": ["Ustavni sud", "Sopta nomination", "Three Seas summit"],   // omit for Quick tier
      "highlights": [
        {
          "article_id": 127744,
          "title": "Milanović Dabri: Gdje si, ustašo?",
          "url": "https://...",
          "portal": "index.hr",
          "published": "2026-04-25T19:37:00",
          "score": -0.6,
          "relevance": "high",
          "quote": "verbatim Croatian sentence that captures the tone",
          "why": "drove the most negative coverage of the week — repeated across 5 portals"
        }
      ],
      "portal_distribution": {"index.hr": 42, "net.hr": 38, "24sata.hr": 31, "jutarnji.hr": 29, "hrt.hr": 25, "dnevnik.hr": 22},
      "portal_scores":       {"index.hr": -0.51, "net.hr": -0.62, "24sata.hr": -0.32, "jutarnji.hr": -0.18, "hrt.hr": -0.08, "dnevnik.hr": -0.21}
    }
  ]
}
```

**Number of highlights by depth tier**:
- Quick: 2
- Standard: 3
- Deep: 5

**Themes**: omitted entirely in Quick tier; 3-5 short-phrase tags per politician otherwise.

**Failure modes — emit the politician explicitly, never silently drop**:
- **Zero articles for a politician this week** → `n_articles: 0, score: null, label: "No coverage", highlights: [], portal_distribution: {}, portal_scores: {}`. The dashboard renders this as "No coverage" — important for honest trend gaps.
- **All articles low-relevance** → set `score: null, label: "Insufficient focused coverage"`. Counts and portal stats still populated.

**`n_articles` honesty rule**: the count must reflect the **full paginated total** for the week — including articles you scored from title+summary alone. Truncating to just the deep-read subset would silently lie about coverage. The numerator of the weighted average is the sum of (score × weight) over **all** scored articles; the denominator is the sum of weights — same formula, applied to the complete set.

**`portal_scores`**: per-portal weighted average of article scores within the week. Used by the dashboard's portal × politician heatmap. Compute it the same way as the overall weekly score, but partitioned by `portal_name`. Only include portals with at least one non-low-relevance article that week.

## Worked example

Article: "Plenković odbio komentirati optužbe o sukobu interesa" (index.hr, 2026-04-12).

- The article centres on the prime minister refusing to address conflict-of-interest allegations against a minister in his cabinet. Reporting is sceptical of his deflection.
- Score: `-0.45` (Negative — critical framing but no direct allegation against him personally).
- Relevance: `high` (he's the headline subject).
- Reasoning: "Article frames Plenković's refusal to comment as evasion, with quoted criticism from opposition MPs."
- Quote: "Premijer je već treći put ovog tjedna izbjegao novinarska pitanja o aferi koja potresa njegovu vladu."

## Edge cases

- **Same story across portals**: If `deduplicate=true` already filtered duplicates, don't worry about it. If you spot a clear duplicate that survived, score it once with the most-covered portal and skip the rest — and note it in your final summary to the user.
- **Wire-service reuse** (HINA copy republished verbatim across 5 portals): score each instance, but expect the portal-bias warning to surface if one outlet dominates a given politician's set.
- **Politician quoted attacking someone else**: this isn't sentiment *toward* them — it's neutral or mildly positive (they're being given a platform). Don't score the target's sentiment here; that's a different politician's article.
