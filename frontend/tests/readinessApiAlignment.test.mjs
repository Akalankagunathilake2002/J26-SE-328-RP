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
const originalFetch = globalThis.fetch;

// Transpile TypeScript source modules into a temporary CommonJS folder for Node test execution
function compileModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "readiness-phase4a-test-"));
  fs.writeFileSync(path.join(tmpBuildDir, "package.json"), JSON.stringify({ type: "commonjs" }));

  for (const relFile of ["lib/profileApi.ts", "lib/assessmentPresentation.ts", "lib/readinessApi.ts", "lib/reportGenerator.ts", "lib/readinessSyncProxy.ts"]) {
    const absInput = path.join(SRC_DIR, relFile);
    const sourceText = fs.readFileSync(absInput, "utf8");
    const result = ts.transpileModule(sourceText, {
      fileName: absInput,
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        moduleResolution: ts.ModuleResolutionKind.Node10,
        target: ts.ScriptTarget.ES2020,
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
    readinessApiModule: cjsRequire("./lib/readinessApi.js"),
    reportGeneratorModule: cjsRequire("./lib/reportGenerator.js"),
    readinessSyncProxyModule: cjsRequire("./lib/readinessSyncProxy.js"),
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

test("1. getIndustryProfiles queries PUBLISHED status and preserves v1.2 metadata fields", async () => {
  const { readinessApi } = mods.readinessApiModule;
  const calls = [];
  globalThis.fetch = async (url) => {
    calls.push(String(url));
    return Response.json([
      {
        industry_profile_id: "11111111-1111-1111-1111-111111111111",
        id: "11111111-1111-1111-1111-111111111111",
        role_id: "RL-000003",
        role_name: "Software Engineer",
        career_level: "JUNIOR",
        domain_id: "DOM-IT",
        domain_name: null,
        domain: "Information Technology",
        primary_observed_title: "Software Engineer",
        profile_version: "1.2",
        profile_status: "PUBLISHED",
      },
    ]);
  };

  const profiles = await readinessApi.getIndustryProfiles({ status: "PUBLISHED", latest_only: true });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].includes("/readiness/industry-profiles?"), true);
  assert.equal(calls[0].includes("status=PUBLISHED"), true);
  assert.equal(calls[0].includes("latest_only=true"), true);
  assert.equal(profiles[0].profile_status, "PUBLISHED");
  assert.equal(profiles[0].domain_name, null);
  assert.equal(profiles[0].domain, "Information Technology");
});

test("2. createAnalysis parses C04 0-1 scores and requiredProficiencyLevel without double conversion", async () => {
  const { readinessApi, normalizeUnitScoreToPercentage, formatReadinessPercentage } = mods.readinessApiModule;
  globalThis.fetch = async (url, init) => {
    assert.equal(String(url).endsWith("/readiness/analyses"), true);
    assert.equal(init.method, "POST");
    return Response.json(
      {
        analysisId: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        user_id: "22222222-2222-2222-2222-222222222222",
        roleId: "RL-000003",
        roleName: "Software Engineer",
        readinessScore: 0.745,
        baselineReadinessScore: 0.6,
        prioritySkills: [
          {
            skillId: "SK-000088",
            skillName: "Docker",
            priorityRank: 1,
            learningPriority: 0.42,
            gap: 0.8,
            requiredProficiencyLevel: "INTERMEDIATE",
          },
          {
            skillId: "SK-000099",
            skillName: "Kubernetes",
            priorityRank: 2,
            learningPriority: 0.25,
            gap: 0.5,
            requiredProficiencyLevel: null,
          },
        ],
      },
      { status: 201 },
    );
  };

  const created = await readinessApi.createAnalysis({
    user_id: "22222222-2222-2222-2222-222222222222",
    industry_profile_id: "11111111-1111-1111-1111-111111111111",
  });
  assert.equal(created.readinessScore, 0.745);
  assert.equal(created.baselineReadinessScore, 0.6);
  assert.equal(created.prioritySkills[0].requiredProficiencyLevel, "INTERMEDIATE");
  assert.equal(created.prioritySkills[1].requiredProficiencyLevel, null);
  assert.equal(normalizeUnitScoreToPercentage(created.readinessScore), 74.5);
  assert.equal(formatReadinessPercentage(normalizeUnitScoreToPercentage(created.readinessScore)), "75%");
});

test("3. HTTP 422 NO_ASSESSABLE_REQUIREMENTS throws structured ReadinessApiError without zero score", async () => {
  const { readinessApi, ReadinessApiError } = mods.readinessApiModule;
  globalThis.fetch = async () =>
    Response.json(
      {
        detail: {
          error_code: "NO_ASSESSABLE_REQUIREMENTS",
          message: "No assessable industry requirements found for readiness scoring.",
          analysis_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
          status: "FAILED",
          readiness_percentage: null,
        },
      },
      { status: 422 },
    );

  await assert.rejects(
    () => readinessApi.createAnalysis({ user_id: "u1", industry_profile_id: "p1" }),
    (err) => {
      assert.equal(err instanceof ReadinessApiError, true);
      assert.equal(err.statusCode, 422);
      assert.equal(err.errorCode, "NO_ASSESSABLE_REQUIREMENTS");
      assert.equal(err.analysisId, "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb");
      assert.equal(err.analysisStatus, "FAILED");
      assert.equal(err.readinessPercentage, null);
      assert.equal(err.isNoAssessableRequirements(), true);
      return true;
    },
  );
});

test("4. HTTP 400 and network errors throw ReadinessApiError with clear diagnostics", async () => {
  const { readinessApi, ReadinessApiError } = mods.readinessApiModule;
  globalThis.fetch = async () =>
    Response.json(
      { detail: "No active student skill profile snapshot found for user." },
      { status: 400 },
    );

  await assert.rejects(
    () => readinessApi.createAnalysis({ user_id: "u1", industry_profile_id: "p1" }),
    (err) => {
      assert.equal(err instanceof ReadinessApiError, true);
      assert.equal(err.statusCode, 400);
      assert.equal(err.isNoAssessableRequirements(), false);
      assert.equal(err.message.includes("No active student skill profile snapshot"), true);
      return true;
    },
  );

  globalThis.fetch = async () => {
    throw new TypeError("fetch failed");
  };

  await assert.rejects(
    () => readinessApi.listAnalyses({ user_id: "u1" }),
    (err) => {
      assert.equal(err instanceof ReadinessApiError, true);
      assert.equal(err.statusCode, 0);
      assert.equal(err.errorCode, "NETWORK_ERROR");
      return true;
    },
  );
});

test("5. listAnalyses and history helpers preserve 0-100 scores and null failed/processing statuses", async () => {
  const { readinessApi, extractHistoryReadinessPercentage, extractHistoryBaselinePercentage } =
    mods.readinessApiModule;

  globalThis.fetch = async () =>
    Response.json({
      items: [
        {
          analysis_id: "a1",
          analysisId: "a1",
          user_id: "u1",
          user_skill_profile_id: "usp1",
          industry_profile_id: "ip1",
          ssks_knowledge_version: "2026.12",
          role_id: "RL-1",
          roleId: "RL-1",
          role_name: "Software Engineer",
          roleName: "Software Engineer",
          profile_type: "ROLE",
          career_level: "JUNIOR",
          matching_method: "RELATIONSHIP_AWARE",
          scoring_config_version: "1.0",
          readiness_percentage: 78.4,
          readinessScore: 78.4,
          baseline_readiness_percentage: 61.2,
          baselineReadinessScore: 61.2,
          status: "COMPLETED",
          failure_code: null,
          failure_message: null,
          started_at: "2026-12-05T10:00:00Z",
          createdAt: "2026-12-05T10:00:00Z",
          completed_at: "2026-12-05T10:00:02Z",
          completedAt: "2026-12-05T10:00:02Z",
        },
        {
          analysis_id: "a2",
          analysisId: "a2",
          user_id: "u1",
          user_skill_profile_id: "usp1",
          industry_profile_id: "ip2",
          ssks_knowledge_version: "2026.12",
          role_id: "RL-2",
          roleId: "RL-2",
          role_name: "Unmapped Role",
          roleName: "Unmapped Role",
          profile_type: "VACANCY",
          career_level: "MID_LEVEL",
          matching_method: "RELATIONSHIP_AWARE",
          scoring_config_version: "1.0",
          readiness_percentage: null,
          readinessScore: null,
          baseline_readiness_percentage: null,
          baselineReadinessScore: null,
          status: "FAILED",
          failure_code: "NO_ASSESSABLE_REQUIREMENTS",
          failure_message: "No assessable requirements",
          started_at: "2026-12-05T09:00:00Z",
          createdAt: "2026-12-05T09:00:00Z",
          completed_at: "2026-12-05T09:00:01Z",
          completedAt: "2026-12-05T09:00:01Z",
        },
        {
          analysis_id: "a3",
          analysisId: "a3",
          user_id: "u1",
          user_skill_profile_id: "usp1",
          industry_profile_id: "ip3",
          ssks_knowledge_version: "2026.12",
          role_id: "RL-3",
          roleId: "RL-3",
          role_name: "Data Analyst",
          roleName: "Data Analyst",
          profile_type: "ROLE",
          career_level: "JUNIOR",
          matching_method: "RELATIONSHIP_AWARE",
          scoring_config_version: "1.0",
          readiness_percentage: null,
          readinessScore: null,
          baseline_readiness_percentage: null,
          baselineReadinessScore: null,
          status: "PROCESSING",
          failure_code: null,
          failure_message: null,
          started_at: "2026-12-05T08:00:00Z",
          createdAt: "2026-12-05T08:00:00Z",
          completed_at: null,
          completedAt: null,
        },
      ],
      total: 3,
      limit: 10,
      offset: 0,
    });

  const history = await readinessApi.listAnalyses({ user_id: "u1" });
  assert.equal(history.total, 3);
  assert.equal(extractHistoryReadinessPercentage(history.items[0]), 78.4);
  assert.equal(extractHistoryBaselinePercentage(history.items[0]), 61.2);
  assert.equal(extractHistoryReadinessPercentage(history.items[1]), null);
  assert.equal(history.items[1].failure_code, "NO_ASSESSABLE_REQUIREMENTS");
  assert.equal(history.items[2].status, "PROCESSING");
  assert.equal(extractHistoryReadinessPercentage(history.items[2]), null);
});

test("6, 8, 9, 10. fetchDetailedAnalysisResult maps v1.2 detail/report fields, UNASSESSED isolation, and nullable proficiencies", async () => {
  const { fetchDetailedAnalysisResult } = mods.readinessApiModule;
  globalThis.fetch = async (url) => {
    const strUrl = String(url);
    if (strUrl.endsWith("/report")) {
      return Response.json({
        analysisId: "ana-v12",
        user_id: "u1",
        roleId: "RL-000003",
        roleName: "Cloud Engineer",
        status: "COMPLETED",
        startedAt: "2026-12-05T10:00:00Z",
        completedAt: "2026-12-05T10:00:05Z",
        reportVersion: "1.0",
        generatedAt: "2026-12-05T10:00:05Z",
        readinessSummary: {
          readinessScore: 76.25,
          tier: "Moderate Readiness",
          interpretation: "Strong core coverage with one gap.",
          totalRequirements: 4,
          assessableRequirements: 3,
          satisfiedCount: 1,
          partialCount: 1,
          deficientCount: 0,
          missingCount: 1,
          unassessedCount: 1,
          summaryText: "Evaluated 3 assessable requirement(s) and excluded 1 unassessed requirement.",
        },
        skillExplanations: [
          {
            industryRequirementId: "req-1",
            skillName: "Python",
            matchedSkillName: "Python 3",
            matchType: "EXACT",
            relationshipId: null,
            relationshipType: null,
            relationshipDirection: null,
            relationshipCoefficient: null,
            matchedViaAlias: true,
            coverageCredit: 1.0,
            requiredProficiency: null,
            userProficiency: "ADVANCED",
            evidenceConfidence: 1.0,
            industryWeight: 0.4,
            satisfaction: 1.0,
            gap: 0.0,
            resultStatus: "MATCHED",
            readinessContribution: 40.0,
            maxPotentialContribution: 40.0,
            explanation: "Matched via verified alias.",
            contributionExplanation: "Full contribution.",
          },
          {
            industryRequirementId: "req-2",
            skillName: "Cloud Computing",
            matchedSkillName: "AWS",
            matchType: "PARTIAL_RELATIONSHIP",
            relationshipId: "rel-1",
            relationshipType: "SPECIALIZES",
            relationshipDirection: "OUTBOUND",
            relationshipCoefficient: 0.7,
            matchedViaAlias: false,
            coverageCredit: 0.7,
            requiredProficiency: "INTERMEDIATE",
            userProficiency: "INTERMEDIATE",
            evidenceConfidence: 0.9,
            industryWeight: 0.35,
            satisfaction: 0.63,
            gap: 0.37,
            resultStatus: "PARTIALLY_COVERED",
            readinessContribution: 22.05,
            maxPotentialContribution: 35.0,
            explanation: "Covered via AWS specialization.",
            contributionExplanation: "Partial relationship contribution.",
          },
          {
            industryRequirementId: "req-3",
            skillName: "Terraform",
            matchedSkillName: null,
            matchType: "NONE",
            relationshipId: null,
            relationshipType: null,
            relationshipDirection: null,
            relationshipCoefficient: null,
            matchedViaAlias: false,
            coverageCredit: 0.0,
            requiredProficiency: null,
            userProficiency: null,
            evidenceConfidence: null,
            industryWeight: 0.25,
            satisfaction: 0.0,
            gap: 1.0,
            resultStatus: "MISSING",
            readinessContribution: 0.0,
            maxPotentialContribution: 25.0,
            explanation: "No Terraform evidence.",
            contributionExplanation: "Zero contribution.",
          },
          {
            industryRequirementId: "req-4",
            skillName: "Legacy Telemetry",
            matchedSkillName: null,
            matchType: "UNASSESSED",
            relationshipId: null,
            relationshipType: null,
            relationshipDirection: null,
            relationshipCoefficient: null,
            matchedViaAlias: false,
            coverageCredit: 0.0,
            requiredProficiency: null,
            userProficiency: null,
            evidenceConfidence: null,
            industryWeight: 0.1,
            satisfaction: null,
            gap: null,
            resultStatus: "UNASSESSED",
            readinessContribution: null,
            maxPotentialContribution: null,
            explanation: "Excluded from scoring due to unassessable requirement.",
            contributionExplanation: "Not included in denominator.",
          },
        ],
        priorityExplanations: [
          {
            skillId: "SK-000300",
            skillName: "Terraform",
            priorityRank: 1,
            learningPriority: 0.25,
            gap: 1.0,
            requiredProficiency: null,
            userProficiency: null,
            demandWeight: 0.25,
            explanation: "High demand weight and full capability gap.",
          },
        ],
        relationshipExplanations: [
          {
            relationshipId: "rel-1",
            relationshipType: "SPECIALIZES",
            relationshipDirection: "OUTBOUND",
            relationshipCoefficient: 0.7,
            requiredSkillName: "Cloud Computing",
            matchedSkillName: "AWS",
            coverageCredit: 0.7,
            explanation: "AWS specializes Cloud Computing.",
          },
        ],
      });
    }

    return Response.json({
      analysis_id: "ana-v12",
      user_id: "u1",
      user_skill_profile_id: "usp1",
      industry_profile_id: "ip1",
      ssks_knowledge_version: "2026.12",
      role_id: "RL-000003",
      role_name: "Cloud Engineer",
      profile_type: "ROLE",
      career_level: "JUNIOR",
      matching_method: "RELATIONSHIP_AWARE",
      scoring_config_version: "1.0",
      readiness_percentage: 76.25,
      baseline_readiness_percentage: 55.0,
      total_demand_weight: 1.0,
      status: "COMPLETED",
      started_at: "2026-12-05T10:00:00Z",
      completed_at: "2026-12-05T10:00:05Z",
      failure_code: null,
      failure_message: null,
      skill_results: [
        {
          id: "sr-1",
          industry_requirement_id: "req-1",
          user_skill_profile_skill_id: "usps-1",
          required_skill_name: "Python",
          matched_skill_name: "Python 3",
          match_type: "EXACT",
          relationship_id: null,
          relationship_type: null,
          relationship_direction: null,
          relationship_coefficient: null,
          industry_weight: 0.4,
          required_proficiency_level: null,
          required_proficiency_score: null,
          user_proficiency_level: "ADVANCED",
          user_proficiency_score: 0.9,
          proficiency_source: "ASSESSMENT",
          coverage_coefficient: 1.0,
          proficiency_alignment: 1.0,
          evidence_confidence: 1.0,
          capability_coverage: 1.0,
          readiness_satisfaction: 1.0,
          gap: 0.0,
          weighted_contribution: 0.4,
          result_status: "MATCHED",
        },
        {
          id: "sr-2",
          industry_requirement_id: "req-2",
          user_skill_profile_skill_id: "usps-2",
          required_skill_name: "Cloud Computing",
          matched_skill_name: "AWS",
          match_type: "PARTIAL_RELATIONSHIP",
          relationship_id: "rel-1",
          relationship_type: "SPECIALIZES",
          relationship_direction: "OUTBOUND",
          relationship_coefficient: 0.7,
          industry_weight: 0.35,
          required_proficiency_level: "INTERMEDIATE",
          required_proficiency_score: 0.6,
          user_proficiency_level: "INTERMEDIATE",
          user_proficiency_score: 0.6,
          proficiency_source: "EVIDENCE",
          coverage_coefficient: 0.7,
          proficiency_alignment: 1.0,
          evidence_confidence: 0.9,
          capability_coverage: 0.7,
          readiness_satisfaction: 0.63,
          gap: 0.37,
          weighted_contribution: 0.2205,
          result_status: "PARTIALLY_COVERED",
        },
        {
          id: "sr-3",
          industry_requirement_id: "req-3",
          user_skill_profile_skill_id: null,
          required_skill_name: "Terraform",
          matched_skill_name: null,
          match_type: "NONE",
          relationship_id: null,
          relationship_type: null,
          relationship_direction: null,
          relationship_coefficient: null,
          industry_weight: 0.25,
          required_proficiency_level: null,
          required_proficiency_score: null,
          user_proficiency_level: null,
          user_proficiency_score: null,
          proficiency_source: null,
          coverage_coefficient: 0.0,
          proficiency_alignment: 0.0,
          evidence_confidence: null,
          capability_coverage: 0.0,
          readiness_satisfaction: 0.0,
          gap: 1.0,
          weighted_contribution: 0.0,
          result_status: "MISSING",
        },
        {
          id: "sr-4",
          industry_requirement_id: "req-4",
          user_skill_profile_skill_id: null,
          required_skill_name: "Legacy Telemetry",
          matched_skill_name: null,
          match_type: "UNASSESSED",
          relationship_id: null,
          relationship_type: null,
          relationship_direction: null,
          relationship_coefficient: null,
          industry_weight: 0.1,
          required_proficiency_level: null,
          required_proficiency_score: null,
          user_proficiency_level: null,
          user_proficiency_score: null,
          proficiency_source: null,
          coverage_coefficient: null,
          proficiency_alignment: null,
          evidence_confidence: null,
          capability_coverage: null,
          readiness_satisfaction: null,
          gap: null,
          weighted_contribution: null,
          result_status: "UNASSESSED",
        },
      ],
      priority_skills: [
        {
          skillId: "SK-000300",
          skillName: "Terraform",
          priorityRank: 1,
          learningPriority: 0.25,
          gap: 1.0,
          requiredProficiencyLevel: null,
        },
      ],
      c04_payload: null,
    });
  };

  const result = await fetchDetailedAnalysisResult("ana-v12");
  assert.equal(result.readinessScore, 76);
  assert.equal(result.baselineReadinessScore, 55);
  assert.equal(result.status, "COMPLETED");
  assert.equal(result.totalRequirements, 4);
  assert.equal(result.assessableRequirements, 3);
  assert.equal(result.missingCount, 1);
  assert.equal(result.unassessedCount, 1);
  assert.equal(result.matchedCount, 2);
  assert.equal(result.skills[0].matchedViaAlias, true);
  assert.equal(result.skills[0].requiredProficiency, null);
  assert.equal(result.skills[1].relationshipType, "SPECIALIZES");
  assert.equal(result.skills[1].relationshipDirection, "OUTBOUND");
  assert.equal(result.skills[1].relationshipCoefficient, 0.7);
  assert.equal(result.skills[1].coverageCredit, 0.7);
  assert.equal(result.skills[1].satisfaction, 0.63);
  assert.equal(result.prioritySkills[0].requiredProficiency, null);
});

test("7. getAnalysisBaseline and extractDetailBaselinePercentage convert 0-1 baseline scores once", async () => {
  const { readinessApi, extractDetailBaselinePercentage, normalizeUnitScoreToPercentage } =
    mods.readinessApiModule;
  const calls = [];
  globalThis.fetch = async (url) => {
    calls.push(String(url));
    return Response.json({
      analysisId: "ana-base",
      user_id: "u1",
      roleId: "RL-1",
      roleName: "Backend Engineer",
      readinessScore: 0.525,
      baselineReadinessScore: 0.525,
      prioritySkills: [],
    });
  };

  const baseline = await readinessApi.getAnalysisBaseline("ana-base");
  assert.equal(calls[0].endsWith("/readiness/analyses/ana-base/baseline"), true);
  assert.equal(normalizeUnitScoreToPercentage(baseline.readinessScore), 52.5);

  const fallbackFromC04 = extractDetailBaselinePercentage({
    baseline_readiness_percentage: null,
    c04_payload: { baselineReadinessScore: 0.45 },
  });
  assert.equal(fallbackFromC04, 45);
});

test("11. deriveOverviewStats handles scored items and null/failed-only history without zero coercion", () => {
  const { deriveOverviewStats } = mods.readinessApiModule;

  const onlyFailedAndProcessing = deriveOverviewStats(
    [
      {
        analysis_id: "a1",
        analysisId: "a1",
        industry_profile_id: "ip1",
        role_id: "RL-1",
        roleId: "RL-1",
        status: "FAILED",
        readiness_percentage: null,
        readinessScore: null,
      },
      {
        analysis_id: "a2",
        analysisId: "a2",
        industry_profile_id: "ip2",
        role_id: "RL-2",
        roleId: "RL-2",
        status: "PROCESSING",
        readiness_percentage: null,
        readinessScore: null,
      },
    ],
    2,
  );
  assert.equal(onlyFailedAndProcessing.overallReadiness, null);
  assert.equal(onlyFailedAndProcessing.matchPercentage, null);
  // FAILED + PROCESSING runs must NOT be counted as completed
  assert.equal(onlyFailedAndProcessing.analysesCompleted, 0);
  assert.equal(onlyFailedAndProcessing.rolesExplored, 2);
  assert.equal(onlyFailedAndProcessing.readinessTrend, "No scored role evaluations yet");

  const scoredStats = deriveOverviewStats(
    [
      {
        analysis_id: "c1",
        analysisId: "c1",
        industry_profile_id: "ip1",
        role_id: "RL-1",
        roleId: "RL-1",
        role_name: "Software Engineer",
        status: "COMPLETED",
        readiness_percentage: 82.5,
        readinessScore: 82.5,
      },
      {
        analysis_id: "c2",
        analysisId: "c2",
        industry_profile_id: "ip2",
        role_id: "RL-2",
        roleId: "RL-2",
        role_name: "Data Engineer",
        status: "COMPLETED",
        readiness_percentage: 67.5,
        readinessScore: 67.5,
      },
    ],
    2,
  );
  assert.equal(scoredStats.overallReadiness, 75);
  assert.equal(scoredStats.matchPercentage, 83);
  assert.equal(scoredStats.readinessTrend, "+15% vs previous role run");
  assert.equal(scoredStats.topMatchingRole, "Software Engineer");
});

test("12. fetchDetailedAnalysisResult does not call /report for FAILED analysis and preserves null readiness", async () => {
  const { fetchDetailedAnalysisResult } = mods.readinessApiModule;
  const calledUrls = [];
  globalThis.fetch = async (url) => {
    calledUrls.push(String(url));
    return Response.json({
      analysis_id: "ana-failed",
      user_id: "u1",
      user_skill_profile_id: "usp1",
      industry_profile_id: "ip1",
      ssks_knowledge_version: "2026.12",
      role_id: "RL-9",
      role_name: "Unassessable Role",
      profile_type: "ROLE",
      career_level: "JUNIOR",
      matching_method: "RELATIONSHIP_AWARE",
      scoring_config_version: "1.0",
      readiness_percentage: null,
      baseline_readiness_percentage: null,
      total_demand_weight: 0,
      status: "FAILED",
      started_at: "2026-12-05T10:00:00Z",
      completed_at: "2026-12-05T10:00:01Z",
      failure_code: "NO_ASSESSABLE_REQUIREMENTS",
      failure_message: "No assessable industry requirements found for readiness scoring.",
      skill_results: [],
      priority_skills: [],
      c04_payload: null,
    });
  };

  const result = await fetchDetailedAnalysisResult("ana-failed");
  assert.equal(calledUrls.length, 1);
  assert.equal(calledUrls.some((u) => u.endsWith("/report")), false);
  assert.equal(result.readinessScore, null);
  assert.equal(result.status, "FAILED");
  assert.equal(result.failureCode, "NO_ASSESSABLE_REQUIREMENTS");
  assert.equal(result.tier, "Assessment Failed");
});

test("13. reportGenerator handles v1.2 readiness_percentage, null proficiency, and rejects incomplete analyses", async () => {
  const { buildCareerReadinessReportHtml, generateCareerReadinessReportHtml } =
    mods.reportGeneratorModule;

  const html = generateCareerReadinessReportHtml({
    analysisId: "ana-12345678",
    roleName: "Backend Engineer",
    careerLevel: "Junior",
    generatedDate: "Dec 5, 2026",
    readinessScore: null,
    tier: "Unavailable",
    summaryText: "Score unavailable.",
    totalRequirements: 2,
    satisfiedCount: 0,
    partialCount: 0,
    missingCount: 1,
    unassessedCount: 1,
    skills: [
      { name: "Go", requiredProficiency: null, status: "Missing" },
      { name: "Legacy Tool", requiredProficiency: null, status: "Unassessed" },
    ],
    priorities: [{ rank: 1, name: "Go", requiredProficiency: null }],
  });

  assert.equal(html.includes(">N/A<"), true);
  assert.equal(html.includes("Legacy Tool"), false);

  globalThis.fetch = async (url) => {
    if (String(url).endsWith("/report")) {
      return Response.json({ detail: "Analysis has not completed" }, { status: 400 });
    }
    return Response.json({
      analysis_id: "ana-proc",
      user_id: "u1",
      user_skill_profile_id: "usp1",
      industry_profile_id: "ip1",
      ssks_knowledge_version: "2026.12",
      role_id: "RL-1",
      role_name: "Backend Engineer",
      career_level: "JUNIOR",
      matching_method: "RELATIONSHIP_AWARE",
      scoring_config_version: "1.0",
      readiness_percentage: null,
      baseline_readiness_percentage: null,
      status: "PROCESSING",
      started_at: "2026-12-05T10:00:00Z",
      completed_at: null,
      failure_code: null,
      failure_message: null,
      skill_results: [],
      priority_skills: [],
    });
  };

  await assert.rejects(
    () => buildCareerReadinessReportHtml("ana-proc"),
    /PROCESSING/i,
  );

  // Verify completed detail fallback renders readiness_percentage and skips UNASSESSED skills
  globalThis.fetch = async (url) => {
    if (String(url).endsWith("/report")) {
      return Response.json({ detail: "Report unavailable" }, { status: 500 });
    }
    return Response.json({
      analysis_id: "ana-comp-1234",
      user_id: "u1",
      user_skill_profile_id: "usp1",
      industry_profile_id: "ip1",
      ssks_knowledge_version: "2026.12",
      role_id: "RL-1",
      role_name: "Platform Engineer",
      career_level: "JUNIOR",
      matching_method: "RELATIONSHIP_AWARE",
      scoring_config_version: "1.0",
      readiness_percentage: 84,
      baseline_readiness_percentage: 70,
      status: "COMPLETED",
      started_at: "2026-12-05T10:00:00Z",
      completed_at: "2026-12-05T10:00:05Z",
      failure_code: null,
      failure_message: null,
      skill_results: [
        {
          id: "sr-1",
          industry_requirement_id: "req-1",
          user_skill_profile_skill_id: "usps-1",
          required_skill_name: "Linux",
          matched_skill_name: "Linux",
          match_type: "EXACT",
          relationship_id: null,
          relationship_type: null,
          relationship_direction: null,
          relationship_coefficient: null,
          industry_weight: 0.5,
          required_proficiency_level: null,
          required_proficiency_score: null,
          user_proficiency_level: "ADVANCED",
          user_proficiency_score: 0.9,
          proficiency_source: "ASSESSMENT",
          coverage_coefficient: 1.0,
          proficiency_alignment: 1.0,
          evidence_confidence: 1.0,
          capability_coverage: 1.0,
          readiness_satisfaction: 1.0,
          gap: 0.0,
          weighted_contribution: 0.5,
          result_status: "MATCHED",
        },
        {
          id: "sr-2",
          industry_requirement_id: "req-2",
          user_skill_profile_skill_id: null,
          required_skill_name: "Unmapped Legacy",
          matched_skill_name: null,
          match_type: "UNASSESSED",
          relationship_id: null,
          relationship_type: null,
          relationship_direction: null,
          relationship_coefficient: null,
          industry_weight: 0.5,
          required_proficiency_level: null,
          required_proficiency_score: null,
          user_proficiency_level: null,
          user_proficiency_score: null,
          proficiency_source: null,
          coverage_coefficient: null,
          proficiency_alignment: null,
          evidence_confidence: null,
          capability_coverage: null,
          readiness_satisfaction: null,
          gap: null,
          weighted_contribution: null,
          result_status: "UNASSESSED",
        },
      ],
      priority_skills: [
        {
          skillId: "SK-2",
          skillName: "Go",
          priorityRank: 1,
          learningPriority: 0.5,
          gap: 1.0,
          requiredProficiencyLevel: "BEGINNER",
        },
      ],
    });
  };
  const openedHtml = await buildCareerReadinessReportHtml("ana-comp-1234");
  assert.equal(openedHtml.includes(">84%<"), true);
  assert.equal(openedHtml.includes("Linux"), true);
  assert.equal(openedHtml.includes("Unmapped Legacy"), false);
  assert.equal(openedHtml.includes("Beginner"), true);
});

test("14. frontend skill-analysis sources contain no obsolete v1.1 contract references", () => {
  const targetFiles = [
    "lib/readinessApi.ts",
    "lib/reportGenerator.ts",
    "components/skill-analysis/StartAnalysisPanel.tsx",
    "components/skill-analysis/RecentAnalysisHistory.tsx",
    "components/skill-analysis/OverviewCards.tsx",
    "components/skill-analysis/CareerReadinessResultModal.tsx",
  ];

  const forbiddenPatterns = [
    /status:\s*["']active["']/,
    /\bdetail\.readiness_score\b/,
    /\bdetail\.baseline_readiness_score\b/,
    /\bdetail\.error_message\b/,
    /\bsr\.coverage_credit\b/,
    /\bsr\.required_proficiency\b/,
    /\bsr\.user_proficiency\b/,
    /\bsr\.satisfaction\b/,
    /\bitem\.readiness_score\b/,
  ];

  for (const rel of targetFiles) {
    const content = fs.readFileSync(path.join(SRC_DIR, rel), "utf8");
    for (const pattern of forbiddenPatterns) {
      assert.equal(
        pattern.test(content),
        false,
        `Found obsolete pattern ${pattern} in ${rel}`,
      );
    }
  }
});


test("15. readinessApi.syncIndustryProfiles posts only on explicit call and parses sync summary", async () => {
  const { readinessApi } = mods.readinessApiModule;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), method: init?.method });
    return Response.json({
      synchronized_at: "2026-12-05T10:15:00Z",
      triggered_by: "admin@skillaro.test",
      newly_discovered_count: 2,
      created_snapshots_count: 2,
      already_synchronized_count: 3,
      no_longer_published_count: 1,
      excluded_count: 1,
      conflict_count: 0,
      failed_count: 0,
      active_catalogue_count: 5,
      items: [],
    });
  };

  const summary = await readinessApi.syncIndustryProfiles();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "/api/readiness/sync");
  assert.equal(calls[0].method, "POST");
  assert.equal(summary.created_snapshots_count, 2);
  assert.equal(summary.no_longer_published_count, 1);
  assert.equal(summary.active_catalogue_count, 5);
});

test("16. forwardReadinessSyncRequest enforces session token and forwards admin Bearer POST", async () => {
  const { forwardReadinessSyncRequest } = mods.readinessSyncProxyModule;

  const missingTokenRes = await forwardReadinessSyncRequest({ token: null });
  assert.equal(missingTokenRes.status, 401);

  const captured = [];
  const okRes = await forwardReadinessSyncRequest({
    token: "admin-jwt-123",
    gatewayUrl: "http://gateway.local:8080",
    fetchImpl: async (url, init) => {
      captured.push({ url: String(url), method: init?.method, auth: init?.headers?.Authorization });
      return Response.json({ created_snapshots_count: 1 }, { status: 200 });
    },
  });
  assert.equal(okRes.status, 200);
  assert.equal(captured.length, 1);
  assert.equal(captured[0].url, "http://gateway.local:8080/readiness/industry-profiles/sync");
  assert.equal(captured[0].method, "POST");
  assert.equal(captured[0].auth, "Bearer admin-jwt-123");
});

test("17. IndustryProfileSyncCard never auto-syncs on mount and requires explicit confirmation", () => {
  const cardSource = fs.readFileSync(
    path.join(SRC_DIR, "components/admin/IndustryProfileSyncCard.tsx"),
    "utf8",
  );
  assert.equal(/\buseEffect\b/.test(cardSource), false);
  assert.equal(cardSource.includes("Sync Published Profiles"), true);
  assert.equal(cardSource.includes("Confirm Sync"), true);
  assert.equal(cardSource.includes("syncIndustryProfiles"), true);
});

test("18. fetchDetailedAnalysisResult maps separate education and experience results cleanly", async () => {
  const { fetchDetailedAnalysisResult } = mods.readinessApiModule;
  globalThis.fetch = async (url) => {
    const u = String(url);
    if (u.endsWith("/report")) {
      return Response.json({
        analysisId: "ana-5b",
        user_id: "u1",
        roleId: "RL-000101",
        roleName: "Full Stack Developer",
        status: "COMPLETED",
        startedAt: "2026-12-06T00:00:00Z",
        reportVersion: "1.0",
        generatedAt: "2026-12-06T00:01:00Z",
        readinessSummary: {
          readinessScore: 67.86,
          tier: "Developing Readiness",
          interpretation: "Skill coverage mode",
          totalRequirements: 4,
          assessableRequirements: 4,
          satisfiedCount: 2,
          partialCount: 1,
          deficientCount: 0,
          missingCount: 1,
          unassessedCount: 0,
          summaryText: "Coverage-based skill evaluation.",
        },
        skillExplanations: [],
        priorityExplanations: [],
        relationshipExplanations: [],
        educationAssessments: [],
        experienceAssessments: [],
      });
    }
    return Response.json({
      analysis_id: "ana-5b",
      user_id: "u1",
      user_skill_profile_id: "usp-1",
      industry_profile_id: "ip-1",
      ssks_knowledge_version: "ssks-live:v1",
      role_id: "RL-000101",
      role_name: "Full Stack Developer",
      career_level: "JUNIOR",
      matching_method: "RELATIONSHIP_AWARE",
      scoring_config_version: "1.0",
      readiness_percentage: 67.86,
      status: "COMPLETED",
      started_at: "2026-12-06T00:00:00Z",
      skill_results: [],
      priority_skills: [],
      education_results: [
        {
          id: "er-1",
          education_requirement_id: "ed-req-1",
          matched_user_education_id: "ued-1",
          required_qualification_level: "SLQF_5",
          assessment_status: "MET",
          qualification_match: true,
          field_match: true,
          completion_match: true,
          assessment_notes: "SLQF_5 in Computer Science meets requirement.",
        },
      ],
      experience_results: [
        {
          id: "xr-1",
          experience_requirement_id: "ex-req-1",
          assessment_status: "PARTIAL",
          required_months: 12,
          qualifying_months: 9,
          experience_type_match: true,
          relevance_match: true,
          assessment_notes: "9 of 12 qualifying months verified.",
          evidence: [
            {
              id: "ev-1",
              user_experience_id: "uex-1",
              counted_months: 9,
              is_excluded: false,
              exclusion_reason: null,
              relevance_notes: "Deduped overlap.",
            },
          ],
        },
      ],
    });
  };

  const result = await fetchDetailedAnalysisResult("ana-5b");
  assert.equal(result.readinessScore, 68);
  assert.equal(result.educationResults?.length, 1);
  assert.equal(result.educationResults?.[0].assessmentStatus, "MET");
  assert.equal(result.experienceResults?.length, 1);
  assert.equal(result.experienceResults?.[0].qualifyingMonths, 9);
  assert.equal(result.experienceResults?.[0].countedRecords, 1);
});

test("19. Fix 1 & Fix 2: zero-confidence MATCHED stays matched (never missing) and nullable flags preserve true/false/null", async () => {
  const { fetchDetailedAnalysisResult } = mods.readinessApiModule;
  globalThis.fetch = async (url) => {
    const u = String(url);
    if (u.endsWith("/report")) {
      return Response.json({
        analysisId: "ana-5e-1",
        user_id: "u1",
        roleId: "RL-000101",
        roleName: "Backend Engineer",
        status: "COMPLETED",
        startedAt: "2026-12-06T00:00:00Z",
        reportVersion: "1.0",
        generatedAt: "2026-12-06T00:01:00Z",
        readinessSummary: {
          readinessScore: 25,
          tier: "Low Readiness",
          interpretation: "Confidence-adjusted score.",
          totalRequirements: 5,
          assessableRequirements: 4,
          satisfiedCount: 1,
          partialCount: 2,
          deficientCount: 1,
          missingCount: 1,
          unassessedCount: 1,
          summaryText: "Summary text.",
        },
        skillExplanations: [],
        priorityExplanations: [],
        relationshipExplanations: [],
        educationAssessments: [],
        experienceAssessments: [],
      });
    }
    return Response.json({
      analysis_id: "ana-5e-1",
      user_id: "u1",
      user_skill_profile_id: "usp-1",
      industry_profile_id: "ip-1",
      ssks_knowledge_version: "ssks-live:v1",
      role_id: "RL-000101",
      role_name: "Backend Engineer",
      career_level: "JUNIOR",
      matching_method: "RELATIONSHIP_AWARE",
      scoring_config_version: "1.0",
      readiness_percentage: 25,
      status: "COMPLETED",
      started_at: "2026-12-06T00:00:00Z",
      skill_results: [
        {
          id: "sr-1",
          industry_requirement_id: "req-1",
          user_skill_profile_skill_id: "sk-1",
          required_skill_name: "Python",
          matched_skill_name: "Python",
          match_type: "EXACT",
          industry_weight: 0.25,
          evidence_confidence: 1.0,
          capability_coverage: 1.0,
          readiness_satisfaction: 1.0,
          gap: 0.0,
          result_status: "MATCHED",
        },
        {
          id: "sr-2",
          industry_requirement_id: "req-2",
          user_skill_profile_skill_id: "sk-2",
          required_skill_name: "Docker",
          matched_skill_name: "Docker",
          match_type: "EXACT",
          industry_weight: 0.25,
          evidence_confidence: 0.0,
          capability_coverage: 1.0,
          readiness_satisfaction: 0.0,
          gap: 0.0,
          result_status: "MATCHED",
        },
        {
          id: "sr-3",
          industry_requirement_id: "req-3",
          user_skill_profile_skill_id: null,
          required_skill_name: "Kubernetes",
          match_type: "NONE",
          industry_weight: 0.25,
          capability_coverage: 0.0,
          readiness_satisfaction: 0.0,
          gap: 1.0,
          result_status: "MISSING",
        },
      ],
      priority_skills: [],
      education_results: [
        {
          id: "er-null",
          education_requirement_id: "ed-1",
          matched_user_education_id: "ue-1",
          required_qualification_level: "SLQF_5",
          is_mandatory: null,
          assessment_status: "MET",
          qualification_match: true,
          field_match: true,
          completion_match: true,
          assessment_notes: "Mandatory flag is unspecified.",
        },
      ],
      experience_results: [
        {
          id: "xr-null",
          experience_requirement_id: "ex-1",
          relevant_experience_required: null,
          assessment_status: "MET",
          required_months: 12,
          qualifying_months: 12,
          experience_type_match: true,
          relevance_match: null,
          assessment_notes: "Relevance unspecified.",
          evidence: [],
        },
      ],
    });
  };

  const detail = await fetchDetailedAnalysisResult("ana-5e-1");
  // deficientCount MUST NOT be added into missingCount
  assert.equal(detail.missingCount, 1);
  assert.equal(detail.educationResults?.[0].isMandatory, null);
  assert.equal(detail.experienceResults?.[0].relevantExperienceRequired, null);
});

test("20. Fix 4: reportGenerator renders Education, Experience, UNASSESSED count, and zero-confidence MATCHED correctly", async () => {
  const { buildCareerReadinessReportHtml } = mods.reportGeneratorModule;

  globalThis.fetch = async (url) => {
    const u = String(url);
    if (u.endsWith("/report")) {
      return Response.json({
        analysisId: "ana-5e-rpt",
        user_id: "u1",
        roleId: "RL-000202",
        roleName: "Data Engineer",
        status: "COMPLETED",
        startedAt: "2026-12-06T00:00:00Z",
        reportVersion: "1.0",
        generatedAt: "2026-12-06T00:05:00Z",
        readinessSummary: {
          readinessScore: 50,
          tier: "Developing Readiness",
          interpretation: "Coverage evaluation.",
          totalRequirements: 3,
          assessableRequirements: 2,
          satisfiedCount: 0,
          partialCount: 1,
          deficientCount: 1,
          missingCount: 1,
          unassessedCount: 1,
          summaryText: "1 confidence-discounted match, 1 missing, 1 unassessed.",
        },
        skillExplanations: [
          {
            industryRequirementId: "r-1",
            skillName: "Apache Spark",
            matchedSkillName: "Apache Spark",
            matchType: "EXACT",
            coverageCredit: 1.0,
            requiredProficiency: null,
            evidenceConfidence: 0.0,
            satisfaction: 0.0,
            gap: 0.0,
            resultStatus: "MATCHED",
            explanation: "Exact match with 0% evidence confidence.",
            contributionExplanation: "Contributed 0.0 due to 0% evidence confidence.",
          },
          {
            industryRequirementId: "r-2",
            skillName: "Airflow",
            matchType: "NONE",
            coverageCredit: 0.0,
            requiredProficiency: "INTERMEDIATE",
            satisfaction: 0.0,
            gap: 1.0,
            resultStatus: "MISSING",
            explanation: "Missing Airflow.",
            contributionExplanation: "Contributed 0.0.",
          },
          {
            industryRequirementId: "r-3",
            skillName: "Legacy Proprietary ETL",
            matchType: "NONE",
            coverageCredit: 0.0,
            requiredProficiency: null,
            resultStatus: "UNASSESSED",
            explanation: "Unassessed candidate skill.",
            contributionExplanation: "Excluded.",
          },
        ],
        priorityExplanations: [],
        relationshipExplanations: [],
        educationAssessments: [
          {
            educationRequirementId: "ed-1",
            requiredQualificationLevel: "SLQF_6",
            acceptedFields: ["Computer Science"],
            completionRequirement: "COMPLETED",
            isMandatory: null,
            matchedStudentQualification: null,
            matchedStudentField: null,
            matchedStudentCompletionStatus: null,
            assessmentStatus: "STUDENT_DATA_UNAVAILABLE",
            explanation: "Student education records unavailable.",
          },
        ],
        experienceAssessments: [
          {
            experienceRequirementId: "ex-1",
            minimumYears: 1.0,
            requiredMonths: 12,
            qualifyingMonths: 9,
            relevantExperienceRequired: false,
            acceptedExperienceTypes: ["FULL_TIME", "INTERNSHIP"],
            assessmentStatus: "PARTIAL",
            explanation: "9 of 12 qualifying months verified.",
            evidence: [
              {
                userExperienceId: "ue-1",
                position: "Data Analyst Intern",
                experienceType: "INTERNSHIP",
                countedMonths: 9,
                isExcluded: false,
              },
            ],
          },
        ],
      });
    }
    return Response.json({
      analysis_id: "ana-5e-rpt",
      user_id: "u1",
      user_skill_profile_id: "usp-1",
      industry_profile_id: "ip-1",
      ssks_knowledge_version: "ssks:v1",
      role_id: "RL-000202",
      role_name: "Data Engineer",
      career_level: "JUNIOR",
      matching_method: "RELATIONSHIP_AWARE",
      scoring_config_version: "1.0",
      readiness_percentage: 50,
      status: "COMPLETED",
      started_at: "2026-12-06T00:00:00Z",
      skill_results: [],
      priority_skills: [],
      education_results: [],
      experience_results: [],
    });
  };

  const html = await buildCareerReadinessReportHtml("ana-5e-rpt");
  // Zero undefined/NaN leaks
  assert.equal(/\bundefined\b|\bNaN\b/.test(html), false);
  // Missing count stays 1 (deficientCount not added)
  assert.equal(html.includes(">1 Missing<"), true);
  // Zero-confidence MATCHED skill Apache Spark appears in Matched/Partial, NOT Missing
  assert.equal(html.includes("Apache Spark"), true);
  // Readiness counts & not-scored notice rendered accurately without listing unassessed names in skill lists
  assert.equal(html.includes("Requirements reviewed"), true);
  assert.equal(html.includes("Included in readiness assessment: 2 · Not scored: 1"), true);
  assert.equal(html.includes("Not scored (1):"), true);
  assert.equal(html.includes("Legacy Proprietary ETL"), false);
  // Education Assessment rendered with recognised qualification name, without raw SLQF_6 or Mandatory: Unspecified
  assert.equal(html.includes("Education Assessment (Informational)"), true);
  assert.equal(html.includes("Bachelor&#039;s degree (Honours)"), true);
  assert.equal(html.includes("SLQF_6"), false);
  assert.equal(html.includes("Mandatory: Unspecified"), false);
  assert.equal(html.includes("Insufficient information"), true);
  // Experience Assessment rendered with human-readable durations and evidence
  assert.equal(html.includes("Experience Assessment (Informational)"), true);
  assert.equal(html.includes("At least 1 year required"), true);
  assert.equal(html.includes("9 months counted"), true);
  assert.equal(html.includes("General experience accepted"), true);
  assert.equal(html.includes("Data Analyst Intern"), true);
});

test("21. downloadCareerReadinessReport and viewCareerReadinessReport stream genuine PDFs through authenticated student proxy", async () => {
  const {
    buildCareerReadinessReportHtml,
    downloadCareerReadinessReport,
    viewCareerReadinessReport,
  } = mods.reportGeneratorModule;
  const requestedUrls = [];
  let capturedBlob = null;
  const openedTabs = [];
  const prevWindow = globalThis.window;
  const prevCreateObjectURL = globalThis.URL.createObjectURL;

  globalThis.URL.createObjectURL = (blob) => {
    capturedBlob = blob;
    return "blob:proxy-report-pdf";
  };
  globalThis.window = {
    open() {
      const tab = { location: { href: "" }, closed: false, focus() {}, close() { tab.closed = true; } };
      openedTabs.push(tab);
      return tab;
    },
  };
  globalThis.fetch = async (url) => {
    const u = String(url);
    requestedUrls.push(u);
    if (!u.startsWith("/api/readiness/student/analyses/")) {
      return Response.json({ detail: "Not authenticated" }, { status: 401 });
    }
    if (u.includes("/report/pdf")) {
      const pdfBytes = new TextEncoder().encode("%PDF-1.4\n%%EOF\n");
      const disp = u.includes("disposition=attachment") ? "attachment" : "inline";
      return new Response(pdfBytes, {
        status: 200,
        headers: {
          "Content-Type": "application/pdf",
          "Content-Disposition": `${disp}; filename="Skillaro_Career_Readiness_Report_QA_ana.pdf"`,
        },
      });
    }
    if (u.endsWith("/report")) {
      return Response.json({
        analysisId: "ana-proxy-1",
        roleName: "QA Engineer",
        readinessSummary: {
          readinessScore: 72.5,
          tier: "Moderate Readiness",
          interpretation: "Solid baseline.",
          totalRequirements: 1,
          assessableRequirements: 1,
          satisfiedCount: 1,
          partialCount: 0,
          deficientCount: 0,
          missingCount: 0,
          unassessedCount: 0,
        },
        skillExplanations: [],
        priorityExplanations: [],
      });
    }
    return Response.json({
      analysis_id: "ana-proxy-1",
      user_id: "u1",
      user_skill_profile_id: "usp1",
      industry_profile_id: "ip1",
      ssks_knowledge_version: "2026.12",
      role_id: "RL-3",
      role_name: "QA Engineer",
      career_level: "JUNIOR",
      matching_method: "RELATIONSHIP_AWARE",
      scoring_config_version: "1.0",
      readiness_percentage: 72.5,
      baseline_readiness_percentage: 72.5,
      status: "COMPLETED",
      started_at: "2026-12-05T10:00:00Z",
      completed_at: "2026-12-05T10:00:05Z",
      skill_results: [],
      priority_skills: [],
    });
  };

  try {
    await viewCareerReadinessReport("ana-proxy-1", "QA Engineer");
    await downloadCareerReadinessReport("ana-proxy-1", "QA Engineer");
    const html = await buildCareerReadinessReportHtml("ana-proxy-1");
    assert.equal(html.includes(">73%<"), true);
  } finally {
    globalThis.window = prevWindow;
    globalThis.URL.createObjectURL = prevCreateObjectURL;
  }

  assert.equal(
    requestedUrls.every((u) => u.startsWith("/api/readiness/student/analyses/ana-proxy-1")),
    true,
  );
  assert.equal(
    requestedUrls.some((u) => u.includes("/report/pdf?disposition=inline")),
    true,
  );
  assert.equal(
    requestedUrls.some((u) => u.includes("/report/pdf?disposition=attachment")),
    true,
  );
  // Saved-only check on optional RAG prevents automatic Gemini calls
  assert.equal(
    requestedUrls.filter((u) => u.includes("/rag-explanation")).every((u) => u.includes("saved_only=true")),
    true,
  );
  assert.ok(capturedBlob !== null);
  assert.equal(capturedBlob.type, "application/pdf");
  const pdfText = await capturedBlob.text();
  assert.equal(pdfText.startsWith("%PDF-1.4"), true);
  assert.equal(openedTabs[0]?.location?.href, "blob:proxy-report-pdf");

  // When proxy PDF call returns 404, throw clear diagnostic error
  globalThis.fetch = async () => Response.json({ detail: "Not found" }, { status: 404 });
  await assert.rejects(
    () => downloadCareerReadinessReport("ana-missing"),
    /Not found/,
  );
});

test("22. fetchDetailedAnalysisResult aligns missingCount with MISSING + DEFICIENT across mixed results", async () => {
  const { fetchDetailedAnalysisResult, isMatchedSkillResult, isMissingSkillResult, isUnassessedSkillResult } =
    mods.readinessApiModule;

  globalThis.fetch = async (url) => {
    const u = String(url);
    if (u.endsWith("/report")) {
      return Response.json({
        analysisId: "ana-mixed",
        roleName: "Data Analyst",
        readinessSummary: {
          readinessScore: 50,
          tier: "Developing Readiness",
          interpretation: "Mixed skills.",
          totalRequirements: 4,
          assessableRequirements: 3,
          satisfiedCount: 1,
          partialCount: 0,
          deficientCount: 1,
          missingCount: 1,
          unassessedCount: 1,
        },
        skillExplanations: [],
        priorityExplanations: [],
      });
    }
    return Response.json({
      analysis_id: "ana-mixed",
      user_id: "u1",
      user_skill_profile_id: "usp1",
      industry_profile_id: "ip1",
      ssks_knowledge_version: "2026.12",
      role_id: "RL-17",
      role_name: "Data Analyst",
      career_level: "JUNIOR",
      matching_method: "RELATIONSHIP_AWARE",
      scoring_config_version: "1.0",
      readiness_percentage: 50,
      baseline_readiness_percentage: 50,
      status: "COMPLETED",
      started_at: "2026-12-05T10:00:00Z",
      completed_at: "2026-12-05T10:00:05Z",
      skill_results: [
        { id: "1", industry_requirement_id: "r1", required_skill_name: "SQL", match_type: "EXACT", result_status: "MATCHED" },
        { id: "2", industry_requirement_id: "r2", required_skill_name: "Python", match_type: "EXACT", result_status: "DEFICIENT" },
        { id: "3", industry_requirement_id: "r3", required_skill_name: "Tableau", match_type: "NONE", result_status: "MISSING" },
        { id: "4", industry_requirement_id: "r4", required_skill_name: "Legacy BI", match_type: "UNASSESSED", result_status: "UNASSESSED" },
      ],
      priority_skills: [],
    });
  };

  const detail = await fetchDetailedAnalysisResult("ana-mixed", { useStudentProxy: true });
  assert.equal(detail.matchedCount, detail.skills.filter(isMatchedSkillResult).length);
  assert.equal(detail.missingCount, detail.skills.filter(isMissingSkillResult).length);
  assert.equal(detail.unassessedCount, detail.skills.filter(isUnassessedSkillResult).length);
  assert.equal(detail.matchedCount, 1);
  assert.equal(detail.missingCount, 2);
  assert.equal(detail.deficientCount, 1);
  assert.equal(detail.unassessedCount, 1);
});

test("23. deriveOverviewStats separates COMPLETED, FAILED, and PENDING statuses and uses completedTotal", () => {
  const { deriveOverviewStats } = mods.readinessApiModule;
  const items = [
    { analysis_id: "1", status: "COMPLETED", readiness_percentage: 80, industry_profile_id: "p1", role_name: "Backend" },
    { analysis_id: "2", status: "FAILED", readiness_percentage: null, industry_profile_id: "p2", role_name: "Frontend" },
    { analysis_id: "3", status: "PENDING", readiness_percentage: null, industry_profile_id: "p3", role_name: "DevOps" },
  ];

  // Even if totalCount is 25 (e.g. lifetime total), completedTotal=12 is authoritative for analysesCompleted
  const stats = deriveOverviewStats(items, 25, 12);
  assert.equal(stats.analysesCompleted, 12);
  assert.equal(stats.overallReadiness, 80);
  assert.equal(stats.analysesTrend, "12 completed of 25 total");

  // When all items fit in page, completedTotal defaults to COMPLETED item count (not totalCount)
  const localStats = deriveOverviewStats(items, 3);
  assert.equal(localStats.analysesCompleted, 1);
  assert.equal(localStats.analysesTrend, "3 role runs (1 failed, 1 pending)");
});

test("24. StartAnalysisPanel delegates result modal to onAnalysisSuccess when provided", () => {
  const src = fs.readFileSync(
    path.resolve(process.cwd(), "src/components/skill-analysis/StartAnalysisPanel.tsx"),
    "utf8",
  );
  assert.equal(src.includes("if (onAnalysisSuccess)"), true);
  assert.equal(src.includes("onAnalysisSuccess(analysisResult.analysisId, analysisResult);"), true);
});
