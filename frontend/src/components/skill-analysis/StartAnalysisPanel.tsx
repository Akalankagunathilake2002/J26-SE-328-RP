"use client";

import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  BarChart3,
  Briefcase,
  Building2,
  ChevronDown,
  Lightbulb,
  Loader2,
  Monitor,
  RefreshCw,
  Zap,
} from "lucide-react";

import { CareerReadinessLoadingModal } from "./CareerReadinessLoadingModal";
import { CareerReadinessResultModal } from "./CareerReadinessResultModal";
import {
  ProficiencyQuestionnaireModal,
  extractSkillsNeedingProficiency,
  filterRequirementsForQuestionnaire,
  type ProficiencyQuestionnaireSkill,
  type QuestionnaireResponseSnapshotItem,
} from "./ProficiencyQuestionnaireModal";
import {
  fetchDetailedAnalysisResult,
  formatCareerLevel,
  type DetailedAnalysisResult,
  type TargetRoleOption,
} from "./types";
import {
  profileApi,
  type SkillProficiencyUpdateItem,
} from "@/lib/profileApi";
import {
  ReadinessApiError,
  readinessApi,
  type IndustryProfileItem,
} from "@/lib/readinessApi";

interface StartAnalysisPanelProps {
  userId?: string;
  studentName?: string;
  onAnalysisSuccess?: (analysisId: string, result: DetailedAnalysisResult) => void;
  onAnalysisFailure?: () => void;
}

interface SubmitFeedbackState {
  title: string;
  message: string;
  variant: "error" | "warning";
}

// Maps backend v1.2 industry profile snapshots into eligible ROLE/VACANCY selector options
function mapProfilesToOptions(profiles: IndustryProfileItem[]): TargetRoleOption[] {
  return profiles
    .filter((p) => p.is_eligible_for_readiness !== false)
    .map((p) => {
      const profileType: "ROLE" | "VACANCY" =
        p.profile_type === "VACANCY" ? "VACANCY" : "ROLE";
      const levelText = formatCareerLevel(p.career_level);
      return {
        id: p.industry_profile_id,
        roleId: p.role_id || p.industry_profile_id,
        profileType,
        label: p.career_level ? `${p.role_name} — ${levelText}` : p.role_name,
        roleName: p.role_name,
        careerLevel: levelText,
        domainName: p.domain_name || p.domain || "Information Technology",
      };
    });
}

// Target role/vacancy selection, proficiency check, and analysis trigger panel
export function StartAnalysisPanel({
  userId,
  studentName,
  onAnalysisSuccess,
  onAnalysisFailure,
}: StartAnalysisPanelProps) {
  const [roles, setRoles] = useState<TargetRoleOption[]>([]);
  const [rolesLoading, setRolesLoading] = useState(true);
  const [rolesError, setRolesError] = useState<string | null>(null);

  const [targetTypeFilter, setTargetTypeFilter] = useState<"ROLE" | "VACANCY">("ROLE");
  const [selectedRoleId, setSelectedRoleId] = useState<string>("");
  const [isDropdownOpen, setIsDropdownOpen] = useState(false);

  const [isCheckingProficiency, setIsCheckingProficiency] = useState(false);
  const [isQuestionnaireOpen, setIsQuestionnaireOpen] = useState(false);
  const [questionnaireSkills, setQuestionnaireSkills] = useState<ProficiencyQuestionnaireSkill[]>([]);
  const [questionnaireSubmitting, setQuestionnaireSubmitting] = useState(false);
  const [questionnaireError, setQuestionnaireError] = useState<string | null>(null);

  const [isLoadingModalOpen, setIsLoadingModalOpen] = useState(false);
  const [isApiDone, setIsApiDone] = useState(false);
  const [analysisResult, setAnalysisResult] = useState<DetailedAnalysisResult | null>(null);
  const [isResultModalOpen, setIsResultModalOpen] = useState(false);
  const [submitFeedback, setSubmitFeedback] = useState<SubmitFeedbackState | null>(null);

  const filteredTargets = useMemo(
    () => roles.filter((r) => r.profileType === targetTypeFilter),
    [roles, targetTypeFilter],
  );
  const roleCount = useMemo(
    () => roles.filter((r) => r.profileType === "ROLE").length,
    [roles],
  );
  const vacancyCount = useMemo(
    () => roles.filter((r) => r.profileType === "VACANCY").length,
    [roles],
  );

  useEffect(() => {
    let ignore = false;
    readinessApi
      .getIndustryProfiles({ status: "PUBLISHED" })
      .then((profiles) => {
        if (ignore) return;
        const options = mapProfilesToOptions(profiles);
        setRoles(options);
        const initialType: "ROLE" | "VACANCY" = options.some((o) => o.profileType === "ROLE")
          ? "ROLE"
          : "VACANCY";
        setTargetTypeFilter(initialType);
        const firstMatch = options.find((o) => o.profileType === initialType);
        if (firstMatch) {
          setSelectedRoleId(firstMatch.id);
        }
        setRolesLoading(false);
      })
      .catch((err) => {
        if (ignore) return;
        setRolesError(
          err instanceof Error ? err.message : "Failed to load target industry profiles.",
        );
        setRolesLoading(false);
      });

    return () => {
      ignore = true;
    };
  }, []);

  const handleTargetTypeChange = (nextType: "ROLE" | "VACANCY") => {
    setTargetTypeFilter(nextType);
    setIsDropdownOpen(false);
    const matching = roles.filter((r) => r.profileType === nextType);
    setSelectedRoleId(matching[0]?.id ?? "");
  };

  const reloadRoles = async () => {
    setRolesLoading(true);
    setRolesError(null);
    try {
      const profiles = await readinessApi.getIndustryProfiles({ status: "PUBLISHED" });
      const options = mapProfilesToOptions(profiles);
      setRoles(options);
      const matching = options.filter((o) => o.profileType === targetTypeFilter);
      setSelectedRoleId((prev) =>
        prev && matching.some((o) => o.id === prev) ? prev : matching[0]?.id ?? "",
      );
    } catch (err) {
      setRolesError(
        err instanceof Error ? err.message : "Failed to load target industry profiles.",
      );
    } finally {
      setRolesLoading(false);
    }
  };

  const selectedRole = filteredTargets.find((r) => r.id === selectedRoleId);

  const launchAnalysis = async (
    profileIdOverride?: string,
    questionnaireResponses?: QuestionnaireResponseSnapshotItem[],
  ) => {
    if (!selectedRoleId) {
      return;
    }

    setSubmitFeedback(null);
    setIsApiDone(false);
    setAnalysisResult(null);
    setIsLoadingModalOpen(true);

    try {
      const response = await readinessApi.createStudentAnalysis({
        user_id: userId,
        industry_profile_id: selectedRoleId,
        ...(profileIdOverride ? { user_skill_profile_id: profileIdOverride } : {}),
        ...(questionnaireResponses && questionnaireResponses.length > 0
          ? { questionnaire_responses: questionnaireResponses as unknown as Array<Record<string, unknown>> }
          : {}),
      });

      const analysisId = response.analysisId;
      if (!analysisId) {
        throw new Error("Readiness engine did not return a valid analysis ID.");
      }

      const fullResult = await fetchDetailedAnalysisResult(analysisId, {
        useStudentProxy: true,
      });
      setAnalysisResult(fullResult);
      setIsApiDone(true);
    } catch (err) {
      setIsLoadingModalOpen(false);
      setIsApiDone(false);
      onAnalysisFailure?.();

      if (err instanceof ReadinessApiError) {
        if (err.isNoAssessableRequirements()) {
          setSubmitFeedback({
            variant: "warning",
            title: "Role Requirements Unassessable",
            message:
              err.message ||
              "No assessable industry requirements were found for this target, so a readiness percentage could not be calculated.",
          });
          return;
        }
        if (err.statusCode === 400) {
          setSubmitFeedback({
            variant: "error",
            title: "Profile Unavailable",
            message: err.message,
          });
          return;
        }
        setSubmitFeedback({
          variant: "error",
          title: err.statusCode === 0 ? "Connection Failed" : "Analysis Failed",
          message: err.message,
        });
        return;
      }

      setSubmitFeedback({
        variant: "error",
        title: "Analysis Failed",
        message:
          err instanceof Error
            ? err.message
            : "Career readiness analysis failed. Please verify backend services and try again.",
      });
    }
  };

  // Pre-flight check: compare target requirements against saved C02 skills before launching C03
  const handleStartAnalysis = async () => {
    if (isLoadingModalOpen || isCheckingProficiency || !selectedRoleId) {
      return;
    }

    setSubmitFeedback(null);
    setQuestionnaireError(null);
    setIsCheckingProficiency(true);

    try {
      const [savedProfile, latestProficiency, targetDetail] = await Promise.all([
        profileApi.getAuthenticatedSavedProfile(),
        profileApi.getAuthenticatedProficiency(),
        readinessApi.getIndustryProfile(selectedRoleId),
      ]);

      const scopedRequirements = filterRequirementsForQuestionnaire(
        targetDetail.requirements || [],
        selectedRole?.profileType || targetTypeFilter,
        targetDetail.core_requirement_ids,
      );
      const needingInput = extractSkillsNeedingProficiency(
        scopedRequirements,
        savedProfile?.skills || [],
        latestProficiency?.skills || [],
      );

      if (needingInput.length > 0) {
        setQuestionnaireSkills(needingInput);
        setIsQuestionnaireOpen(true);
        return;
      }

      await launchAnalysis(latestProficiency?.profile_id);
    } catch (err) {
      setSubmitFeedback({
        variant: "error",
        title: "Unable to Prepare Analysis",
        message:
          err instanceof Error
            ? err.message
            : "Could not load your saved skill profile or target requirements.",
      });
    } finally {
      setIsCheckingProficiency(false);
    }
  };

  const handlePersistProficiencyAndRun = async (
    items: SkillProficiencyUpdateItem[],
    snapshot?: QuestionnaireResponseSnapshotItem[],
  ) => {
    setQuestionnaireSubmitting(true);
    setQuestionnaireError(null);
    try {
      const updated = await profileApi.saveProficiency(items);
      setIsQuestionnaireOpen(false);
      await launchAnalysis(updated.profile_id, snapshot);
    } catch (err) {
      setQuestionnaireError(
        err instanceof Error
          ? err.message
          : "Failed to save your proficiency responses to your profile.",
      );
    } finally {
      setQuestionnaireSubmitting(false);
    }
  };

  const handleLoadingComplete = () => {
    setIsLoadingModalOpen(false);
    if (analysisResult) {
      if (onAnalysisSuccess) {
        onAnalysisSuccess(analysisResult.analysisId, analysisResult);
      } else {
        setIsResultModalOpen(true);
      }
    }
  };

  return (
    <div className="bg-white border-2 border-ink rounded-2xl p-5 sm:p-6 shadow-[4px_4px_0px_#000]">
      {/* Header */}
      <div className="flex items-center justify-between gap-3 flex-wrap mb-4">
        <div className="flex items-center gap-2">
          <BarChart3 className="size-5 text-ink" />
          <h2 className="font-extrabold text-lg sm:text-xl text-ink">Start New Analysis</h2>
        </div>

        {/* ROLE vs VACANCY Target Type Selector */}
        <div
          role="group"
          aria-label="Analysis target type"
          className="inline-flex rounded-xl border-2 border-ink bg-cream p-0.5 shadow-[2px_2px_0px_#000]"
        >
          <button
            type="button"
            onClick={() => handleTargetTypeChange("ROLE")}
            className={`px-3 py-1.5 rounded-lg text-xs font-extrabold flex items-center gap-1.5 transition-colors cursor-pointer ${
              targetTypeFilter === "ROLE"
                ? "bg-lime text-ink border border-ink"
                : "text-muted hover:text-ink"
            }`}
          >
            <Briefcase className="size-3.5" />
            <span>Career Role ({roleCount})</span>
          </button>
          <button
            type="button"
            onClick={() => handleTargetTypeChange("VACANCY")}
            className={`px-3 py-1.5 rounded-lg text-xs font-extrabold flex items-center gap-1.5 transition-colors cursor-pointer ${
              targetTypeFilter === "VACANCY"
                ? "bg-sun text-ink border border-ink"
                : "text-muted hover:text-ink"
            }`}
          >
            <Building2 className="size-3.5" />
            <span>Job Ad ({vacancyCount})</span>
          </button>
        </div>
      </div>

      {/* Submission feedback banner */}
      {submitFeedback && (
        <div
          className={`mb-4 rounded-xl p-3.5 flex items-start gap-3 border-2 ${
            submitFeedback.variant === "warning"
              ? "bg-amber-50 border-amber-500 text-amber-900 shadow-[2px_2px_0px_#d97706]"
              : "bg-red-50 border-red-500 text-red-800 shadow-[2px_2px_0px_#ef4444]"
          }`}
        >
          <AlertCircle
            className={`size-5 shrink-0 mt-0.5 ${
              submitFeedback.variant === "warning" ? "text-amber-600" : "text-red-600"
            }`}
          />
          <div className="flex-1 text-xs sm:text-sm font-semibold">
            <p className="font-bold">{submitFeedback.title}</p>
            <p className="mt-0.5">{submitFeedback.message}</p>
          </div>
        </div>
      )}

      {/* Form Controls: Domain & Target Role/Vacancy */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div>
          <label className="block text-xs font-bold uppercase tracking-wider text-ink mb-1.5">
            Domain
          </label>
          <div
            title="Domain is fixed to Information Technology for this evaluation scope"
            className="w-full bg-[#f1f4f9] border-2 border-ink/30 rounded-xl px-4 py-3 flex items-center gap-3 cursor-not-allowed select-none"
          >
            <Monitor className="size-5 text-ink/50 shrink-0" />
            <span className="text-sm font-semibold text-ink/70">
              Information Technology — IT
            </span>
          </div>
        </div>

        <div className="relative">
          <label className="block text-xs font-bold uppercase tracking-wider text-ink mb-1.5">
            {targetTypeFilter === "VACANCY" ? "Target Job Advertisement" : "Target Career Role"}
          </label>

          {rolesLoading ? (
            <div className="w-full bg-white border-2 border-ink rounded-xl px-4 py-3 flex items-center justify-between shadow-[2px_2px_0px_#000]">
              <div className="flex items-center gap-2.5 text-muted text-sm font-semibold">
                <Loader2 className="size-4 animate-spin text-ink" />
                <span>Loading available targets...</span>
              </div>
            </div>
          ) : rolesError ? (
            <div className="w-full bg-red-50 border-2 border-red-400 rounded-xl px-3 py-2 flex items-center justify-between gap-2 shadow-[2px_2px_0px_#ef4444]">
              <span className="text-xs font-bold text-red-700 truncate">{rolesError}</span>
              <button
                type="button"
                onClick={reloadRoles}
                className="text-xs font-black text-ink underline flex items-center gap-1 shrink-0 cursor-pointer"
              >
                <RefreshCw className="size-3" />
                Retry
              </button>
            </div>
          ) : filteredTargets.length === 0 ? (
            <div className="w-full bg-gray-50 border-2 border-ink/40 rounded-xl px-4 py-3 text-xs font-semibold text-muted">
              No published{" "}
              {targetTypeFilter === "VACANCY" ? "job advertisements" : "career roles"} available.
            </div>
          ) : (
            <>
              <button
                type="button"
                onClick={() => setIsDropdownOpen((prev) => !prev)}
                aria-expanded={isDropdownOpen}
                aria-haspopup="listbox"
                className="w-full bg-white border-2 border-ink rounded-xl px-4 py-3 flex items-center justify-between gap-2 shadow-[2px_2px_0px_#000] hover:bg-cream transition-colors text-left cursor-pointer"
              >
                <div className="flex items-center gap-3 min-w-0">
                  {targetTypeFilter === "VACANCY" ? (
                    <Building2 className="size-5 text-ink shrink-0" />
                  ) : (
                    <Briefcase className="size-5 text-ink shrink-0" />
                  )}
                  <span className="text-sm font-bold text-ink truncate">
                    {selectedRole ? selectedRole.label : "Select target"}
                  </span>
                </div>
                <ChevronDown
                  className={`size-5 text-ink shrink-0 transition-transform ${
                    isDropdownOpen ? "rotate-180" : ""
                  }`}
                />
              </button>

              {isDropdownOpen && (
                <ul
                  role="listbox"
                  className="absolute left-0 right-0 mt-1.5 bg-white border-2 border-ink rounded-xl shadow-[4px_4px_0px_#000] py-1 z-30 max-h-60 overflow-y-auto"
                >
                  {filteredTargets.map((role) => (
                    <li
                      key={role.id}
                      role="option"
                      aria-selected={role.id === selectedRoleId}
                      onClick={() => {
                        setSelectedRoleId(role.id);
                        setIsDropdownOpen(false);
                      }}
                      className={`px-4 py-2.5 text-sm font-semibold cursor-pointer transition-colors flex items-center justify-between gap-2.5 ${
                        role.id === selectedRoleId
                          ? "bg-lime text-ink font-bold"
                          : "hover:bg-sand text-ink"
                      }`}
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        {role.profileType === "VACANCY" ? (
                          <Building2 className="size-4 shrink-0" />
                        ) : (
                          <Briefcase className="size-4 shrink-0" />
                        )}
                        <span className="truncate">{role.label}</span>
                      </div>
                      <span className="text-[10px] font-black uppercase px-1.5 py-0.5 rounded border border-ink/40 bg-white shrink-0">
                        {role.profileType}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      </div>

      {/* Full-width Analyze Readiness Button */}
      <button
        type="button"
        disabled={
          isLoadingModalOpen ||
          isCheckingProficiency ||
          rolesLoading ||
          filteredTargets.length === 0 ||
          !selectedRoleId
        }
        onClick={handleStartAnalysis}
        className={`mt-4 w-full bg-sun hover:bg-butter border-2 border-ink shadow-[3px_3px_0px_#000] rounded-xl py-3.5 px-6 font-black text-base sm:text-lg text-ink flex items-center justify-center gap-2.5 transition-all ${
          isLoadingModalOpen ||
          isCheckingProficiency ||
          rolesLoading ||
          filteredTargets.length === 0 ||
          !selectedRoleId
            ? "opacity-60 cursor-not-allowed"
            : "cursor-pointer hover:translate-x-[1px] hover:translate-y-[1px] hover:shadow-[2px_2px_0px_#000] active:translate-x-[3px] active:translate-y-[3px] active:shadow-none"
        }`}
      >
        <Zap
          className={`size-5 fill-ink text-ink ${
            isLoadingModalOpen || isCheckingProficiency ? "animate-pulse" : ""
          }`}
        />
        <span>
          {isCheckingProficiency
            ? "Checking Skill Proficiency..."
            : isLoadingModalOpen
              ? "Analyzing Readiness..."
              : "Analyze Readiness"}
        </span>
      </button>

      {/* Instructions Panel */}
      <div className="mt-5 bg-lime border-2 border-ink rounded-xl p-5 sm:p-6 relative overflow-hidden shadow-[2px_2px_0px_#000]">
        <div className="flex items-center gap-2.5 mb-4">
          <span className="size-8 rounded-full bg-white border-2 border-ink flex items-center justify-center shadow-[1px_1px_0px_#000] shrink-0">
            <Lightbulb className="size-4 text-ink fill-sun" />
          </span>
          <h3 className="font-extrabold text-base sm:text-lg text-ink">What happens next?</h3>
        </div>

        <div className="flex flex-col gap-3.5 w-full">
          <div className="flex items-start gap-3">
            <span className="size-7 rounded-full bg-[#edddfc] border-2 border-ink font-black text-xs flex items-center justify-center shadow-[1px_1px_0px_#000] shrink-0 mt-0.5">
              1
            </span>
            <div>
              <p className="font-bold text-xs sm:text-sm text-ink leading-tight">
                We check your saved skill profile &amp; self-reported proficiency
              </p>
              <p className="text-[11px] sm:text-xs text-ink/80 mt-0.5 leading-relaxed">
                If any relevant skills lack proficiency input, you can optionally rate or skip them first.
              </p>
            </div>
          </div>

          <div className="flex items-start gap-3">
            <span className="size-7 rounded-full bg-[#edddfc] border-2 border-ink font-black text-xs flex items-center justify-center shadow-[1px_1px_0px_#000] shrink-0 mt-0.5">
              2
            </span>
            <div>
              <p className="font-bold text-xs sm:text-sm text-ink leading-tight">
                We evaluate exact and verified skill matches
              </p>
              <p className="text-[11px] sm:text-xs text-ink/80 mt-0.5 leading-relaxed">
                Your updated profile version is matched against the selected career role or job ad.
              </p>
            </div>
          </div>

          <div className="flex items-start gap-3">
            <span className="size-7 rounded-full bg-[#edddfc] border-2 border-ink font-black text-xs flex items-center justify-center shadow-[1px_1px_0px_#000] shrink-0 mt-0.5">
              3
            </span>
            <div>
              <p className="font-bold text-xs sm:text-sm text-ink leading-tight">
                We identify your readiness and gaps
              </p>
              <p className="text-[11px] sm:text-xs text-ink/80 mt-0.5 leading-relaxed">
                You&apos;ll receive a deterministic readiness score, skill gaps, and ranked learning priorities.
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Proficiency Questionnaire Modal */}
      <ProficiencyQuestionnaireModal
        isOpen={isQuestionnaireOpen}
        targetLabel={selectedRole?.label ?? "Selected Target"}
        targetType={selectedRole?.profileType ?? targetTypeFilter}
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

      {/* Career Readiness Loading Modal */}
      <CareerReadinessLoadingModal
        isOpen={isLoadingModalOpen}
        isCompleted={isApiDone}
        onClose={() => setIsLoadingModalOpen(false)}
        onComplete={handleLoadingComplete}
      />

      {/* Career Readiness Results Modal */}
      <CareerReadinessResultModal
        isOpen={isResultModalOpen}
        onClose={() => setIsResultModalOpen(false)}
        data={analysisResult}
        studentName={studentName}
      />
    </div>
  );
}
