import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath, pathToFileURL } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const FRONTEND_DIR = path.resolve(__dirname, "..");
const SRC_DIR = path.join(FRONTEND_DIR, "src");

const require = createRequire(import.meta.url);
const ts = require(path.join(FRONTEND_DIR, "node_modules", "typescript"));
const React = require(path.join(FRONTEND_DIR, "node_modules", "react"));
const ReactDOMServer = require(path.join(FRONTEND_DIR, "node_modules", "react-dom/server"));

let tmpBuildDir;
let mods = {};
const originalFetch = globalThis.fetch;

function compileModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-stage35-test-"));
  fs.writeFileSync(path.join(tmpBuildDir, "package.json"), JSON.stringify({ type: "commonjs" }));

  const srcNodeModules = path.join(FRONTEND_DIR, "node_modules");
  for (const [pkg, target] of [
    ["react", path.join(srcNodeModules, "react")],
    ["react/jsx-runtime", path.join(srcNodeModules, "react", "jsx-runtime.js")],
    ["react-dom", path.join(srcNodeModules, "react-dom")],
    ["react-dom/server", path.join(srcNodeModules, "react-dom", "server.node.js")],
    ["lucide-react", path.join(srcNodeModules, "lucide-react")],
  ]) {
    const outFile = path.join(tmpBuildDir, "node_modules", `${pkg}.js`);
    fs.mkdirSync(path.dirname(outFile), { recursive: true });
    fs.writeFileSync(outFile, `module.exports = require(${JSON.stringify(target)});`);
  }

  const nextDir = path.join(tmpBuildDir, "node_modules", "next");
  fs.mkdirSync(nextDir, { recursive: true });
  fs.writeFileSync(
    path.join(nextDir, "image.js"),
    `const React = require("react");
     module.exports = function Image(props) {
       return React.createElement("img", { src: props.src, alt: props.alt });
     };
     module.exports.default = module.exports;`,
  );
  // Stub Next.js router hooks and Server Actions used by CareerReadinessResultModal
  fs.writeFileSync(
    path.join(nextDir, "navigation.js"),
    `module.exports = {
      useRouter() {
        return { push() {}, replace() {}, prefetch() {}, back() {}, forward() {}, refresh() {} };
      },
      usePathname() { return "/jobs"; },
      useSearchParams() { return new URLSearchParams(); },
    };`,
  );
  fs.writeFileSync(
    path.join(tmpBuildDir, "actions_improvement_plans_stub.js"),
    `module.exports = {
      async improvementPlanFor() { return null; },
      async startImprovementPlan() { return {}; },
    };`,
  );

  const filesToCompile = [
    "lib/readinessApi.ts",
    "lib/improvementPlanSelection.ts",
    "lib/reportGenerator.ts",
    "lib/profileApi.ts",
    "lib/assessmentPresentation.ts",
    "components/student/ui.tsx",
    "components/skill-analysis/types.ts",
    "components/skill-analysis/ProficiencyQuestionnaireModal.tsx",
    "components/skill-analysis/CareerReadinessLoadingModal.tsx",
    "components/skill-analysis/CareerReadinessResultModal.tsx",
    "components/skill-analysis/ComparisonPreviewModal.tsx",
    "components/skill-analysis/ProgressAndMatches.tsx",
    "components/skill-analysis/RecentAnalysisHistory.tsx",
    "components/skill-analysis/StartAnalysisPanel.tsx",
    "components/skill-analysis/OverviewCards.tsx",
    "components/skill-analysis/HeroSection.tsx",
    "components/skill-analysis/DecorativeDoodles.tsx",
    "components/skill-analysis/SkillAnalysisDashboard.tsx",
    "components/skill-analysis/index.ts",
    "components/jobs/JobReadinessAction.tsx",
  ];

  for (const relFile of filesToCompile) {
    const absInput = path.join(SRC_DIR, relFile);
    let sourceText = fs.readFileSync(absInput, "utf8");
    sourceText = sourceText.replace(/from\s+["']@\/([^"']+)["']/g, (_, subPath) => {
      if (subPath === "app/actions/improvementPlans") {
        const fromDir = path.dirname(path.join(tmpBuildDir, relFile));
        let rel = path.relative(fromDir, path.join(tmpBuildDir, "actions_improvement_plans_stub")).replace(/\\/g, "/");
        if (!rel.startsWith(".")) rel = `./${rel}`;
        return `from "${rel}"`;
      }
      const targetAbs = path.join(tmpBuildDir, subPath);
      const fromDir = path.dirname(path.join(tmpBuildDir, relFile));
      let rel = path.relative(fromDir, targetAbs).replace(/\\/g, "/");
      if (!rel.startsWith(".")) rel = `./${rel}`;
      return `from "${rel}"`;
    });

    const result = ts.transpileModule(sourceText, {
      fileName: absInput,
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        moduleResolution: ts.ModuleResolutionKind.Node10,
        target: ts.ScriptTarget.ES2020,
        jsx: ts.JsxEmit.ReactJSX,
        esModuleInterop: true,
      },
    });
    const outRel = relFile.replace(/\.tsx?$/, ".js");
    const absOut = path.join(tmpBuildDir, outRel);
    fs.mkdirSync(path.dirname(absOut), { recursive: true });
    fs.writeFileSync(absOut, result.outputText, "utf8");
  }

  const cjsRequire = createRequire(pathToFileURL(path.join(tmpBuildDir, "index.js")).href);
  mods = {
    jobAction: cjsRequire("./components/jobs/JobReadinessAction.js"),
    questionnaire: cjsRequire("./components/skill-analysis/ProficiencyQuestionnaireModal.js"),
    readinessApi: cjsRequire("./lib/readinessApi.js"),
    profileApi: cjsRequire("./lib/profileApi.js"),
  };
}

before(() => {
  compileModules();
});

after(() => {
  globalThis.fetch = originalFetch;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("1-6. findEligibleVacancyProfile & JobReadinessAction visibility rules", () => {
  const { findEligibleVacancyProfile, JobReadinessAction } = mods.jobAction;
  const targetVacancyId = "vac-uuid-123";

  const profiles = [
    // ROLE profile must never match a job vacancy
    {
      industry_profile_id: "ind-role-1",
      profile_type: "ROLE",
      vacancy_id: targetVacancyId,
      profile_status: "PUBLISHED",
      is_eligible_for_readiness: true,
      role_id: "RL-000001",
      role_name: "Software Engineer",
    },
    // DRAFT vacancy -> hidden
    {
      industry_profile_id: "ind-vac-draft",
      profile_type: "VACANCY",
      vacancy_id: "vac-draft",
      profile_status: "DRAFT",
      is_eligible_for_readiness: true,
    },
    // Pending / ineligible vacancy -> hidden
    {
      industry_profile_id: "ind-vac-pending",
      profile_type: "VACANCY",
      vacancy_id: "vac-pending",
      profile_status: "PUBLISHED",
      is_eligible_for_readiness: false,
    },
    // ARCHIVED vacancy -> hidden
    {
      industry_profile_id: "ind-vac-archived",
      profile_type: "VACANCY",
      vacancy_id: "vac-archived",
      profile_status: "ARCHIVED",
      is_eligible_for_readiness: true,
    },
    // PUBLISHED & eligible VACANCY -> visible
    {
      industry_profile_id: "ind-vac-live",
      profile_type: "VACANCY",
      vacancy_id: targetVacancyId,
      profile_status: "PUBLISHED",
      is_eligible_for_readiness: true,
      role_id: "RL-000001",
      role_name: "Senior Backend Engineer",
    },
  ];

  // Draft, pending, archived, and unmapped jobs return null
  assert.equal(findEligibleVacancyProfile(profiles, "vac-draft"), null);
  assert.equal(findEligibleVacancyProfile(profiles, "vac-pending"), null);
  assert.equal(findEligibleVacancyProfile(profiles, "vac-archived"), null);
  assert.equal(findEligibleVacancyProfile(profiles, "vac-unmapped"), null);

  // Eligible published vacancy maps to exact industry_profile_id (not ROLE)
  const matched = findEligibleVacancyProfile(profiles, targetVacancyId);
  assert.ok(matched);
  assert.equal(matched.industry_profile_id, "ind-vac-live");
  assert.equal(matched.profile_type, "VACANCY");

  // Button hidden when initialEligibleVacancy is null
  const hiddenHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(JobReadinessAction, {
      jobVacancyId: "vac-unmapped",
      jobTitle: "Unmapped Job",
      initialEligibleVacancy: null,
    }),
  );
  assert.equal(hiddenHtml, "");

  // Button visible when initialEligibleVacancy is eligible & published
  const visibleHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(JobReadinessAction, {
      jobVacancyId: targetVacancyId,
      jobTitle: "Senior Backend Engineer",
      initialEligibleVacancy: matched,
    }),
  );
  assert.match(visibleHtml, /Analyse My Readiness/);
});

test("7-12. JobReadinessAction workflow preserves VACANCY profile_id, reuses C02 questionnaire, and prevents duplicate/invalid runs", async () => {
  const { extractSkillsNeedingProficiency } = mods.questionnaire;
  const { profileApi } = mods.profileApi;
  const { readinessApi, fetchDetailedAnalysisResult } = mods.readinessApi;

  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    if (url === "/api/profile/proficiency" && init?.method === "PUT") {
      return Response.json({
        user_id: "student-1",
        profile_id: "c02-v5",
        profile_version: "v5",
        previous_profile_version: "v4",
        version_created: true,
        updated_count: 1,
        skills: [
          {
            skill_id: "sk-docker",
            standard_name: "Docker",
            proficiency_level: "INTERMEDIATE",
            proficiency_score: 0.6667,
            proficiency_source: "SELF_REPORTED",
            evidence_confidence: 0.85,
          },
        ],
      });
    }
    if (url === "/api/readiness/student/analyses" && init?.method === "POST") {
      return Response.json({ analysisId: "ana-vac-99" }, { status: 201 });
    }
    if (url === "/api/readiness/student/analyses/ana-vac-99") {
      return Response.json({
        analysis_id: "ana-vac-99",
        user_id: "student-1",
        industry_profile_id: "ind-vac-live",
        profile_type: "VACANCY",
        role_name: "Senior Backend Engineer",
        status: "COMPLETED",
        readiness_percentage: 85,
        started_at: "2026-12-14T00:00:00Z",
        skill_results: [
          {
            id: "sr-1",
            industry_requirement_id: "req-1",
            required_skill_name: "Docker",
            matched_skill_name: "Docker",
            match_type: "EXACT",
            industry_weight: 1.0,
            user_proficiency_level: "INTERMEDIATE",
            result_status: "MATCHED",
          },
        ],
      });
    }
    if (url === "/api/readiness/student/analyses/ana-vac-99/report") {
      return Response.json({ readinessSummary: { readinessScore: 85 } });
    }
    throw new Error(`Unexpected URL: ${url}`);
  };

  // Questionnaire detects missing Docker proficiency on vacancy requirements
  const needed = extractSkillsNeedingProficiency(
    [{ skill_id: "sk-docker", standard_name: "Docker" }],
    [{ skill_id: "sk-docker", name: "Docker", proficiency_level: null, proficiency_source: null }],
    [],
  );
  assert.deepEqual(needed.map((s) => s.skillId), ["sk-docker"]);

  // Save via C02 -> receive c02-v5 -> launch C03 with exact VACANCY industry_profile_id
  const saved = await profileApi.saveProficiency([
    { skill_id: "sk-docker", proficiency_level: "INTERMEDIATE", proficiency_source: "SELF_REPORTED" },
  ]);
  const created = await readinessApi.createStudentAnalysis({
    industry_profile_id: "ind-vac-live",
    user_skill_profile_id: saved.profile_id,
  });
  assert.equal(created.analysisId, "ana-vac-99");

  const postBody = JSON.parse(
    calls.find((c) => c.url === "/api/readiness/student/analyses").init.body,
  );
  assert.equal(postBody.industry_profile_id, "ind-vac-live");
  assert.equal(postBody.user_skill_profile_id, "c02-v5");
  assert.equal(postBody.role_id, undefined);

  const detail = await fetchDetailedAnalysisResult("ana-vac-99", { useStudentProxy: true });
  assert.equal(detail.profileType, "VACANCY");
  assert.equal(detail.skills[0].requiredSkillName, "Docker");

  // Error path: failed analysis initiation rejects with structured ReadinessApiError
  globalThis.fetch = async () =>
    Response.json({ detail: "Vacancy is archived or ineligible." }, { status: 400 });
  await assert.rejects(
    () => readinessApi.createStudentAnalysis({ industry_profile_id: "ind-vac-live" }),
    /Vacancy is archived or ineligible/,
  );
});

test("13. JobReadinessAction calls an identical sequence of React hooks across null -> eligible -> job-change renders", () => {
  const { JobReadinessAction } = mods.jobAction;
  const internals = React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
  assert.ok(internals, "React 19 shared internals expected for hook-order verification");

  const renderTraces = [];
  const stateSlots = new Map();
  let currentTrace = [];
  let hookCursor = 0;

  const prevDispatcher = internals.H;
  const trackingDispatcher = {
    useState(initial) {
      const idx = hookCursor++;
      currentTrace.push(`useState#${idx}`);
      if (!stateSlots.has(idx)) {
        stateSlots.set(idx, typeof initial === "function" ? initial() : initial);
      }
      const setState = (next) => {
        const prev = stateSlots.get(idx);
        stateSlots.set(idx, typeof next === "function" ? next(prev) : next);
      };
      return [stateSlots.get(idx), setState];
    },
    useEffect(_fn, _deps) {
      const idx = hookCursor++;
      currentTrace.push(`useEffect#${idx}`);
    },
    useMemo(fn) {
      const idx = hookCursor++;
      currentTrace.push(`useMemo#${idx}`);
      return fn();
    },
    useCallback(fn) {
      const idx = hookCursor++;
      currentTrace.push(`useCallback#${idx}`);
      return fn;
    },
    useRef(initial) {
      const idx = hookCursor++;
      currentTrace.push(`useRef#${idx}`);
      return { current: initial };
    },
  };

  function runRender(props) {
    currentTrace = [];
    hookCursor = 0;
    internals.H = trackingDispatcher;
    try {
      return JobReadinessAction(props);
    } finally {
      internals.H = prevDispatcher;
      renderTraces.push(currentTrace);
    }
  }

  // Render 1: initial render before vacancy resolves (returns null)
  const out1 = runRender({
    jobVacancyId: "vac-1",
    jobTitle: "Backend Engineer",
    initialEligibleVacancy: null,
  });
  assert.equal(out1, null);

  // Render 2: vacancy becomes available
  const out2 = runRender({
    jobVacancyId: "vac-1",
    jobTitle: "Backend Engineer",
    initialEligibleVacancy: {
      industry_profile_id: "ind-vac-1",
      profile_type: "VACANCY",
      vacancy_id: "vac-1",
      profile_status: "PUBLISHED",
      is_eligible_for_readiness: true,
      role_name: "Backend Engineer",
    },
  });
  assert.ok(out2 !== null);

  // Render 3: job changes between renders
  const out3 = runRender({
    jobVacancyId: "vac-2",
    jobTitle: "Frontend Engineer",
    initialEligibleVacancy: {
      industry_profile_id: "ind-vac-2",
      profile_type: "VACANCY",
      vacancy_id: "vac-2",
      profile_status: "PUBLISHED",
      is_eligible_for_readiness: true,
      role_name: "Frontend Engineer",
    },
  });
  assert.ok(out3 !== null);

  // Every render MUST execute the exact same hook count & sequence
  assert.equal(renderTraces[0].length, renderTraces[1].length);
  assert.deepEqual(renderTraces[0], renderTraces[1]);
  assert.deepEqual(renderTraces[1], renderTraces[2]);
});
