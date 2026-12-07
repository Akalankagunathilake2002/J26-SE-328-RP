"""The ads for the insights from the database: every ad of the collected sites, open or closed, with the
skills, role and flags the loader stored (see app/database/market_pulse.py)."""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy.engine import Engine

from app.database.market_pulse import load_analysed
from app.insights.model import InsightAd, from_analysed
from app.processing.skills import SkillLexicon


def load_insight_ads(engine: Engine, sites: Sequence[str], lexicon: SkillLexicon | None = None,
                     ) -> tuple[list[InsightAd], str | None] | None:
    """The ads and the time of the newest sync (else the newest load). None when there are no ads."""
    loaded = load_analysed(engine, sites, True, lexicon or SkillLexicon.load())
    if loaded is None:
        return None
    analysed, last_sync, loaded_at = loaded
    generated_at = max((t for t in last_sync.values() if t), default=None) or loaded_at
    return [from_analysed(item) for item in analysed], generated_at
