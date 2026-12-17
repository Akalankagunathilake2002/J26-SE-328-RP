"use client";

import { useEffect, useState } from "react";
import { AlertCircle, Loader2, Zap } from "lucide-react";

import {
  CareerReadinessLoadingModal,
  CareerReadinessResultModal,
  ComparisonPreviewModal,
  ProficiencyQuestionnaireModal,
  buildComparisonPreviewSummary,
  extractSkillsNeedingProficiency,
  filterRequirementsForQuestionnaire,
  type ComparisonPreviewSummary,
  type ProficiencyQuestionnaireSkill,
  type QuestionnaireResponseSnapshotItem,
} from "@/components/skill-analysis";
import {
  profileApi,
  type SkillProfile,
  type SkillProficiencyUpdateItem,
} from "@/lib/profileApi";
import {
  ReadinessApiError,
  fetchDetailedAnalysisResult,
  readinessApi,
  type DetailedAnalysisResult,
  type IndustryProfileItem,
} from "@/lib/readinessApi";

/**
 * Selects the published, eligible C03 VACANCY profile mapped to a given job advertisement.
 * Never falls back to a ROLE profile or an ineligible/draft/archived vacancy.
 */
export function findEligibleVacancyProfile(
  profiles: IndustryProfileItem[],
  jobVacancyId: string,
): IndustryProfileItem | null {
  if (!jobVacancyId) {
    return null;
  }
  return (
    profiles.find(
      (p) =>
        p.profile_type === "VACANCY" &&
        p.vacancy_id === jobVacancyId &&
        p.profile_status === "PUBLISHED" &&
        p.is_eligible_for_readiness === true,
    ) ?? null
  );
}

interface JobReadinessActionProps {
  jobVacancyId: string;
  jobTitle: string;
  studentName?: string;
  initialEligibleVacancy?: IndustryProfileItem | null;
}

export function JobReadinessAction({
  jobVacancyId,
  jobTitle,
  studentName,
  initialEligibleVacancy,
}: JobReadinessActionProps) {
  const [prevJobVacancyId, setPrevJobVacancyId] = useState(jobVacancyId);
  const [fetchedVacancy, setFetchedVacancy] = useState<IndustryProfileItem | null>(null);
  const eligibleVacancy =
    initialEligibleVacancy !== undefined ? initialEligibleVacancy : fetchedVacancy;
  const [isCheckingProficiency, setIsCheckingProficiency] = useState(false);
  const [isQuestionnaireOpen, setIsQuestionnaireOpen] = useState(false);
  const [questionnaireSkills, setQuestionnaireSkills] = useState<ProficiencyQuestionnaireSkill[]>([]);
  const [questionnaireSubmitting, setQuestionnaireSubmitting] = useState(false);
  const [questionnaireError, setQuestionnaireError] = useState<string | null>(null);

  const [isLoadingModalOpen, setIsLoadingModalOpen] = useState(false);
  const [isApiDone, setIsApiDone] = useState(false);
  const [analysisResult, setAnalysisResult] = useState<DetailedAnalysisResult | null>(null);
  const [isResultModalOpen, setIsResultModalOpen] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [isPreviewOpen, setIsPreviewOpen] = useState(false);
  const [previewSummary, setPreviewSummary] = useState<ComparisonPreviewSummary | null>(null);
  const [previewSavedProfile, setPreviewSavedProfile] = useState<SkillProfile | null>(null);
  const [pendingProfileIdOverride, setPendingProfileIdOverride] = useState<string | undefined>(
    undefined,
  );
  const [pendingQuestionnaireSnapshot, setPendingQuestionnaireSnapshot] = useState<
    QuestionnaireResponseSnapshotItem[] | undefined
  >(undefined);
  const [pendingAnalysisId, setPendingAnalysisId] = useState<string | null>(null);

  // Reset vacancy-specific state cleanly when switching between jobs
  if (jobVacancyId !== prevJobVacancyId) {
    setPrevJobVacancyId(jobVacancyId);
    setFetchedVacancy(null);
    setIsPreviewOpen(false);
    setPreviewSummary(null);
    setPendingAnalysisId(null);
    setErrorMessage(null);
  }

  useEffect(() => {
    if (initialEligibleVacancy !== undefined) {
      return;
    }

    let ignore = false;
    readinessApi
      .getIndustryProfiles({ profile_type: "VACANCY", status: "PUBLISHED" })
      .then((profiles) => {
        if (ignore) return;
        setFetchedVacancy(findEligibleVacancyProfile(profiles, jobVacancyId));
      })
      .catch(() => {
        // Hide the readiness action quietly when eligibility cannot be confirmed.
        if (!ignore) {
          setFetchedVacancy(null);
        }
      });

    return () => {
      ignore = true;
    };
  }, [jobVacancyId, initialEligibleVacancy]);

  if (!eligibleVacancy) {
    return null;
  }

  const busy = isCheckingProficiency || isLoadingModalOpen || questionnaireSubmitting;

  const launchVacancyAnalysis = async () => {
    setIsPreviewOpen(false);
    setErrorMessage(null);
    setIsApiDone(false);
    setAnalysisResult(null);
    setIsLoadingModalOpen(true);

    try {
      let analysisId = pendingAnalysisId;
      if (!analysisId) {
        const response = await readinessApi.createStudentAnalysis({
          industry_profile_id: eligibleVacancy.industry_profile_id,
          target_type: "VACANCY",
          ...(pendingProfileIdOverride
            ? { user_skill_profile_id: pendingProfileIdOverride }
            : {}),
          ...(pendingQuestionnaireSnapshot && pendingQuestionnaireSnapshot.length > 0
            ? {
                questionnaire_responses:
                  pendingQuestionnaireSnapshot as unknown as Array<Record<string, unknown>>,
              }
            : {}),
        });
        analysisId = response.analysisId;
        if (!analysisId) {
          throw new Error("Readiness engine did not return a valid analysis ID.");
        }
        setPendingAnalysisId(analysisId);
      }

      const fullResult = await fetchDetailedAnalysisResult(analysisId, {
        useStudentProxy: true,
      });
      setAnalysisResult(fullResult);
      setPendingAnalysisId(null);
      setIsApiDone(true);
    } catch (err) {
      setIsLoadingModalOpen(false);
      setIsApiDone(false);
      if (err instanceof ReadinessApiError) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage(
          err instanceof Error
            ? err.message
            : "Career readiness analysis failed. Please try again.",
        );
      }
    }
  };

  const handleAnalyseClick = async () => {
    if (busy) {
      return;
    }

    setErrorMessage(null);
    setQuestionnaireError(null);
    setIsCheckingProficiency(true);

    try {
      const [savedProfile, latestProficiency, targetDetail] = await Promise.all([
        profileApi.getAuthenticatedSavedProfile(),
        profileApi.getAuthenticatedProficiency(),
        readinessApi.getIndustryProfile(eligibleVacancy.industry_profile_id),
      ]);

      setPreviewSavedProfile(savedProfile);
      const effectiveProfileId = latestProficiency?.profile_id;
      setPendingProfileIdOverride(effectiveProfileId);
      setPendingAnalysisId(null);

      const scopedRequirements = filterRequirementsForQuestionnaire(
        targetDetail.requirements || [],
        "VACANCY",
        targetDetail.core_requirement_ids,
      );
      const needingInput = extractSkillsNeedingProficiency(
        scopedRequirements,
        savedProfile?.skills || [],
        latestProficiency?.skills || [],
      );

      setPreviewSummary(
        buildComparisonPreviewSummary(targetDetail, savedProfile, latestProficiency),
      );

      if (needingInput.length > 0) {
        setQuestionnaireSkills(needingInput);
        setIsQuestionnaireOpen(true);
        return;
      }

      setPendingQuestionnaireSnapshot(undefined);
      setIsPreviewOpen(true);
    } catch (err) {
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Could not prepare readiness analysis for this vacancy.",
      );
    } finally {
      setIsCheckingProficiency(false);
    }
  };

  const handlePersistProficiencyAndRun = async (
    items: SkillProficiencyUpdateItem[],
    snapshot?: QuestionnaireResponseSnapshotItem[],
  ) => {
    if (questionnaireSubmitting) {
      return;
    }
    setQuestionnaireSubmitting(true);
    setQuestionnaireError(null);
    try {
      const updated = await profileApi.saveProficiency(items);
      setPendingProfileIdOverride(updated.profile_id);
      setPendingQuestionnaireSnapshot(snapshot);
      setIsQuestionnaireOpen(false);
      const targetDetail = await readinessApi.getIndustryProfile(
        eligibleVacancy.industry_profile_id,
      );
      setPreviewSummary(
        buildComparisonPreviewSummary(targetDetail, previewSavedProfile, {
          user_id: updated.user_id,
          profile_id: updated.profile_id,
          profile_version: updated.profile_version,
          skills: updated.skills,
        }),
      );
      setIsPreviewOpen(true);
    } catch (err) {
      setQuestionnaireError(
        err instanceof Error
          ? err.message
          : "Failed to save your proficiency responses.",
      );
    } finally {
      setQuestionnaireSubmitting(false);
    }
  };

  const handleLoadingComplete = () => {
    setIsLoadingModalOpen(false);
    if (analysisResult) {
      setIsResultModalOpen(true);
    }
  };

  return (
    <div className="flex flex-col gap-2.5 border-t border-[#efebe3] pt-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-extrabold text-[#1d1b24]">
            Check how your skills match this job
          </p>
          <p className="text-xs text-[#5a5663]">
            Evaluates your saved profile directly against this vacancy&apos;s requirements.
          </p>
        </div>

        <button
          type="button"
          disabled={busy}
          onClick={handleAnalyseClick}
          className="inline-flex min-h-10 items-center gap-2 rounded-[14px] bg-[#5b3df5] px-4 py-2 text-sm font-semibold text-white shadow-[0_10px_22px_-12px_rgba(91,61,245,0.85)] transition-colors hover:bg-[#4a2fd0] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/25 disabled:cursor-not-allowed disabled:opacity-60 cursor-pointer"
        >
          {busy ? (
            <Loader2 className="size-4 animate-spin" aria-hidden="true" />
          ) : (
            <Zap className="size-4" aria-hidden="true" />
          )}
          <span>
            {isCheckingProficiency
              ? "Preparing Check..."
              : isLoadingModalOpen
                ? "Analysing Readiness..."
                : "Analyse My Readiness"}
          </span>
        </button>
      </div>

      {errorMessage && (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 rounded-xl border border-red-300 bg-red-50 px-3 py-2 text-xs font-semibold text-red-800"
        >
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 size-4 shrink-0 text-red-600" aria-hidden="true" />
            <span>{errorMessage}</span>
          </div>
          <button
            type="button"
            onClick={pendingAnalysisId ? launchVacancyAnalysis : handleAnalyseClick}
            className="rounded-lg border border-red-400 bg-white px-2.5 py-1 text-[11px] font-black text-red-900 hover:bg-red-100 shrink-0 cursor-pointer"
          >
            Retry
          </button>
        </div>
      )}

      <ComparisonPreviewModal
        isOpen={isPreviewOpen}
        summary={previewSummary}
        savedProfile={previewSavedProfile}
        submitting={isLoadingModalOpen}
        onClose={() => setIsPreviewOpen(false)}
        onConfirm={launchVacancyAnalysis}
      />

      <ProficiencyQuestionnaireModal
        isOpen={isQuestionnaireOpen}
        targetLabel={jobTitle}
        targetType="VACANCY"
        skills={questionnaireSkills}
        submitting={questionnaireSubmitting}
        errorMessage={questionnaireError}
        onClose={() => {
          if (!questionnaireSubmitting) {
            setIsQuestionnaireOpen(false);
          }
        }}
        onSubmit={handlePersistProficiencyAndRun}
        onSkipAll={handlePersistProficiencyAndRun}
      />

      <CareerReadinessLoadingModal
        isOpen={isLoadingModalOpen}
        isCompleted={isApiDone}
        onClose={() => setIsLoadingModalOpen(false)}
        onComplete={handleLoadingComplete}
      />

      <CareerReadinessResultModal
        isOpen={isResultModalOpen}
        onClose={() => setIsResultModalOpen(false)}
        data={analysisResult}
        studentName={studentName}
      />
    </div>
  );
}
