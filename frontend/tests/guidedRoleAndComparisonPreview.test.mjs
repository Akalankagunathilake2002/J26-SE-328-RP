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
const ReactDOM = require(path.join(FRONTEND_DIR, "node_modules", "react-dom"));
const ReactDOMServer = require(path.join(FRONTEND_DIR, "node_modules", "react-dom/server"));

let tmpBuildDir;
let mods = {};

function compileModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-guided-preview-test-"));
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

  const filesToCompile = [
    "lib/readinessApi.ts",
    "lib/reportGenerator.ts",
    "lib/profileApi.ts",
    "lib/assessmentPresentation.ts",
    "components/student/ui.tsx",
    "components/skill-analysis/types.ts",
    "components/skill-analysis/ProficiencyQuestionnaireModal.tsx",
    "components/skill-analysis/CareerReadinessLoadingModal.tsx",
    "components/skill-analysis/CareerReadinessResultModal.tsx",
    "components/skill-analysis/ComparisonPreviewModal.tsx",
    "components/skill-analysis/StartAnalysisPanel.tsx",
  ];

  for (const relFile of filesToCompile) {
    const absInput = path.join(SRC_DIR, relFile);
    let sourceText = fs.readFileSync(absInput, "utf8");
    sourceText = sourceText.replace(/from\s+["']@\/([^"']+)["']/g, (_, subPath) => {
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
    startPanel: cjsRequire("./components/skill-analysis/StartAnalysisPanel.js"),
    previewModal: cjsRequire("./components/skill-analysis/ComparisonPreviewModal.js"),
    resultModal: cjsRequire("./components/skill-analysis/CareerReadinessResultModal.js"),
  };
}

before(() => {
  compileModules();
});

after(() => {
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("1. Guided ROLE selection filters domains, deduplicates roles, orders career levels, and excludes VACANCY/ineligible profiles", () => {
  const {
    extractAvailableDomains,
    extractRolesForDomain,
    extractCareerLevelsForRole,
    resolveRoleProfile,
  } = mods.startPanel;

  const profiles = [
    {
      industry_profile_id: "p-swe-sr",
      profile_type: "ROLE",
      profile_status: "PUBLISHED",
      is_eligible_for_readiness: true,
      domain_id: "DOM-IT",
      domain_name: "Information Technology",
      role_id: "RL-000030",
      role_name: "Software Engineer",
      career_level: "SENIOR",
    },
    {
      industry_profile_id: "p-swe-jr",
      profile_type: "ROLE",
      profile_status: "PUBLISHED",
      is_eligible_for_readiness: true,
      domain_id: "DOM-IT",
      domain_name: "Information Technology",
      role_id: "RL-000030",
      role_name: "Software Engineer",
      career_level: "JUNIOR",
    },
    {
      industry_profile_id: "p-hr-jr",
      profile_type: "ROLE",
      profile_status: "PUBLISHED",
      is_eligible_for_readiness: true,
      domain_id: "DOM-HR",
      domain_name: "Human Resources",
      role_id: "RL-000016",
      role_name: "HR Executive",
      career_level: "JUNIOR",
    },
    {
      industry_profile_id: "p-vac",
      profile_type: "VACANCY",
      profile_status: "PUBLISHED",
      is_eligible_for_readiness: true,
      domain_id: "DOM-IT",
      domain_name: "Information Technology",
      role_id: null,
      role_name: "Vacancy Job",
      career_level: null,
    },
    {
      industry_profile_id: "p-ineligible",
      profile_type: "ROLE",
      profile_status: "PUBLISHED",
      is_eligible_for_readiness: false,
      domain_id: "DOM-FIN",
      domain_name: "Finance",
      role_id: "RL-99",
      role_name: "Ineligible Role",
      career_level: "JUNIOR",
    },
  ];

  const domains = extractAvailableDomains(profiles);
  assert.deepEqual(
    domains.map((d) => d.domainId),
    ["DOM-HR", "DOM-IT"],
  );

  const itRoles = extractRolesForDomain(profiles, "DOM-IT");
  assert.deepEqual(itRoles, [{ roleId: "RL-000030", roleName: "Software Engineer" }]);

  const levels = extractCareerLevelsForRole(profiles, "DOM-IT", "RL-000030");
  assert.deepEqual(
    levels.map((l) => l.careerLevel),
    ["JUNIOR", "SENIOR"],
  );

  assert.equal(extractCareerLevelsForRole(profiles, "DOM-IT", "RL-UNKNOWN").length, 0);
  assert.equal(resolveRoleProfile(profiles, "DOM-IT", "RL-000030", "JUNIOR")?.industry_profile_id, "p-swe-jr");
  assert.equal(resolveRoleProfile(profiles, "DOM-IT", "RL-000030", "LEAD"), null);
});

test("2. ComparisonPreviewSummary & ComparisonPreviewModal accurately distinguish ROLE core vs extended and VACANCY all-requirements", () => {
  const { buildComparisonPreviewSummary, ComparisonPreviewModal } = mods.previewModal;

  const roleTarget = {
    industry_profile_id: "ip-role-1",
    profile_type: "ROLE",
    role_name: "Backend Engineer",
    domain_name: "Information Technology",
    career_level: "JUNIOR",
    profile_version: "2026-12-01",
    core_requirement_ids: ["req-1"],
    selection_preview: {
      policy_version: "role-core-v1.0",
      profile_type: "ROLE",
      demand_threshold: 0.1,
      max_core_count: 25,
      min_fallback_count: 5,
      original_requirement_count: 2,
      eligible_requirement_count: 2,
      selected_core_count: 1,
      extended_requirement_count: 1,
      excluded_invalid_count: 0,
      extended_requirement_ids: ["req-2"],
      excluded_requirement_ids: [],
    },
    requirements: [
      { id: "req-1", skill_id: "SK-1", standard_name: "Python", demand_weight: 0.8 },
      { id: "req-2", skill_id: "SK-2", standard_name: "Perl", demand_weight: 0.05 },
    ],
    education_requirements: [],
    experience_requirements: [],
  };

  const savedProfile = {
    skills: [
      { skill_id: "SK-1", name: "Python", proficiency_level: "INTERMEDIATE", proficiency_source: "SELF_REPORTED", evidence: [{ id: "ev1" }] },
      { skill_id: "SK-3", name: "Docker", proficiency_level: null, proficiency_source: "NOT_ASSESSED", evidence: [] },
    ],
    education: [{ qualification_level: "SLQF_6", field_of_study: "Computer Science", completion_status: "IN_PROGRESS" }],
    experience: [],
  };

  const roleSummary = buildComparisonPreviewSummary(roleTarget, savedProfile, {
    user_id: "u1",
    profile_id: "usp-1",
    profile_version: "v3",
    skills: [],
  });
  assert.equal(roleSummary.coreRequirements.length, 1);
  assert.equal(roleSummary.extendedRequirements.length, 1);
  assert.equal(roleSummary.selfReportedSkillCount, 1);
  assert.equal(roleSummary.unassessedSkillCount, 1);
  assert.equal(roleSummary.studentEducationCount, 1);
  assert.equal(roleSummary.studentExperienceCount, 0);

  const roleHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(ComparisonPreviewModal, {
      isOpen: true,
      summary: roleSummary,
      savedProfile,
      submitting: false,
      onClose: () => {},
      onConfirm: () => {},
    }),
  );
  assert.match(roleHtml, /Career Role Analysis/);
  assert.match(roleHtml, /Core Skills Included in Readiness Score \(1\)/);
  assert.match(roleHtml, /Additional Industry Skills \(1 extended — not scored\)/);
  assert.match(roleHtml, /Bachelor&#x27;s degree \(Honours\) \(Computer Science\) — In progress/);
  assert.match(roleHtml, /None recorded/);

  const vacTarget = {
    industry_profile_id: "ip-vac-1",
    profile_type: "VACANCY",
    role_name: "Senior React Developer",
    profile_version: "vac-v1",
    requirements: [
      { id: "v1", skill_id: "SK-1", standard_name: "React", importance: "REQUIRED", demand_weight: 1.0 },
      { id: "v2", skill_id: "SK-2", standard_name: "GraphQL", importance: "PREFERRED", demand_weight: 0.5 },
    ],
    education_requirements: [],
    experience_requirements: [],
  };
  const vacSummary = buildComparisonPreviewSummary(vacTarget, savedProfile, null);
  assert.equal(vacSummary.coreRequirements.length, 2);
  assert.equal(vacSummary.requiredCount, 1);
  assert.equal(vacSummary.preferredCount, 1);

  const vacHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(ComparisonPreviewModal, {
      isOpen: true,
      summary: vacSummary,
      savedProfile,
      submitting: false,
      onClose: () => {},
      onConfirm: () => {},
    }),
  );
  assert.match(vacHtml, /Vacancy Analysis/);
  assert.match(vacHtml, /All Vacancy Requirements Assessed \(2\)/);
  assert.match(vacHtml, /REQUIRED/);
  assert.match(vacHtml, /PREFERRED/);
});

test("3. StartAnalysisPanel preserves pendingAnalysisId for safe retry and CareerReadinessResultContent renders extended skills", () => {
  const startSrc = fs.readFileSync(
    path.join(SRC_DIR, "components/skill-analysis/StartAnalysisPanel.tsx"),
    "utf8",
  );
  assert.equal(startSrc.includes("pendingAnalysisId"), true);
  assert.equal(startSrc.includes("if (!analysisId)"), true);

  const { CareerReadinessResultContent } = mods.resultModal;
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(CareerReadinessResultContent, {
      data: {
        analysisId: "ana-ext-1",
        roleId: "RL-30",
        roleName: "Software Engineer",
        profileType: "ROLE",
        careerLevel: "Junior",
        analysisDate: "2026-12-17T00:00:00Z",
        status: "COMPLETED",
        readinessScore: 80,
        tier: "HIGH",
        explanation: "Core skills evaluated.",
        totalRequirements: 2,
        assessableRequirements: 1,
        satisfiedCount: 1,
        partialCount: 0,
        deficientCount: 0,
        missingCount: 0,
        unassessedCount: 1,
        matchedCount: 1,
        skills: [{ id: "s1", requiredSkillName: "Python", resultStatus: "MATCHED" }],
        prioritySkills: [],
        extendedRequirements: [{ requirementId: "r2", standardName: "Legacy Perl" }],
        questionnaireSummary: { responseCount: 1 },
      },
      onClose: () => {},
    }),
  );
  assert.match(html, /1 additional lower-demand industry skill\(s\) were not included in your primary score/);
  assert.doesNotMatch(html, /Legacy Perl/);
  assert.match(html, /1 self-reported practical-exposure questionnaire response/);
});
