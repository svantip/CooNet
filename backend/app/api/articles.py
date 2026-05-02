from datetime import date, datetime, time, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.auth import require_read_key
from app.database import get_db
from app.models import Article, EntityMention, EntityTerm
from app.quality import entity_canonical_table
from app.schemas import ArticleList, ArticleOut, EntityFacet, EntityFacetList, EntityOut

router = APIRouter()


def _canonical_match_subquery(entity_text: str, entity_type: str | None):
    """Return a subquery of article_ids whose mentions canonicalize to entity_text.

    Matches when either the term itself or the term's canonical target has
    the given (entity_type, entity_text). Blocked terms are excluded.
    """
    term = aliased(EntityTerm)
    canon = aliased(EntityTerm)

    canon_text = func.coalesce(canon.entity_text, term.entity_text)
    canon_type = func.coalesce(canon.entity_type, term.entity_type)

    q = (
        select(EntityMention.article_id)
        .join(term, term.id == EntityMention.term_id)
        .outerjoin(canon, canon.id == term.canonical_id)
        .where(~term.blocked)
        .where(or_(canon.id.is_(None), ~canon.blocked))
        .where(canon_text == entity_text)
    )
    if entity_type:
        q = q.where(canon_type == entity_type)
    return q


@router.get("", response_model=ArticleList, dependencies=[Depends(require_read_key)])
async def list_articles(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    portal_id: int | None = None,
    search: str | None = None,
    category: str | None = None,
    entity_type: str | None = None,
    entity_text: str | None = None,
    entity_text_2: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    db: AsyncSession = Depends(get_db),
):
    q = select(Article).options(
        selectinload(Article.portal),
        selectinload(Article.mentions)
        .selectinload(EntityMention.term)
        .selectinload(EntityTerm.canonical),
    )

    if portal_id:
        q = q.where(Article.portal_id == portal_id)
    if category:
        q = q.where(Article.normalized_category == category)
    if search:
        pattern = f"%{search}%"
        q = q.where(or_(Article.title.ilike(pattern), Article.content.ilike(pattern)))
    if entity_text:
        q = q.where(Article.id.in_(_canonical_match_subquery(entity_text, entity_type)))
    if entity_text_2:
        q = q.where(Article.id.in_(_canonical_match_subquery(entity_text_2, None)))
    if date_from:
        q = q.where(Article.published >= datetime.combine(date_from, time.min, tzinfo=timezone.utc))
    if date_to:
        q = q.where(Article.published <= datetime.combine(date_to, time.max, tzinfo=timezone.utc))

    count_q = select(func.count()).select_from(q.subquery())
    total = (await db.execute(count_q)).scalar() or 0

    q = q.order_by(Article.published.desc())
    q = q.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(q)
    articles = result.scalars().unique().all()

    # Restrict the chips on each article to canonical entities that pass the
    # global threshold. The view already encodes the threshold, so the set of
    # allowed (type, text) pairs is just everything `entity_canonical` exposes.
    allowed_rows = await db.execute(
        select(entity_canonical_table.c.entity_type, entity_canonical_table.c.entity_text)
    )
    allowed_canonical: set[tuple[str, str]] = {(r[0], r[1]) for r in allowed_rows}

    items = []
    for a in articles:
        # Collapse mentions to unique canonical (type, text), skipping blocked
        # and anything filtered out of `entity_canonical`.
        seen: set[tuple[str, str]] = set()
        canonical_entities: list[EntityOut] = []
        for m in a.mentions:
            term = m.term
            if term.blocked:
                continue
            canon = term.canonical
            if canon is not None and canon.blocked:
                continue
            etype = canon.entity_type if canon else term.entity_type
            etext = canon.entity_text if canon else term.entity_text
            key = (etype, etext)
            if key in seen:
                continue
            if key not in allowed_canonical:
                continue
            seen.add(key)
            canonical_entities.append(EntityOut(entity_type=etype, entity_text=etext))

        out = ArticleOut.model_validate(a)
        out.entities = canonical_entities
        out.portal_name = a.portal.name if a.portal else None
        items.append(out)

    return ArticleList(items=items, total=total, page=page, page_size=page_size)


@router.get("/categories", response_model=list[str], dependencies=[Depends(require_read_key)])
async def list_categories(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Article.normalized_category)
        .where(Article.normalized_category.isnot(None), Article.normalized_category != "")
        .distinct()
        .order_by(Article.normalized_category)
    )
    return [row[0] for row in result]


_ALLOWED_ENTITY_TYPES = ("PER", "ORG", "LOC")


@router.get(
    "/entities/facets",
    response_model=EntityFacetList,
    dependencies=[Depends(require_read_key)],
)
async def entity_facets(
    entity_type: str | None = None,
    search: str | None = None,
    limit: int = Query(10, ge=1, le=100),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    ec = entity_canonical_table.c
    q = (
        select(ec.entity_type, ec.entity_text, ec.mention_count.label("count"))
        .where(ec.entity_type.in_(_ALLOWED_ENTITY_TYPES))
        .where(ec.quality_score >= min_quality)
        .order_by(ec.mention_count.desc())
        .limit(limit)
    )
    if entity_type:
        q = q.where(ec.entity_type == entity_type)
    if search:
        q = q.where(ec.entity_text.ilike(f"%{search}%"))

    result = await db.execute(q)
    facets = [
        EntityFacet(entity_type=row[0], entity_text=row[1], count=row[2])
        for row in result
    ]
    return EntityFacetList(facets=facets)
