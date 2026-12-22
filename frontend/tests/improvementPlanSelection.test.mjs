import assert from "node:assert/strict";
import test from "node:test";

import {
  MAX_PLAN_SKILLS,
  applyPlanLookupResult,
  buildModalStateKey,
  createInitialPlanSelectionState,
  formatPrioritySelectionSummary,
  getDefaultSelectedSkillIds,
  hydrateSavedSkillIds,
  isPlanSelectionModified,
  toggleSelectedSkillId,
} from "../src/lib/improvementPlanSelection.ts";

const makeSkills = (count, prefix = "SK") =>
  Array.from({ length: count }, (_, i) => ({ skillId: `${prefix}-${i + 1}` }));

test("5 priority skills selects all 5 initially", () => {
  const selected = getDefaultSelectedSkillIds(makeSkills(5));
  assert.equal(selected.length, 5);
  assert.deepEqual(selected, ["SK-1", "SK-2", "SK-3", "SK-4", "SK-5"]);
});

test("20 priority skills selects all 20 initially", () => {
  const selected = getDefaultSelectedSkillIds(makeSkills(20));
  assert.equal(selected.length, 20);
  assert.equal(selected[0], "SK-1");
  assert.equal(selected[19], "SK-20");
});

test("25 priority skills selects only the top 20 in priority order", () => {
  const selected = getDefaultSelectedSkillIds(makeSkills(25));
  assert.equal(selected.length, MAX_PLAN_SKILLS);
  assert.equal(selected[0], "SK-1");
  assert.equal(selected[19], "SK-20");
  assert.equal(selected.includes("SK-21"), false);
});

test("empty priority skills produces empty selection", () => {
  assert.deepEqual(getDefaultSelectedSkillIds([]), []);
});

test("cannot select a 21st skill, but deselecting allows selecting another", () => {
  const initial = getDefaultSelectedSkillIds(makeSkills(25));
  const blocked = toggleSelectedSkillId(initial, "SK-21");
  assert.equal(blocked.length, 20);
  assert.equal(blocked.includes("SK-21"), false);

  const afterDeselect = toggleSelectedSkillId(blocked, "SK-20");
  assert.equal(afterDeselect.length, 19);
  assert.equal(afterDeselect.includes("SK-20"), false);

  const afterSelectNew = toggleSelectedSkillId(afterDeselect, "SK-21");
  assert.equal(afterSelectNew.length, 20);
  assert.equal(afterSelectNew.includes("SK-21"), true);
});

test("formatPrioritySelectionSummary reflects visible, total, and selected counts", () => {
  assert.equal(
    formatPrioritySelectionSummary(4, 14, 14),
    "Showing 4 of 14 skills · 14 selected",
  );
  assert.equal(
    formatPrioritySelectionSummary(14, 14, 5),
    "Showing 14 of 14 skills · 5 selected",
  );
});

test("buildModalStateKey changes on analysisId, roleName, status, priorityCount, or skill IDs", () => {
  const skills = makeSkills(5);
  const base = buildModalStateKey({
    analysisId: "a1",
    roleName: "Backend Developer",
    status: "COMPLETED",
    prioritySkills: skills,
  });
  assert.notEqual(
    base,
    buildModalStateKey({
      analysisId: "a2",
      roleName: "Backend Developer",
      status: "COMPLETED",
      prioritySkills: skills,
    }),
  );
  assert.notEqual(
    base,
    buildModalStateKey({
      analysisId: "a1",
      roleName: "Data Analyst",
      status: "COMPLETED",
      prioritySkills: skills,
    }),
  );
  assert.notEqual(
    base,
    buildModalStateKey({
      analysisId: "a1",
      roleName: "Backend Developer",
      status: "PENDING",
      prioritySkills: [],
    }),
  );
  assert.notEqual(
    base,
    buildModalStateKey({
      analysisId: "a1",
      roleName: "Backend Developer",
      status: "COMPLETED",
      prioritySkills: makeSkills(6),
    }),
  );
  // Same analysisId, roleName, status, and count (5), but different skill IDs
  assert.notEqual(
    base,
    buildModalStateKey({
      analysisId: "a1",
      roleName: "Backend Developer",
      status: "COMPLETED",
      prioritySkills: makeSkills(5, "ALT"),
    }),
  );
});

test("existing plan with 5 saved skills hydrates exactly those 5 in priority order", () => {
  const priorities = makeSkills(14);
  const hydrated = hydrateSavedSkillIds(["SK-10", "SK-2", "SK-14", "SK-5", "SK-1"], priorities);
  assert.deepEqual(hydrated, ["SK-1", "SK-2", "SK-5", "SK-10", "SK-14"]);
});

test("existing plan with 14 saved skills hydrates all 14", () => {
  const priorities = makeSkills(14);
  const saved = priorities.map((s) => s.skillId);
  const hydrated = hydrateSavedSkillIds(saved, priorities);
  assert.equal(hydrated.length, 14);
  assert.deepEqual(hydrated, saved);
});

test("invalid, empty, and duplicate saved IDs are ignored during hydration", () => {
  const priorities = makeSkills(6);
  const hydrated = hydrateSavedSkillIds(
    ["", "  ", "SK-999", "SK-3", "SK-3", "SK-1", "OBSOLETE"],
    priorities,
  );
  assert.deepEqual(hydrated, ["SK-1", "SK-3"]);
});

test("saved IDs exceeding 20 are safely capped at 20", () => {
  const priorities = makeSkills(25);
  const saved = priorities.map((s) => s.skillId);
  const hydrated = hydrateSavedSkillIds(saved, priorities);
  assert.equal(hydrated.length, MAX_PLAN_SKILLS);
  assert.equal(hydrated[19], "SK-20");
});

test("new plan (null lookup) keeps top-20 default and unmodified state", () => {
  const priorities = makeSkills(25);
  const key = buildModalStateKey({
    analysisId: "a1",
    roleName: "Role",
    status: "COMPLETED",
    prioritySkills: priorities,
  });
  const init = createInitialPlanSelectionState(key, priorities, true);
  const afterLookup = applyPlanLookupResult(init, key, null, priorities);
  assert.equal(afterLookup.selectedIds.length, 20);
  assert.equal(afterLookup.baselineIds, null);
  assert.equal(isPlanSelectionModified(afterLookup), false);
});

test("hydrating existing plan sets baseline without marking modified, and toggling/restoring tracks modification", () => {
  const priorities = makeSkills(10);
  const key = buildModalStateKey({
    analysisId: "a1",
    roleName: "Role",
    status: "COMPLETED",
    prioritySkills: priorities,
  });
  const init = createInitialPlanSelectionState(key, priorities, true);
  const hydratedState = applyPlanLookupResult(init, key, ["SK-2", "SK-4", "SK-6"], priorities);

  assert.deepEqual(hydratedState.selectedIds, ["SK-2", "SK-4", "SK-6"]);
  assert.equal(isPlanSelectionModified(hydratedState), false);

  // Student removes SK-4 -> modified
  const deselectedState = {
    ...hydratedState,
    selectedIds: toggleSelectedSkillId(hydratedState.selectedIds, "SK-4"),
    userEdited: true,
  };
  assert.deepEqual(deselectedState.selectedIds, ["SK-2", "SK-6"]);
  assert.equal(isPlanSelectionModified(deselectedState), true);

  // Student re-adds SK-4 (even though appended at end of array) -> baseline restored -> unmodified
  const restoredState = {
    ...deselectedState,
    selectedIds: toggleSelectedSkillId(deselectedState.selectedIds, "SK-4"),
    userEdited: true,
  };
  assert.deepEqual(restoredState.selectedIds, ["SK-2", "SK-6", "SK-4"]);
  assert.equal(isPlanSelectionModified(restoredState), false);
});

test("late lookup cannot overwrite a student's manual selection", () => {
  const priorities = makeSkills(10);
  const key = buildModalStateKey({
    analysisId: "a1",
    roleName: "Role",
    status: "COMPLETED",
    prioritySkills: priorities,
  });
  const init = createInitialPlanSelectionState(key, priorities, true);

  // Student edits selection before improvementPlanFor resolves
  const manuallyEdited = {
    ...init,
    selectedIds: ["SK-1"],
    userEdited: true,
  };

  const afterLateLookup = applyPlanLookupResult(
    manuallyEdited,
    key,
    ["SK-2", "SK-3", "SK-4"],
    priorities,
  );
  assert.deepEqual(afterLateLookup.selectedIds, ["SK-1"]);
  assert.deepEqual(afterLateLookup.baselineIds, ["SK-2", "SK-3", "SK-4"]);
  assert.equal(isPlanSelectionModified(afterLateLookup), true);
});

test("switching analyses discards late lookup results from the previous analysis", () => {
  const prioritiesA = makeSkills(6, "A");
  const prioritiesB = makeSkills(4, "B");
  const keyA = buildModalStateKey({
    analysisId: "analysis-A",
    roleName: "Role A",
    status: "COMPLETED",
    prioritySkills: prioritiesA,
  });
  const keyB = buildModalStateKey({
    analysisId: "analysis-B",
    roleName: "Role B",
    status: "COMPLETED",
    prioritySkills: prioritiesB,
  });

  const stateForB = createInitialPlanSelectionState(keyB, prioritiesB, true);
  // Late lookup from analysis A arrives after switching to B
  const afterStaleLookup = applyPlanLookupResult(stateForB, keyA, ["A-1", "A-2"], prioritiesA);

  assert.equal(afterStaleLookup.key, keyB);
  assert.deepEqual(afterStaleLookup.selectedIds, ["B-1", "B-2", "B-3", "B-4"]);
  assert.equal(afterStaleLookup.baselineIds, null);
  assert.equal(isPlanSelectionModified(afterStaleLookup), false);
});
