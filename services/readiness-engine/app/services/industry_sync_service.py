from datetime import UTC, datetime
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.common import (
    IngestionStatus,
    SnapshotConflictError,
    SnapshotIntegrityError,
)
from app.repositories.readiness_repo import ReadinessSnapshotRepository
from app.repositories.upstream_c01_repo import (
    C01IndustryProfileHeader,
    UpstreamC01Repository,
    evaluate_c01_profile_eligibility,
    is_c01_profile_eligible,
)
from app.schemas.profiles import IndustryProfileSyncItem, IndustryProfileSyncSummary


def _build_sync_item_from_header(
    header: C01IndustryProfileHeader,
    *,
    snapshot_id: uuid.UUID | None,
    outcome: str,
    reason: str | None = None,
) -> IndustryProfileSyncItem:
    role_ident = (
        header.role_id
        or (str(header.candidate_role_id) if header.candidate_role_id else None)
    )
    return IndustryProfileSyncItem(
        source_profile_id=header.profile_id,
        snapshot_id=snapshot_id,
        profile_type=header.profile_type,
        role_id=role_ident,
        vacancy_id=header.vacancy_id,
        primary_observed_title=header.primary_observed_title,
        profile_version=header.profile_version,
        mapping_status=header.mapping_status,
        profile_status=header.profile_status,
        outcome=outcome,
        reason=reason,
    )


class IndustryProfileSyncService:
    """Manual synchronization of eligible C01 industry profiles into immutable C03 snapshots."""

    def __init__(
        self,
        *,
        c01_repo: UpstreamC01Repository | None = None,
        readiness_repo: ReadinessSnapshotRepository | None = None,
    ) -> None:
        self.c01_repo = c01_repo or UpstreamC01Repository()
        self.readiness_repo = readiness_repo or ReadinessSnapshotRepository()

    async def sync_published_profiles(
        self,
        session: AsyncSession,
        *,
        triggered_by: str | None = None,
    ) -> IndustryProfileSyncSummary:
        """Synchronize eligible C01 published profiles into C03 without mutating historical snapshots."""
        existing_snapshots = await self.readiness_repo.list_all_industry_snapshots(session)
        existing_by_source = {snap.source_profile_id: snap for snap in existing_snapshots}

        c01_headers = await self.c01_repo.list_all_profile_headers(session)
        c01_by_source = {hdr.profile_id: hdr for hdr in c01_headers}

        items: list[IndustryProfileSyncItem] = []
        newly_discovered_count = 0
        created_snapshots_count = 0
        already_synchronized_count = 0
        no_longer_published_count = 0
        excluded_count = 0
        conflict_count = 0
        failed_count = 0

        # Track stored snapshots whose C01 source is no longer currently published.
        for snap in existing_snapshots:
            live_hdr = c01_by_source.get(snap.source_profile_id)
            if live_hdr is None or live_hdr.profile_status != "PUBLISHED":
                no_longer_published_count += 1
                status_label = live_hdr.profile_status if live_hdr else "MISSING"
                role_ident = (
                    snap.role_id
                    or (str(snap.candidate_role_id) if snap.candidate_role_id else None)
                )
                items.append(
                    IndustryProfileSyncItem(
                        source_profile_id=snap.source_profile_id,
                        snapshot_id=snap.id,
                        profile_type=snap.profile_type,
                        role_id=role_ident,
                        vacancy_id=snap.vacancy_id,
                        primary_observed_title=snap.primary_observed_title or str(snap.id),
                        profile_version=snap.profile_version,
                        mapping_status=snap.mapping_status,
                        profile_status=status_label,
                        outcome="NO_LONGER_PUBLISHED",
                        reason=f"SOURCE_STATUS_{status_label}",
                    )
                )

        # Evaluate every C01 source profile for eligibility and snapshot ingestion.
        for hdr in c01_headers:
            existing_snap = existing_by_source.get(hdr.profile_id)
            eligible, exclude_reason = evaluate_c01_profile_eligibility(hdr)
            if not eligible:
                # Previously synced unpublished sources were already reported as NO_LONGER_PUBLISHED.
                if existing_snap is not None and hdr.profile_status != "PUBLISHED":
                    continue
                excluded_count += 1
                items.append(
                    _build_sync_item_from_header(
                        hdr,
                        snapshot_id=existing_snap.id if existing_snap else None,
                        outcome="EXCLUDED",
                        reason=exclude_reason,
                    )
                )
                continue

            if existing_snap is None:
                newly_discovered_count += 1

            try:
                bundle = await self.c01_repo.get_profile_bundle_by_id(
                    session, hdr.profile_id, published_only=True
                )
                if bundle is None or not is_c01_profile_eligible(bundle.header):
                    excluded_count += 1
                    items.append(
                        _build_sync_item_from_header(
                            hdr,
                            snapshot_id=existing_snap.id if existing_snap else None,
                            outcome="EXCLUDED",
                            reason="SOURCE_CHANGED_DURING_SYNC",
                        )
                    )
                    continue

                result = await self.readiness_repo.ingest_industry_profile_snapshot(
                    session, bundle
                )
                assert result.snapshot is not None
                if result.status == IngestionStatus.CREATED:
                    created_snapshots_count += 1
                    existing_by_source[hdr.profile_id] = result.snapshot
                    items.append(
                        _build_sync_item_from_header(
                            hdr,
                            snapshot_id=result.snapshot.id,
                            outcome="CREATED",
                        )
                    )
                else:
                    already_synchronized_count += 1
                    items.append(
                        _build_sync_item_from_header(
                            hdr,
                            snapshot_id=result.snapshot.id,
                            outcome="ALREADY_SYNCHRONIZED",
                        )
                    )
            except SnapshotConflictError as exc:
                conflict_count += 1
                items.append(
                    _build_sync_item_from_header(
                        hdr,
                        snapshot_id=existing_snap.id if existing_snap else None,
                        outcome="CONFLICT",
                        reason=str(exc),
                    )
                )
            except (SnapshotIntegrityError, Exception) as exc:  # noqa: BLE001
                failed_count += 1
                items.append(
                    _build_sync_item_from_header(
                        hdr,
                        snapshot_id=existing_snap.id if existing_snap else None,
                        outcome="FAILED",
                        reason=str(exc),
                    )
                )

        if created_snapshots_count > 0:
            await session.commit()

        active_catalogue = await self.readiness_repo.list_synchronized_industry_catalogue(
            session, status_filter="PUBLISHED", latest_only=True
        )

        # Capture completion time rather than start time once catalogue evaluation finishes.
        completed_at = datetime.now(UTC)

        # A sync run is successful only when zero item failures and zero conflicts occurred.
        sync_succeeded = failed_count == 0 and conflict_count == 0
        sync_status_updated = False
        if sync_succeeded:
            sync_status_updated = await self.readiness_repo.record_successful_sync(
                session,
                synchronized_at=completed_at,
                triggered_by=triggered_by,
                active_catalogue_count=len(active_catalogue),
            )
            if sync_status_updated:
                await session.commit()

        return IndustryProfileSyncSummary(
            synchronized_at=completed_at,
            triggered_by=triggered_by,
            newly_discovered_count=newly_discovered_count,
            created_snapshots_count=created_snapshots_count,
            already_synchronized_count=already_synchronized_count,
            no_longer_published_count=no_longer_published_count,
            excluded_count=excluded_count,
            conflict_count=conflict_count,
            failed_count=failed_count,
            active_catalogue_count=len(active_catalogue),
            sync_succeeded=sync_succeeded,
            sync_status_updated=sync_status_updated,
            items=items,
        )
