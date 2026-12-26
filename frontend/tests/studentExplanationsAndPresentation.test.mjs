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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-student-expl-test-"));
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
    "lib/readinessApi.ts",
    "lib/improvementPlanSelection.ts",
    "lib/assessmentPresentation.ts",
    "lib/reportGenerator.ts",
    "components/student/ui.tsx",
    "components/skill-analysis/types.ts",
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
    presentation: cjsRequire("./lib/assessmentPresentation.js"),
    report: cjsRequire("./lib/reportGenerator.js"),
    modal: cjsRequire("./components/skill-analysis/CareerReadinessResultModal.js"),
  };
}

before(() => compileModules());

after(() => {
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("Humanizer helpers eliminate internal enums, SLQF codes, and taxonomy jargon", () => {
  const { humanizeSkillProficiency, humanizeRagProvenance, humanizeStudentFacingText } = mods.presentation;

  assert.equal(humanizeSkillProficiency("BEGINNER"), "Beginner");
  assert.equal(humanizeSkillProficiency("ADVANCED"), "Advanced");
  assert.equal(humanizeSkillProficiency("NOT_ASSESSED"), null);
  assert.equal(humanizeSkillProficiency("UNSPECIFIED"), null);

  assert.equal(humanizeRagProvenance("SELF_REPORTED"), "Based on your self-reported experience");
  assert.equal(humanizeRagProvenance("VERIFIED_PROJECT"), "Supported by your submitted profile evidence");
  assert.equal(humanizeRagProvenance("DETERMINISTIC_SNAPSHOT"), "From your completed assessment");

  const cleaned = humanizeStudentFacingText(
    "Skill requirement 'Git' is UNASSESSED due to canonical taxonomy mapping (Required: UNSPECIFIED); SLQF_5 IN_PROGRESS; leaving a full capability gap of 1.00.",
  );
  assert.doesNotMatch(cleaned, /UNASSESSED|UNSPECIFIED|SLQF_5|canonical taxonomy mapping|capability gap of/i);
  assert.match(cleaned, /Bachelor's degree/);
});

test("Result modal renders readable proficiency tiers and hides raw snapshot codes", () => {
  const { CareerReadinessResultContent } = mods.modal;
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(CareerReadinessResultContent, {
      data: {
        analysisId: "ana-friendly-1",
        roleId: "RL-1",
        roleName: "Software Engineer",
        profileType: "ROLE",
        careerLevel: "JUNIOR",
        status: "COMPLETED",
        readinessScore: 55,
        tier: "DEVELOPING",
        explanation:
          "Reviewed 3 requirement(s); 1 not scored. SLQF_6 IN_PROGRESS with Required: UNSPECIFIED.",
        totalRequirements: 3,
        assessableRequirements: 2,
        satisfiedCount: 1,
        partialCount: 0,
        deficientCount: 0,
        missingCount: 1,
        unassessedCount: 1,
        matchedCount: 1,
        skills: [
          {
            id: "s-1",
            industryRequirementId: "req-1",
            requiredSkillName: "Python",
            matchType: "EXACT",
            coverageCredit: 1,
            requiredProficiency: "ADVANCED",
            userProficiency: "ADVANCED",
            evidenceConfidence: 1,
            resultStatus: "MATCHED",
          },
          {
            id: "s-2",
            industryRequirementId: "req-2",
            requiredSkillName: "Git",
            matchType: "NONE",
            coverageCredit: 0,
            requiredProficiency: "BEGINNER",
            resultStatus: "MISSING",
          },
          {
            id: "s-3",
            industryRequirementId: "req-3",
            requiredSkillName: "Mentoring",
            matchType: "UNASSESSED",
            coverageCredit: 0,
            resultStatus: "UNASSESSED",
          },
        ],
        prioritySkills: [
          { skillId: "SK-GIT", skillName: "Git", priorityRank: 1, requiredProficiency: "BEGINNER" },
        ],
      },
      onClose: () => {},
    }),
  );

  assert.match(html, /You: Advanced/);
  assert.match(html, /Target: Beginner/);
  assert.match(html, /Bachelor&#x27;s degree \(Honours\)/);
  assert.doesNotMatch(html, /UNASSESSED|UNSPECIFIED|SLQF_6|DETERMINISTIC_SNAPSHOT|BEGINNER|ADVANCED|canonical skill mapping/);
});

test("HTML report keeps unassessed requirements out of skill gaps and avoids canonical mapping wording", () => {
  const { generateCareerReadinessReportHtml } = mods.report;
  const html = generateCareerReadinessReportHtml({
    analysisId: "ana-html-sep-1",
    roleName: "Product Analyst",
    careerLevel: "Junior",
    generatedDate: "17 Dec 2026",
    readinessScore: 60,
    tier: "Developing Readiness",
    summaryText: "Reviewed 3 requirements.",
    totalRequirements: 3,
    assessableRequirements: 2,
    satisfiedCount: 1,
    partialCount: 0,
    missingCount: 1,
    unassessedCount: 1,
    skills: [
      { name: "SQL", status: "Met" },
      { name: "Tableau", status: "Missing" },
      { name: "Stakeholder Alignment", status: "Unassessed" },
    ],
    priorities: [{ rank: 1, name: "Tableau", requiredProficiency: "INTERMEDIATE" }],
    extendedRequirements: [{ requirementId: "ext-1", standardName: "Looker" }],
  });

  assert.match(html, /Not scored \(1\):/);
  assert.doesNotMatch(html, /Stakeholder Alignment/);
  assert.match(html, /Additional Industry Skills — Not Included in Readiness Score/);
  assert.doesNotMatch(html, /canonical skill|UNASSESSED|UNSPECIFIED/);
});
