"""The ad as the insights read it: its role and counted skills (as on Market Pulse), plus its dates and salary."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from app.processing.skills import AnalysedAd

SRI_LANKA = timezone(timedelta(hours=5, minutes=30))
# Skills of this category are qualifications (degrees, diplomas), not skills that cluster or trend.
QUALIFICATION = "Qualification"


@dataclass(frozen=True)
class InsightAd:
    item: AnalysedAd
    posted: date | None  # the posting day the ad states (None: not stated)
    closing: date | None
    first_seen: date | None  # first collected (Sri Lanka time)
    last_seen: date | None  # last found live on its site
    salary_text: str | None

    @property
    def status(self) -> str:
        return self.item.ad.status

    @property
    def company(self) -> str | None:
        return self.item.ad.company

    @property
    def role(self) -> str:
        return self.item.role.role

    @property
    def sectors(self) -> list[str]:
        return self.item.sectors

    @property
    def has_text(self) -> bool:
        return self.item.has_text

    def skill_names(self, qualifications: bool = False) -> set[str]:
        """The skills the ad asks for (qualifications only if asked for)."""
        return {skill.name for skill in self.item.skills if qualifications or skill.category != QUALIFICATION}

    @property
    def start(self) -> date | None:
        """The day the ad went up: as it states, else the day it was first collected."""
        return self.posted or self.first_seen

    @property
    def seen(self) -> date | None:
        """The last day the ad was known to be live: for the analysis window."""
        return self.last_seen or self.first_seen or self.posted

    @property
    def days_open(self) -> int | None:
        """Days from going up to the last day it was seen live (None without both days)."""
        if self.start and self.last_seen and self.last_seen >= self.start:
            return (self.last_seen - self.start).days
        return None


def from_analysed(item: AnalysedAd, salary_text: str | None = None) -> InsightAd:
    """From an ad as ``analyse`` leaves it (its JobAd has every field, as in the processed files)."""
    ad = item.ad
    first_seen = local_day(ad.collected_at)
    return InsightAd(
        item=item,
        posted=parse_day(ad.posted_date),
        closing=parse_day(ad.closing_date),
        first_seen=first_seen,
        last_seen=local_day(ad.last_seen_at) or first_seen,
        salary_text=salary_text if salary_text is not None else ad.salary_text,
    )


def parse_day(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def local_day(value) -> date | None:
    """A UTC timestamp (ISO string or datetime) as a Sri Lankan date."""
    if value is None or value == "":
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return parse_day(value)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(SRI_LANKA).date()
    return parse_day(value)
