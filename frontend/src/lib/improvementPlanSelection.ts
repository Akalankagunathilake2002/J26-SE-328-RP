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

/** Builds a state-reset key covering identity, status, and priority skill identities. */
export function buildModalStateKey(params: {
  analysisId: string;
  roleName: string;
  status: string;
  prioritySkills: ReadonlyArray<SelectablePrioritySkill>;
}): string {
  const skillSignature = params.prioritySkills.map((s) => s.skillId).join(",");
  return `${params.analysisId}-${params.roleName}-${params.status}-${params.prioritySkills.length}-${skillSignature}`;
}

/** Formats visible vs total and selected skill counts for the Learning Priorities card. */
export function formatPrioritySelectionSummary(
  visibleCount: number,
  totalCount: number,
  selectedCount: number,
): string {
  return `Showing ${visibleCount} of ${totalCount} skills · ${selectedCount} selected`;
}

/** Filters saved C04 skill IDs against the current analysis priorities in priority order, capped at 20. */
export function hydrateSavedSkillIds(
  savedSkillIds: ReadonlyArray<string>,
  prioritySkills: ReadonlyArray<SelectablePrioritySkill>,
  maxSkills: number = MAX_PLAN_SKILLS,
): string[] {
  const savedSet = new Set(
    savedSkillIds
      .filter((id): id is string => typeof id === "string")
      .map((id) => id.trim())
      .filter(Boolean),
  );
  if (savedSet.size === 0) return [];

  const hydrated: string[] = [];
  const seen = new Set<string>();
  for (const skill of prioritySkills) {
    const id = skill.skillId;
    if (!id || seen.has(id) || !savedSet.has(id)) continue;
    seen.add(id);
    hydrated.push(id);
    if (hydrated.length >= maxSkills) break;
  }
  return hydrated;
}

/** Compares two skill selections as sets so toggling off and back on restores baseline equality. */
export function areSkillSelectionsEqual(
  a: ReadonlyArray<string>,
  b: ReadonlyArray<string>,
): boolean {
  const setA = new Set(a.filter(Boolean));
  const setB = new Set(b.filter(Boolean));
  if (setA.size !== setB.size) return false;
  for (const id of setA) {
    if (!setB.has(id)) return false;
  }
  return true;
}

export interface PlanSelectionState {
  key: string;
  selectedIds: string[];
  baselineIds: string[] | null;
  userEdited: boolean;
}

export function createInitialPlanSelectionState(
  key: string,
  prioritySkills: ReadonlyArray<SelectablePrioritySkill>,
  canPlan: boolean,
): PlanSelectionState {
  return {
    key,
    selectedIds: canPlan ? getDefaultSelectedSkillIds(prioritySkills) : [],
    baselineIds: null,
    userEdited: false,
  };
}

/** Applies an asynchronous existing-plan lookup result without clobbering newer analyses or user edits. */
export function applyPlanLookupResult(
  prev: PlanSelectionState,
  requestKey: string,
  savedSkillIds: ReadonlyArray<string> | null,
  prioritySkills: ReadonlyArray<SelectablePrioritySkill>,
  maxSkills: number = MAX_PLAN_SKILLS,
): PlanSelectionState {
  if (prev.key !== requestKey || savedSkillIds === null) {
    return prev;
  }
  const hydrated = hydrateSavedSkillIds(savedSkillIds, prioritySkills, maxSkills);
  return {
    ...prev,
    selectedIds: prev.userEdited ? prev.selectedIds : hydrated,
    baselineIds: hydrated,
  };
}

export function isPlanSelectionModified(state: PlanSelectionState): boolean {
  if (state.baselineIds === null) return false;
  return !areSkillSelectionsEqual(state.selectedIds, state.baselineIds);
}
