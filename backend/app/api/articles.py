from datetime import date, datetime, time, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import Article, Entity, Portal
from app.quality import quality_subquery
from app.schemas import ArticleList, ArticleOut, EntityFacet, EntityFacetList

router = APIRouter()


@router.get("", response_model=ArticleList)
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
        selectinload(Article.portal), selectinload(Article.entities)
    )

    if portal_id:
        q = q.where(Article.portal_id == portal_id)
    if category:
        q = q.where(Article.normalized_category == category)
    if search:
        pattern = f"%{search}%"
        q = q.where(or_(Article.title.ilike(pattern), Article.content.ilike(pattern)))
    if entity_text:
        sub1 = select(Entity.article_id).where(Entity.entity_text == entity_text)
        if entity_type:
            sub1 = sub1.where(Entity.entity_type == entity_type)
        q = q.where(Article.id.in_(sub1))
    if entity_text_2:
        sub2 = select(Entity.article_id).where(Entity.entity_text == entity_text_2)
        q = q.where(Article.id.in_(sub2))
    if date_from:
        q = q.where(Article.published >= datetime.combine(date_from, time.min, tzinfo=timezone.utc))
    if date_to:
        q = q.where(Article.published <= datetime.combine(date_to, time.max, tzinfo=timezone.utc))

    # Count
    count_q = select(func.count()).select_from(q.subquery())
    total = (await db.execute(count_q)).scalar() or 0

    # Paginate
    q = q.order_by(Article.published.desc())
    q = q.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(q)
    articles = result.scalars().all()

    items = []
    for a in articles:
        out = ArticleOut.model_validate(a)
        out.portal_name = a.portal.name if a.portal else None
        items.append(out)

    return ArticleList(items=items, total=total, page=page, page_size=page_size)


@router.get("/categories", response_model=list[str])
async def list_categories(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Article.normalized_category)
        .where(Article.normalized_category.isnot(None), Article.normalized_category != "")
        .distinct()
        .order_by(Article.normalized_category)
    )
    return [row[0] for row in result]


_ALLOWED_ENTITY_TYPES = ("PER", "ORG", "LOC")


@router.get("/entities/facets", response_model=EntityFacetList)
async def entity_facets(
    entity_type: str | None = None,
    search: str | None = None,
    limit: int = Query(10, ge=1, le=100),
    min_quality: float = Query(0.3, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
):
    q = (
        select(Entity.entity_type, Entity.entity_text, func.count().label("count"))
        .where(Entity.entity_type.in_(_ALLOWED_ENTITY_TYPES))
        .where(Entity.entity_text.in_(quality_subquery(min_quality)))
        .group_by(Entity.entity_type, Entity.entity_text)
        .order_by(func.count().desc())
        .limit(limit)
    )
    if entity_type:
        q = q.where(Entity.entity_type == entity_type)
    if search:
        q = q.where(Entity.entity_text.ilike(f"%{search}%"))

    result = await db.execute(q)
    facets = [
        EntityFacet(entity_type=row[0], entity_text=row[1], count=row[2])
        for row in result
    ]
    return EntityFacetList(facets=facets)
