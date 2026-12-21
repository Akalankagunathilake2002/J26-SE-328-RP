export const MAX_PLAN_SKILLS = 20;

export interface SelectablePrioritySkill {
  skillId: string;
}

/** Returns up to the top 20 unique skill IDs in priority order for initial or "Select top 20" state. */
export function getDefaultSelectedSkillIds(
  prioritySkills: ReadonlyArray<SelectablePrioritySkill>,
  maxSkills: number = MAX_PLAN_SKILLS,
): string[] {
  const seen = new Set<string>();
  const selected: string[] = [];
  for (const skill of prioritySkills) {
    const id = skill.skillId;
    if (!id || seen.has(id)) continue;
    seen.add(id);
    selected.push(id);
    if (selected.length >= maxSkills) break;
  }
  return selected;
}

/** Toggles a skill ID while enforcing the maximum selection limit. */
export function toggleSelectedSkillId(
  selectedIds: ReadonlyArray<string>,
  skillId: string,
  maxSkills: number = MAX_PLAN_SKILLS,
): string[] {
  if (!skillId) return [...selectedIds];
  if (selectedIds.includes(skillId)) {
    return selectedIds.filter((id) => id !== skillId);
  }
  if (selectedIds.length >= maxSkills) {
    return [...selectedIds];
  }
  return [...selectedIds, skillId];
}

/** Builds a state-reset key covering identity, status, and priority skill count. */
export function buildModalStateKey(params: {
  analysisId: string;
  roleName: string;
  status: string;
  priorityCount: number;
}): string {
  return `${params.analysisId}-${params.roleName}-${params.status}-${params.priorityCount}`;
}

/** Formats visible vs total and selected skill counts for the Learning Priorities card. */
export function formatPrioritySelectionSummary(
  visibleCount: number,
  totalCount: number,
  selectedCount: number,
): string {
  return `Showing ${visibleCount} of ${totalCount} skills · ${selectedCount} selected`;
}
