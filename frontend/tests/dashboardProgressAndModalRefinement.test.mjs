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

function compileModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-dash-modal-ref-"));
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

  // Stub Next.js router hooks and Server Actions used by CareerReadinessResultModal
  fs.mkdirSync(path.join(tmpBuildDir, "node_modules", "next"), { recursive: true });
  fs.writeFileSync(
    path.join(tmpBuildDir, "node_modules", "next", "navigation.js"),
    `module.exports = {
      useRouter() {
        return { push() {}, replace() {}, prefetch() {}, back() {}, forward() {}, refresh() {} };
      },
      usePathname() { return "/skill-analysis"; },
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
    "lib/profileApi.ts",
    "lib/assessmentPresentation.ts",
    "lib/readinessApi.ts",
    "lib/improvementPlanSelection.ts",
    "lib/reportGenerator.ts",
    "components/student/ui.tsx",
    "components/skill-analysis/types.ts",
    "components/skill-analysis/OverviewCards.tsx",
    "components/skill-analysis/ProgressAndMatches.tsx",
    "components/skill-analysis/CareerReadinessResultModal.tsx",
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
        target: ts.ScriptTarget.ES2022,
        jsx: ts.JsxEmit.ReactJSX,
        esModuleInterop: true,
        allowSyntheticDefaultImports: true,
      },
    });

    const outPath = path.join(tmpBuildDir, relFile.replace(/\.tsx?$/, ".js"));
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, result.outputText);
  }
}

before(async () => {
  compileModules();
  mods.pres = await import(
    pathToFileURL(path.join(tmpBuildDir, "lib/assessmentPresentation.js")).href
  );
  mods.api = await import(pathToFileURL(path.join(tmpBuildDir, "lib/readinessApi.js")).href);
  mods.report = await import(
    pathToFileURL(path.join(tmpBuildDir, "lib/reportGenerator.js")).href
  );
  mods.overview = await import(
    pathToFileURL(path.join(tmpBuildDir, "components/skill-analysis/OverviewCards.js")).href
  );
  mods.progress = await import(
    pathToFileURL(path.join(tmpBuildDir, "components/skill-analysis/ProgressAndMatches.js")).href
  );
  mods.modal = await import(
    pathToFileURL(
      path.join(tmpBuildDir, "components/skill-analysis/CareerReadinessResultModal.js"),
    ).href
  );
});

after(() => {
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("Result modal scopes overview strictly to core requirements, hides extended chip wall, and places RAG near top", () => {
  const { CareerReadinessResultContent } = mods.modal;
  const { generateCareerReadinessReportHtml } = mods.report;

  const decisions = [
    ...Array.from({ length: 10 }, (_, i) => ({
      requirementId: `c-part-${i}`,
      standardName: `CorePartial${i}`,
      scope: "CORE",
    })),
    ...Array.from({ length: 15 }, (_, i) => ({
      requirementId: `c-miss-${i}`,
      standardName: `CoreMissing${i}`,
      scope: "CORE",
    })),
    ...Array.from({ length: 30 }, (_, i) => ({
      requirementId: `ext-${i}`,
      standardName: `ExtendedSkill${i}`,
      scope: "EXTENDED",
    })),
    ...Array.from({ length: 19 }, (_, i) => ({
      requirementId: `exc-${i}`,
      standardName: `ExcludedSkill${i}`,
      scope: "EXCLUDED",
    })),
  ];

  const skills = [
    ...Array.from({ length: 10 }, (_, i) => ({
      id: `sr-part-${i}`,
      industryRequirementId: `c-part-${i}`,
      requiredSkillName: `CorePartial${i}`,
      matchType: "EXACT",
      coverageCredit: 1,
      requiredProficiency: "ADVANCED",
      userProficiency: "INTERMEDIATE",
      resultStatus: "PARTIALLY_COVERED",
      satisfaction: 0.7,
    })),
    ...Array.from({ length: 15 }, (_, i) => ({
      id: `sr-miss-${i}`,
      industryRequirementId: `c-miss-${i}`,
      requiredSkillName: `CoreMissing${i}`,
      matchType: "NONE",
      coverageCredit: 0,
      requiredProficiency: "INTERMEDIATE",
      resultStatus: "MISSING",
    })),
    ...Array.from({ length: 30 }, (_, i) => ({
      id: `sr-ext-${i}`,
      industryRequirementId: `ext-${i}`,
      requiredSkillName: `ExtendedSkill${i}`,
      matchType: "UNASSESSED",
      coverageCredit: 0,
      requiredProficiency: null,
      resultStatus: "UNASSESSED",
    })),
    ...Array.from({ length: 19 }, (_, i) => ({
      id: `sr-exc-${i}`,
      industryRequirementId: `exc-${i}`,
      requiredSkillName: `ExcludedSkill${i}`,
      matchType: "UNASSESSED",
      coverageCredit: 0,
      requiredProficiency: null,
      resultStatus: "UNASSESSED",
    })),
  ];

  const extendedRequirements = Array.from({ length: 30 }, (_, i) => ({
    requirementId: `ext-${i}`,
    standardName: `ExtendedSkill${i}`,
  }));

  const modalHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(CareerReadinessResultContent, {
      data: {
        analysisId: "ana-core-only-1",
        roleId: "RL-1",
        roleName: "Backend Engineer",
        profileType: "ROLE",
        careerLevel: "JUNIOR",
        status: "COMPLETED",
        readinessScore: 28,
        tier: "LOW",
        explanation: "Core requirements evaluated.",
        totalRequirements: 74,
        assessableRequirements: 25,
        satisfiedCount: 0,
        partialCount: 10,
        deficientCount: 0,
        missingCount: 15,
        unassessedCount: 49,
        matchedCount: 10,
        skills,
        prioritySkills: [{ skillId: "sk-1", skillName: "CoreMissing0", priorityRank: 1 }],
        selectionDiagnostics: {
          originalRequirementCount: 74,
          selectedCoreCount: 25,
          extendedRequirementCount: 30,
          excludedInvalidCount: 19,
          requirementDecisions: decisions,
        },
        extendedRequirements,
      },
      onClose: () => {},
    }),
  );

  // Core counts rendered cleanly without 49 unassessed or extended chip wall
  assert.match(modalHtml, /Core requirements/);
  assert.match(modalHtml, />25</);
  assert.match(modalHtml, /Included in score: 25/);
  assert.match(modalHtml, /Partially matched/);
  assert.match(modalHtml, />10</);
  assert.match(modalHtml, />15</);
  assert.doesNotMatch(modalHtml, /ExtendedSkill0/);
  assert.doesNotMatch(modalHtml, />74</);
  assert.doesNotMatch(modalHtml, />49</);
  assert.doesNotMatch(modalHtml, />Assessed</);

  // Evidence-Grounded Explanation appears inside Readiness Overview BEFORE Matched Skills (no separate duplicate section)
  const overviewIdx = modalHtml.indexOf("Readiness Overview");
  const ragIdx = modalHtml.indexOf("Evidence-Grounded Explanation");
  const matchedIdx = modalHtml.indexOf("Matched Skills");
  assert.ok(overviewIdx > 0 && ragIdx > overviewIdx && matchedIdx > ragIdx);
  assert.equal(modalHtml.match(/Evidence-Grounded Explanation/g)?.length, 1);
  assert.match(modalHtml, /Generate Detailed AI Explanation/);

  // Extended requirements remain available in downloadable PDF report
  const reportHtml = generateCareerReadinessReportHtml({
    analysisId: "ana-core-only-1",
    roleName: "Backend Engineer",
    careerLevel: "Junior",
    generatedDate: "17 Dec 2026",
    readinessScore: 28,
    tier: "Low Readiness",
    summaryText: "Core summary.",
    totalRequirements: 74,
    assessableRequirements: 25,
    satisfiedCount: 0,
    partialCount: 10,
    missingCount: 15,
    unassessedCount: 49,
    skills: [{ name: "CorePartial0", requiredProficiency: "ADVANCED", status: "Partial" }],
    priorities: [],
    extendedRequirements,
  });
  assert.match(reportHtml, /Additional Industry Skills — Not Included in Readiness Score/);
  assert.match(reportHtml, /ExtendedSkill0/);
});

test("readinessApi classifies 404 Not Found variants cleanly without hiding failures", async () => {
  const { readinessApi, ReadinessApiError } = mods.api;
  const origFetch = globalThis.fetch;

  try {
    // 1. Exact FastAPI unrouted 404 -> BACKEND_ROUTE_NOT_FOUND
    globalThis.fetch = async () =>
      Response.json({ detail: "Not Found" }, { status: 404 });
    await assert.rejects(
      () => readinessApi.getStudentRagExplanation("ana-1", { explanation_type: "OVERALL" }),
      (err) => err instanceof ReadinessApiError && err.errorCode === "BACKEND_ROUTE_NOT_FOUND",
    );

    // 2. Next.js non-JSON 404 -> PROXY_ROUTE_NOT_FOUND
    globalThis.fetch = async () =>
      new Response("<html>404</html>", { status: 404, headers: { "Content-Type": "text/html" } });
    await assert.rejects(
      () => readinessApi.getStudentRagExplanation("ana-1", { explanation_type: "OVERALL" }),
      (err) => err instanceof ReadinessApiError && err.errorCode === "PROXY_ROUTE_NOT_FOUND",
    );

    // 3. Structured EXPLANATION_NOT_FOUND -> EXPLANATION_NOT_FOUND
    globalThis.fetch = async () =>
      Response.json(
        { detail: { error_code: "EXPLANATION_NOT_FOUND", message: "No saved explanation yet." } },
        { status: 404 },
      );
    await assert.rejects(
      () =>
        readinessApi.getStudentRagExplanation("ana-1", {
          explanation_type: "OVERALL",
          saved_only: true,
        }),
      (err) => err instanceof ReadinessApiError && err.errorCode === "EXPLANATION_NOT_FOUND",
    );

    // 4. Cross-student 403 -> FORBIDDEN
    globalThis.fetch = async () =>
      Response.json({ detail: "Not authorized" }, { status: 403 });
    await assert.rejects(
      () => readinessApi.getStudentRagExplanation("ana-1", { explanation_type: "OVERALL" }),
      (err) => err instanceof ReadinessApiError && err.errorCode === "FORBIDDEN",
    );

    // 5. Missing analysis 404 -> ANALYSIS_NOT_FOUND & incomplete 400 -> ANALYSIS_NOT_COMPLETED
    globalThis.fetch = async () =>
      Response.json({ detail: "Analysis with ID 'ana-missing' not found" }, { status: 404 });
    await assert.rejects(
      () => readinessApi.getStudentRagExplanation("ana-missing", { explanation_type: "OVERALL" }),
      (err) => err instanceof ReadinessApiError && err.errorCode === "ANALYSIS_NOT_FOUND",
    );

    globalThis.fetch = async () =>
      Response.json(
        { detail: { error_code: "ANALYSIS_NOT_COMPLETED", message: "Analysis still running" } },
        { status: 400 },
      );
    await assert.rejects(
      () => readinessApi.generateStudentRagExplanation("ana-pending", { explanation_type: "OVERALL" }),
      (err) => err instanceof ReadinessApiError && err.errorCode === "ANALYSIS_NOT_COMPLETED",
    );

    // 6. classifyRagError only treats EXPLANATION_NOT_FOUND as normal generate-ready state
    const { classifyRagError } = mods.modal;
    assert.equal(
      classifyRagError(
        new ReadinessApiError("No saved explanation yet", {
          statusCode: 404,
          errorCode: "EXPLANATION_NOT_FOUND",
        }),
      ).canGenerate,
      true,
    );
    for (const code of [
      "BACKEND_ROUTE_NOT_FOUND",
      "PROXY_ROUTE_NOT_FOUND",
      "ANALYSIS_NOT_FOUND",
      "ANALYSIS_NOT_COMPLETED",
      "TARGET_NOT_FOUND",
      "FORBIDDEN",
    ]) {
      assert.equal(
        classifyRagError(new ReadinessApiError("err", { statusCode: 404, errorCode: code }))
          .canGenerate,
        false,
      );
    }

    // 7. Reopening saved explanation via GET saved_only returns persisted insight cleanly
    globalThis.fetch = async () =>
      Response.json({
        analysis_id: "ana-1",
        explanation_type: "OVERALL",
        model_used: "gemini-3.5-flash-lite",
        is_fallback: false,
        summary: "Saved snapshot summary.",
        explanation: "Loaded from database snapshot.",
        supporting_evidence: [],
        practical_next_steps: [],
        evidence_limitations: [],
        facts_vs_recommendations_separated: true,
        generated_at: "2026-12-17T10:00:00Z",
      });
    const savedResp = await readinessApi.getStudentRagExplanation("ana-1", {
      explanation_type: "OVERALL",
      saved_only: true,
    });
    assert.equal(savedResp.summary, "Saved snapshot summary.");
  } finally {
    globalThis.fetch = origFetch;
  }
});

test("Dashboard metrics strictly separate ROLE performance from VACANCY activity", () => {
  const { deriveOverviewStats } = mods.api;
  const { OverviewCards } = mods.overview;

  const mixed = [
    {
      analysis_id: "vac-top",
      industry_profile_id: "ip-vac",
      role_id: "vac-1",
      role_name: "Test Eng",
      profile_type: "VACANCY",
      career_level: "JUNIOR",
      status: "COMPLETED",
      readiness_percentage: 96,
      createdAt: "2026-12-16T10:00:00Z",
    },
    {
      analysis_id: "role-1",
      industry_profile_id: "ip-role-1",
      role_id: "RL-SE",
      role_name: "Software Engineer",
      profile_type: "ROLE",
      career_level: "JUNIOR",
      status: "COMPLETED",
      readiness_percentage: 72,
      createdAt: "2026-12-15T10:00:00Z",
    },
  ];

  const stats = deriveOverviewStats(mixed, 2);
  assert.equal(stats.topMatchingRole, "Software Engineer");
  assert.equal(stats.matchPercentage, 72);
  assert.equal(stats.overallReadiness, 72);
  assert.equal(stats.analysesCompleted, 1);
  assert.equal(stats.vacancyAnalysesCount, 1);
  assert.equal(stats.topVacancyTitle, "Test Eng");
  assert.equal(stats.topVacancyScore, 96);

  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(OverviewCards, { stats, loading: false }),
  );
  assert.match(html, /Software Engineer/);
  assert.match(html, /72% role match/);
  assert.match(html, /Vacancy Activity/);
  assert.match(html, /Best job check: Test Eng \(96%\)/);

  // Only VACANCY runs -> Top Matching Role stays empty state ("No roles evaluated")
  const vacancyOnlyStats = deriveOverviewStats([mixed[0]], 1);
  assert.equal(vacancyOnlyStats.topMatchingRole, "No roles evaluated");
  assert.equal(vacancyOnlyStats.matchPercentage, null);
  assert.equal(vacancyOnlyStats.vacancyAnalysesCount, 1);
});

test("buildComparableProgressSeries enforces canonical role + career_level matching and adaptive aggregation", () => {
  const { buildComparableProgressSeries } = mods.pres;
  const { ProgressAndMatches } = mods.progress;

  // Sparse + same-day analyses, plus different level, different role, and VACANCY noise
  const mixedItems = [
    {
      analysis_id: "r-jun-2",
      role_id: "RL-SE",
      role_name: "Software Engineer",
      profile_type: "ROLE",
      career_level: "JUNIOR",
      scoring_config_version: "1.2",
      readiness_percentage: 78,
      status: "COMPLETED",
      started_at: "2026-12-10T15:00:00Z",
    },
    {
      analysis_id: "r-jun-1",
      role_id: "RL-SE",
      role_name: "Software Engineer",
      profile_type: "ROLE",
      career_level: "JUNIOR",
      scoring_config_version: "1.0",
      readiness_percentage: 64,
      status: "COMPLETED",
      started_at: "2026-12-10T09:00:00Z",
    },
    {
      analysis_id: "r-sen-1",
      role_id: "RL-SE",
      role_name: "Software Engineer",
      profile_type: "ROLE",
      career_level: "SENIOR",
      scoring_config_version: "1.2",
      readiness_percentage: 42,
      status: "COMPLETED",
      started_at: "2026-12-11T10:00:00Z",
    },
    {
      analysis_id: "vac-1",
      role_id: "RL-SE",
      role_name: "Test Eng Vacancy",
      profile_type: "VACANCY",
      career_level: "JUNIOR",
      scoring_config_version: "1.2",
      readiness_percentage: 99,
      status: "COMPLETED",
      started_at: "2026-12-12T10:00:00Z",
    },
  ];

  const series = buildComparableProgressSeries(mixedItems, "RL-SE::JUNIOR");
  assert.equal(series.granularity, "INDIVIDUAL");
  assert.equal(series.rawRunCount, 2);
  assert.equal(series.points.length, 2);
  // Chronological & same-day disambiguation, Senior & Vacancy excluded
  assert.equal(series.points[0].score, 64);
  assert.equal(series.points[1].score, 78);
  assert.match(series.points[0].label, /#1/);
  assert.match(series.points[1].label, /#2/);
  assert.equal(series.hasMixedScoringPolicies, true);

  // Weekly aggregation (>6 runs over >14 and <=90 days)
  const weeklyItems = Array.from({ length: 8 }, (_, i) => ({
    analysis_id: `wk-${i}`,
    role_id: "RL-DA",
    role_name: "Data Analyst",
    profile_type: "ROLE",
    career_level: "JUNIOR",
    readiness_percentage: 50 + i * 3,
    status: "COMPLETED",
    started_at: new Date(Date.UTC(2026, 9, 1 + i * 6)).toISOString(),
  }));
  const weeklySeries = buildComparableProgressSeries(weeklyItems, "RL-DA::JUNIOR");
  assert.equal(weeklySeries.granularity, "WEEKLY");
  assert.ok(weeklySeries.points.length >= 2 && weeklySeries.points.length <= 8);

  // Monthly aggregation (>6 runs over >90 days)
  const monthlyItems = Array.from({ length: 8 }, (_, i) => ({
    analysis_id: `mo-${i}`,
    role_id: "RL-DA",
    role_name: "Data Analyst",
    profile_type: "ROLE",
    career_level: "JUNIOR",
    readiness_percentage: 45 + i * 4,
    status: "COMPLETED",
    started_at: new Date(Date.UTC(2026, i, 15)).toISOString(),
  }));
  const monthlySeries = buildComparableProgressSeries(monthlyItems, "RL-DA::JUNIOR");
  assert.equal(monthlySeries.granularity, "MONTHLY");
  assert.equal(monthlySeries.points.length, 8);

  const chartHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(ProgressAndMatches, { items: mixedItems, loading: false }),
  );
  assert.match(chartHtml, /Role Readiness Progress/);
  assert.match(chartHtml, /Best Career Role Matches/);
  assert.match(chartHtml, /Recent Vacancy Checks/);
  assert.match(chartHtml, /Test Eng Vacancy/);
});
