"""Per-portal extraction-success stats for the thesis evaluation table.

Computes, per portal, the real extraction success rate from scrape-run logs:
    success = SUM(content_fetched) / SUM(articles_found)

Reads the connection string from DATABASE_URL (asyncpg DSN). Override with
COONET_DB_URL if you port-forward production to localhost, e.g.:

    COONET_DB_URL=postgresql://coonet:PASS@localhost:5432/coonet \
        python scripts/extraction_stats.py
"""
import asyncio
import os

import asyncpg

QUERY = """
SELECT
    p.name                                                        AS portal,
    p.feed_type                                                   AS tip,
    COALESCE(SUM(srp.articles_found), 0)                          AS kandidata,
    COALESCE(SUM(srp.content_fetched), 0)                         AS dohvaceno,
    ROUND(100.0 * SUM(srp.content_fetched)
          / NULLIF(SUM(srp.articles_found), 0), 1)                AS uspjeh_pct,
    (SELECT COUNT(*) FROM articles a WHERE a.portal_id = p.id)     AS pohranjeno
FROM portals p
LEFT JOIN scrape_run_portals srp ON srp.portal_id = p.id
GROUP BY p.id, p.name, p.feed_type
ORDER BY uspjeh_pct DESC NULLS LAST;
"""


def _dsn() -> str:
    dsn = os.environ.get("COONET_DB_URL") or os.environ.get("DATABASE_URL", "")
    # asyncpg wants a plain postgresql:// DSN, not the SQLAlchemy +asyncpg form.
    return dsn.replace("postgresql+asyncpg://", "postgresql://")


async def main() -> None:
    conn = await asyncpg.connect(_dsn())
    try:
        rows = await conn.fetch(QUERY)
    finally:
        await conn.close()

    head = f"{'portal':22} {'tip':8} {'kandidata':>10} {'dohvaceno':>10} {'uspjeh%':>8} {'pohranjeno':>11}"
    print(head)
    print("-" * len(head))
    for r in rows:
        print(
            f"{r['portal']:22} {str(r['tip']):8} {r['kandidata']:>10} "
            f"{r['dohvaceno']:>10} {str(r['uspjeh_pct']):>8} {r['pohranjeno']:>11}"
        )


if __name__ == "__main__":
    asyncio.run(main())
