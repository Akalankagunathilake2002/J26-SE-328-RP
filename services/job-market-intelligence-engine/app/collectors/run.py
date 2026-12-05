"""Command line: collect job ads, then rebuild the processed data.

    python -m app.collectors.run --site topjobs --sector HR --limit 25
    python -m app.collectors.run --site all --sector all --limit 25
    python -m app.collectors.run --site all --sector all --sync --limit 25   # also refresh statuses
    python -m app.collectors.run --site all --reparse     # offline: rebuild processed/ from raw/

--sync also marks every stored ad active, expired or removed (see app/collectors/base.py) and adds
a row to data/processed/sync_log.csv. scripts/sync.sh runs it with a log file, and
app/collectors/schedule.py runs it once a day.

Only one run at a time can use a data folder (a lock file, data/.run.lock), so a sync started by
hand never overlaps the daily one.

Image ads get their text from the saved flyer with OCR (Tesseract; skip with --no-ocr).
Every run ends by refreshing data/processed/quality_report.md and the skill profile
(skill_profile.md and skill_profile.json), and, with SKILLBRIDGE_DATABASE_URL set, by loading
everything into PostgreSQL (app/database/loader.py).

The User-Agent names the project. Set SKILLBRIDGE_CONTACT (in the environment or the service's
.env file) to add a contact address to it.
"""

from __future__ import annotations

import argparse
import logging
import os
import socket
import sys
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app.collectors.base import BaseCollector, CollectResult, SyncResult, utc_now
from app.collectors.config import Settings, load_sectors, load_settings, load_sites
from app.collectors.dedup import deduplicate
from app.collectors.http import PoliteClient, SiteBlocked
from app.collectors.itpro import ItproCollector
from app.collectors.models import JobAd, SiteConfig
from app.collectors.report import write_report
from app.collectors.storage import Storage
from app.collectors.text_utils import clean_ad
from app.collectors.topjobs import TopjobsCollector
from app.processing.ocr import add_ocr_text, tesseract_available
from app.processing.skills import extraction_from_settings, write_profile

COLLECTORS: dict[str, type[BaseCollector]] = {"topjobs": TopjobsCollector, "itpro": ItproCollector}
LOCK_FILE = ".run.lock"
STALE_LOCK_SECONDS = 2 * 3600  # a sync takes about 15 minutes, so an older lock is from a killed run

log = logging.getLogger("collectors")


class RunInProgress(Exception):
    """Another run, on this computer or in the job-market-sync container, is using the data folder."""


@contextmanager
def run_lock(data_dir: Path) -> Iterator[None]:
    """One run at a time per data folder, since every run rewrites processed/. The daily sync in
    Docker and runs on the host share the folder, so this is a lock file, not a process lock."""
    path = Path(data_dir) / LOCK_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            holder, age = path.read_text(encoding="utf-8").strip(), time.time() - path.stat().st_mtime
        except FileNotFoundError:  # that run has just finished
            holder, age = "", STALE_LOCK_SECONDS
        if age < STALE_LOCK_SECONDS:
            raise RunInProgress(holder) from None
        log.warning("removing the lock of a run that did not finish (%s)", holder)
        path.unlink(missing_ok=True)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write(f"{socket.gethostname()}, pid {os.getpid()}, started {utc_now()}\n")
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


class OfflineClient:
    """Used by --reparse: nothing may be fetched while rebuilding from raw/."""

    def get(self, url: str):
        raise RuntimeError(f"--reparse must not fetch {url}")


def parse_args(argv: Sequence[str] | None, sectors: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Collect job ads and rebuild the processed data.")
    parser.add_argument("--site", default="all", help="a site from config/sector_mapping.yaml, or 'all'")
    parser.add_argument("--sector", default="all", choices=[*sectors, "all"])
    parser.add_argument("--limit", type=int, default=25, help="new ads per sector (default: 25)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sync", action="store_true", help="also update the status of every stored ad")
    mode.add_argument("--reparse", action="store_true", help="no network: rebuild processed/ from raw/")
    parser.add_argument("--no-ocr", action="store_true", help="don't read text from flyer images")
    return parser.parse_args(argv)


def choose_sites(requested: str, sites: dict[str, SiteConfig]) -> list[str]:
    """Sites to run. Raises ValueError with a readable reason if the request can't be run."""
    if requested == "all":
        return [name for name, site in sites.items() if site.enabled and name in COLLECTORS]
    if requested not in sites:
        raise ValueError(f"Unknown site '{requested}'. Known sites: {', '.join(sites)}")
    site = sites[requested]
    if not site.enabled:
        raise ValueError(f"{requested} is not collected: {site.disabled_reason}")
    if requested not in COLLECTORS:
        raise ValueError(f"There is no collector for {requested} yet.")
    return [requested]


def main(
    argv: Sequence[str] | None = None,
    settings: Settings | None = None,
    sites: dict[str, SiteConfig] | None = None,
) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    sector_names = load_sectors()
    args = parse_args(argv, sector_names)
    settings = settings or load_settings()
    sites = sites if sites is not None else load_sites()

    try:
        names = choose_sites(args.site, sites)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    try:
        with run_lock(settings.data_dir):
            return run(args, settings, sites, names, sector_names)
    except RunInProgress as exc:
        print(f"error: another run is using {settings.data_dir} ({exc}). Try again when it has finished.", file=sys.stderr)
        return 1


def run(
    args: argparse.Namespace, settings: Settings, sites: dict[str, SiteConfig], names: list[str], sector_names: list[str]
) -> int:
    """Collect (unless --reparse), then rebuild the processed data, report, profile and database."""
    sectors = sector_names if args.sector == "all" else [args.sector]
    storage = Storage(settings.data_dir)
    exit_code = 0
    if not args.reparse:
        for name in names:
            client = PoliteClient(sites[name].base_url, settings.contact)
            collector = COLLECTORS[name](sites[name], client, storage)
            try:
                if args.sync:
                    result, statuses = collector.sync(sectors, args.limit)
                else:
                    result, statuses = collector.collect(sectors, args.limit), None
            except SiteBlocked as exc:
                log.error("%s: stopped, the site asked us to stop (%s)", name, exc)
                exit_code = 1
                continue
            log_result(name, result)
            checked_at = utc_now()
            storage.record_listing_counts(name, result.listed, checked_at)
            if statuses is not None:
                log_sync(name, statuses)
                storage.append_sync_log(sync_log_row(name, checked_at, result, statuses))

    # The processed data, report and profile always cover every collected site, not only the ones
    # collected in this run (otherwise "--site itpro" would drop the topjobs ads from them).
    names = list(dict.fromkeys([*choose_sites("all", sites), *names]))
    ads = [ad for name in names for ad in COLLECTORS[name](sites[name], OfflineClient(), storage).reparse()]
    if not args.no_ocr:
        run_ocr(ads)
    write_processed(storage, names, ads)
    log.info("data quality report in %s", write_report(storage, names, sector_names))
    extraction = extraction_from_settings(settings, storage)
    log.info("skill profile per job role in %s", write_profile(storage, names, extraction=extraction)[0])
    if settings.database_url and load_database(settings.database_url, storage, names):
        publish_profiles(settings, storage, names)
    return exit_code


def load_database(url: str, storage: Storage, sites: list[str]) -> bool:
    """Load into PostgreSQL. A failure is logged, never fatal: the files are complete, and the next
    run loads everything again."""
    try:
        from sqlalchemy.exc import SQLAlchemyError

        from app.database.loader import connect, load
    except ImportError as exc:
        log.error("database not updated: %s (pip install -e \".[db]\")", exc)
        return False
    try:
        result = load(connect(url), storage, sites)
    except (SQLAlchemyError, ImportError) as exc:  # the driver is imported when connecting
        log.error("database not updated (%s); the next run will load everything", type(exc).__name__)
        return False
    log.info("database: %d ads and %d skill mentions loaded", result.ads, result.skill_mentions)
    return True


def publish_profiles(settings, storage: Storage, sites: list[str]) -> None:
    """Publish the role profiles C03 reads (app/database/role_profiles.py), then bring the company jobs'
    profiles up to date with SSKS (new ids or domains: app/companies/store.py). Never fatal."""
    try:
        from sqlalchemy.exc import SQLAlchemyError

        from app.companies import store
        from app.database.loader import connect
        from app.database.role_profiles import publish_role_profiles, summary
        from app.integrations.ssks import SSKSClient
    except ImportError as exc:
        log.error("role profiles not published (%s); the next run tries again", type(exc).__name__)
        return
    engine = connect(settings.database_url)
    client = SSKSClient(settings.ssks_url, cache_path=storage.processed_dir / "ssks_cache.json") if settings.ssks_url else None
    try:
        result = publish_role_profiles(engine, sites, client=client)
    except SQLAlchemyError as exc:
        log.error("role profiles not published (%s); the next run tries again", type(exc).__name__)
        return
    log.info(summary(result))
    try:
        written = store.refresh_vacancy_profiles(engine, datetime.now(timezone.utc), client)
    except SQLAlchemyError as exc:
        log.warning("company job profiles not checked (%s); the next run tries again", type(exc).__name__)
        return
    if written:
        log.info("company job profiles: %d new versions (new SSKS ids or domains)", written)


def log_result(site: str, result: CollectResult) -> None:
    for sector, new in result.new_ads.items():
        listed = result.listed.get(sector, 0)
        log.info("%s / %s: %d listed, %d new ads downloaded", site, sector, listed, new)
        if listed == 0:
            log.warning(
                "%s / %s: no ads found on the listing pages. The page layout may have changed; "
                "save a listing page and check the site's parse_listing.", site, sector
            )
    log.info(
        "%s: %d already stored, %d gone (404), %d skipped, %d flyers downloaded again",
        site, result.already_stored, result.gone, len(result.skipped), result.repaired,
    )
    for skipped in result.skipped:
        log.info("  skipped %s", skipped)


def log_sync(site: str, statuses: SyncResult) -> None:
    if statuses.live_on_homepage is None:
        log.warning("%s: homepage not used, so no ad was marked removed", site)
    else:
        log.info("%s: %d ads live on the homepage", site, statuses.live_on_homepage)
    log.info(
        "%s: %d stored ads active; this sync: %d expired, %d removed, %d live again",
        site, statuses.active, len(statuses.expired), len(statuses.removed), len(statuses.reactivated),
    )
    if statuses.unconfirmed:
        log.info(
            "%s: %d agency ads are missing from their category page but can't be checked on the "
            "homepage; they stay active until their closing date", site, statuses.unconfirmed,
        )


def sync_log_row(site: str, synced_at: str, result: CollectResult, statuses: SyncResult) -> dict:
    return {
        "synced_at": synced_at,
        "site": site,
        "live_on_homepage": "" if statuses.live_on_homepage is None else statuses.live_on_homepage,
        "listed": len(result.seen),
        "new_ads": sum(result.new_ads.values()),
        "active": statuses.active,
        "expired": len(statuses.expired),
        "removed": len(statuses.removed),
        "reactivated": len(statuses.reactivated),
        "unconfirmed": statuses.unconfirmed,
    }


def run_ocr(ads: list[JobAd]) -> None:
    if not tesseract_available():
        log.warning("Tesseract not found (install it: brew install tesseract); image ads keep no text.")
        return
    stats = add_ocr_text(ads)
    log.info(
        "OCR: %d flyers read, %d from cache, %d without text, %d failed",
        stats.read, stats.cached, stats.no_text, stats.failed,
    )


def write_processed(storage: Storage, sites: list[str], ads: list[JobAd]) -> None:
    """Clean every ad (personal data removed), drop duplicates, and write processed/."""
    unique, removed = deduplicate([clean_ad(ad) for ad in ads])
    for site in sites:
        storage.write_jsonl(site, [ad for ad in unique if ad.site == site])
    storage.write_combined_csv(unique)
    storage.write_dedup_log(record.as_row() for record in removed)
    log.info("processed: %d unique ads (%d duplicates removed) in %s", len(unique), len(removed), storage.processed_dir)


if __name__ == "__main__":
    sys.exit(main())
