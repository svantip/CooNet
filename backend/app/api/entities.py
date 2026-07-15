"""Entity term curation API.

Each action is a single-row update on `entity_terms`. After any mutation we
refresh the `entity_canonical` materialized view so read paths see the change.
"""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import Integer, and_, cast, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql import ColumnElement

from app.database import get_db
from app.models import Article, EntityMention, EntityTerm, Portal
from app.quality import (
    entity_canonical_table,
    get_entity_min_articles,
    refresh_entity_views,
)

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


class AliasOut(BaseModel):
    """A term that has been absorbed into a canonical group."""
    id: int
    entity_type: str
    entity_text: str


class CuratedGroupOut(BaseModel):
    """One row per canonical group on the curated tab.

    The merged source term never gets its own row — it's listed under
    `aliases`. Counts include every absorbed alias's mentions.
    """
    id: int
    entity_type: str
    entity_text: str
    blocked: bool
    mention_count: int
    article_count: int
    curated_at: datetime | None
    aliases: list[AliasOut] = []


class CuratedGroupListResponse(BaseModel):
    items: list[CuratedGroupOut]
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


class PatchTermResponse(BaseModel):
    ok: bool
    id: int
    requested: str
    applied: str
    canonical_id: int | None = None
    canonical_text: str | None = None
    canonical_type: str | None = None


# ── Internals ───────────────────────────────────────────────────────────

_ALLOWED_TYPES = {"PER", "ORG", "LOC"}


async def _refresh_canonical(db: AsyncSession) -> None:
    """Refresh the entity materialized views after a curation change."""
    await refresh_entity_views(db)


async def _resolve_root(db: AsyncSession, term: EntityTerm) -> EntityTerm:
    """Walk canonical_id chain to the root with a cycle guard.

    The materialized view at 008_normalize_entities.py only resolves one hop,
    so callers that set canonical_id must point directly at the root — never
    at another alias.
    """
    seen: set[int] = {term.id}
    current = term
    while current.canonical_id is not None:
        if current.canonical_id in seen:
            break
        next_term = await db.get(EntityTerm, current.canonical_id)
        if next_term is None:
            break
        seen.add(next_term.id)
        current = next_term
    return current


async def _flatten_dependents(
    db: AsyncSession, source_id: int, new_canonical_id: int | None
) -> None:
    """Re-point every term currently aliased to source_id at new_canonical_id.

    Without this, after `Gvardiol(PER) → Joško Gvardiol(PER)` the older
    `Gvardiol(ORG) → Gvardiol(PER)` row gets stranded one hop from the new
    root, and the one-level materialized view groups its mentions under
    Gvardiol(PER) instead of Joško Gvardiol(PER).
    """
    await db.execute(
        update(EntityTerm)
        .where(EntityTerm.canonical_id == source_id)
        .values(canonical_id=new_canonical_id)
    )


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
    show_all: bool = Query(
        False,
        description="Include terms the quality heuristics filtered out "
        "(is_quality = false). Default shows only entities that pass the "
        "heuristics — the same set analytics sees.",
    ),
    db: AsyncSession = Depends(get_db),
):
    """Top non-blocked, non-canonicalized, non-curated terms.

    By default this is the *filtered* set: only terms that pass the quality
    heuristics (`entity_canonical.is_quality`) — the same entities analytics
    shows. The heuristics are the first line of defence; curation is the second,
    where the operator blocks the junk that slipped through. Pass `show_all=true`
    to also surface heuristic-dropped terms (e.g. to rescue a false negative).

    Each row carries a set of heuristic `flags` (and a summed `suspicion_score`)
    so the UI can make likely-garbage terms jump out from the long tail.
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
    if not show_all:
        # Only terms that survive the quality gate — the same set analytics
        # sees. Uncurated terms are their own canonical, so they match
        # entity_canonical on (entity_type, entity_text).
        ec = entity_canonical_table.c
        base = base.join(
            entity_canonical_table,
            and_(
                ec.entity_type == EntityTerm.entity_type,
                ec.entity_text == EntityTerm.entity_text,
            ),
        ).where(ec.is_quality)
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


@router.get("/terms/curated", response_model=CuratedGroupListResponse)
async def list_curated_terms(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    entity_type: str | None = Query(None),
    search: str | None = Query(None),
    sort: Literal["curated_at", "mentions", "articles"] = Query("curated_at"),
    db: AsyncSession = Depends(get_db),
):
    """One row per canonical group an operator has acted on.

    A group is a term that is NOT itself an alias (`canonical_id IS NULL`)
    and is either curated (block/retype/merge) or has aliases pointing at
    it. The absorbed source terms appear under each row's `aliases` array,
    never as their own rows — see `feedback_entity_merge_visibility`.
    Mention/article counts roll up the canonical's own mentions plus every
    alias's mentions.
    """
    canonical = aliased(EntityTerm)
    member = aliased(EntityTerm)

    # Roll up mentions across the canonical itself + every term aliased to it.
    mention_count_sub = (
        select(func.count())
        .select_from(EntityMention)
        .where(EntityMention.term_id.in_(
            select(member.id).where(
                (member.id == canonical.id)
                | (member.canonical_id == canonical.id)
            )
        ))
        .correlate(canonical)
        .scalar_subquery()
    )
    article_count_sub = (
        select(func.count(func.distinct(EntityMention.article_id)))
        .select_from(EntityMention)
        .where(EntityMention.term_id.in_(
            select(member.id).where(
                (member.id == canonical.id)
                | (member.canonical_id == canonical.id)
            )
        ))
        .correlate(canonical)
        .scalar_subquery()
    )

    # A group is "actionable" on the curated tab when the canonical itself
    # is curated/blocked, OR something has been merged into it (so an
    # operator can still detach aliases or re-merge it elsewhere).
    has_aliases = (
        select(func.count())
        .select_from(member)
        .where(member.canonical_id == canonical.id)
        .correlate(canonical)
        .scalar_subquery()
    )

    base = (
        select(
            canonical.id.label("id"),
            canonical.entity_type.label("entity_type"),
            canonical.entity_text.label("entity_text"),
            canonical.blocked.label("blocked"),
            canonical.curated_at.label("curated_at"),
            mention_count_sub.label("mention_count"),
            article_count_sub.label("article_count"),
        )
        .select_from(canonical)
        .where(canonical.canonical_id.is_(None))
        .where(
            canonical.curated_at.isnot(None)
            | canonical.blocked
            | (has_aliases > 0)
        )
    )
    if entity_type:
        base = base.where(canonical.entity_type == entity_type)
    if search:
        base = base.where(canonical.entity_text.ilike(f"%{search}%"))

    total_q = select(func.count()).select_from(base.subquery())
    total = (await db.execute(total_q)).scalar() or 0

    if sort == "mentions":
        base = base.order_by(mention_count_sub.desc())
    elif sort == "articles":
        base = base.order_by(article_count_sub.desc())
    else:
        base = base.order_by(canonical.curated_at.desc().nullslast())
    base = base.offset(offset).limit(limit)
    rows = (await db.execute(base)).all()

    canonical_ids = [r.id for r in rows]
    aliases_by_canonical: dict[int, list[AliasOut]] = {cid: [] for cid in canonical_ids}
    if canonical_ids:
        alias_rows = (
            await db.execute(
                select(
                    EntityTerm.id,
                    EntityTerm.entity_type,
                    EntityTerm.entity_text,
                    EntityTerm.canonical_id,
                )
                .where(EntityTerm.canonical_id.in_(canonical_ids))
                .order_by(EntityTerm.entity_text)
            )
        ).all()
        for ar in alias_rows:
            aliases_by_canonical[ar.canonical_id].append(
                AliasOut(id=ar.id, entity_type=ar.entity_type, entity_text=ar.entity_text)
            )

    items = [
        CuratedGroupOut(
            id=r.id,
            entity_type=r.entity_type,
            entity_text=r.entity_text,
            blocked=r.blocked,
            mention_count=r.mention_count or 0,
            article_count=r.article_count or 0,
            curated_at=r.curated_at,
            aliases=aliases_by_canonical.get(r.id, []),
        )
        for r in rows
    ]
    return CuratedGroupListResponse(items=items, total=total)


@router.get("/terms", response_model=TermSearchResponse)
async def search_terms(
    search: str = Query(..., min_length=1),
    limit: int = Query(20, ge=1, le=50),
    entity_type: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Typeahead search over entity terms — used by the merge-target picker.

    Aliased terms (canonical_id IS NOT NULL) are intentionally included: the
    operator may want to retarget an existing alias. The merge handler walks
    to the root before writing, so picking an alias is safe.
    """
    q = (
        select(EntityTerm.id, EntityTerm.entity_type, EntityTerm.entity_text)
        .where(EntityTerm.entity_text.ilike(f"%{search}%"))
        .where(~EntityTerm.blocked)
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


@router.patch("/terms/{term_id}", response_model=PatchTermResponse)
async def patch_term(
    term_id: int,
    body: PatchTermRequest,
    db: AsyncSession = Depends(get_db),
):
    """Apply a curation action to a single term row.

    Always flattens the resulting alias chain: the patched term and any
    terms previously aliased to it end up pointing directly at the root.
    The response reports both `requested` and `applied` so the UI can
    surface cases where a retype collapsed into an existing term.
    """
    term = await db.get(EntityTerm, term_id)
    if term is None:
        raise HTTPException(404, f"term {term_id} not found")

    now = datetime.now(timezone.utc)
    applied = body.action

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
        # unique constraint. Collapse into that existing term instead and
        # report applied="merge" so the UI can surface what happened.
        existing = (
            await db.execute(
                select(EntityTerm).where(
                    EntityTerm.entity_type == body.target_type,
                    EntityTerm.entity_text == term.entity_text,
                )
            )
        ).scalar_one_or_none()
        if existing is not None and existing.id != term.id:
            root = await _resolve_root(db, existing)
            if root.id == term.id:
                raise HTTPException(
                    400, "retype would create a cycle into the source term"
                )
            term.canonical_id = root.id
            await _flatten_dependents(db, term.id, root.id)
            applied = "merge"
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
        # Walk to the root: re-pointing a term that is itself an alias is fine,
        # but the new canonical_id must always reference the root so the
        # one-level materialized view resolves correctly.
        root = await _resolve_root(db, target)
        if root.id == term.id:
            raise HTTPException(400, "merge would create a cycle into the source term")
        term.canonical_id = root.id
        await _flatten_dependents(db, term.id, root.id)
        term.curated_at = now

    elif body.action == "unmerge":
        # Detach this term from its canonical. Anything previously absorbed
        # into this term stays absorbed into it — they followed this row's
        # canonical, so we cut them loose along with it.
        await _flatten_dependents(db, term.id, None)
        term.canonical_id = None
        term.curated_at = None

    await db.flush()

    canonical_text: str | None = None
    canonical_type: str | None = None
    if term.canonical_id is not None:
        canonical = await db.get(EntityTerm, term.canonical_id)
        if canonical is not None:
            canonical_text = canonical.entity_text
            canonical_type = canonical.entity_type

    await _refresh_canonical(db)
    return PatchTermResponse(
        ok=True,
        id=term.id,
        requested=body.action,
        applied=applied,
        canonical_id=term.canonical_id,
        canonical_text=canonical_text,
        canonical_type=canonical_type,
    )
