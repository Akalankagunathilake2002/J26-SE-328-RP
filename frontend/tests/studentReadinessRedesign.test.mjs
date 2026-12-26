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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-student-redesign-test-"));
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
    "lib/readinessApi.ts",
    "lib/improvementPlanSelection.ts",
    "lib/reportGenerator.ts",
    "lib/profileApi.ts",
    "lib/assessmentPresentation.ts",
    "components/student/ui.tsx",
    "components/skill-analysis/types.ts",
    "components/skill-analysis/HeroSection.tsx",
    "components/skill-analysis/OverviewCards.tsx",
    "components/skill-analysis/ProgressAndMatches.tsx",
    "components/skill-analysis/ProficiencyQuestionnaireModal.tsx",
    "components/skill-analysis/ComparisonPreviewModal.tsx",
    "components/skill-analysis/CareerReadinessLoadingModal.tsx",
    "components/skill-analysis/CareerReadinessResultModal.tsx",
    "components/skill-analysis/RecentAnalysisHistory.tsx",
    "components/skill-analysis/StartAnalysisPanel.tsx",
    "components/skill-analysis/SkillAnalysisDashboard.tsx",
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
  mods.studentUi = await import(
    pathToFileURL(path.join(tmpBuildDir, "components/student/ui.js")).href
  );
  mods.hero = await import(
    pathToFileURL(path.join(tmpBuildDir, "components/skill-analysis/HeroSection.js")).href
  );
  mods.dashboard = await import(
    pathToFileURL(
      path.join(tmpBuildDir, "components/skill-analysis/SkillAnalysisDashboard.js"),
    ).href
  );
  mods.history = await import(
    pathToFileURL(
      path.join(tmpBuildDir, "components/skill-analysis/RecentAnalysisHistory.js"),
    ).href
  );
  mods.resultModal = await import(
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

test("Education and experience humanizers never expose raw SLQF codes or internal enums", () => {
  const { humanizeEducationOutcome, humanizeExperienceOutcome, humanizeSkillStatus } =
    mods.studentUi;

  const eduInProgress = humanizeEducationOutcome(
    "PARTIAL_OR_IN_PROGRESS",
    "Student SLQF_6 qualification is IN_PROGRESS compared to SLQF rank 3.",
  );
  assert.equal(eduInProgress.label, "In progress");
  assert.doesNotMatch(eduInProgress.description, /SLQF/i);

  const eduUnavailable = humanizeEducationOutcome("STUDENT_DATA_UNAVAILABLE", null);
  assert.equal(eduUnavailable.label, "Insufficient information");
  assert.doesNotMatch(eduUnavailable.label, /STUDENT_DATA_UNAVAILABLE/);

  const expUnclear = humanizeExperienceOutcome("UNCLEAR_RELEVANCE", null);
  assert.equal(expUnclear.label, "Relevance unclear");

  const expNone = humanizeExperienceOutcome("NO_RECORDED_EXPERIENCE", null);
  assert.equal(expNone.label, "Experience gap identified");

  assert.equal(humanizeSkillStatus("DEFICIENT").label, "Needs depth");
  assert.equal(humanizeSkillStatus("MISSING").label, "Missing");
  assert.equal(humanizeSkillStatus("MATCHED").label, "Matched");
});

test("HeroSection and SkillAnalysisDashboard provide sub-navigation to dedicated history without inline history table or neo-brutalist doodles", () => {
  const { HeroSection } = mods.hero;
  const { SkillAnalysisDashboard } = mods.dashboard;

  const heroHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(HeroSection, { firstName: "Salma", activeTab: "analysis" }),
  );
  assert.match(heroHtml, /Role Analysis/);
  assert.match(heroHtml, /\/skill-analysis\/history/);
  assert.doesNotMatch(heroHtml, /readiness-illustration\.png/);
  assert.doesNotMatch(heroHtml, /shadow-\[\d+px_\d+px_0px_#000\]/);

  const dashboardHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SkillAnalysisDashboard, {
      userId: "stu-1",
      firstName: "Salma",
      studentName: "Salma",
    }),
  );
  assert.match(dashboardHtml, /Start Career Role Analysis/);
  assert.match(dashboardHtml, /View Analysis History/);
  assert.doesNotMatch(dashboardHtml, /Search analysis history/);
});

test("RecentAnalysisHistory renders search, type/status filters, and ROLE/VACANCY actions", () => {
  const { RecentAnalysisHistory } = mods.history;
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(RecentAnalysisHistory, {
      items: [
        {
          analysis_id: "a-role-1",
          user_id: "u-1",
          industry_profile_id: "p-1",
          role_name: "Data Analyst",
          profile_type: "ROLE",
          career_level: "JUNIOR",
          status: "COMPLETED",
          readiness_percentage: 84,
          created_at: "2026-12-16T10:00:00Z",
        },
        {
          analysis_id: "a-vac-1",
          user_id: "u-1",
          industry_profile_id: "p-2",
          role_name: "Cloud Intern",
          profile_type: "VACANCY",
          career_level: "INTERN",
          status: "FAILED",
          readiness_percentage: null,
          created_at: "2026-12-15T10:00:00Z",
        },
      ],
      loading: false,
    }),
  );

  assert.match(html, /Search by role, vacancy, or level/);
  assert.match(html, /All types/);
  assert.match(html, /All statuses/);
  assert.match(html, /Data Analyst/);
  assert.match(html, /Cloud Intern/);
  assert.match(html, /84%/);
  assert.match(html, /Failed/);
  assert.match(html, />View</);
  assert.match(html, />Download PDF</);
  assert.doesNotMatch(html, /View Report/);
  assert.doesNotMatch(html, /min-w-\[740px\]/);
  assert.match(html, /md:table-row/);
});

test("CareerReadinessResultContent renders humanized education/experience, non-scored extended skills, and progressive RAG explanation controls", () => {
  const { CareerReadinessResultContent } = mods.resultModal;
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(CareerReadinessResultContent, {
      data: {
        analysisId: "ana-redesign-1",
        roleId: "RL-1",
        roleName: "Software Engineer",
        profileType: "ROLE",
        careerLevel: "JUNIOR",
        status: "COMPLETED",
        readinessScore: 72,
        tier: "MODERATE",
        explanation: "Core skills evaluated.",
        totalRequirements: 2,
        assessableRequirements: 2,
        satisfiedCount: 1,
        partialCount: 0,
        deficientCount: 1,
        missingCount: 1,
        unassessedCount: 0,
        matchedCount: 1,
        skills: [
          {
            id: "sk-1",
            requiredSkillName: "Python",
            matchType: "EXACT",
            coverageCredit: 1,
            requiredProficiency: "INTERMEDIATE",
            userProficiency: "INTERMEDIATE",
            resultStatus: "MATCHED",
            evidenceConfidence: 0.9,
          },
          {
            id: "sk-2",
            requiredSkillName: "Docker",
            matchType: "EXACT",
            coverageCredit: 1,
            requiredProficiency: "ADVANCED",
            userProficiency: "BEGINNER",
            resultStatus: "DEFICIENT",
          },
        ],
        prioritySkills: [
          {
            skillId: "sk-2",
            skillName: "Docker",
            priorityRank: 1,
            requiredProficiency: "ADVANCED",
          },
        ],
        extendedRequirements: [{ requirementId: "ext-1", standardName: "GraphQL" }],
        educationResults: [
          {
            id: "edu-1",
            requiredQualificationLevel: "SLQF_2",
            isMandatory: true,
            acceptedFields: ["Computer Science"],
            completionRequirement: "COMPLETED",
            studentQualificationLevel: "SLQF_6",
            studentFieldOfStudy: "Computer Science",
            studentCompletionStatus: "IN_PROGRESS",
            assessmentStatus: "PARTIAL_OR_IN_PROGRESS",
            notes: "Student SLQF_6 degree is IN_PROGRESS.",
          },
        ],
        experienceResults: [
          {
            id: "exp-1",
            requiredMonths: 12,
            minimumYears: 1,
            qualifyingMonths: 0,
            relevantExperienceRequired: true,
            assessmentStatus: "NO_RECORDED_EXPERIENCE",
            evidence: [],
            notes: "No recorded experience found.",
          },
        ],
      },
      onClose: () => {},
    }),
  );

  assert.match(html, /Needs depth/);
  assert.match(html, /In progress/);
  assert.match(html, /Bachelor&#x27;s degree \(Honours\) in Computer Science is still in progress/);
  assert.match(html, /Experience gap identified/);
  assert.match(html, /Core requirements/);
  assert.doesNotMatch(html, /SLQF_6/);
  assert.doesNotMatch(html, /PARTIAL_OR_IN_PROGRESS/);
  assert.match(html, /1 additional lower-demand industry skill\(s\) were not included in your primary score/);
  assert.doesNotMatch(html, /GraphQL/);
  assert.match(html, /Explain/);
  assert.match(html, /Evidence-Grounded Explanation/);
  assert.match(html, /Generate Detailed AI Explanation/);
  assert.match(html, /View Report/);
  assert.match(html, /Download PDF/);
});
