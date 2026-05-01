"""Entity term curation API.

Each action is a single-row update on `entity_terms`. After any mutation we
refresh the `entity_canonical` materialized view so read paths see the change.
"""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import Integer, and_, cast, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql import ColumnElement

from app.database import get_db
from app.models import Article, EntityMention, EntityTerm, Portal
from app.quality import get_entity_min_articles

router = APIRouter()


# ── Schemas ─────────────────────────────────────────────────────────────

class TermOut(BaseModel):
    id: int
    entity_type: str
    entity_text: str
    canonical_id: int | None
    canonical_text: str | None
    blocked: bool
    mention_count: int
    article_count: int
    curated_at: datetime | None
    # Heuristic quality signals — populated on the uncurated listing to help
    # operators spot likely-garbage terms. Empty/defaults on other listings.
    flags: list[str] = []
    suspicion_score: int = 0
    sample_title: str | None = None


class TermListResponse(BaseModel):
    items: list[TermOut]
    total: int


class TermSearchOut(BaseModel):
    id: int
    entity_type: str
    entity_text: str


class TermSearchResponse(BaseModel):
    items: list[TermSearchOut]


class TermArticleOut(BaseModel):
    id: int
    title: str
    url: str
    published: datetime | None
    portal_name: str | None


class TermArticleListResponse(BaseModel):
    items: list[TermArticleOut]
    total: int


class PatchTermRequest(BaseModel):
    action: Literal["block", "unblock", "retype", "merge", "unmerge"]
    target_type: str | None = None
    target_term_id: int | None = None


# ── Internals ───────────────────────────────────────────────────────────

_ALLOWED_TYPES = {"PER", "ORG", "LOC"}


async def _refresh_canonical(db: AsyncSession) -> None:
    """Refresh the entity_canonical materialized view concurrently.

    Must run outside a transaction, so we commit any pending work first.
    """
    await db.commit()
    await db.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY entity_canonical"))
    await db.commit()


def _term_counts_subquery():
    """Per-term mention + article counts from entity_mentions."""
    return (
        select(
            EntityMention.term_id.label("term_id"),
            func.count().label("mention_count"),
            func.count(func.distinct(EntityMention.article_id)).label("article_count"),
        )
        .group_by(EntityMention.term_id)
        .subquery()
    )


# ── Suspicion heuristics ────────────────────────────────────────────────
#
# These are pure surface-form checks that flag likely-garbage terms so the
# operator's attention lands on them first. None of them are hard filters —
# a flagged term may still be legitimate and the operator decides.

# Croatian stopwords that should never appear between word boundaries inside
# a proper noun. `i`, `u`, `o`, `s` are omitted — too many false positives
# against single-letter initials.
_STOPWORD_INSIDE_RE = (
    r"\y(sa|na|od|za|je|do|iz|te|ili|ali|ni|pa|uz|ka|ko|koji|koja|"
    r"kao|sve|svi|taj|ova|ovaj|ovog|ovoj|tog|svoj|sam|nije|bio|bila)\y"
)


def _suspicion_flag_exprs() -> dict[str, ColumnElement[bool]]:
    """SQL expressions for each flag name. All columns refer to entity_terms."""
    t = EntityTerm.entity_text
    etype = EntityTerm.entity_type
    return {
        "short": func.length(t) < 3,
        "lowercase_start": t.op("~")(r"^[a-zčćšđž]"),
        "has_punct": t.op("~")(r'[.,/\\()\[\]{}"<>?!;:@#$%^&*=+|~`]'),
        "has_digit": t.op("~")(r"[0-9]"),
        "single_token_per": and_(etype == "PER", t.op("!~")(r"\s")),
        "stopword_inside": t.op("~*")(_STOPWORD_INSIDE_RE),
        "many_tokens": (
            func.array_length(func.regexp_split_to_array(t, r"\s+"), 1) >= 5
        ),
    }


def _sample_title_subquery():
    """A single article title where the term appears — for operator context."""
    return (
        select(Article.title)
        .select_from(EntityMention)
        .join(Article, Article.id == EntityMention.article_id)
        .where(EntityMention.term_id == EntityTerm.id)
        .limit(1)
        .correlate(EntityTerm)
        .scalar_subquery()
    )


# ── Endpoints ───────────────────────────────────────────────────────────

@router.get("/terms/uncurated", response_model=TermListResponse)
async def list_uncurated_terms(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    min_mentions: int = Query(20, ge=1),
    min_articles: int | None = Query(None, ge=1),
    entity_type: str | None = Query(None),
    search: str | None = Query(None),
    sort: Literal["mentions", "suspicion", "articles"] = Query("mentions"),
    direction: Literal["asc", "desc"] = Query("desc"),
    suspicious_only: bool = Query(False),
    db: AsyncSession = Depends(get_db),
):
    """Top non-blocked, non-canonicalized, non-curated terms.

    These are what an operator should triage next. Each row carries a set of
    heuristic `flags` (and a summed `suspicion_score`) so the UI can make
    likely-garbage terms jump out from the long tail of legitimate ones.
    """
    if min_articles is None:
        min_articles = await get_entity_min_articles(db)

    counts = _term_counts_subquery()
    canon = aliased(EntityTerm)
    flag_exprs = _suspicion_flag_exprs()
    flag_names = list(flag_exprs.keys())

    score_expr = sum(
        (cast(expr, Integer) for expr in flag_exprs.values()),
        start=cast(0, Integer),
    ).label("suspicion_score")

    flag_columns = [expr.label(f"flag_{name}") for name, expr in flag_exprs.items()]

    base = (
        select(
            EntityTerm.id,
            EntityTerm.entity_type,
            EntityTerm.entity_text,
            EntityTerm.canonical_id,
            canon.entity_text.label("canonical_text"),
            EntityTerm.blocked,
            counts.c.mention_count,
            counts.c.article_count,
            EntityTerm.curated_at,
            score_expr,
            _sample_title_subquery().label("sample_title"),
            *flag_columns,
        )
        .select_from(EntityTerm)
        .join(counts, counts.c.term_id == EntityTerm.id)
        .outerjoin(canon, canon.id == EntityTerm.canonical_id)
        .where(EntityTerm.curated_at.is_(None))
        .where(~EntityTerm.blocked)
        .where(EntityTerm.canonical_id.is_(None))
        .where(counts.c.mention_count >= min_mentions)
        .where(counts.c.article_count >= min_articles)
    )
    if entity_type:
        base = base.where(EntityTerm.entity_type == entity_type)
    if search:
        base = base.where(EntityTerm.entity_text.ilike(f"%{search}%"))
    if suspicious_only:
        # At least one flag must fire. OR-ing the boolean exprs is cheaper
        # than filtering on the summed score (no CASE wrapping).
        any_flag = flag_exprs[flag_names[0]]
        for name in flag_names[1:]:
            any_flag = any_flag | flag_exprs[name]
        base = base.where(any_flag)

    total_q = select(func.count()).select_from(base.subquery())
    total = (await db.execute(total_q)).scalar() or 0

    def _dir(col):
        return col.asc() if direction == "asc" else col.desc()

    if sort == "suspicion":
        base = base.order_by(
            _dir(score_expr),
            counts.c.mention_count.desc(),
        )
    elif sort == "articles":
        base = base.order_by(
            _dir(counts.c.article_count),
            counts.c.mention_count.desc(),
        )
    else:
        base = base.order_by(_dir(counts.c.mention_count))

    base = base.offset(offset).limit(limit)
    rows = (await db.execute(base)).all()

    items = []
    for r in rows:
        flags = [name for name in flag_names if getattr(r, f"flag_{name}")]
        items.append(
            TermOut(
                id=r.id,
                entity_type=r.entity_type,
                entity_text=r.entity_text,
                canonical_id=r.canonical_id,
                canonical_text=r.canonical_text,
                blocked=r.blocked,
                mention_count=r.mention_count,
                article_count=r.article_count,
                curated_at=r.curated_at,
                flags=flags,
                suspicion_score=r.suspicion_score or 0,
                sample_title=r.sample_title,
            )
        )
    return TermListResponse(items=items, total=total)


@router.get("/terms/curated", response_model=TermListResponse)
async def list_curated_terms(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    entity_type: str | None = Query(None),
    search: str | None = Query(None),
    sort: Literal["curated_at", "mentions", "articles"] = Query("curated_at"),
    db: AsyncSession = Depends(get_db),
):
    """Terms an operator has acted on (blocked, retyped, or merged)."""
    counts = _term_counts_subquery()
    canon = aliased(EntityTerm)

    base = (
        select(
            EntityTerm.id,
            EntityTerm.entity_type,
            EntityTerm.entity_text,
            EntityTerm.canonical_id,
            canon.entity_text.label("canonical_text"),
            EntityTerm.blocked,
            func.coalesce(counts.c.mention_count, 0).label("mention_count"),
            func.coalesce(counts.c.article_count, 0).label("article_count"),
            EntityTerm.curated_at,
        )
        .select_from(EntityTerm)
        .outerjoin(counts, counts.c.term_id == EntityTerm.id)
        .outerjoin(canon, canon.id == EntityTerm.canonical_id)
        .where(EntityTerm.curated_at.isnot(None))
    )
    if entity_type:
        base = base.where(EntityTerm.entity_type == entity_type)
    if search:
        base = base.where(EntityTerm.entity_text.ilike(f"%{search}%"))

    total_q = select(func.count()).select_from(base.subquery())
    total = (await db.execute(total_q)).scalar() or 0

    if sort == "mentions":
        base = base.order_by(func.coalesce(counts.c.mention_count, 0).desc())
    elif sort == "articles":
        base = base.order_by(func.coalesce(counts.c.article_count, 0).desc())
    else:
        base = base.order_by(EntityTerm.curated_at.desc())
    base = base.offset(offset).limit(limit)
    rows = (await db.execute(base)).all()

    items = [
        TermOut(
            id=r.id,
            entity_type=r.entity_type,
            entity_text=r.entity_text,
            canonical_id=r.canonical_id,
            canonical_text=r.canonical_text,
            blocked=r.blocked,
            mention_count=r.mention_count,
            article_count=r.article_count,
            curated_at=r.curated_at,
        )
        for r in rows
    ]
    return TermListResponse(items=items, total=total)


@router.get("/terms", response_model=TermSearchResponse)
async def search_terms(
    search: str = Query(..., min_length=1),
    limit: int = Query(20, ge=1, le=50),
    entity_type: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Typeahead search over entity terms — used by the merge-target picker."""
    q = (
        select(EntityTerm.id, EntityTerm.entity_type, EntityTerm.entity_text)
        .where(EntityTerm.entity_text.ilike(f"%{search}%"))
        .where(~EntityTerm.blocked)
        .where(EntityTerm.canonical_id.is_(None))
        .order_by(func.length(EntityTerm.entity_text), EntityTerm.entity_text)
        .limit(limit)
    )
    if entity_type:
        q = q.where(EntityTerm.entity_type == entity_type)

    rows = (await db.execute(q)).all()
    return TermSearchResponse(
        items=[
            TermSearchOut(id=r.id, entity_type=r.entity_type, entity_text=r.entity_text)
            for r in rows
        ]
    )


@router.get("/terms/{term_id}/articles", response_model=TermArticleListResponse)
async def list_term_articles(
    term_id: int,
    limit: int = Query(5, ge=1, le=50),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Articles where this specific term appears — used by the curation focus panel.

    Matches by raw `entity_mentions.term_id`, not canonical text, so the operator
    sees exactly what this alias produced.
    """
    base = (
        select(Article.id, Article.title, Article.url, Article.published, Portal.name)
        .select_from(EntityMention)
        .join(Article, Article.id == EntityMention.article_id)
        .outerjoin(Portal, Portal.id == Article.portal_id)
        .where(EntityMention.term_id == term_id)
        .group_by(Article.id, Article.title, Article.url, Article.published, Portal.name)
    )

    total_q = select(func.count()).select_from(base.subquery())
    total = (await db.execute(total_q)).scalar() or 0

    rows = (
        await db.execute(
            base.order_by(Article.published.desc().nullslast()).offset(offset).limit(limit)
        )
    ).all()

    items = [
        TermArticleOut(
            id=r[0],
            title=r[1],
            url=r[2],
            published=r[3],
            portal_name=r[4],
        )
        for r in rows
    ]
    return TermArticleListResponse(items=items, total=total)


@router.patch("/terms/{term_id}")
async def patch_term(
    term_id: int,
    body: PatchTermRequest,
    db: AsyncSession = Depends(get_db),
):
    """Apply a curation action to a single term row."""
    term = await db.get(EntityTerm, term_id)
    if term is None:
        raise HTTPException(404, f"term {term_id} not found")

    now = datetime.now(timezone.utc)

    if body.action == "block":
        term.blocked = True
        term.curated_at = now

    elif body.action == "unblock":
        term.blocked = False
        term.curated_at = now

    elif body.action == "retype":
        if body.target_type not in _ALLOWED_TYPES:
            raise HTTPException(400, f"target_type must be one of {sorted(_ALLOWED_TYPES)}")
        # If a term with the same text already exists under the target type,
        # a plain UPDATE would collide with the (entity_type, entity_text)
        # unique constraint. Collapse into that existing term instead —
        # semantically "this alias belongs to that canonical under the
        # correct type".
        existing = (
            await db.execute(
                select(EntityTerm).where(
                    EntityTerm.entity_type == body.target_type,
                    EntityTerm.entity_text == term.entity_text,
                )
            )
        ).scalar_one_or_none()
        if existing is not None and existing.id != term.id:
            # Never point at an already-aliased target — walk to its root.
            target = existing
            if target.canonical_id is not None:
                root = await db.get(EntityTerm, target.canonical_id)
                if root is not None:
                    target = root
            term.canonical_id = target.id
        else:
            term.entity_type = body.target_type
        term.curated_at = now

    elif body.action == "merge":
        if body.target_term_id is None:
            raise HTTPException(400, "target_term_id required for merge")
        if body.target_term_id == term.id:
            raise HTTPException(400, "cannot merge a term into itself")
        target = await db.get(EntityTerm, body.target_term_id)
        if target is None:
            raise HTTPException(404, f"target term {body.target_term_id} not found")
        if target.canonical_id is not None:
            raise HTTPException(
                400,
                f"target term {target.id} is itself an alias; merge into its canonical instead",
            )
        term.canonical_id = target.id
        term.curated_at = now

    elif body.action == "unmerge":
        term.canonical_id = None
        term.curated_at = None

    await db.flush()
    await _refresh_canonical(db)
    return {"ok": True, "id": term.id, "action": body.action}
