-- C03 Readiness Engine Database Schema Migration 002
-- Implements v1.2 immutability triggers, profile-type weighting validation,
-- analysis completeness and experience reconciliation guards, and cross-schema grants.

BEGIN;

-- Block updates and deletes on immutable snapshot headers and child records.
CREATE OR REPLACE FUNCTION readiness.prevent_snapshot_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Immutable readiness snapshot table %.% cannot be modified or deleted (%)',
        TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP;
END;
$$;

-- Enforce C01 profile-type-dependent demand_weight and importance rules on requirement insert.
CREATE OR REPLACE FUNCTION readiness.validate_industry_requirement_policy()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_profile_type VARCHAR(10);
BEGIN
    SELECT profile_type INTO v_profile_type
    FROM readiness.industry_profiles
    WHERE id = NEW.industry_profile_id;

    IF v_profile_type IS NULL THEN
        RAISE EXCEPTION 'Parent industry_profile % not found', NEW.industry_profile_id;
    END IF;

    IF v_profile_type = 'ROLE' THEN
        IF NEW.importance IS NOT NULL THEN
            RAISE EXCEPTION 'ROLE requirement must have NULL importance (got %)', NEW.importance;
        END IF;
        IF NEW.demand_frequency IS NULL OR NEW.demand_weight <> NEW.demand_frequency THEN
            RAISE EXCEPTION 'ROLE requirement demand_weight (%) must equal demand_frequency (%)',
                NEW.demand_weight, NEW.demand_frequency;
        END IF;
    ELSIF v_profile_type = 'VACANCY' THEN
        IF NEW.importance IS NULL OR NEW.importance NOT IN ('REQUIRED', 'PREFERRED') THEN
            RAISE EXCEPTION 'VACANCY requirement must have importance REQUIRED or PREFERRED';
        END IF;
        IF NEW.importance = 'REQUIRED' AND NEW.demand_weight <> 1.0000 THEN
            RAISE EXCEPTION 'VACANCY REQUIRED requirement must have demand_weight 1.0000 (got %)', NEW.demand_weight;
        END IF;
        IF NEW.importance = 'PREFERRED' AND NEW.demand_weight <> 0.5000 THEN
            RAISE EXCEPTION 'VACANCY PREFERRED requirement must have demand_weight 0.5000 (got %)', NEW.demand_weight;
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

-- Enforce analysis lifecycle transitions, provenance immutability, completeness, and experience reconciliation.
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

        -- Requirements with NULL required_proficiency_score must remain UNASSESSED.
        SELECT COUNT(*) INTO v_invalid_unassessed_count
        FROM readiness.analysis_skill_results asr
        JOIN readiness.industry_profile_requirements ipr ON ipr.id = asr.industry_requirement_id
        WHERE asr.analysis_id = NEW.analysis_id
          AND ipr.required_proficiency_score IS NULL
          AND asr.result_status <> 'UNASSESSED';

        IF v_invalid_unassessed_count > 0 THEN
            RAISE EXCEPTION 'Cannot complete analysis %: % unscorable requirements are not marked UNASSESSED',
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

-- Prevent modifying or deleting child rows of finalized analyses, and prevent late inserts once COMPLETED/FAILED.
CREATE OR REPLACE FUNCTION readiness.guard_analysis_child_immutability()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_analysis_id UUID;
    v_status VARCHAR(20);
BEGIN
    IF TG_TABLE_NAME = 'analysis_experience_evidence' THEN
        SELECT aer.analysis_id INTO v_analysis_id
        FROM readiness.analysis_experience_results aer
        WHERE aer.id = COALESCE(NEW.analysis_experience_result_id, OLD.analysis_experience_result_id);
    ELSE
        v_analysis_id := COALESCE(NEW.analysis_id, OLD.analysis_id);
    END IF;

    SELECT status INTO v_status
    FROM readiness.analyses
    WHERE analysis_id = v_analysis_id;

    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        IF v_status IN ('COMPLETED', 'FAILED') OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Analysis child table %.% cannot be modified or deleted once finalized (analysis %, status=%)',
                TG_TABLE_SCHEMA, TG_TABLE_NAME, v_analysis_id, v_status;
        END IF;
    ELSIF TG_OP = 'INSERT' AND v_status IN ('COMPLETED', 'FAILED') THEN
        RAISE EXCEPTION 'Cannot insert into %.% for finalized analysis % (status=%)',
            TG_TABLE_SCHEMA, TG_TABLE_NAME, v_analysis_id, v_status;
    END IF;

    RETURN COALESCE(NEW, OLD);
END;
$$;

-- Preserve candidate_discovery_runs audit trail while permitting asynchronous post-analysis status progression.
CREATE OR REPLACE FUNCTION readiness.guard_candidate_discovery_run()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'readiness.candidate_discovery_runs record % cannot be deleted', OLD.id;
    END IF;

    IF OLD.status IN ('COMPLETED', 'FAILED') THEN
        RAISE EXCEPTION 'Finalized candidate_discovery_runs record % (status=%) is immutable', OLD.id, OLD.status;
    END IF;

    RETURN NEW;
END;
$$;

-- Snapshot immutability triggers (tables 1-10)
DROP TRIGGER IF EXISTS trg_immutable_user_skill_profiles ON readiness.user_skill_profiles;
CREATE TRIGGER trg_immutable_user_skill_profiles
    BEFORE UPDATE OR DELETE ON readiness.user_skill_profiles
    FOR EACH ROW EXECUTE FUNCTION readiness.prevent_snapshot_mutation();

DROP TRIGGER IF EXISTS trg_immutable_user_skill_profile_skills ON readiness.user_skill_profile_skills;
CREATE TRIGGER trg_immutable_user_skill_profile_skills
    BEFORE UPDATE OR DELETE ON readiness.user_skill_profile_skills
    FOR EACH ROW EXECUTE FUNCTION readiness.prevent_snapshot_mutation();

DROP TRIGGER IF EXISTS trg_immutable_skill_evidence ON readiness.skill_evidence;
CREATE TRIGGER trg_immutable_skill_evidence
    BEFORE UPDATE OR DELETE ON readiness.skill_evidence
    FOR EACH ROW EXECUTE FUNCTION readiness.prevent_snapshot_mutation();

DROP TRIGGER IF EXISTS trg_immutable_user_profile_education ON readiness.user_profile_education;
CREATE TRIGGER trg_immutable_user_profile_education
    BEFORE UPDATE OR DELETE ON readiness.user_profile_education
    FOR EACH ROW EXECUTE FUNCTION readiness.prevent_snapshot_mutation();

DROP TRIGGER IF EXISTS trg_immutable_user_profile_experience ON readiness.user_profile_experience;
CREATE TRIGGER trg_immutable_user_profile_experience
    BEFORE UPDATE OR DELETE ON readiness.user_profile_experience
    FOR EACH ROW EXECUTE FUNCTION readiness.prevent_snapshot_mutation();

DROP TRIGGER IF EXISTS trg_immutable_industry_profiles ON readiness.industry_profiles;
CREATE TRIGGER trg_immutable_industry_profiles
    BEFORE UPDATE OR DELETE ON readiness.industry_profiles
    FOR EACH ROW EXECUTE FUNCTION readiness.prevent_snapshot_mutation();

DROP TRIGGER IF EXISTS trg_immutable_industry_profile_requirements ON readiness.industry_profile_requirements;
CREATE TRIGGER trg_immutable_industry_profile_requirements
    BEFORE UPDATE OR DELETE ON readiness.industry_profile_requirements
    FOR EACH ROW EXECUTE FUNCTION readiness.prevent_snapshot_mutation();

DROP TRIGGER IF EXISTS trg_immutable_industry_skill_evidence ON readiness.industry_skill_evidence;
CREATE TRIGGER trg_immutable_industry_skill_evidence
    BEFORE UPDATE OR DELETE ON readiness.industry_skill_evidence
    FOR EACH ROW EXECUTE FUNCTION readiness.prevent_snapshot_mutation();

DROP TRIGGER IF EXISTS trg_immutable_industry_profile_education ON readiness.industry_profile_education;
CREATE TRIGGER trg_immutable_industry_profile_education
    BEFORE UPDATE OR DELETE ON readiness.industry_profile_education
    FOR EACH ROW EXECUTE FUNCTION readiness.prevent_snapshot_mutation();

DROP TRIGGER IF EXISTS trg_immutable_industry_profile_experience ON readiness.industry_profile_experience;
CREATE TRIGGER trg_immutable_industry_profile_experience
    BEFORE UPDATE OR DELETE ON readiness.industry_profile_experience
    FOR EACH ROW EXECUTE FUNCTION readiness.prevent_snapshot_mutation();

-- Industry requirement profile-type weighting trigger
DROP TRIGGER IF EXISTS trg_validate_industry_requirement_policy ON readiness.industry_profile_requirements;
CREATE TRIGGER trg_validate_industry_requirement_policy
    BEFORE INSERT OR UPDATE ON readiness.industry_profile_requirements
    FOR EACH ROW EXECUTE FUNCTION readiness.validate_industry_requirement_policy();

-- Analysis and result immutability triggers (tables 11-18)
DROP TRIGGER IF EXISTS trg_guard_analysis_lifecycle ON readiness.analyses;
CREATE TRIGGER trg_guard_analysis_lifecycle
    BEFORE UPDATE OR DELETE ON readiness.analyses
    FOR EACH ROW EXECUTE FUNCTION readiness.guard_analysis_lifecycle();

DROP TRIGGER IF EXISTS trg_guard_analysis_skill_results ON readiness.analysis_skill_results;
CREATE TRIGGER trg_guard_analysis_skill_results
    BEFORE INSERT OR UPDATE OR DELETE ON readiness.analysis_skill_results
    FOR EACH ROW EXECUTE FUNCTION readiness.guard_analysis_child_immutability();

DROP TRIGGER IF EXISTS trg_guard_analysis_priority_skills ON readiness.analysis_priority_skills;
CREATE TRIGGER trg_guard_analysis_priority_skills
    BEFORE INSERT OR UPDATE OR DELETE ON readiness.analysis_priority_skills
    FOR EACH ROW EXECUTE FUNCTION readiness.guard_analysis_child_immutability();

DROP TRIGGER IF EXISTS trg_guard_analysis_reports ON readiness.analysis_reports;
CREATE TRIGGER trg_guard_analysis_reports
    BEFORE UPDATE OR DELETE ON readiness.analysis_reports
    FOR EACH ROW EXECUTE FUNCTION readiness.guard_analysis_child_immutability();

DROP TRIGGER IF EXISTS trg_guard_candidate_discovery_runs ON readiness.candidate_discovery_runs;
CREATE TRIGGER trg_guard_candidate_discovery_runs
    BEFORE UPDATE OR DELETE ON readiness.candidate_discovery_runs
    FOR EACH ROW EXECUTE FUNCTION readiness.guard_candidate_discovery_run();

DROP TRIGGER IF EXISTS trg_guard_analysis_education_results ON readiness.analysis_education_results;
CREATE TRIGGER trg_guard_analysis_education_results
    BEFORE INSERT OR UPDATE OR DELETE ON readiness.analysis_education_results
    FOR EACH ROW EXECUTE FUNCTION readiness.guard_analysis_child_immutability();

DROP TRIGGER IF EXISTS trg_guard_analysis_experience_results ON readiness.analysis_experience_results;
CREATE TRIGGER trg_guard_analysis_experience_results
    BEFORE INSERT OR UPDATE OR DELETE ON readiness.analysis_experience_results
    FOR EACH ROW EXECUTE FUNCTION readiness.guard_analysis_child_immutability();

DROP TRIGGER IF EXISTS trg_guard_analysis_experience_evidence ON readiness.analysis_experience_evidence;
CREATE TRIGGER trg_guard_analysis_experience_evidence
    BEFORE INSERT OR UPDATE OR DELETE ON readiness.analysis_experience_evidence
    FOR EACH ROW EXECUTE FUNCTION readiness.guard_analysis_child_immutability();

-- Preserve downstream C04 read-only contract grants
GRANT USAGE ON SCHEMA readiness TO learning_svc;
GRANT SELECT ON readiness.analyses, readiness.analysis_priority_skills TO learning_svc;

INSERT INTO readiness.schema_migrations (version, description)
VALUES ('002_v1_2_triggers_and_integrity', 'Add v1.2 immutability triggers, policy checks, and C04 grants')
ON CONFLICT (version) DO NOTHING;

COMMIT;
