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

let tmpBuildDir;
let mods = {};

function compileModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-edu-pres-test-"));
  fs.writeFileSync(path.join(tmpBuildDir, "package.json"), JSON.stringify({ type: "commonjs" }));

  for (const relFile of ["lib/profileApi.ts", "lib/assessmentPresentation.ts"]) {
    const absInput = path.join(SRC_DIR, relFile);
    const sourceText = fs.readFileSync(absInput, "utf8");
    const result = ts.transpileModule(sourceText, {
      fileName: absInput,
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
        esModuleInterop: true,
      },
    });
    const outPath = path.join(tmpBuildDir, relFile.replace(/\.ts$/, ".js"));
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, result.outputText);
  }
}

before(async () => {
  compileModules();
  mods.pres = await import(
    pathToFileURL(path.join(tmpBuildDir, "lib/assessmentPresentation.js")).href
  );
});

after(() => {
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("resolveQualificationName maps recognised SLQF codes and handles unmapped levels cleanly", () => {
  const { resolveQualificationName, UNSPECIFIED_QUALIFICATION_LABEL } = mods.pres;
  assert.equal(resolveQualificationName("SLQF_2"), "G.C.E. A/L");
  assert.equal(resolveQualificationName("SLQF_3"), "Diploma");
  assert.equal(resolveQualificationName("SLQF_5"), "Bachelor's degree");
  assert.equal(resolveQualificationName("SLQF_6"), "Bachelor's degree (Honours)");
  assert.equal(resolveQualificationName("SLFQ_5"), "Bachelor's degree");
  assert.equal(resolveQualificationName("CUSTOM_UNMAPPED"), UNSPECIFIED_QUALIFICATION_LABEL);
  assert.equal(resolveQualificationName(null), UNSPECIFIED_QUALIFICATION_LABEL);
});

test("summarizeEducationForModal distinguishes all vs some requirements expecting completion without repetition", () => {
  const { summarizeEducationForModal } = mods.pres;

  const mixedCompletion = summarizeEducationForModal([
    {
      id: "e1",
      requiredQualificationLevel: "SLQF_5",
      completionRequirement: "COMPLETED",
      studentQualificationLevel: "SLQF_5",
      studentFieldOfStudy: "Software Engineering",
      studentCompletionStatus: "IN_PROGRESS",
      assessmentStatus: "PARTIAL_OR_IN_PROGRESS",
    },
    {
      id: "e2",
      requiredQualificationLevel: "SLQF_3",
      completionRequirement: "EITHER",
      studentQualificationLevel: "SLQF_5",
      studentFieldOfStudy: "Software Engineering",
      studentCompletionStatus: "IN_PROGRESS",
      assessmentStatus: "MET",
    },
  ]);

  assert.equal(mixedCompletion.statusLabel, "In progress");
  assert.match(
    mixedCompletion.summarySentence,
    /Your Bachelor's degree in Software Engineering is still in progress\. Some requirements for this role expect a completed qualification\./,
  );
  assert.doesNotMatch(mixedCompletion.summarySentence, /SLQF_/);

  const allCompleted = summarizeEducationForModal([
    {
      id: "e3",
      requiredQualificationLevel: "SLQF_5",
      completionRequirement: "COMPLETED",
      studentQualificationLevel: "SLQF_6",
      studentFieldOfStudy: "Computer Science",
      studentCompletionStatus: "COMPLETED",
      assessmentStatus: "MET",
    },
  ]);
  assert.equal(allCompleted.statusLabel, "Meets requirement");
  assert.match(allCompleted.summarySentence, /Bachelor's degree \(Honours\) in Computer Science meets/);

  const missingData = summarizeEducationForModal([
    {
      id: "e4",
      requiredQualificationLevel: "SLQF_5",
      completionRequirement: "COMPLETED",
      assessmentStatus: "STUDENT_DATA_UNAVAILABLE",
    },
  ]);
  assert.equal(missingData.statusLabel, "Insufficient information");
  assert.match(missingData.summarySentence, /Bachelor's degree/);
  assert.doesNotMatch(missingData.summarySentence, /STUDENT_DATA_UNAVAILABLE/);
});

test("presentEducationRequirementForReport preserves distinct requirements and omits unspecified mandatory flags", () => {
  const { presentEducationRequirementForReport } = mods.pres;

  const reqA = presentEducationRequirementForReport({
    id: "r1",
    requiredQualificationLevel: "SLQF_2",
    isMandatory: null,
    acceptedFields: ["Mathematics", "Computing"],
    completionRequirement: "COMPLETED",
    studentQualificationLevel: "SLQF_6",
    studentFieldOfStudy: "Computer Science",
    studentCompletionStatus: "IN_PROGRESS",
    assessmentStatus: "PARTIAL_OR_IN_PROGRESS",
    fieldMatch: false,
    completionMatch: false,
  });

  const reqB = presentEducationRequirementForReport({
    id: "r2",
    requiredQualificationLevel: "SLQF_5",
    isMandatory: true,
    acceptedFields: ["Computer Science"],
    completionRequirement: "COMPLETED",
    studentQualificationLevel: "SLQF_6",
    studentFieldOfStudy: "Computer Science",
    studentCompletionStatus: "IN_PROGRESS",
    assessmentStatus: "PARTIAL_OR_IN_PROGRESS",
    fieldMatch: true,
    completionMatch: false,
  });

  assert.equal(reqA.requiredQualificationName, "G.C.E. A/L");
  assert.equal(reqB.requiredQualificationName, "Bachelor's degree");
  assert.equal(reqA.mandatoryLabel, null);
  assert.equal(reqB.mandatoryLabel, "Mandatory");
  assert.equal(reqA.studentSummary, "Bachelor's degree (Honours) in Computer Science (In progress)");
  assert.doesNotMatch(reqA.explanation, /SLQF_|PARTIAL_OR_IN_PROGRESS/);
  assert.match(reqA.explanation, /still in progress/);
});
