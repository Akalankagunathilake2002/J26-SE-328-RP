// API client for the C02 Evidence-Based Skill Profile microservice.
// Requests go through the API gateway; set NEXT_PUBLIC_PROFILE_API_URL to call the service directly
// (for example http://localhost:8004 while running it outside Docker).

const API_BASE =
  process.env.NEXT_PUBLIC_PROFILE_API_URL || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8080";

export type SourceType =
  | "cv"
  | "project_description"
  | "academic_document"
  | "certificate"
  | "portfolio_link"
  | "experience_letter";

export type EvidenceType =
  | "project_demonstrated"
  | "cv_self_reported"
  | "academic_exposure"
  | "certificate_supported"
  | "portfolio_supported"
  | "experience_supported"
  | "unverified_mention";

export type ConfidenceLevel = "strong" | "moderate" | "weak";

export interface ProfileDocument {
  name: string;
  source_type: SourceType;
  type_detected_by: string | null;
  type_confidence: number | null;
  sections: string[];
  skill_count: number;
}

export interface EvidenceContribution {
  source: SourceType;
  evidence_type: EvidenceType;
  mentions: number;
  strength: number;
}

export interface SkillMention {
  skill_id: string;
  name: string;
  matched_text: string;
  section: string;
  sentence: string;
  method: string;
  match_method: string;
  match_score: number;
  evidence_type: EvidenceType;
}

export type ProficiencyLevel = "BEGINNER" | "INTERMEDIATE" | "ADVANCED";
export type ProficiencySource = "SELF_REPORTED" | "NOT_ASSESSED";

export interface ProfileSkill {
  skill_id: string;
  name: string;
  confidence: number;
  confidence_level: ConfidenceLevel;
  proficiency_level?: string | null;
  proficiency_source?: string | null;
  evidence: EvidenceContribution[];
  documents: string[];
  source_types: SourceType[];
  mentions: SkillMention[];
}

export interface SkillProficiencyUpdateItem {
  skill_id: string;
  proficiency_level?: ProficiencyLevel | null;
  proficiency_source: ProficiencySource;
}

export interface SkillProficiencyOut {
  skill_id: string;
  standard_name?: string | null;
  skill_name?: string | null;
  proficiency_level?: string | null;
  proficiency_score?: number | null;
  proficiency_source?: string | null;
  evidence_confidence?: number | null;
}

export interface LatestProficiencyResponse {
  user_id: string;
  profile_id: string;
  profile_version: string;
  skills: SkillProficiencyOut[];
}

export interface ProficiencyUpdateResponse {
  user_id: string;
  profile_id: string;
  profile_version: string;
  previous_profile_version?: string | null;
  version_created: boolean;
  updated_count: number;
  skills: SkillProficiencyOut[];
}

export interface UnlinkedSpan {
  text: string;
  section: string;
  sentence: string;
  detection_score: number;
}

export interface SkillProfile {
  documents: ProfileDocument[];
  skills: ProfileSkill[];
  unlinked: UnlinkedSpan[];
  education: EducationEntry[];
  experience: ExperienceEntry[];
  /** When the profile was saved for the user (null when it could not be saved). */
  saved_at: string | null;
  /** The structured version saved for the readiness engine (v1, v2, ...). */
  profile_version?: string | null;
}

export type CompletionStatus = "COMPLETED" | "IN_PROGRESS" | "NOT_COMPLETED";

export type ExperienceType =
  | "FULL_TIME_EMPLOYMENT"
  | "PART_TIME_EMPLOYMENT"
  | "INTERNSHIP"
  | "APPRENTICESHIP"
  | "FREELANCE"
  | "SELF_EMPLOYMENT"
  | "VOLUNTEERING"
  | "CONTRACT";

interface BackgroundRecord {
  /** "cv": found in a CV; "student": typed in. */
  source: "cv" | "student";
  /** False for a suggestion from a CV that the student has not saved yet. */
  confirmed: boolean;
  document: string | null;
  /** ISO dates (YYYY-MM-DD); null when unknown. */
  start_date: string | null;
  end_date: string | null;
}

export interface EducationEntry extends BackgroundRecord {
  /** SLQF level code, e.g. "SLQF_5"; null when unknown. */
  qualification_level: string | null;
  field_of_study: string | null;
  institution: string | null;
  completion_status: CompletionStatus | null;
}

export interface ExperienceEntry extends BackgroundRecord {
  position: string | null;
  organisation: string | null;
  experience_type: ExperienceType | null;
  /** Still working there (then there is no end date). */
  is_current: boolean | null;
  description: string | null;
  /** The SSKS role the student chose for this job (the position stays in their own words). */
  role_id?: string | null;
  /** SSKS's name of that role. */
  role_name?: string | null;
}

/** An SSKS role offered for a job title, best first. */
export interface RoleOption {
  role_id: string;
  name: string;
  /** exact: SSKS knows the title; suggested: a close name; search: the name contains the words. */
  match: "exact" | "suggested" | "search";
}

// Sri Lanka Qualifications Framework levels: the codes the job profiles and readiness engine use.
export const QUALIFICATION_LEVELS: Record<string, string> = {
  SLQF_1: "G.C.E. O/L",
  SLQF_2: "G.C.E. A/L",
  SLQF_3: "Diploma",
  SLQF_4: "Higher Diploma / HND",
  SLQF_5: "Bachelor's degree",
  SLQF_6: "Bachelor's degree (Honours)",
  SLQF_7: "Postgraduate Certificate",
  SLQF_8: "Postgraduate Diploma",
  SLQF_9: "Master's degree",
  SLQF_10: "Master's degree (research)",
  SLQF_11: "MPhil",
  SLQF_12: "PhD / Doctorate",
};

export const COMPLETION_LABELS: Record<CompletionStatus, string> = {
  COMPLETED: "Completed",
  IN_PROGRESS: "Still studying",
  NOT_COMPLETED: "Not completed",
};

export const EXPERIENCE_TYPE_LABELS: Record<ExperienceType, string> = {
  INTERNSHIP: "Internship",
  FULL_TIME_EMPLOYMENT: "Full-time job",
  PART_TIME_EMPLOYMENT: "Part-time job",
  FREELANCE: "Freelance",
  VOLUNTEERING: "Volunteering",
  CONTRACT: "Contract",
  APPRENTICESHIP: "Apprenticeship",
  SELF_EMPLOYMENT: "Self-employed",
};

export const SOURCE_LABELS: Record<SourceType, string> = {
  cv: "CV",
  project_description: "Project report",
  academic_document: "Academic document",
  certificate: "Certificate",
  portfolio_link: "GitHub",
  experience_letter: "Experience letter",
};

export const EVIDENCE_LABELS: Record<EvidenceType, string> = {
  project_demonstrated: "used in work",
  cv_self_reported: "listed",
  academic_exposure: "studied",
  certificate_supported: "certified",
  portfolio_supported: "in code",
  experience_supported: "used at work",
  unverified_mention: "interest only",
};

async function errorMessage(response: Response): Promise<string> {
  const body = await response.json().catch(() => null);
  const detail = body?.detail;
  if (typeof detail === "string") return detail;
  // A refused record: FastAPI lists what is wrong ("Value error, start_date must not be after end_date")
  if (Array.isArray(detail) && typeof detail[0]?.msg === "string") return detail[0].msg.replace(/^Value error, /, "");
  if (response.status >= 502) return "The skill profile service is not running. Please try again shortly.";
  return `Request failed (${response.status})`;
}

export const profileApi = {
  /** Build one profile from documents and GitHub links and save it for the user. */
  async buildProfile(files: File[], githubLinks: string[], userId: string): Promise<SkillProfile> {
    const form = new FormData();
    form.append("user_id", userId);
    files.forEach((file) => form.append("files", file));
    githubLinks.filter((link) => link.trim()).forEach((link) => form.append("portfolio_links", link.trim()));

    let response: Response;
    try {
      response = await fetch(`${API_BASE}/api/v1/profile/build`, { method: "POST", body: form });
    } catch {
      throw new Error("Can't reach the skill profile service. Is it running?");
    }
    if (!response.ok) throw new Error(await errorMessage(response));
    return response.json();
  },

  /** The user's last saved profile, or null when they have not built one yet. */
  async getSavedProfile(userId: string): Promise<SkillProfile | null> {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}/api/v1/profile/users/${encodeURIComponent(userId)}`);
    } catch {
      throw new Error("Can't reach the skill profile service. Is it running?");
    }
    if (response.status === 404) return null;
    if (!response.ok) throw new Error(await errorMessage(response));
    return response.json();
  },

  /** Save the student's reviewed education and experience (replaces what was saved before). */
  async saveBackground(
    userId: string,
    education: EducationEntry[],
    experience: ExperienceEntry[],
  ): Promise<SkillProfile> {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}/api/v1/profile/users/${encodeURIComponent(userId)}/background`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ education, experience }),
      });
    } catch {
      throw new Error("Can't reach the skill profile service. Is it running?");
    }
    if (!response.ok) throw new Error(await errorMessage(response));
    return response.json();
  },

  /** SSKS roles for a job title or search words, best first. */
  async searchRoles(words: string): Promise<RoleOption[]> {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}/api/v1/profile/roles?q=${encodeURIComponent(words.trim())}`);
    } catch {
      throw new Error("Can't reach the skill profile service. Is it running?");
    }
    if (!response.ok) throw new Error(await errorMessage(response));
    return response.json();
  },

  /** Delete the user's saved profile, so they can build a new one from scratch. */
  async clearProfile(userId: string): Promise<void> {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}/api/v1/profile/users/${encodeURIComponent(userId)}`, {
        method: "DELETE",
      });
    } catch {
      throw new Error("Can't reach the skill profile service. Is it running?");
    }
    if (!response.ok) throw new Error(await errorMessage(response));
  },

  /** Fetch the authenticated student's saved profile through the session-authenticated Next.js proxy. */
  async getAuthenticatedSavedProfile(): Promise<SkillProfile | null> {
    let response: Response;
    try {
      response = await fetch("/api/profile/saved", { cache: "no-store" });
    } catch {
      throw new Error("Can't reach the skill profile service. Is it running?");
    }
    if (response.status === 404) return null;
    if (!response.ok) throw new Error(await errorMessage(response));
    return response.json();
  },

  /** Fetch the authenticated student's latest structured profile proficiencies via Next.js proxy. */
  async getAuthenticatedProficiency(): Promise<LatestProficiencyResponse | null> {
    let response: Response;
    try {
      response = await fetch("/api/profile/proficiency", { cache: "no-store" });
    } catch {
      throw new Error("Can't reach the skill profile service. Is it running?");
    }
    if (response.status === 404) return null;
    if (!response.ok) throw new Error(await errorMessage(response));
    return response.json();
  },

  /** Persist self-reported or NOT_ASSESSED skill proficiencies as a new C02 structured profile version. */
  async saveProficiency(
    skills: SkillProficiencyUpdateItem[],
  ): Promise<ProficiencyUpdateResponse> {
    let response: Response;
    try {
      response = await fetch("/api/profile/proficiency", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ skills }),
      });
    } catch {
      throw new Error("Can't reach the skill profile service. Is it running?");
    }
    if (!response.ok) throw new Error(await errorMessage(response));
    return response.json();
  },
};
