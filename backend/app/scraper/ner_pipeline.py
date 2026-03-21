"""NER pipeline — extract named entities from article content using spaCy."""

import logging
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, Entity

logger = logging.getLogger("scraper.ner")

# Lazy-loaded spaCy model
_nlp = None


def _get_nlp():
    global _nlp
    if _nlp is None:
        import spacy
        try:
            _nlp = spacy.load("hr_core_news_lg")
            logger.info("Loaded spaCy model: hr_core_news_lg")
        except OSError:
            try:
                _nlp = spacy.load("hr_core_news_sm")
                logger.warning("Fell back to hr_core_news_sm (install hr_core_news_lg for better results)")
            except OSError:
                logger.error(
                    "No Croatian spaCy model found. Install with: "
                    "python -m spacy download hr_core_news_lg"
                )
                raise
    return _nlp


def extract_entities(text: str) -> list[dict]:
    """Extract named entities from text, lemmatized and deduplicated."""
    if not text or len(text) < 20:
        return []

    nlp = _get_nlp()

    max_len = 100_000
    if len(text) > max_len:
        text = text[:max_len]

    doc = nlp(text)

    entities = []
    seen = set()
    for ent in doc.ents:
        # Use lemma for canonical form, fall back to surface text
        lemma = (ent.lemma_ or ent.text).strip()
        # Title-case for consistency (e.g. "hrvatska" → "Hrvatska")
        if lemma:
            lemma = lemma[0].upper() + lemma[1:]
        key = (ent.label_, lemma.lower())
        if key in seen:
            continue
        seen.add(key)
        entities.append({
            "entity_type": ent.label_,
            "entity_text": lemma,
            "start_char": ent.start_char,
            "end_char": ent.end_char,
        })

    return entities


async def process_article_ner(db: AsyncSession, article: Article):
    """Run NER on a single article and save entities."""
    if not article.content:
        return

    entities = extract_entities(article.content)

    for e in entities:
        db.add(Entity(
            article_id=article.id,
            entity_type=e["entity_type"],
            entity_text=e["entity_text"],
            start_char=e["start_char"],
            end_char=e["end_char"],
        ))


async def process_untagged_articles(db: AsyncSession, batch_size: int = 50):
    """Find articles without entities and run NER on them."""
    q = (
        select(Article)
        .where(Article.content.isnot(None), Article.content != "")
        .where(
            ~Article.id.in_(
                select(Entity.article_id).distinct()
            )
        )
        .limit(batch_size)
    )
    result = await db.execute(q)
    articles = result.scalars().all()

    if not articles:
        logger.info("No untagged articles found")
        return 0

    logger.info(f"Processing NER for {len(articles)} articles...")
    for article in articles:
        try:
            await process_article_ner(db, article)
        except Exception as e:
            logger.error(f"NER failed for article {article.id}: {e}")

    await db.commit()
    logger.info(f"NER complete for {len(articles)} articles")
    return len(articles)


async def reprocess_all_entities(db: AsyncSession, batch_size: int = 100) -> int:
    """Delete all entities and re-run NER with lemmatization on every article."""
    from sqlalchemy import delete

    # Clear existing entities
    await db.execute(delete(Entity))
    await db.flush()
    logger.info("Cleared all entities for reprocessing")

    # Fetch all articles with content
    q = select(Article).where(Article.content.isnot(None), Article.content != "")
    result = await db.execute(q)
    articles = list(result.scalars().all())

    total = len(articles)
    logger.info(f"Reprocessing NER for {total} articles...")

    processed = 0
    for article in articles:
        try:
            await process_article_ner(db, article)
            processed += 1
            if processed % batch_size == 0:
                await db.flush()
                logger.info(f"  {processed}/{total}...")
        except Exception as e:
            logger.error(f"NER failed for article {article.id}: {e}")

    await db.commit()
    logger.info(f"NER reprocessing complete: {processed}/{total} articles")
    return processed
