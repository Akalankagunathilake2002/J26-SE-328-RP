// API client module for C03 Career Readiness Engine microservice

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

export type AnalysisStatus = "PENDING" | "PROCESSING" | "COMPLETED" | "FAILED" | (string & {});
export type IndustryProfileStatus = "DRAFT" | "PUBLISHED" | "ARCHIVED" | (string & {});

// Structured API error preserving backend status codes and machine-readable error metadata
export class ReadinessApiError extends Error {
  statusCode: number;
  errorCode: string | null;
  analysisId: string | null;
  analysisStatus: string | null;
  readinessPercentage: number | null;

  constructor(
    message: string,
    options: {
      statusCode: number;
      errorCode?: string | null;
      analysisId?: string | null;
      analysisStatus?: string | null;
      readinessPercentage?: number | null;
    },
  ) {
    super(message);
    this.name = "ReadinessApiError";
    this.statusCode = options.statusCode;
    this.errorCode = options.errorCode ?? null;
    this.analysisId = options.analysisId ?? null;
    this.analysisStatus = options.analysisStatus ?? null;
    this.readinessPercentage = options.readinessPercentage ?? null;
  }

  // Identifies HTTP 422 unassessable role analyses that should not display a 0% readiness score
  isNoAssessableRequirements(): boolean {
    return this.statusCode === 422 && this.errorCode === "NO_ASSESSABLE_REQUIREMENTS";
  }
}

export interface ReadinessHealthResponse {
  status: string;
  service: string;
}

export interface IndustryProfileItem {
  industry_profile_id: string;
  id?: string | null;
  source_profile_id?: string | null;
  profile_type?: "ROLE" | "VACANCY" | (string & {}) | null;
  vacancy_id?: string | null;
  role_id: string | null;
  candidate_role_id?: string | null;
  role_name: string;
  career_level: string | null;
  domain_id: string | null;
  domain_name: string | null;
  domain: string | null;
  primary_observed_title: string | null;
  mapping_status?: string | null;
  profile_version: string | null;
  profile_status: IndustryProfileStatus | null;
  is_eligible_for_readiness?: boolean;
  job_posting_count?: number | null;
  ads_with_text?: number | null;
  observation_period_from?: string | null;
  observation_period_to?: string | null;
  published_at?: string | null;
  source_created_at?: string | null;
  received_at?: string | null;
}

export interface IndustrySkillEvidenceItem {
  id: string;
  site: string;
  job_id: string;
  company?: string | null;
  job_title?: string | null;
  source_date?: string | null;
  text_excerpt: string;
}

export interface IndustryProfileRequirementItem {
  id: string;
  source_requirement_id: string;
  skill_id: string | null;
  candidate_skill_id: string | null;
  standard_name: string;
  primary_observed_term: string | null;
  observed_terms: string[];
  mapping_status: string;
  skill_type: string;
  importance: "REQUIRED" | "PREFERRED" | string | null;
  demand_weight: number;
  demand_frequency: number | null;
  job_ads_containing_skill: number | null;
  required_proficiency_level: string | null;
  required_proficiency_score: number | null;
  sample_evidence: IndustrySkillEvidenceItem[];
}

export interface IndustryProfileEducationItem {
  id: string;
  source_education_req_id: string;
  qualification_level: string;
  accepted_fields: string[];
  completion_requirement: string;
  is_mandatory: boolean | null;
  job_ads_count: number | null;
}

export interface IndustryProfileExperienceItem {
  id: string;
  source_experience_req_id: string;
  minimum_years: number | null;
  relevant_experience_required: boolean | null;
  accepted_experience_types: string[];
  job_ads_count: number | null;
}

export interface IndustryProfileVersionItem {
  industry_profile_id: string;
  source_profile_id: string;
  profile_version: string;
  profile_status: IndustryProfileStatus;
  is_eligible_for_readiness: boolean;
  published_at: string | null;
  source_created_at: string | null;
  received_at: string;
  is_current: boolean;
}

export interface ProfileGovernanceCapabilities {
  owner_component: string;
  snapshot_immutable: boolean;
  can_publish: boolean;
  can_unpublish_or_archive: boolean;
  can_edit_metadata: boolean;
  can_recover_version: boolean;
  can_inspect_history: boolean;
  missing_upstream_contracts: string[];
}

export interface SelectionPreview {
  policy_version: string;
  profile_type: string;
  demand_threshold: number | null;
  max_core_count: number | null;
  min_fallback_count: number | null;
  original_requirement_count: number;
  eligible_requirement_count: number;
  selected_core_count: number;
  extended_requirement_count: number;
  excluded_invalid_count: number;
  extended_requirement_ids?: string[];
  excluded_requirement_ids?: string[];
}

export interface IndustryProfileDetailResponse extends IndustryProfileItem {
  description?: string | null;
  observed_titles?: string[];
  snapshot_profile_status?: string | null;
  eligibility_reason?: string | null;
  requirements?: IndustryProfileRequirementItem[];
  core_requirement_ids?: string[];
  selection_preview?: SelectionPreview | null;
  education_requirements?: IndustryProfileEducationItem[];
  experience_requirements?: IndustryProfileExperienceItem[];
  version_history?: IndustryProfileVersionItem[];
  governance_capabilities?: ProfileGovernanceCapabilities;
}

export interface IndustryProfileSyncItem {
  source_profile_id: string;
  snapshot_id: string | null;
  profile_type: string;
  role_id: string | null;
  vacancy_id: string | null;
  primary_observed_title: string;
  profile_version: string;
  mapping_status: string;
  profile_status: string;
  outcome: string;
  reason: string | null;
}

export interface IndustryProfileSyncSummary {
  synchronized_at: string;
  triggered_by: string | null;
  newly_discovered_count: number;
  created_snapshots_count: number;
  already_synchronized_count: number;
  no_longer_published_count: number;
  excluded_count: number;
  conflict_count: number;
  failed_count: number;
  active_catalogue_count: number;
  sync_succeeded?: boolean;
  sync_status_updated?: boolean;
  items: IndustryProfileSyncItem[];
}

export interface IndustryProfileSyncStatusResponse {
  last_successful_sync_at: string | null;
  last_successful_sync_by: string | null;
  last_active_catalogue_count: number | null;
  history_persisted: boolean;
}

export type EngineSettingValueType = "STRING" | "INTEGER" | "DECIMAL" | "BOOLEAN";
export type EngineSettingCategory = "SCORING" | "DISCOVERY";

export interface EngineSettingItem {
  setting_key: string;
  display_name: string;
  description: string;
  category: EngineSettingCategory;
  value: string | number | boolean;
  value_type: EngineSettingValueType;
  default_value: string | number | boolean;
  min_value: number | null;
  max_value: number | null;
  updated_at: string;
  updated_by: string | null;
}

export interface EngineSettingsListResponse {
  active_config_version: string;
  settings: EngineSettingItem[];
}

export interface EngineSettingUpdateResponse {
  active_config_version: string;
  setting: EngineSettingItem;
}

export interface ScoringConfigSnapshotItem {
  config_version: string;
  config_payload: Record<string, string | number | boolean>;
  created_at: string;
  created_by: string | null;
}

/** Formats an internal analysis UUID into a compact administrator-facing reference code. */
export function formatAnalysisReference(analysisId: string | null | undefined): string {
  const clean = (analysisId ?? "").replace(/-/g, "").trim();
  if (!clean) return "AN-UNKNOWN";
  return `AN-${clean.slice(0, 8).toUpperCase()}`;
}

export interface IndustryProfileQueryParams {
  domain_id?: string;
  career_level?: string;
  profile_type?: "ROLE" | "VACANCY";
  status?: IndustryProfileStatus;
  latest_only?: boolean;
}

export interface AnalysisCreatePayload {
  user_id?: string;
  user_skill_profile_id?: string;
  role_id?: string;
  career_level?: string;
  domain_id?: string;
  target_type?: "ROLE" | "VACANCY";
  industry_profile_id?: string;
  matching_method?: string;
  scoring_config_version?: string;
  snapshot_id?: string;
  questionnaire_responses?: Array<Record<string, unknown>>;
}

export interface PrioritySkillItem {
  skillId: string;
  skillName: string;
  priorityRank: number;
  learningPriority: number;
  gap: number;
  requiredProficiencyLevel?: string | null;
}

// Target C04 external JSON contract using a 0-1 normalized readiness scale
export interface C04AnalysisResponse {
  analysisId: string;
  user_id: string;
  roleId: string;
  roleName: string;
  readinessScore: number | null;
  baselineReadinessScore: number | null;
  prioritySkills: PrioritySkillItem[];
}

export interface SkillResultDetailItem {
  id: string;
  industry_requirement_id: string;
  user_skill_profile_skill_id: string | null;
  required_skill_name: string;
  matched_skill_name: string | null;
  match_type: string;
  relationship_id: string | null;
  relationship_type: string | null;
  relationship_direction: string | null;
  relationship_coefficient: number | null;
  industry_weight: number;
  required_proficiency_level: string | null;
  required_proficiency_score: number | null;
  user_proficiency_level: string | null;
  user_proficiency_score: number | null;
  proficiency_source: string | null;
  coverage_coefficient: number | null;
  proficiency_alignment: number | null;
  evidence_confidence: number | null;
  capability_coverage: number | null;
  readiness_satisfaction: number | null;
  gap: number | null;
  weighted_contribution: number | null;
  result_status: string;
}

export interface EducationResultDetailItem {
  id: string;
  education_requirement_id: string;
  matched_user_education_id: string | null;
  required_qualification_level?: string | null;
  accepted_fields?: string[];
  completion_requirement?: string | null;
  is_mandatory?: boolean | null;
  student_qualification_level?: string | null;
  student_field_of_study?: string | null;
  student_completion_status?: string | null;
  assessment_status: string;
  qualification_match: boolean | null;
  field_match: boolean | null;
  completion_match: boolean | null;
  assessment_notes: string | null;
}

export interface ExperienceEvidenceItem {
  id: string;
  user_experience_id: string;
  position?: string | null;
  experience_type?: string | null;
  organisation?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  is_current?: boolean | null;
  counted_months: number;
  is_excluded: boolean;
  exclusion_reason: string | null;
  relevance_notes: string | null;
}

export interface ExperienceResultDetailItem {
  id: string;
  experience_requirement_id: string;
  minimum_years?: number | null;
  relevant_experience_required?: boolean | null;
  accepted_experience_types?: string[];
  assessment_status: string;
  required_months: number | null;
  qualifying_months: number | null;
  experience_type_match: boolean | null;
  relevance_match: boolean | null;
  assessment_notes: string | null;
  evidence?: ExperienceEvidenceItem[];
}

// Detailed v1.2 analysis execution response using a 0-100 percentage scale
export interface AnalysisDetailResponse {
  analysis_id: string;
  user_id: string;
  user_skill_profile_id: string;
  user_profile_version?: string | null;
  industry_profile_id: string;
  industry_profile_version?: string | null;
  ssks_knowledge_version: string;
  role_id: string | null;
  role_name: string | null;
  profile_type?: string | null;
  career_level: string | null;
  matching_method: string;
  scoring_config_version: string;
  readiness_percentage: number | null;
  baseline_readiness_percentage: number | null;
  total_demand_weight?: number | null;
  status: AnalysisStatus;
  started_at: string;
  completed_at: string | null;
  failure_code?: string | null;
  failure_message?: string | null;
  skill_results: SkillResultDetailItem[];
  priority_skills: PrioritySkillItem[];
  education_results?: EducationResultDetailItem[];
  experience_results?: ExperienceResultDetailItem[];
  c04_payload?: C04AnalysisResponse | Record<string, unknown> | null;
}

// Summary history item returned on a 0-100 percentage scale with UI compatibility aliases
export interface AnalysisHistoryItem {
  analysis_id: string;
  analysisId: string;
  user_id: string;
  user_skill_profile_id: string;
  industry_profile_id: string;
  ssks_knowledge_version?: string | null;
  role_id: string;
  roleId: string;
  role_name: string | null;
  roleName: string | null;
  profile_type?: string | null;
  career_level: string | null;
  matching_method: string;
  scoring_config_version?: string | null;
  readiness_percentage: number | null;
  readinessScore: number | null;
  baseline_readiness_percentage: number | null;
  baselineReadinessScore: number | null;
  status: AnalysisStatus;
  failure_code?: string | null;
  failure_message?: string | null;
  started_at: string;
  createdAt: string;
  completed_at: string | null;
  completedAt: string | null;
}

export interface AnalysisHistoryQueryParams {
  user_id?: string;
  status?: string;
  role_id?: string;
  limit?: number;
  offset?: number;
}

export interface AnalysisHistoryResponse {
  items: AnalysisHistoryItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface SkillExplanationItem {
  industryRequirementId?: string | null;
  skillName: string;
  matchedSkillName?: string | null;
  matchType: string;
  relationshipId?: string | null;
  relationshipType?: string | null;
  relationshipDirection?: string | null;
  relationshipCoefficient?: number | null;
  matchedViaAlias?: boolean;
  coverageCredit: number;
  requiredProficiency: string | null;
  userProficiency?: string | null;
  evidenceConfidence?: number | null;
  industryWeight?: number | null;
  satisfaction?: number | null;
  gap?: number | null;
  resultStatus: string;
  readinessContribution?: number | null;
  maxPotentialContribution?: number | null;
  explanation: string;
  contributionExplanation: string;
}

export interface PriorityExplanationItem {
  skillId: string;
  skillName: string;
  priorityRank: number;
  learningPriority: number;
  gap: number;
  requiredProficiency: string | null;
  userProficiency?: string | null;
  demandWeight?: number | null;
  explanation: string;
}

export interface RelationshipExplanationItem {
  relationshipId: string;
  relationshipType?: string | null;
  relationshipDirection?: string | null;
  relationshipCoefficient?: number | null;
  requiredSkillName: string;
  matchedSkillName: string;
  coverageCredit: number;
  explanation: string;
}

export interface ReadinessSummary {
  readinessScore: number | null;
  tier: string;
  interpretation: string;
  totalRequirements: number;
  assessableRequirements: number;
  satisfiedCount: number;
  partialCount: number;
  deficientCount: number;
  missingCount: number;
  unassessedCount: number;
  summaryText: string;
}

export interface EducationAssessmentItem {
  educationRequirementId: string;
  requiredQualificationLevel?: string | null;
  acceptedFields?: string[];
  completionRequirement?: string | null;
  isMandatory?: boolean | null;
  matchedStudentQualification?: string | null;
  matchedStudentField?: string | null;
  matchedStudentCompletionStatus?: string | null;
  assessmentStatus: string;
  qualificationMatch?: boolean | null;
  fieldMatch?: boolean | null;
  completionMatch?: boolean | null;
  explanation: string;
}

export interface ExperienceEvidenceReportItem {
  userExperienceId: string;
  position?: string | null;
  experienceType?: string | null;
  countedMonths: number;
  isExcluded: boolean;
  exclusionReason?: string | null;
  relevanceNotes?: string | null;
}

export interface ExperienceAssessmentItem {
  experienceRequirementId: string;
  minimumYears?: number | null;
  requiredMonths?: number | null;
  qualifyingMonths?: number | null;
  relevantExperienceRequired?: boolean | null;
  acceptedExperienceTypes?: string[];
  experienceTypeMatch?: boolean | null;
  relevanceMatch?: boolean | null;
  assessmentStatus: string;
  explanation: string;
  evidence?: ExperienceEvidenceReportItem[];
}

export interface AnalysisReportResponse {
  analysisId: string;
  user_id: string;
  roleId: string;
  roleName: string;
  status: string;
  startedAt: string;
  completedAt?: string | null;
  reportVersion: string;
  generatedAt: string;
  readinessSummary: ReadinessSummary;
  skillExplanations: SkillExplanationItem[];
  priorityExplanations: PriorityExplanationItem[];
  relationshipExplanations: RelationshipExplanationItem[];
  educationAssessments?: EducationAssessmentItem[];
  experienceAssessments?: ExperienceAssessmentItem[];
}

export interface CandidateDiscoveryRun {
  id: string;
  analysis_id: string;
  embedding_model: string;
  similarity_threshold: number;
  max_submissions?: number | null;
  status: string;
  candidates_submitted_count: number;
  skills_requested_count?: number;
  skills_missing_embedding_count?: number;
  skills_unready_embedding_count?: number;
  pairs_evaluated_count?: number;
  pairs_above_threshold_count?: number;
  already_exists_count?: number;
  failed_submissions_count?: number;
  started_at: string;
  completed_at?: string | null;
  error_summary?: string | null;
}

// Parses FastAPI / Next.js proxy error payloads into structured, distinguishable ReadinessApiError instances
export async function parseReadinessApiError(
  res: Response,
  label: string,
): Promise<ReadinessApiError> {
  const contentType = (res.headers.get("content-type") || "").toLowerCase();
  const isJson = contentType.includes("application/json");

  if (!isJson) {
    if (res.status === 404) {
      return new ReadinessApiError(
        `${label}: the Next.js proxy route was not found in the web application.`,
        { statusCode: 404, errorCode: "PROXY_ROUTE_NOT_FOUND" },
      );
    }
    return new ReadinessApiError(`${label}: ${res.statusText || res.status}`, {
      statusCode: res.status,
    });
  }

  try {
    const body = await res.json();
    const detail = body?.detail;
    if (detail && typeof detail === "object") {
      const record = detail as Record<string, unknown>;
      const errorCode = typeof record.error_code === "string" ? record.error_code : null;
      const msg =
        typeof record.message === "string" && record.message.trim()
          ? record.message
          : `${label}: ${res.statusText || res.status}`;
      return new ReadinessApiError(msg, {
        statusCode: res.status,
        errorCode,
        analysisId: typeof record.analysis_id === "string" ? record.analysis_id : null,
        analysisStatus: typeof record.status === "string" ? record.status : null,
        readinessPercentage:
          typeof record.readiness_percentage === "number" ? record.readiness_percentage : null,
      });
    }
    if (typeof detail === "string" && detail.trim()) {
      const trimmed = detail.trim();
      if (res.status === 404 && trimmed === "Not Found") {
        return new ReadinessApiError(
          `${label}: the Readiness Engine endpoint was not found on the backend service.`,
          { statusCode: 404, errorCode: "BACKEND_ROUTE_NOT_FOUND" },
        );
      }
      if (res.status === 404 && /analysis/i.test(trimmed) && /not found/i.test(trimmed)) {
        return new ReadinessApiError(trimmed, {
          statusCode: 404,
          errorCode: "ANALYSIS_NOT_FOUND",
        });
      }
      if (res.status === 404 && (/not part of this analysis/i.test(trimmed) || /not found in this analysis/i.test(trimmed))) {
        return new ReadinessApiError(trimmed, {
          statusCode: 404,
          errorCode: "TARGET_NOT_FOUND",
        });
      }
      if (res.status === 401) {
        return new ReadinessApiError(trimmed, {
          statusCode: 401,
          errorCode: "UNAUTHORIZED",
        });
      }
      if (res.status === 403) {
        return new ReadinessApiError(trimmed, {
          statusCode: 403,
          errorCode: "FORBIDDEN",
        });
      }
      if (res.status === 400 && /unsupported explanation_type/i.test(trimmed)) {
        return new ReadinessApiError(trimmed, {
          statusCode: 400,
          errorCode: "UNSUPPORTED_EXPLANATION_TYPE",
        });
      }
      return new ReadinessApiError(trimmed, { statusCode: res.status });
    }
  } catch {
    // Non-JSON / malformed error body fallback
  }
  return new ReadinessApiError(`${label}: ${res.statusText || res.status}`, {
    statusCode: res.status,
  });
}

// Executes a JSON request against the Readiness Engine and throws structured errors on failure
async function fetchReadinessJson<T>(url: string, label: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch (err) {
    throw new ReadinessApiError(
      err instanceof Error ? `Network error while contacting Readiness Engine: ${err.message}` : label,
      { statusCode: 0, errorCode: "NETWORK_ERROR" },
    );
  }
  if (!res.ok) {
    throw await parseReadinessApiError(res, label);
  }
  return res.json() as Promise<T>;
}

export const readinessApi = {
  // Check health and connectivity to the Readiness Engine
  async checkHealth(): Promise<ReadinessHealthResponse> {
    return fetchReadinessJson<ReadinessHealthResponse>(
      `${API_BASE}/readiness/health`,
      "Readiness health check failed",
    );
  },

  // List available target industry profiles for role dropdown selection
  async getIndustryProfiles(params?: IndustryProfileQueryParams): Promise<IndustryProfileItem[]> {
    const query = new URLSearchParams();
    if (params?.domain_id) query.set("domain_id", params.domain_id);
    if (params?.career_level) query.set("career_level", params.career_level);
    if (params?.profile_type) query.set("profile_type", params.profile_type);
    if (params?.status) query.set("status", params.status);
    if (params?.latest_only !== undefined) query.set("latest_only", String(params.latest_only));

    const qs = query.toString();
    const url = `${API_BASE}/readiness/industry-profiles${qs ? `?${qs}` : ""}`;
    return fetchReadinessJson<IndustryProfileItem[]>(url, "Failed to retrieve industry profiles");
  },

  // Retrieve a single industry profile by ID
  async getIndustryProfile(industryProfileId: string): Promise<IndustryProfileDetailResponse> {
    return fetchReadinessJson<IndustryProfileDetailResponse>(
      `${API_BASE}/readiness/industry-profiles/${encodeURIComponent(industryProfileId)}`,
      `Failed to retrieve industry profile ${industryProfileId}`,
    );
  },

  // Trigger a new career readiness analysis run
  async createAnalysis(payload: AnalysisCreatePayload): Promise<C04AnalysisResponse> {
    return fetchReadinessJson<C04AnalysisResponse>(
      `${API_BASE}/readiness/analyses`,
      "Failed to initiate career readiness analysis",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    );
  },

  // List paginated historical analysis records filtered by student user ID
  async listAnalyses(params?: AnalysisHistoryQueryParams): Promise<AnalysisHistoryResponse> {
    const query = new URLSearchParams();
    if (params?.user_id) query.set("user_id", params.user_id);
    if (params?.status) query.set("status", params.status);
    if (params?.role_id) query.set("role_id", params.role_id);
    if (params?.limit !== undefined) query.set("limit", String(params.limit));
    if (params?.offset !== undefined) query.set("offset", String(params.offset));

    const qs = query.toString();
    const url = `${API_BASE}/readiness/analyses${qs ? `?${qs}` : ""}`;
    return fetchReadinessJson<AnalysisHistoryResponse>(url, "Failed to retrieve analysis history");
  },

  // Retrieve detailed analysis execution results including per-skill breakdown
  async getAnalysisById(analysisId: string): Promise<AnalysisDetailResponse> {
    return fetchReadinessJson<AnalysisDetailResponse>(
      `${API_BASE}/readiness/analyses/${encodeURIComponent(analysisId)}`,
      `Failed to retrieve analysis details for ${analysisId}`,
    );
  },

  // Retrieve C04-formatted output payload (0-1 normalized scale) for downstream systems
  async getAnalysisC04(analysisId: string): Promise<C04AnalysisResponse> {
    return fetchReadinessJson<C04AnalysisResponse>(
      `${API_BASE}/readiness/analyses/${encodeURIComponent(analysisId)}/c04`,
      `Failed to retrieve C04 payload for ${analysisId}`,
    );
  },

  // Retrieve exact-matching baseline comparison payload (0-1 normalized scale)
  async getAnalysisBaseline(analysisId: string): Promise<C04AnalysisResponse> {
    return fetchReadinessJson<C04AnalysisResponse>(
      `${API_BASE}/readiness/analyses/${encodeURIComponent(analysisId)}/baseline`,
      `Failed to retrieve baseline payload for ${analysisId}`,
    );
  },

  // Retrieve deterministic explanation report (0-100 percentage scale) for completed analysis
  async getAnalysisReport(analysisId: string): Promise<AnalysisReportResponse> {
    return fetchReadinessJson<AnalysisReportResponse>(
      `${API_BASE}/readiness/analyses/${encodeURIComponent(analysisId)}/report`,
      `Failed to retrieve analysis explanation report for ${analysisId}`,
    );
  },

  // Retrieve candidate discovery run audit records
  async getCandidateDiscoveryRuns(analysisId: string): Promise<CandidateDiscoveryRun[]> {
    return fetchReadinessJson<CandidateDiscoveryRun[]>(
      `${API_BASE}/readiness/analyses/${encodeURIComponent(analysisId)}/candidate-discovery`,
      `Failed to retrieve candidate discovery runs for ${analysisId}`,
    );
  },

  // Explicitly trigger admin industry profile synchronization via the authenticated Next.js proxy
  async syncIndustryProfiles(): Promise<IndustryProfileSyncSummary> {
    return fetchReadinessJson<IndustryProfileSyncSummary>(
      "/api/readiness/sync",
      "Failed to synchronize published industry profiles",
      {
        method: "POST",
      },
    );
  },

  // Student-authenticated endpoints routed through Next.js session proxies
  async createStudentAnalysis(payload: AnalysisCreatePayload): Promise<C04AnalysisResponse> {
    return fetchReadinessJson<C04AnalysisResponse>(
      "/api/readiness/student/analyses",
      "Failed to initiate career readiness analysis",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    );
  },

  async listStudentAnalyses(
    params?: AnalysisHistoryQueryParams,
  ): Promise<AnalysisHistoryResponse> {
    const query = new URLSearchParams();
    if (params?.status) query.set("status", params.status);
    if (params?.role_id) query.set("role_id", params.role_id);
    if (params?.limit !== undefined) query.set("limit", String(params.limit));
    if (params?.offset !== undefined) query.set("offset", String(params.offset));
    const qs = query.toString();
    return fetchReadinessJson<AnalysisHistoryResponse>(
      `/api/readiness/student/analyses${qs ? `?${qs}` : ""}`,
      "Failed to retrieve analysis history",
    );
  },

  async getStudentAnalysisById(analysisId: string): Promise<AnalysisDetailResponse> {
    return fetchReadinessJson<AnalysisDetailResponse>(
      `/api/readiness/student/analyses/${encodeURIComponent(analysisId)}`,
      `Failed to retrieve analysis details for ${analysisId}`,
    );
  },

  async getStudentAnalysisReport(analysisId: string): Promise<AnalysisReportResponse> {
    return fetchReadinessJson<AnalysisReportResponse>(
      `/api/readiness/student/analyses/${encodeURIComponent(analysisId)}/report`,
      `Failed to retrieve analysis explanation report for ${analysisId}`,
    );
  },

  async getStudentRagExplanation(
    analysisId: string,
    params?: { explanation_type?: string; target_id?: string; saved_only?: boolean },
  ): Promise<RagExplanationResponse> {
    const query = new URLSearchParams();
    if (params?.explanation_type) query.set("explanation_type", params.explanation_type);
    if (params?.target_id) query.set("target_id", params.target_id);
    if (params?.saved_only) query.set("saved_only", "true");
    const qs = query.toString();
    return fetchReadinessJson<RagExplanationResponse>(
      `/api/readiness/student/analyses/${encodeURIComponent(analysisId)}/rag-explanation${qs ? `?${qs}` : ""}`,
      `Failed to retrieve AI explanation for ${analysisId}`,
    );
  },

  async generateStudentRagExplanation(
    analysisId: string,
    payload: { explanation_type: string; target_id?: string; regenerate?: boolean },
  ): Promise<RagExplanationResponse> {
    return fetchReadinessJson<RagExplanationResponse>(
      `/api/readiness/student/analyses/${encodeURIComponent(analysisId)}/rag-explanation`,
      `Failed to generate AI explanation for ${analysisId}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    );
  },
};

export interface RagSupportingEvidenceItem {
  source_id: string;
  source_type: string;
  provenance: string;
  fact: string;
}

export interface RagExplanationResponse {
  summary: string;
  explanation: string;
  supporting_evidence: RagSupportingEvidenceItem[];
  evidence_limitations: string[];
  practical_next_steps: string[];
  source_references: string[];
  facts_vs_recommendations_separated: boolean;
  generated_at: string;
  model_version: string;
  prompt_version: string;
  is_fallback: boolean;
  fallback_reason?: string | null;
}

// Formatted role or vacancy option for the target selector
export interface TargetRoleOption {
  id: string;
  roleId: string;
  profileType: "ROLE" | "VACANCY";
  label: string;
  roleName: string;
  careerLevel: string;
  domainName: string;
}

// Summary overview metrics derived from analysis history with strict ROLE vs VACANCY separation
export interface OverviewMetrics {
  overallReadiness: number | null;
  readinessTrend: string;
  analysesCompleted: number;
  analysesTrend: string;
  topMatchingRole: string;
  topMatchingRoleLevel?: string | null;
  matchPercentage: number | null;
  rolesExplored: number;
  rolesTrend: string;
  vacancyAnalysesCount?: number;
  vacancyCompletedCount?: number;
  topVacancyTitle?: string | null;
  topVacancyScore?: number | null;
}

// Single skill result item formatted for the results modal
export interface ReadinessSkillResult {
  id: string;
  industryRequirementId?: string;
  requiredSkillName: string;
  matchedSkillName?: string;
  matchType: string;
  relationshipId?: string;
  relationshipType?: string;
  relationshipDirection?: string;
  relationshipCoefficient?: number;
  matchedViaAlias?: boolean;
  coverageCredit: number;
  requiredProficiency: string | null;
  requiredProficiencyScore?: number;
  userProficiency?: string;
  userProficiencyScore?: number;
  proficiencySource?: string;
  gap?: number;
  resultStatus: string;
  explanation?: string;
  evidenceConfidence?: number;
  satisfaction?: number;
  industryWeight?: number;
  weightedContribution?: number;
  readinessContribution?: number;
  maxPotentialContribution?: number;
}

// Actionable priority gap item conforming to C04 contract
export interface ReadinessPrioritySkill {
  skillId: string;
  skillName: string;
  priorityRank: number;
  learningPriority: number;
  gap: number;
  requiredProficiency?: string | null;
  explanation?: string;
}

export interface ReadinessEducationResult {
  id: string;
  educationRequirementId: string;
  requiredQualificationLevel: string | null;
  acceptedFields: string[];
  completionRequirement: string | null;
  isMandatory: boolean | null;
  studentQualificationLevel: string | null;
  studentFieldOfStudy: string | null;
  studentCompletionStatus: string | null;
  assessmentStatus: string;
  qualificationMatch: boolean | null;
  fieldMatch: boolean | null;
  completionMatch: boolean | null;
  notes: string;
}

export interface ReadinessExperienceResult {
  id: string;
  experienceRequirementId: string;
  minimumYears: number | null;
  requiredMonths: number | null;
  qualifyingMonths: number | null;
  relevantExperienceRequired?: boolean | null;
  acceptedExperienceTypes?: string[];
  experienceTypeMatch: boolean | null;
  relevanceMatch: boolean | null;
  assessmentStatus: string;
  notes: string;
  countedRecords: number;
  excludedRecords: number;
  evidence?: {
    id: string;
    userExperienceId: string;
    position?: string | null;
    experienceType?: string | null;
    countedMonths: number;
    isExcluded: boolean;
    exclusionReason?: string | null;
    relevanceNotes?: string | null;
  }[];
}

// Full analysis evaluation details consumed by the results modal
export interface DetailedAnalysisResult {
  analysisId: string;
  roleId: string;
  roleName: string;
  profileType?: "ROLE" | "VACANCY" | null;
  careerLevel: string;
  analysisDate?: string | null;
  status: AnalysisStatus;
  readinessScore: number | null;
  baselineReadinessScore?: number | null;
  tier: string;
  explanation: string;
  failureCode?: string | null;
  failureMessage?: string | null;
  totalRequirements: number;
  assessableRequirements: number;
  satisfiedCount: number;
  partialCount: number;
  deficientCount: number;
  missingCount: number;
  unassessedCount: number;
  matchedCount?: number;
  skills: ReadinessSkillResult[];
  prioritySkills: ReadinessPrioritySkill[];
  educationResults?: ReadinessEducationResult[];
  experienceResults?: ReadinessExperienceResult[];
  selectionDiagnostics?: Record<string, unknown> | null;
  extendedRequirements?: Array<{
    requirementId?: string;
    skillId?: string | null;
    standardName?: string;
    demandWeight?: number | null;
    demandFrequency?: number | null;
    skillType?: string | null;
    requiredProficiencyLevel?: string | null;
    reason?: string;
    rank?: number | null;
  }>;
  questionnaireSummary?: {
    rubricVersion?: string;
    selfReportedDisclaimer?: string;
    responseCount?: number;
    responses?: Array<Record<string, unknown>>;
  } | null;
}

// Converts a 0-1 normalized C04/baseline score into a 0-100 percentage at presentation boundaries
export function normalizeUnitScoreToPercentage(unitScore: number | null | undefined): number | null {
  if (unitScore === null || unitScore === undefined || !Number.isFinite(unitScore)) {
    return null;
  }
  const clamped = Math.min(1, Math.max(0, unitScore));
  return Math.round(clamped * 10000) / 100;
}

// Extracts the authoritative 0-100 readiness percentage from a history item without converting null to 0
export function extractHistoryReadinessPercentage(
  item: Pick<AnalysisHistoryItem, "readiness_percentage" | "readinessScore">,
): number | null {
  const val = item.readiness_percentage ?? item.readinessScore;
  return typeof val === "number" && Number.isFinite(val) ? val : null;
}

// Extracts the authoritative 0-100 baseline percentage from a history item
export function extractHistoryBaselinePercentage(
  item: Pick<AnalysisHistoryItem, "baseline_readiness_percentage" | "baselineReadinessScore">,
): number | null {
  const val = item.baseline_readiness_percentage ?? item.baselineReadinessScore;
  return typeof val === "number" && Number.isFinite(val) ? val : null;
}

// Extracts baseline percentage from detail, converting c04_payload.baselineReadinessScore (0-1) once if needed
export function extractDetailBaselinePercentage(detail: AnalysisDetailResponse): number | null {
  if (
    typeof detail.baseline_readiness_percentage === "number" &&
    Number.isFinite(detail.baseline_readiness_percentage)
  ) {
    return detail.baseline_readiness_percentage;
  }
  const c04Baseline = detail.c04_payload?.baselineReadinessScore;
  if (typeof c04Baseline === "number" && Number.isFinite(c04Baseline)) {
    return normalizeUnitScoreToPercentage(c04Baseline);
  }
  return null;
}

// Formats a 0-100 percentage for display, returning a neutral label when unavailable
export function formatReadinessPercentage(
  percentage: number | null | undefined,
  unavailableLabel = "Unavailable",
): string {
  if (percentage === null || percentage === undefined || !Number.isFinite(percentage)) {
    return unavailableLabel;
  }
  return `${Math.round(percentage)}%`;
}

// Identifies unassessed requirements so they are never misclassified as matched or missing
export function isUnassessedSkillResult(skill: {
  resultStatus?: string | null;
  matchType?: string | null;
}): boolean {
  const status = (skill.resultStatus || "").toUpperCase();
  const match = (skill.matchType || "").toUpperCase();
  return status === "UNASSESSED" || match === "UNASSESSED";
}

// Identifies requirements with verified exact or relationship-based coverage (full or partial)
export function isMatchedSkillResult(skill: {
  resultStatus?: string | null;
  matchType?: string | null;
}): boolean {
  if (isUnassessedSkillResult(skill)) return false;
  const status = (skill.resultStatus || "").toUpperCase();
  const match = (skill.matchType || "").toUpperCase();
  if (status === "MISSING" || status === "DEFICIENT") return false;
  return (
    status === "MATCHED" ||
    status === "PARTIALLY_COVERED" ||
    status === "SATISFIED" ||
    status === "COVERED" ||
    status === "PARTIAL" ||
    match === "EXACT" ||
    match === "EQUIVALENT" ||
    match === "RELATIONSHIP" ||
    match === "PARTIAL_RELATIONSHIP"
  );
}

// Identifies missing or deficient skill requirements needing learning focus
export function isMissingSkillResult(skill: {
  resultStatus?: string | null;
  matchType?: string | null;
}): boolean {
  if (isUnassessedSkillResult(skill)) return false;
  const status = (skill.resultStatus || "").toUpperCase();
  const match = (skill.matchType || "").toUpperCase();
  return status === "MISSING" || status === "DEFICIENT" || (!status && (match === "NONE" || match === "MISSING"));
}

// Formats career level strings into human-readable titles
export function formatCareerLevel(level?: string | null): string {
  if (!level) return "Junior";
  const normalized = level.trim().toUpperCase();
  switch (normalized) {
    case "INTERNSHIP":
    case "INTERN":
      return "Internship";
    case "JUNIOR":
    case "ENTRY_LEVEL":
      return "Junior";
    case "MID":
    case "MID_LEVEL":
      return "Mid-Level";
    case "SENIOR":
      return "Senior";
    case "LEAD":
      return "Lead";
    default:
      return level.charAt(0).toUpperCase() + level.slice(1).toLowerCase();
  }
}

// Formats ISO date timestamps for table display
export function formatAnalysisDate(dateString?: string | null): string {
  if (!dateString) return "Recently";
  try {
    const d = new Date(dateString);
    if (isNaN(d.getTime())) return "Recently";
    return new Intl.DateTimeFormat("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(d);
  } catch {
    return "Recently";
  }
}

// Derives overview metrics strictly separating ROLE career performance from VACANCY job activity
export function deriveOverviewStats(
  items: AnalysisHistoryItem[] = [],
  totalCount = 0,
  completedTotal?: number,
): OverviewMetrics {
  const isVacancy = (a: AnalysisHistoryItem) =>
    (a.profile_type || "").trim().toUpperCase() === "VACANCY";
  const isRole = (a: AnalysisHistoryItem) => {
    const t = (a.profile_type || "").trim().toUpperCase();
    return t === "ROLE" || t === "";
  };

  const roleItems = items.filter(isRole);
  const vacancyItems = items.filter(isVacancy);

  const completedVacancyScored = vacancyItems.filter(
    (a) => a.status === "COMPLETED" && extractHistoryReadinessPercentage(a) !== null,
  );
  let topVacancyTitle: string | null = null;
  let topVacancyScore: number | null = null;
  if (completedVacancyScored.length > 0) {
    let bestVac = completedVacancyScored[0];
    let bestVacScore = extractHistoryReadinessPercentage(bestVac) as number;
    for (const v of completedVacancyScored) {
      const s = extractHistoryReadinessPercentage(v) as number;
      if (s > bestVacScore) {
        bestVacScore = s;
        bestVac = v;
      }
    }
    const rawVacName = bestVac.role_name || bestVac.roleName || "Target Vacancy";
    topVacancyTitle = rawVacName.includes("—") ? rawVacName.split("—")[0].trim() : rawVacName;
    topVacancyScore = Math.round(bestVacScore);
  }

  const completedRoleItems = roleItems.filter((a) => a.status === "COMPLETED");
  const failedRoleCount = roleItems.filter((a) => a.status === "FAILED").length;
  const pendingRoleCount = roleItems.filter(
    (a) => a.status === "PENDING" || a.status === "PROCESSING",
  ).length;
  const authoritativeCompletedCount =
    vacancyItems.length === 0 &&
    typeof completedTotal === "number" &&
    Number.isFinite(completedTotal)
      ? Math.max(0, completedTotal)
      : completedRoleItems.length;

  const scoredRoleCompleted = completedRoleItems.filter(
    (a) => extractHistoryReadinessPercentage(a) !== null,
  );

  const distinctRoles = new Set(
    roleItems.map((a) => `${a.role_id || a.roleId || a.industry_profile_id}::${(a.career_level || "").toUpperCase()}`),
  ).size;

  if (scoredRoleCompleted.length === 0) {
    const hasFailed = failedRoleCount > 0;
    const totalInitiated =
      vacancyItems.length === 0 ? totalCount || roleItems.length : roleItems.length;
    const trendParts: string[] = [];
    if (failedRoleCount > 0) trendParts.push(`${failedRoleCount} failed`);
    if (pendingRoleCount > 0) trendParts.push(`${pendingRoleCount} pending`);
    const breakdown =
      totalInitiated === 0
        ? "Start a career role analysis"
        : trendParts.length > 0
          ? `${totalInitiated} role runs (${trendParts.join(", ")})`
          : `${totalInitiated} role runs initiated`;
    return {
      overallReadiness: null,
      readinessTrend: hasFailed ? "No scored role evaluations yet" : "No role analyses yet",
      analysesCompleted: authoritativeCompletedCount,
      analysesTrend: breakdown,
      topMatchingRole: "No roles evaluated",
      topMatchingRoleLevel: null,
      matchPercentage: null,
      rolesExplored: distinctRoles,
      rolesTrend: "Career roles explored",
      vacancyAnalysesCount: vacancyItems.length,
      vacancyCompletedCount: completedVacancyScored.length,
      topVacancyTitle,
      topVacancyScore,
    };
  }

  const scores = scoredRoleCompleted.map((a) => extractHistoryReadinessPercentage(a) as number);
  const avgScore = Math.round(scores.reduce((sum, s) => sum + s, 0) / scores.length);

  let readinessTrend = "Average across role analyses";
  if (scoredRoleCompleted.length >= 2) {
    const latest = scores[0];
    const prev = scores[1];
    const diff = latest - prev;
    if (diff > 0) {
      readinessTrend = `+${Math.round(diff)}% vs previous role run`;
    } else if (diff < 0) {
      readinessTrend = `${Math.round(diff)}% vs previous role run`;
    } else {
      readinessTrend = "Consistent with previous run";
    }
  } else {
    readinessTrend = `Latest role score: ${Math.round(scores[0])}%`;
  }

  let topRole = scoredRoleCompleted[0];
  let maxScore = scores[0];
  for (let i = 0; i < scoredRoleCompleted.length; i++) {
    if (scores[i] > maxScore) {
      maxScore = scores[i];
      topRole = scoredRoleCompleted[i];
    }
  }

  const rawRoleName = topRole.role_name || topRole.roleName || "Target Role";
  const topRoleDisplay = rawRoleName.includes("—")
    ? rawRoleName.split("—")[0].trim()
    : rawRoleName;

  const totalInitiated =
    vacancyItems.length === 0 ? totalCount || roleItems.length : roleItems.length;
  const statusNotes: string[] = [];
  if (failedRoleCount > 0) statusNotes.push(`${failedRoleCount} failed`);
  if (pendingRoleCount > 0) statusNotes.push(`${pendingRoleCount} pending`);
  const analysesTrend =
    totalInitiated > roleItems.length
      ? `${authoritativeCompletedCount} completed of ${totalInitiated} total`
      : statusNotes.length > 0
        ? `${totalInitiated} role runs (${statusNotes.join(", ")})`
        : `${authoritativeCompletedCount} role ${authoritativeCompletedCount === 1 ? "analysis" : "analyses"} completed`;

  return {
    overallReadiness: avgScore,
    readinessTrend,
    analysesCompleted: authoritativeCompletedCount,
    analysesTrend,
    topMatchingRole: topRoleDisplay,
    topMatchingRoleLevel: topRole.career_level ? formatCareerLevel(topRole.career_level) : null,
    matchPercentage: Math.round(maxScore),
    rolesExplored: distinctRoles,
    rolesTrend: "Distinct role targets",
    vacancyAnalysesCount: vacancyItems.length,
    vacancyCompletedCount: completedVacancyScored.length,
    topVacancyTitle,
    topVacancyScore,
  };
}

// Derives a qualitative tier badge only when a numeric readiness percentage exists
function resolveQualitativeTier(score: number | null, status: AnalysisStatus): string {
  if (status === "FAILED") return "Assessment Failed";
  if (status === "PENDING" || status === "PROCESSING") return "In Progress";
  if (score === null) return "Score Unavailable";
  if (score >= 80) return "High Readiness";
  if (score >= 60) return "Moderate Readiness";
  if (score >= 40) return "Developing Readiness";
  return "Low Readiness";
}

// Combines analysis detail and report endpoints into a unified modal result
export async function fetchDetailedAnalysisResult(
  analysisId: string,
  options?: { useStudentProxy?: boolean },
): Promise<DetailedAnalysisResult> {
  const detail = options?.useStudentProxy
    ? await readinessApi.getStudentAnalysisById(analysisId)
    : await readinessApi.getAnalysisById(analysisId);

  let report: AnalysisReportResponse | null = null;
  if (detail.status === "COMPLETED") {
    try {
      report = options?.useStudentProxy
        ? await readinessApi.getStudentAnalysisReport(analysisId)
        : await readinessApi.getAnalysisReport(analysisId);
    } catch {
      report = null;
    }
  }

  const c04ScorePct =
    detail.c04_payload && typeof detail.c04_payload.readinessScore === "number"
      ? normalizeUnitScoreToPercentage(detail.c04_payload.readinessScore)
      : null;

  const rawScore =
    report?.readinessSummary?.readinessScore ??
    detail.readiness_percentage ??
    c04ScorePct ??
    null;

  const score =
    rawScore !== null && rawScore !== undefined && Number.isFinite(Number(rawScore))
      ? Math.round(Number(rawScore))
      : null;

  const baselinePct = extractDetailBaselinePercentage(detail);
  const baselineRounded = baselinePct !== null ? Math.round(baselinePct) : null;

  const tier = report?.readinessSummary?.tier || resolveQualitativeTier(score, detail.status);

  const skills: ReadinessSkillResult[] = (detail.skill_results || []).map((sr) => {
    const exp = report?.skillExplanations?.find(
      (e) =>
        (e.industryRequirementId && e.industryRequirementId === sr.industry_requirement_id) ||
        e.skillName === sr.required_skill_name,
    );
    const satisfaction = sr.readiness_satisfaction ?? exp?.satisfaction ?? undefined;
    const coverage = sr.capability_coverage ?? sr.coverage_coefficient ?? exp?.coverageCredit ?? 0;
    return {
      id: sr.id || sr.industry_requirement_id || sr.required_skill_name,
      industryRequirementId: sr.industry_requirement_id || undefined,
      requiredSkillName: sr.required_skill_name,
      matchedSkillName: sr.matched_skill_name || exp?.matchedSkillName || undefined,
      matchType: sr.match_type || exp?.matchType || "NONE",
      relationshipId: sr.relationship_id || exp?.relationshipId || undefined,
      relationshipType: sr.relationship_type || exp?.relationshipType || undefined,
      relationshipDirection: sr.relationship_direction || exp?.relationshipDirection || undefined,
      relationshipCoefficient: sr.relationship_coefficient ?? exp?.relationshipCoefficient ?? undefined,
      matchedViaAlias: exp?.matchedViaAlias ?? false,
      coverageCredit: coverage,
      requiredProficiency: sr.required_proficiency_level ?? exp?.requiredProficiency ?? null,
      requiredProficiencyScore: sr.required_proficiency_score ?? undefined,
      userProficiency: sr.user_proficiency_level ?? exp?.userProficiency ?? undefined,
      userProficiencyScore: sr.user_proficiency_score ?? undefined,
      proficiencySource: sr.proficiency_source ?? undefined,
      gap: sr.gap ?? exp?.gap ?? undefined,
      resultStatus: sr.result_status || exp?.resultStatus || "MISSING",
      explanation: exp?.explanation || exp?.contributionExplanation,
      evidenceConfidence: sr.evidence_confidence ?? exp?.evidenceConfidence ?? undefined,
      satisfaction,
      industryWeight: sr.industry_weight ?? exp?.industryWeight ?? undefined,
      weightedContribution: sr.weighted_contribution ?? undefined,
      readinessContribution: exp?.readinessContribution ?? undefined,
      maxPotentialContribution: exp?.maxPotentialContribution ?? undefined,
    };
  });

  if (skills.length === 0 && report?.skillExplanations) {
    for (const exp of report.skillExplanations) {
      skills.push({
        id: exp.industryRequirementId || exp.skillName,
        industryRequirementId: exp.industryRequirementId || undefined,
        requiredSkillName: exp.skillName,
        matchedSkillName: exp.matchedSkillName || undefined,
        matchType: exp.matchType || "NONE",
        relationshipId: exp.relationshipId || undefined,
        relationshipType: exp.relationshipType || undefined,
        relationshipDirection: exp.relationshipDirection || undefined,
        relationshipCoefficient: exp.relationshipCoefficient ?? undefined,
        matchedViaAlias: exp.matchedViaAlias ?? false,
        coverageCredit: exp.coverageCredit ?? 0,
        requiredProficiency: exp.requiredProficiency ?? null,
        userProficiency: exp.userProficiency || undefined,
        gap: exp.gap ?? undefined,
        resultStatus: exp.resultStatus || "MISSING",
        explanation: exp.explanation || exp.contributionExplanation,
        evidenceConfidence: exp.evidenceConfidence ?? undefined,
        satisfaction: exp.satisfaction ?? undefined,
        industryWeight: exp.industryWeight ?? undefined,
        readinessContribution: exp.readinessContribution ?? undefined,
        maxPotentialContribution: exp.maxPotentialContribution ?? undefined,
      });
    }
  }

  const totalRequirements =
    report?.readinessSummary?.totalRequirements ?? detail.skill_results?.length ?? skills.length;

  const unassessedCount =
    report?.readinessSummary?.unassessedCount ??
    skills.filter((s) => isUnassessedSkillResult(s)).length;

  const assessableRequirements =
    report?.readinessSummary?.assessableRequirements ??
    Math.max(0, totalRequirements - unassessedCount);

  const deficientCount =
    report?.readinessSummary?.deficientCount ??
    skills.filter((s) => (s.resultStatus || "").toUpperCase() === "DEFICIENT").length;

  const missingCount =
    skills.length > 0
      ? skills.filter((s) => isMissingSkillResult(s)).length
      : (report?.readinessSummary?.missingCount ?? 0) + deficientCount;

  const satisfiedCount =
    report?.readinessSummary?.satisfiedCount ??
    skills.filter(
      (s) =>
        !isUnassessedSkillResult(s) &&
        !isMissingSkillResult(s) &&
        (s.satisfaction !== undefined
          ? s.satisfaction >= 0.999
          : s.resultStatus === "MATCHED" || s.resultStatus === "SATISFIED"),
    ).length;

  const partialCount =
    report?.readinessSummary?.partialCount ??
    skills.filter(
      (s) =>
        !isUnassessedSkillResult(s) &&
        !isMissingSkillResult(s) &&
        !(s.satisfaction !== undefined
          ? s.satisfaction >= 0.999
          : s.resultStatus === "MATCHED" || s.resultStatus === "SATISFIED"),
    ).length;

  const matchedCount = skills.filter((s) => isMatchedSkillResult(s)).length;

  let explanation =
    report?.readinessSummary?.summaryText ||
    report?.readinessSummary?.interpretation ||
    detail.failure_message ||
    "";

  if (!explanation) {
    if (detail.status === "FAILED") {
      explanation =
        detail.failure_code === "NO_ASSESSABLE_REQUIREMENTS"
          ? "This role analysis could not compute a readiness score because no assessable industry requirements were found."
          : "This career readiness analysis did not complete successfully.";
    } else if (detail.status === "PENDING" || detail.status === "PROCESSING") {
      explanation = "This career readiness analysis is still in progress.";
    } else if (matchedCount === assessableRequirements && assessableRequirements > 0 && satisfiedCount === 0 && score !== null) {
      explanation = `All ${assessableRequirements} assessable skills match your profile with zero capability gaps. Your readiness score of ${score}% reflects developing evidence confidence rather than missing skills. Verifying skills with certificates or assessments will increase your score.`;
    } else {
      explanation = `Reviewed ${totalRequirements} requirement(s) for '${detail.role_name || "Target Role"}' (${assessableRequirements} included in readiness assessment${unassessedCount > 0 ? `, ${unassessedCount} not scored` : ""}). ${satisfiedCount} fully satisfied, ${partialCount} partial, and ${missingCount} missing.`;
    }
  }

  const prioritySkills: ReadinessPrioritySkill[] = (detail.priority_skills || []).map((ps) => {
    const prioExp = report?.priorityExplanations?.find((pe) => pe.skillId === ps.skillId);
    return {
      skillId: ps.skillId,
      skillName: ps.skillName,
      priorityRank: ps.priorityRank,
      learningPriority: ps.learningPriority,
      gap: ps.gap,
      requiredProficiency: ps.requiredProficiencyLevel ?? prioExp?.requiredProficiency ?? null,
      explanation: prioExp?.explanation,
    };
  });

  if (prioritySkills.length === 0 && report?.priorityExplanations) {
    for (const pe of report.priorityExplanations) {
      prioritySkills.push({
        skillId: pe.skillId,
        skillName: pe.skillName,
        priorityRank: pe.priorityRank,
        learningPriority: pe.learningPriority,
        gap: pe.gap,
        requiredProficiency: pe.requiredProficiency ?? null,
        explanation: pe.explanation,
      });
    }
  }

  const educationResults: ReadinessEducationResult[] = (detail.education_results || []).map((er) => {
    const eduExp = report?.educationAssessments?.find(
      (ea) => ea.educationRequirementId === er.education_requirement_id,
    );
    return {
      id: er.id || er.education_requirement_id,
      educationRequirementId: er.education_requirement_id,
      requiredQualificationLevel:
        er.required_qualification_level ?? eduExp?.requiredQualificationLevel ?? null,
      acceptedFields: er.accepted_fields ?? eduExp?.acceptedFields ?? [],
      completionRequirement: er.completion_requirement ?? eduExp?.completionRequirement ?? null,
      isMandatory: er.is_mandatory ?? eduExp?.isMandatory ?? null,
      studentQualificationLevel:
        er.student_qualification_level ?? eduExp?.matchedStudentQualification ?? null,
      studentFieldOfStudy: er.student_field_of_study ?? eduExp?.matchedStudentField ?? null,
      studentCompletionStatus:
        er.student_completion_status ?? eduExp?.matchedStudentCompletionStatus ?? null,
      assessmentStatus: er.assessment_status || eduExp?.assessmentStatus || "STUDENT_DATA_UNAVAILABLE",
      qualificationMatch: er.qualification_match ?? eduExp?.qualificationMatch ?? null,
      fieldMatch: er.field_match ?? eduExp?.fieldMatch ?? null,
      completionMatch: er.completion_match ?? eduExp?.completionMatch ?? null,
      notes: er.assessment_notes || eduExp?.explanation || "",
    };
  });

  if (educationResults.length === 0 && report?.educationAssessments) {
    for (const ea of report.educationAssessments) {
      educationResults.push({
        id: ea.educationRequirementId,
        educationRequirementId: ea.educationRequirementId,
        requiredQualificationLevel: ea.requiredQualificationLevel ?? null,
        acceptedFields: ea.acceptedFields ?? [],
        completionRequirement: ea.completionRequirement ?? null,
        isMandatory: ea.isMandatory ?? null,
        studentQualificationLevel: ea.matchedStudentQualification ?? null,
        studentFieldOfStudy: ea.matchedStudentField ?? null,
        studentCompletionStatus: ea.matchedStudentCompletionStatus ?? null,
        assessmentStatus: ea.assessmentStatus,
        qualificationMatch: ea.qualificationMatch ?? null,
        fieldMatch: ea.fieldMatch ?? null,
        completionMatch: ea.completionMatch ?? null,
        notes: ea.explanation,
      });
    }
  }

  const experienceResults: ReadinessExperienceResult[] = (detail.experience_results || []).map((xr) => {
    const expReport = report?.experienceAssessments?.find(
      (xa) => xa.experienceRequirementId === xr.experience_requirement_id,
    );
    const evList = xr.evidence ?? [];
    const repEvList = expReport?.evidence ?? [];
    const mappedEvidence =
      evList.length > 0
        ? evList.map((ev) => ({
            id: ev.id,
            userExperienceId: ev.user_experience_id,
            position: ev.position ?? null,
            experienceType: ev.experience_type ?? null,
            countedMonths: ev.counted_months,
            isExcluded: ev.is_excluded,
            exclusionReason: ev.exclusion_reason ?? null,
            relevanceNotes: ev.relevance_notes ?? null,
          }))
        : repEvList.map((ev) => ({
            id: ev.userExperienceId,
            userExperienceId: ev.userExperienceId,
            position: ev.position ?? null,
            experienceType: ev.experienceType ?? null,
            countedMonths: ev.countedMonths,
            isExcluded: ev.isExcluded,
            exclusionReason: ev.exclusionReason ?? null,
            relevanceNotes: ev.relevanceNotes ?? null,
          }));
    return {
      id: xr.id || xr.experience_requirement_id,
      experienceRequirementId: xr.experience_requirement_id,
      minimumYears: xr.minimum_years ?? expReport?.minimumYears ?? null,
      requiredMonths: xr.required_months ?? expReport?.requiredMonths ?? null,
      qualifyingMonths: xr.qualifying_months ?? expReport?.qualifyingMonths ?? null,
      relevantExperienceRequired:
        xr.relevant_experience_required ?? expReport?.relevantExperienceRequired ?? null,
      acceptedExperienceTypes:
        xr.accepted_experience_types ?? expReport?.acceptedExperienceTypes ?? [],
      experienceTypeMatch: xr.experience_type_match ?? expReport?.experienceTypeMatch ?? null,
      relevanceMatch: xr.relevance_match ?? expReport?.relevanceMatch ?? null,
      assessmentStatus: xr.assessment_status || expReport?.assessmentStatus || "STUDENT_DATA_UNAVAILABLE",
      notes: xr.assessment_notes || expReport?.explanation || "",
      countedRecords: evList.filter((ev) => !ev.is_excluded && ev.counted_months > 0).length,
      excludedRecords: evList.filter((ev) => ev.is_excluded).length,
      evidence: mappedEvidence,
    };
  });

  if (experienceResults.length === 0 && report?.experienceAssessments) {
    for (const xa of report.experienceAssessments) {
      const evList = xa.evidence ?? [];
      experienceResults.push({
        id: xa.experienceRequirementId,
        experienceRequirementId: xa.experienceRequirementId,
        minimumYears: xa.minimumYears ?? null,
        requiredMonths: xa.requiredMonths ?? null,
        qualifyingMonths: xa.qualifyingMonths ?? null,
        relevantExperienceRequired: xa.relevantExperienceRequired ?? null,
        acceptedExperienceTypes: xa.acceptedExperienceTypes ?? [],
        experienceTypeMatch: xa.experienceTypeMatch ?? null,
        relevanceMatch: xa.relevanceMatch ?? null,
        assessmentStatus: xa.assessmentStatus,
        notes: xa.explanation,
        countedRecords: evList.filter((ev) => !ev.isExcluded && ev.countedMonths > 0).length,
        excludedRecords: evList.filter((ev) => ev.isExcluded).length,
        evidence: evList.map((ev) => ({
          id: ev.userExperienceId,
          userExperienceId: ev.userExperienceId,
          position: ev.position ?? null,
          experienceType: ev.experienceType ?? null,
          countedMonths: ev.countedMonths,
          isExcluded: ev.isExcluded,
          exclusionReason: ev.exclusionReason ?? null,
          relevanceNotes: ev.relevanceNotes ?? null,
        })),
      });
    }
  }

  return {
    analysisId: detail.analysis_id || analysisId,
    roleId: detail.role_id || detail.industry_profile_id || "",
    roleName: detail.role_name || report?.roleName || "Target Role",
    profileType:
      detail.profile_type === "VACANCY"
        ? "VACANCY"
        : detail.profile_type === "ROLE"
          ? "ROLE"
          : null,
    careerLevel: formatCareerLevel(detail.career_level),
    analysisDate: detail.completed_at || detail.started_at || null,
    status: detail.status,
    readinessScore: score,
    baselineReadinessScore: baselineRounded,
    tier,
    explanation,
    failureCode: detail.failure_code ?? null,
    failureMessage: detail.failure_message ?? null,
    totalRequirements,
    assessableRequirements,
    satisfiedCount,
    partialCount,
    deficientCount,
    missingCount,
    unassessedCount,
    matchedCount,
    skills,
    prioritySkills,
    educationResults,
    experienceResults,
    selectionDiagnostics:
      ((detail as unknown as Record<string, unknown>).selection_diagnostics as Record<string, unknown> | null) ??
      ((report as unknown as Record<string, unknown> | null)?.selectionDiagnostics as Record<string, unknown> | null) ??
      null,
    extendedRequirements:
      ((detail as unknown as Record<string, unknown>).extended_requirements as DetailedAnalysisResult["extendedRequirements"]) ??
      ((report as unknown as Record<string, unknown> | null)?.extendedRequirements as DetailedAnalysisResult["extendedRequirements"]) ??
      [],
    questionnaireSummary:
      ((detail as unknown as Record<string, unknown>).questionnaire_summary as DetailedAnalysisResult["questionnaireSummary"]) ??
      ((report as unknown as Record<string, unknown> | null)?.questionnaireSummary as DetailedAnalysisResult["questionnaireSummary"]) ??
      null,
  };
}
