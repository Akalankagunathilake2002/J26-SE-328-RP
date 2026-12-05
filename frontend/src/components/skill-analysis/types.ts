// Re-export shared analysis types and utilities from readinessApi
export type {
  TargetRoleOption,
  OverviewMetrics,
  ReadinessSkillResult,
  ReadinessPrioritySkill,
  DetailedAnalysisResult,
  AnalysisHistoryItem,
} from "@/lib/readinessApi";

export {
  formatCareerLevel,
  formatAnalysisDate,
  formatReadinessPercentage,
  deriveOverviewStats,
  fetchDetailedAnalysisResult,
  isMatchedSkillResult,
  isMissingSkillResult,
  isUnassessedSkillResult,
} from "@/lib/readinessApi";

export interface AnalysisHistoryRecord {
  id: string;
  role: string;
  careerLevel: string;
  readinessScore: number | null;
  date: string;
}
