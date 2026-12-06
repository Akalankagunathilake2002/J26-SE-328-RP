-- C03 Readiness Engine Database Schema Migration 003
-- Phase 5B: Updates readiness.guard_analysis_lifecycle() so verified canonical
-- industry requirements with NULL required_proficiency_score can complete with
-- coverage-based results (MATCHED, PARTIALLY_COVERED, MISSING), while keeping
-- unmapped/non-canonical or invalid requirements strictly UNASSESSED.
-- Preserves all other lifecycle, completeness, provenance, immutability, and
-- experience reconciliation invariants from migration 002.

BEGIN;

CREATE OR REPLACE FUNCTION readiness.guard_analysis_lifecycle()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_missing_req_count INTEGER;
    v_invalid_unassessed_count INTEGER;
    v_unreconciled_exp_count INTEGER;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Historical readiness.analyses record % cannot be deleted', OLD.analysis_id;
    END IF;

    IF OLD.status IN ('COMPLETED', 'FAILED') THEN
        RAISE EXCEPTION 'Finalized readiness.analyses record % (status=%) is immutable',
            OLD.analysis_id, OLD.status;
    END IF;

    IF NEW.analysis_id IS DISTINCT FROM OLD.analysis_id
       OR NEW.user_id IS DISTINCT FROM OLD.user_id
       OR NEW.user_skill_profile_id IS DISTINCT FROM OLD.user_skill_profile_id
       OR NEW.industry_profile_id IS DISTINCT FROM OLD.industry_profile_id
       OR NEW.ssks_knowledge_version IS DISTINCT FROM OLD.ssks_knowledge_version
       OR NEW.matching_method IS DISTINCT FROM OLD.matching_method
       OR NEW.scoring_config_version IS DISTINCT FROM OLD.scoring_config_version
       OR NEW.started_at IS DISTINCT FROM OLD.started_at
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'Immutable provenance fields on readiness.analyses % cannot be modified', OLD.analysis_id;
    END IF;

    IF OLD.status = 'PENDING' AND NEW.status NOT IN ('PENDING', 'PROCESSING', 'FAILED') THEN
        RAISE EXCEPTION 'Invalid analysis status transition from PENDING to %', NEW.status;
    ELSIF OLD.status = 'PROCESSING' AND NEW.status NOT IN ('PROCESSING', 'COMPLETED', 'FAILED') THEN
        RAISE EXCEPTION 'Invalid analysis status transition from PROCESSING to %', NEW.status;
    END IF;

    IF NEW.status = 'COMPLETED' THEN
        -- Every industry skill requirement for the snapshot must have a persisted result row.
        SELECT COUNT(*) INTO v_missing_req_count
        FROM readiness.industry_profile_requirements ipr
        WHERE ipr.industry_profile_id = NEW.industry_profile_id
          AND NOT EXISTS (
              SELECT 1 FROM readiness.analysis_skill_results asr
              WHERE asr.analysis_id = NEW.analysis_id
                AND asr.industry_requirement_id = ipr.id
          );

        IF v_missing_req_count > 0 THEN
            RAISE EXCEPTION 'Cannot complete analysis %: % industry requirements lack skill result rows',
                NEW.analysis_id, v_missing_req_count;
        END IF;

        -- Unmapped, non-canonical, or non-positive proficiency requirements must stay UNASSESSED;
        -- verified canonical requirements with NULL required_proficiency_score use coverage scoring.
        SELECT COUNT(*) INTO v_invalid_unassessed_count
        FROM readiness.analysis_skill_results asr
        JOIN readiness.industry_profile_requirements ipr ON ipr.id = asr.industry_requirement_id
        WHERE asr.analysis_id = NEW.analysis_id
          AND (
              ipr.mapping_status <> 'VERIFIED'
              OR ipr.skill_id IS NULL
              OR (ipr.required_proficiency_score IS NOT NULL AND ipr.required_proficiency_score <= 0)
          )
          AND asr.result_status <> 'UNASSESSED';

        IF v_invalid_unassessed_count > 0 THEN
            RAISE EXCEPTION 'Cannot complete analysis %: % non-canonical or unscorable requirements are not marked UNASSESSED',
                NEW.analysis_id, v_invalid_unassessed_count;
        END IF;

        -- Qualifying months on experience results must reconcile to the sum of counted_months in evidence.
        SELECT COUNT(*) INTO v_unreconciled_exp_count
        FROM readiness.analysis_experience_results aer
        WHERE aer.analysis_id = NEW.analysis_id
          AND aer.qualifying_months IS NOT NULL
          AND aer.qualifying_months <> COALESCE((
              SELECT SUM(aee.counted_months)
              FROM readiness.analysis_experience_evidence aee
              WHERE aee.analysis_experience_result_id = aer.id
          ), 0);

        IF v_unreconciled_exp_count > 0 THEN
            RAISE EXCEPTION 'Cannot complete analysis %: % experience results fail counted_months reconciliation',
                NEW.analysis_id, v_unreconciled_exp_count;
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

INSERT INTO readiness.schema_migrations (version, description)
VALUES (
    '003_v1_2_allow_coverage_scoring_on_null_proficiency',
    'Allow coverage-based results for verified requirements with NULL required_proficiency_score while keeping non-canonical requirements UNASSESSED'
)
ON CONFLICT (version) DO NOTHING;

COMMIT;
