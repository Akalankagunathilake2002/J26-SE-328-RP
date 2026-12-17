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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-exp-pres-test-"));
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

test("formatExperienceDuration renders human-readable durations without rounding away meaning", () => {
  const { formatExperienceDuration, formatYearsDuration } = mods.pres;
  assert.equal(formatExperienceDuration(15), "1 year and 3 months");
  assert.equal(formatExperienceDuration(36), "3 years");
  assert.equal(formatExperienceDuration(6), "6 months");
  assert.equal(formatExperienceDuration(30), "2 years and 6 months");
  assert.equal(formatExperienceDuration(0), "0 months");
  assert.equal(formatExperienceDuration(null), null);
  assert.equal(formatYearsDuration(1.5), "1 year and 6 months");
});

test("summarizeExperienceForModal produces accurate one-sentence summaries across states", () => {
  const { summarizeExperienceForModal } = mods.pres;

  assert.equal(
    summarizeExperienceForModal([]).summarySentence,
    "No experience requirement was specified for this target.",
  );

  const partial = summarizeExperienceForModal([
    {
      requiredMonths: 36,
      qualifyingMonths: 15,
      assessmentStatus: "PARTIAL",
      notes: "Partially meets minimum 36 month(s) requirement with 15 qualifying month(s).",
    },
  ]);
  assert.equal(
    partial.summarySentence,
    "You have 1 year and 3 months of experience counted towards the 3 years requested for this role.",
  );

  const unclear = summarizeExperienceForModal([
    {
      requiredMonths: 36,
      qualifyingMonths: null,
      assessmentStatus: "STUDENT_DATA_UNAVAILABLE",
      notes: "RELEVANCE_UNCLEAR",
      evidence: [
        { position: "Volunteer", experienceType: "VOLUNTEERING", countedMonths: 0, isExcluded: true },
      ],
    },
  ]);
  assert.equal(
    unclear.summarySentence,
    "Your recorded experience is not sufficient to confirm whether you meet this role's experience requirement.",
  );

  const noRecorded = summarizeExperienceForModal([
    {
      requiredMonths: 36,
      qualifyingMonths: null,
      assessmentStatus: "STUDENT_DATA_UNAVAILABLE",
      evidence: [],
    },
  ]);
  assert.equal(
    noRecorded.summarySentence,
    "No professional experience has been recorded in your profile; this role asks for at least 3 years.",
  );
});

test("presentExperienceRequirementForReport formats evidence records and hides internal enums", () => {
  const { presentExperienceRequirementForReport } = mods.pres;

  const rep = presentExperienceRequirementForReport({
    requiredMonths: 36,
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
      {
        position: "Final Year Research Project",
        experienceType: "ACADEMIC_PROJECT",
        countedMonths: 0,
        isExcluded: true,
        exclusionReason: "Academic project not counted as professional employment",
      },
    ],
  });

  assert.equal(rep.minimumDurationLabel, "At least 3 years required");
  assert.equal(rep.recordedDurationLabel, "1 year and 3 months counted");
  assert.equal(rep.relevanceLabel, null);
  assert.equal(rep.outcomeLabel, "Partially meets requirement");
  assert.doesNotMatch(rep.explanation, /month\(s\)|RELEVANCE_UNCLEAR|STUDENT_DATA_UNAVAILABLE/);
  assert.equal(rep.evidenceItems[0].durationText, "1 year and 3 months counted");
  assert.equal(rep.evidenceItems[1].typeLabel, "Academic project");
  assert.match(rep.evidenceItems[1].durationText, /Excluded — Academic project/);
});
