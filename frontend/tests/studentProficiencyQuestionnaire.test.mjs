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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-stage33-test-"));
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

  // Stub next/server, next/headers, and @/lib/auth for route handler tests
  const nextDir = path.join(tmpBuildDir, "node_modules", "next");
  fs.mkdirSync(nextDir, { recursive: true });
  fs.writeFileSync(
    path.join(nextDir, "server.js"),
    `module.exports = {
       NextRequest: Request,
       NextResponse: Response,
     };`,
  );
  fs.writeFileSync(
    path.join(nextDir, "headers.js"),
    `module.exports = {
       cookies: async () => ({
         get: (name) => (name === "session" && globalThis.__TEST_SESSION_TOKEN__ ? { value: globalThis.__TEST_SESSION_TOKEN__ } : undefined),
       }),
     };`,
  );

  const authOut = path.join(tmpBuildDir, "lib", "auth.js");
  fs.mkdirSync(path.dirname(authOut), { recursive: true });
  fs.writeFileSync(
    authOut,
    `module.exports = {
       SESSION_COOKIE: "session",
       getSessionToken: async () => globalThis.__TEST_SESSION_TOKEN__ || null,
       getSession: async () => globalThis.__TEST_SESSION_PAYLOAD__ || null,
       getCurrentUser: async () => globalThis.__TEST_SESSION_USER__ || null,
     };`,
  );

  const filesToCompile = [
    "lib/readinessApi.ts",
    "lib/reportGenerator.ts",
    "lib/profileApi.ts",
    "lib/assessmentPresentation.ts",
    "lib/studentProxy.ts",
    "app/api/profile/proficiency/route.ts",
    "app/api/readiness/student/analyses/route.ts",
    "components/student/ui.tsx",
    "components/skill-analysis/types.ts",
    "components/skill-analysis/ProficiencyQuestionnaireModal.tsx",
    "components/skill-analysis/ProgressAndMatches.tsx",
    "components/skill-analysis/RecentAnalysisHistory.tsx",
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
    readinessApi: cjsRequire("./lib/readinessApi.js"),
    profileApi: cjsRequire("./lib/profileApi.js"),
    studentProxy: cjsRequire("./lib/studentProxy.js"),
    profileProficiencyRoute: cjsRequire("./app/api/profile/proficiency/route.js"),
    studentAnalysesRoute: cjsRequire("./app/api/readiness/student/analyses/route.js"),
    questionnaire: cjsRequire("./components/skill-analysis/ProficiencyQuestionnaireModal.js"),
    progressAndMatches: cjsRequire("./components/skill-analysis/ProgressAndMatches.js"),
    recentHistory: cjsRequire("./components/skill-analysis/RecentAnalysisHistory.js"),
    resultModal: cjsRequire("./components/skill-analysis/CareerReadinessResultModal.js"),
    startPanel: cjsRequire("./components/skill-analysis/StartAnalysisPanel.js"),
  };
}

before(() => {
  compileModules();
});

after(() => {
  globalThis.fetch = originalFetch;
  delete globalThis.__TEST_SESSION_TOKEN__;
  delete globalThis.__TEST_SESSION_PAYLOAD__;
  delete globalThis.__TEST_SESSION_USER__;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("1. extractSkillsNeedingProficiency isolates missing/NOT_ASSESSED student skills without treating confidence as proficiency", () => {
  const { extractSkillsNeedingProficiency } = mods.questionnaire;
  const requirements = [
    { skill_id: "sk-python", standard_name: "Python" },
    { skill_id: "sk-sql", standard_name: "SQL" },
    { skill_id: "sk-docker", standard_name: "Docker" },
    { skill_id: "sk-k8s", standard_name: "Kubernetes" },
    { skill_id: "sk-python", standard_name: "Python" }, // duplicate req
    { skill_id: null, standard_name: "Unmapped Skill" },
  ];
  const studentSkills = [
    // High confidence, but NO proficiency -> MUST be requested
    { skill_id: "sk-python", name: "Python", proficiency_level: null, proficiency_source: null },
    // Explicit NOT_ASSESSED -> MUST be requested
    { skill_id: "sk-sql", name: "SQL", proficiency_level: null, proficiency_source: "NOT_ASSESSED" },
    // Already assessed -> MUST NOT be requested
    { skill_id: "sk-docker", name: "Docker", proficiency_level: "INTERMEDIATE", proficiency_source: "SELF_REPORTED" },
    // sk-k8s is NOT in studentSkills -> MUST NOT fabricate a proficiency claim
  ];

  const needed = extractSkillsNeedingProficiency(requirements, studentSkills);
  assert.deepEqual(
    needed.map((s) => s.skillId),
    ["sk-python", "sk-sql"],
  );

  // When authoritative C02 proficiency endpoint has Python saved, only SQL remains
  const remaining = extractSkillsNeedingProficiency(requirements, studentSkills, [
    { skill_id: "sk-python", proficiency_level: "ADVANCED", proficiency_source: "SELF_REPORTED" },
  ]);
  assert.deepEqual(
    remaining.map((s) => s.skillId),
    ["sk-sql"],
  );
});

test("2. buildProficiencyUpdatePayload maps ratings to SELF_REPORTED and skipped/unanswered to NOT_ASSESSED", () => {
  const { buildProficiencyUpdatePayload } = mods.questionnaire;
  const skills = [
    { skillId: "sk-1" },
    { skillId: "sk-2" },
    { skillId: "sk-3" },
    { skillId: "sk-4" },
    { skillId: "sk-5" },
  ];
  const payload = buildProficiencyUpdatePayload(skills, {
    "sk-1": "BEGINNER",
    "sk-2": "INTERMEDIATE",
    "sk-3": "ADVANCED",
    "sk-4": "SKIP",
    // sk-5 left unanswered -> partial submission treats unanswered as NOT_ASSESSED
  });

  assert.deepEqual(payload, [
    { skill_id: "sk-1", proficiency_level: "BEGINNER", proficiency_source: "SELF_REPORTED" },
    { skill_id: "sk-2", proficiency_level: "INTERMEDIATE", proficiency_source: "SELF_REPORTED" },
    { skill_id: "sk-3", proficiency_level: "ADVANCED", proficiency_source: "SELF_REPORTED" },
    { skill_id: "sk-4", proficiency_level: null, proficiency_source: "NOT_ASSESSED" },
    { skill_id: "sk-5", proficiency_level: null, proficiency_source: "NOT_ASSESSED" },
  ]);
});

test("3. studentProxy rejects missing session (401) and forwards Bearer token + pinned user_id", async () => {
  const { forwardStudentC02Request } = mods.studentProxy;

  const unauthRes = await forwardStudentC02Request("PUT", "/proficiency", {
    token: null,
    userId: "student-1",
  });
  assert.equal(unauthRes.status, 401);

  const calls = [];
  const okRes = await forwardStudentC02Request(
    "PUT",
    "/proficiency",
    {
      token: "jwt-abc",
      userId: "student-1",
      gatewayUrl: "http://gateway.test:8080",
      fetchImpl: async (url, init) => {
        calls.push({ url, init });
        return Response.json({ profile_id: "prof-v2", profile_version: "v2" }, { status: 200 });
      },
    },
    JSON.stringify({ skills: [] }),
  );
  assert.equal(okRes.status, 200);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "http://gateway.test:8080/api/v1/profile/users/student-1/proficiency");
  assert.equal(calls[0].init.headers.Authorization, "Bearer jwt-abc");
});

test("4. POST /api/readiness/student/analyses pins user_id to authenticated session and preserves user_skill_profile_id", async () => {
  const { POST } = mods.studentAnalysesRoute;
  globalThis.__TEST_SESSION_TOKEN__ = "jwt-student-9";
  globalThis.__TEST_SESSION_PAYLOAD__ = { sub: "student-9", role: "STUDENT" };
  globalThis.__TEST_SESSION_USER__ = { id: "student-9", role: "STUDENT" };

  const forwarded = [];
  globalThis.fetch = async (url, init) => {
    forwarded.push({ url, init });
    return Response.json({ analysis_id: "ana-99", status: "COMPLETED" }, { status: 201 });
  };

  const req = new Request("http://localhost/api/readiness/student/analyses", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      user_id: "spoofed-other-user",
      industry_profile_id: "ind-1",
      user_skill_profile_id: "prof-v2",
    }),
  });

  const res = await POST(req);
  assert.equal(res.status, 201);
  assert.equal(forwarded.length, 1);
  const sentBody = JSON.parse(forwarded[0].init.body);
  assert.equal(sentBody.user_id, "student-9");
  assert.equal(sentBody.industry_profile_id, "ind-1");
  assert.equal(sentBody.user_skill_profile_id, "prof-v2");
  assert.equal(forwarded[0].init.headers.Authorization, "Bearer jwt-student-9");
});

test("5. profileApi.saveProficiency & readinessApi student proxy calls handle success and validation errors", async () => {
  const { profileApi } = mods.profileApi;
  const { readinessApi, fetchDetailedAnalysisResult } = mods.readinessApi;

  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    if (url === "/api/profile/proficiency") {
      return Response.json(
        {
          user_id: "student-1",
          profile_id: "prof-v3",
          profile_version: "v3",
          previous_profile_version: "v2",
          version_created: true,
          updated_count: 1,
          skills: [
            {
              skill_id: "sk-python",
              skill_name: "Python",
              proficiency_level: "ADVANCED",
              proficiency_score: 0.9,
              proficiency_source: "SELF_REPORTED",
            },
          ],
        },
        { status: 200 },
      );
    }
    if (url === "/api/readiness/student/analyses" && init?.method === "POST") {
      return Response.json(
        {
          analysisId: "ana-new",
          userId: "student-1",
          industryProfileId: "vac-1",
          userSkillProfileId: "prof-v3",
          status: "COMPLETED",
          readinessScore: 0.82,
          readinessBand: "HIGH",
        },
        { status: 201 },
      );
    }
    if (url === "/api/readiness/student/analyses/ana-new") {
      return Response.json({
        analysis_id: "ana-new",
        user_id: "student-1",
        industry_profile_id: "vac-1",
        profile_type: "VACANCY",
        status: "COMPLETED",
        readiness_percentage: 82,
        readiness_band: "HIGH",
        started_at: "2026-12-13T10:00:00Z",
        completed_at: "2026-12-13T10:01:00Z",
        matched_skills: [],
        gap_skills: [],
        unassessed_skills: [],
      });
    }
    if (url === "/api/readiness/student/analyses/ana-new/report") {
      return Response.json({ readinessSummary: { readinessScore: 82 } });
    }
    throw new Error(`Unexpected URL: ${url}`);
  };

  const saved = await profileApi.saveProficiency([
    { skill_id: "sk-python", proficiency_level: "ADVANCED", proficiency_source: "SELF_REPORTED" },
  ]);
  assert.equal(saved.profile_id, "prof-v3");
  assert.equal(saved.profile_version, "v3");

  const created = await readinessApi.createStudentAnalysis({
    industry_profile_id: "vac-1",
    user_skill_profile_id: saved.profile_id,
  });
  assert.equal(created.analysisId, "ana-new");

  const detail = await fetchDetailedAnalysisResult("ana-new", { useStudentProxy: true });
  assert.equal(detail.analysisId, "ana-new");
  assert.equal(detail.readinessScore, 82);
  assert.equal(detail.profileType, "VACANCY");
  assert.equal(detail.analysisDate, "2026-12-13T10:01:00Z");

  // Validation error test
  globalThis.fetch = async () =>
    Response.json({ detail: "Invalid proficiency payload." }, { status: 422 });
  await assert.rejects(
    () =>
      profileApi.saveProficiency([
        { skill_id: "sk-unknown", proficiency_level: "BEGINNER", proficiency_source: "SELF_REPORTED" },
      ]),
    /Invalid proficiency payload/,
  );
});

test("6. ProficiencyQuestionnaireModal renders VACANCY/ROLE badge, options, disclaimer, and error state", () => {
  const { ProficiencyQuestionnaireModal } = mods.questionnaire;
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(ProficiencyQuestionnaireModal, {
      isOpen: true,
      targetLabel: "Backend Engineer — Acme Corp",
      targetType: "VACANCY",
      skills: [
        {
          skillId: "sk-python",
          skillName: "Python",
          existingProficiencyLevel: null,
          existingProficiencySource: "NOT_ASSESSED",
        },
      ],
      submitting: false,
      errorMessage: "Profile version conflict detected.",
      onClose: () => {},
      onSubmit: () => {},
      onSkipAll: () => {},
    }),
  );

  assert.match(html, /Self-Reported Proficiency Check/);
  assert.match(html, /Vacancy/);
  assert.match(html, /Python/);
  assert.match(html, /How would you describe your experience working with Python\?/);
  assert.match(html, /Tutorial-guided practice/);
  assert.match(html, /Building applications or features/);
  assert.match(html, /Complex engineering decisions/);
  assert.match(html, /Have not used this skill/);
  assert.match(html, /Not sure \/ cannot assess/);
  assert.match(html, /self-reported/);
  assert.match(html, /Profile version conflict detected/);
});

test("7. ProgressAndMatches removes fake bars and shows honest empty state or real completed history", () => {
  const { ProgressAndMatches } = mods.progressAndMatches;

  const emptyHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(ProgressAndMatches, {
      items: [],
      loading: false,
    }),
  );
  assert.match(emptyHtml, /No completed role analyses yet/);
  assert.match(emptyHtml, /No evaluated targets yet/);
  assert.doesNotMatch(emptyHtml, /COMING SOON/);

  const populatedHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(ProgressAndMatches, {
      items: [
        {
          analysis_id: "ana-1",
          user_id: "u-1",
          industry_profile_id: "ind-1",
          role_name: "Cloud Engineer",
          career_level: "JUNIOR",
          status: "COMPLETED",
          readiness_percentage: 74,
          readiness_band: "MODERATE",
          created_at: "2026-12-10T10:00:00Z",
        },
      ],
      loading: false,
    }),
  );
  assert.match(populatedHtml, /Cloud Engineer/);
  assert.match(populatedHtml, /74%/);
});

test("8. StartAnalysisPanel separates ROLE target selector from Explore Job Market vacancy CTA", () => {
  const { StartAnalysisPanel } = mods.startPanel;
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(StartAnalysisPanel, {
      userId: "student-1",
      studentName: "Ayesha",
    }),
  );
  assert.match(html, /Start Career Role Analysis/);
  assert.match(html, /Analysing a specific/);
  assert.match(html, /Explore Job Market/);
  assert.match(html, /href="\/jobs"/);
  assert.doesNotMatch(html, /1\. Domain/);
  assert.doesNotMatch(html, /Job Ad \(0\)/);
  assert.match(html, /Preview &amp; Analyze Readiness/);
});

test("9. GET /api/profile/proficiency and profileApi.getAuthenticatedProficiency load persisted C02 proficiencies", async () => {
  const { GET } = mods.profileProficiencyRoute;
  const { profileApi } = mods.profileApi;

  // Unauthenticated GET returns 401
  delete globalThis.__TEST_SESSION_TOKEN__;
  delete globalThis.__TEST_SESSION_USER__;
  const unauthRes = await GET();
  assert.equal(unauthRes.status, 401);

  // Authenticated GET forwards Bearer token to C02 /users/{session_user}/proficiency
  globalThis.__TEST_SESSION_TOKEN__ = "jwt-student-5";
  globalThis.__TEST_SESSION_USER__ = { id: "student-5", role: "STUDENT" };
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, init });
    return Response.json({
      user_id: "student-5",
      profile_id: "prof-v4",
      profile_version: "v4",
      skills: [
        {
          skill_id: "sk-python",
          standard_name: "Python",
          proficiency_level: "INTERMEDIATE",
          proficiency_score: 0.6667,
          proficiency_source: "SELF_REPORTED",
          evidence_confidence: 0.9,
        },
      ],
    });
  };

  const proxyRes = await GET();
  assert.equal(proxyRes.status, 200);
  assert.equal(calls[0].url, "http://localhost:8080/api/v1/profile/users/student-5/proficiency");
  assert.equal(calls[0].init.headers.Authorization, "Bearer jwt-student-5");

  // Client helper returns null on 404 and parsed response on 200
  globalThis.fetch = async () => Response.json({ detail: "Not found" }, { status: 404 });
  assert.equal(await profileApi.getAuthenticatedProficiency(), null);

  globalThis.fetch = async () =>
    Response.json({
      user_id: "student-5",
      profile_id: "prof-v4",
      profile_version: "v4",
      skills: [
        {
          skill_id: "sk-python",
          proficiency_level: "INTERMEDIATE",
          proficiency_source: "SELF_REPORTED",
        },
      ],
    });
  const loaded = await profileApi.getAuthenticatedProficiency();
  assert.equal(loaded.profile_id, "prof-v4");
  assert.equal(loaded.skills[0].proficiency_level, "INTERMEDIATE");
});

test("10. RecentAnalysisHistory renders ROLE/VACANCY badges, persisted scores, and empty/error states", () => {
  const { RecentAnalysisHistory } = mods.recentHistory;

  const emptyHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(RecentAnalysisHistory, {
      items: [],
      loading: false,
    }),
  );
  assert.match(emptyHtml, /No matching analyses found/);

  const errorHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(RecentAnalysisHistory, {
      items: [],
      loading: false,
      error: "Readiness Engine unavailable (503)",
    }),
  );
  assert.match(errorHtml, /Readiness Engine unavailable/);

  const listHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(RecentAnalysisHistory, {
      items: [
        {
          analysis_id: "ana-vac-1",
          user_id: "u-1",
          industry_profile_id: "vac-1",
          role_name: "DevOps Vacancy",
          profile_type: "VACANCY",
          career_level: "JUNIOR",
          status: "COMPLETED",
          readiness_percentage: 78,
          created_at: "2026-12-13T10:00:00Z",
        },
      ],
      loading: false,
    }),
  );
  assert.match(listHtml, /DevOps Vacancy/);
  assert.match(listHtml, /Vacancy/);
  assert.match(listHtml, /78%/);
});

test("11. CareerReadinessResultContent renders Skill Readiness, ROLE/VACANCY badge, education, experience evidence, and empty states", () => {
  const { CareerReadinessResultContent } = mods.resultModal;

  const fullHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(CareerReadinessResultContent, {
      data: {
        analysisId: "ana-edu-exp",
        roleId: "RL-000003",
        roleName: "Backend Engineer Vacancy",
        profileType: "VACANCY",
        careerLevel: "Junior",
        analysisDate: "2026-12-13T10:00:00Z",
        status: "COMPLETED",
        readinessScore: 76,
        tier: "MODERATE",
        explanation: "Good core match.",
        totalRequirements: 2,
        assessableRequirements: 2,
        satisfiedCount: 1,
        partialCount: 0,
        deficientCount: 0,
        missingCount: 1,
        unassessedCount: 0,
        matchedCount: 1,
        skills: [
          {
            id: "s-1",
            requiredSkillName: "Python",
            matchedSkillName: "Python",
            resultStatus: "MATCHED",
            userProficiency: "INTERMEDIATE",
            requiredProficiency: "ADVANCED",
            evidenceConfidence: 0.9,
          },
          {
            id: "s-2",
            requiredSkillName: "Kubernetes",
            resultStatus: "MISSING",
            requiredProficiency: "BEGINNER",
          },
        ],
        prioritySkills: [],
        educationResults: [
          {
            id: "edu-1",
            educationRequirementId: "req-edu-1",
            requiredQualificationLevel: "BACHELOR",
            acceptedFields: ["Computer Science"],
            completionRequirement: "COMPLETED",
            isMandatory: true,
            studentQualificationLevel: "BACHELOR",
            studentFieldOfStudy: "Computer Science",
            studentCompletionStatus: "COMPLETED",
            assessmentStatus: "MET",
            qualificationMatch: true,
            fieldMatch: true,
            completionMatch: true,
            notes: "Meets SLQF level 6 requirement.",
          },
        ],
        experienceResults: [
          {
            id: "exp-1",
            experienceRequirementId: "req-exp-1",
            minimumYears: 1,
            requiredMonths: 12,
            qualifyingMonths: 14,
            relevantExperienceRequired: true,
            acceptedExperienceTypes: ["FULL_TIME"],
            experienceTypeMatch: true,
            relevanceMatch: true,
            assessmentStatus: "MET",
            notes: "14 qualifying months after overlap deduplication.",
            countedRecords: 1,
            excludedRecords: 1,
            evidence: [
              {
                id: "ev-1",
                userExperienceId: "uexp-1",
                position: "Junior Backend Engineer",
                experienceType: "FULL_TIME",
                countedMonths: 14,
                isExcluded: false,
              },
              {
                id: "ev-2",
                userExperienceId: "uexp-2",
                position: "Retail Assistant",
                experienceType: "PART_TIME",
                countedMonths: 0,
                isExcluded: true,
                exclusionReason: "unrelated role",
              },
            ],
          },
        ],
      },
      onClose: () => {},
    }),
  );

  const cleanFullHtml = fullHtml.replace(/<!-- -->/g, "");
  assert.match(cleanFullHtml, /76%/);
  assert.match(cleanFullHtml, /Skill Readiness/);
  assert.match(cleanFullHtml, /Vacancy/);
  assert.match(cleanFullHtml, /Education Assessment/);
  assert.match(cleanFullHtml, /Meets requirement/);
  assert.match(cleanFullHtml, /Your qualification in Computer Science meets the education requirement/);
  assert.match(cleanFullHtml, /Experience Assessment/);
  assert.match(cleanFullHtml, /1 year and 2 months of relevant experience meeting the 1 year requested/);
  assert.match(cleanFullHtml, /View Report/);
  assert.match(cleanFullHtml, /Download PDF/);

  const emptyHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(CareerReadinessResultContent, {
      data: {
        analysisId: "ana-empty",
        roleId: "RL-000001",
        roleName: "Intern Role",
        profileType: "ROLE",
        careerLevel: "Intern",
        status: "COMPLETED",
        readinessScore: 100,
        tier: "HIGH",
        explanation: "All skills matched.",
        totalRequirements: 1,
        assessableRequirements: 1,
        satisfiedCount: 1,
        partialCount: 0,
        deficientCount: 0,
        missingCount: 0,
        unassessedCount: 0,
        matchedCount: 1,
        skills: [],
        prioritySkills: [],
        educationResults: [],
        experienceResults: [],
      },
      onClose: () => {},
    }),
  );

  assert.match(emptyHtml, /No education requirement was specified for this target/);
  assert.match(emptyHtml, /No experience requirement was specified for this target/);
});

test("12. Experience-oriented questionnaire rubric maps every option cleanly and preserves verified evidence", () => {
  const {
    buildProficiencyUpdatePayload,
    buildQuestionnaireQuestionPrompt,
    buildQuestionnaireSnapshot,
    extractSkillsNeedingProficiency,
  } = mods.questionnaire;

  assert.equal(
    buildQuestionnaireQuestionPrompt("React"),
    "How would you describe your experience working with React?",
  );

  // Independently assessed (ASSESSMENT / INFERRED) skills are NEVER prompted or overwritten
  const needing = extractSkillsNeedingProficiency(
    [
      { skill_id: "SK-1", standard_name: "React" },
      { skill_id: "SK-2", standard_name: "Python" },
      { skill_id: "SK-3", standard_name: "Docker" },
      { skill_id: "SK-4", standard_name: "SQL" },
      { skill_id: "SK-5", standard_name: "Git" },
      { skill_id: "SK-6", standard_name: "AWS" },
      { skill_id: "SK-ASSESSED", standard_name: "Java" },
    ],
    [
      { skill_id: "SK-1", name: "React", proficiency_level: null, proficiency_source: null },
      { skill_id: "SK-2", name: "Python", proficiency_level: null, proficiency_source: null },
      { skill_id: "SK-3", name: "Docker", proficiency_level: null, proficiency_source: null },
      { skill_id: "SK-4", name: "SQL", proficiency_level: null, proficiency_source: null },
      { skill_id: "SK-5", name: "Git", proficiency_level: null, proficiency_source: null },
      { skill_id: "SK-6", name: "AWS", proficiency_level: null, proficiency_source: null },
      { skill_id: "SK-ASSESSED", name: "Java", proficiency_level: "INTERMEDIATE", proficiency_source: "ASSESSMENT" },
    ],
  );
  assert.equal(needing.some((s) => s.skillId === "SK-ASSESSED"), false);

  const answers = {
    "SK-1": "TUTORIAL_GUIDED",
    "SK-2": "INDEPENDENT_SMALL",
    "SK-3": "INTEGRATED_APPS",
    "SK-4": "COMPLEX_ENGINEERING",
    "SK-5": "NOT_USED",
    "SK-6": "NOT_SURE",
  };
  const payload = buildProficiencyUpdatePayload(needing, answers);
  const byId = Object.fromEntries(payload.map((p) => [p.skill_id, p]));

  assert.deepEqual(byId["SK-1"], { skill_id: "SK-1", proficiency_level: "BEGINNER", proficiency_source: "SELF_REPORTED" });
  assert.deepEqual(byId["SK-2"], { skill_id: "SK-2", proficiency_level: "BEGINNER", proficiency_source: "SELF_REPORTED" });
  assert.deepEqual(byId["SK-3"], { skill_id: "SK-3", proficiency_level: "INTERMEDIATE", proficiency_source: "SELF_REPORTED" });
  assert.deepEqual(byId["SK-4"], { skill_id: "SK-4", proficiency_level: "ADVANCED", proficiency_source: "SELF_REPORTED" });
  assert.deepEqual(byId["SK-5"], { skill_id: "SK-5", proficiency_level: null, proficiency_source: "NOT_ASSESSED" });
  assert.deepEqual(byId["SK-6"], { skill_id: "SK-6", proficiency_level: null, proficiency_source: "NOT_ASSESSED" });

  // Snapshot preserves distinction between NOT_USED and NOT_SURE
  const snapshot = buildQuestionnaireSnapshot(needing, answers);
  const snapById = Object.fromEntries(snapshot.map((s) => [s.skill_id, s]));
  assert.equal(snapById["SK-5"].selected_option_id, "NOT_USED");
  assert.equal(snapById["SK-6"].selected_option_id, "NOT_SURE");
});

test("13. filterRequirementsForQuestionnaire scopes ROLE to core requirements and preserves all VACANCY requirements", () => {
  const { filterRequirementsForQuestionnaire } = mods.questionnaire;
  const reqs = [
    { id: "r1", skill_id: "SK-1", standard_name: "Python" },
    { id: "r2", skill_id: "SK-2", standard_name: "Docker" },
    { id: "r3", skill_id: "SK-3", standard_name: "Legacy" },
  ];

  const roleFiltered = filterRequirementsForQuestionnaire(reqs, "ROLE", ["r1", "r2"]);
  assert.deepEqual(roleFiltered.map((r) => r.id), ["r1", "r2"]);

  const vacFiltered = filterRequirementsForQuestionnaire(reqs, "VACANCY", ["r1"]);
  assert.deepEqual(vacFiltered.map((r) => r.id), ["r1", "r2", "r3"]);
});
