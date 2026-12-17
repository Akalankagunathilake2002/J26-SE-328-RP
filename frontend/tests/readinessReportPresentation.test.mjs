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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-report-pres-test-"));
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
    "lib/profileApi.ts",
    "lib/assessmentPresentation.ts",
    "lib/readinessApi.ts",
    "lib/reportGenerator.ts",
    "components/student/ui.tsx",
    "components/skill-analysis/types.ts",
    "components/skill-analysis/CareerReadinessResultModal.tsx",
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
  mods.report = await import(
    pathToFileURL(path.join(tmpBuildDir, "lib/reportGenerator.js")).href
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

test("Modal and PDF report display accurate Requirements reviewed / Included in readiness assessment / Not scored labels", () => {
  const { CareerReadinessResultContent } = mods.modal;
  const { generateCareerReadinessReportHtml } = mods.report;

  const modalHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(CareerReadinessResultContent, {
      data: {
        analysisId: "ana-counts-1",
        roleId: "RL-1",
        roleName: "Full Stack Engineer",
        profileType: "ROLE",
        careerLevel: "JUNIOR",
        status: "COMPLETED",
        readinessScore: 68,
        tier: "MODERATE",
        explanation: "Reviewed 62 requirements.",
        totalRequirements: 62,
        assessableRequirements: 25,
        satisfiedCount: 15,
        partialCount: 5,
        deficientCount: 2,
        missingCount: 5,
        unassessedCount: 37,
        matchedCount: 20,
        skills: [],
        prioritySkills: [],
        educationResults: [
          {
            id: "edu-1",
            requiredQualificationLevel: "SLQF_2",
            isMandatory: null,
            acceptedFields: [],
            completionRequirement: "COMPLETED",
            studentQualificationLevel: "SLQF_5",
            studentFieldOfStudy: "Software Engineering",
            studentCompletionStatus: "IN_PROGRESS",
            assessmentStatus: "PARTIAL_OR_IN_PROGRESS",
          },
          {
            id: "edu-2",
            requiredQualificationLevel: "SLQF_5",
            isMandatory: true,
            acceptedFields: ["Software Engineering"],
            completionRequirement: "COMPLETED",
            studentQualificationLevel: "SLQF_5",
            studentFieldOfStudy: "Software Engineering",
            studentCompletionStatus: "IN_PROGRESS",
            assessmentStatus: "PARTIAL_OR_IN_PROGRESS",
          },
        ],
        experienceResults: [
          {
            id: "exp-1",
            requiredMonths: 36,
            minimumYears: 3,
            qualifyingMonths: 15,
            relevantExperienceRequired: true,
            assessmentStatus: "PARTIAL",
            evidence: [],
            notes: "Partially meets minimum 36 month(s) requirement with 15 qualifying month(s).",
          },
        ],
      },
      onClose: () => {},
    }),
  );

  assert.match(modalHtml, /Requirements reviewed/);
  assert.match(modalHtml, />62</);
  assert.match(modalHtml, /Included in readiness assessment: 25/);
  assert.match(modalHtml, /Not scored: 37/);
  assert.match(modalHtml, /Bachelor&#x27;s degree in Software Engineering is still in progress/);
  assert.match(modalHtml, /1 year and 3 months of experience counted towards the 3 years requested/);
  assert.doesNotMatch(modalHtml, /SLQF_2|SLQF_5|Mandatory: Unspecified/);

  const reportHtml = generateCareerReadinessReportHtml({
    analysisId: "ana-counts-1",
    roleName: "Full Stack Engineer",
    careerLevel: "Junior",
    studentName: "Salma",
    generatedDate: "17 Dec 2026",
    readinessScore: 68,
    tier: "Moderate Readiness",
    summaryText: "Reviewed 62 requirements (25 included in readiness assessment, 37 not scored).",
    totalRequirements: 62,
    assessableRequirements: 25,
    satisfiedCount: 15,
    partialCount: 5,
    missingCount: 5,
    unassessedCount: 37,
    skills: [{ name: "TypeScript", requiredProficiency: "INTERMEDIATE", status: "Met" }],
    priorities: [],
    educationAssessments: [
      {
        requiredQualificationLevel: "SLQF_2",
        isMandatory: null,
        acceptedFields: [],
        completionRequirement: "COMPLETED",
        matchedStudentQualification: "SLQF_5",
        matchedStudentField: "Software Engineering",
        matchedStudentCompletionStatus: "IN_PROGRESS",
        assessmentStatus: "PARTIAL_OR_IN_PROGRESS",
      },
      {
        requiredQualificationLevel: "SLQF_5",
        isMandatory: true,
        acceptedFields: ["Software Engineering"],
        completionRequirement: "COMPLETED",
        matchedStudentQualification: "SLQF_5",
        matchedStudentField: "Software Engineering",
        matchedStudentCompletionStatus: "IN_PROGRESS",
        assessmentStatus: "PARTIAL_OR_IN_PROGRESS",
      },
    ],
    experienceAssessments: [
      {
        requiredMonths: 36,
        minimumYears: 3,
        qualifyingMonths: 15,
        relevantExperienceRequired: null,
        assessmentStatus: "PARTIAL",
        notes: "Partially meets minimum 36 month(s) requirement with 15 qualifying month(s).",
        evidence: [
          {
            position: "Software Intern",
            experienceType: "INTERNSHIP",
            countedMonths: 15,
            isExcluded: false,
          },
        ],
      },
    ],
    ragInsights: {
      education: {
        analysis_id: "ana-counts-1",
        explanation_type: "EDUCATION",
        summary: "Your degree level meets the benchmarks, though study is still in progress.",
        explanation:
          "Your Bachelor's degree in Software Engineering satisfies the qualification level for both requirements while remaining in progress.",
        supporting_evidence: [],
        evidence_limitations: [],
        practical_next_steps: [],
        source_references: [],
        facts_vs_recommendations_separated: true,
        generated_at: "2026-12-17T10:00:00Z",
        model_version: "gemini-3.5-flash-lite",
        prompt_version: "rag-explain-v1.0",
        is_fallback: true,
      },
    },
  });

  assert.match(reportHtml, /Requirements reviewed/);
  assert.match(reportHtml, /Included in readiness assessment: 25 · Not scored: 37/);
  assert.match(reportHtml, /G\.C\.E\. A\/L/);
  assert.match(reportHtml, /Bachelor&#039;s degree/);
  assert.match(reportHtml, /Your qualification: Bachelor&#039;s degree in Software Engineering \(In progress\)/);
  assert.match(reportHtml, /still in progress while completion is required/);
  assert.doesNotMatch(reportHtml, /SLQF_2|SLQF_5|Mandatory: Unspecified/);
  assert.match(reportHtml, /At least 3 years required/);
  assert.match(reportHtml, /1 year and 3 months counted/);
  assert.doesNotMatch(reportHtml, /minimum 36 month\(s\)|RELEVANCE_UNCLEAR|STUDENT_DATA_UNAVAILABLE/);
  assert.match(reportHtml, /Contextual Assessment Insights/);
  assert.match(reportHtml, /Deterministic Evidence Summary/);
});
