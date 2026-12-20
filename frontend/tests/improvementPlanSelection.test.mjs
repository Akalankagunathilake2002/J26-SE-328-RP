import assert from "node:assert/strict";
import test from "node:test";

import {
  MAX_PLAN_SKILLS,
  getDefaultSelectedSkillIds,
  toggleSelectedSkillId,
} from "../src/lib/improvementPlanSelection.ts";

const makeSkills = (count) =>
  Array.from({ length: count }, (_, i) => ({ skillId: `SK-${i + 1}` }));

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
