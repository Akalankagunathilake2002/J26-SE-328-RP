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

function compileAndLoadModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "ssks-ai-ui-test-"));
  fs.writeFileSync(path.join(tmpBuildDir, "package.json"), JSON.stringify({ type: "commonjs" }));

  const nextStubDir = path.join(tmpBuildDir, "node_modules", "next");
  fs.mkdirSync(nextStubDir, { recursive: true });
  fs.writeFileSync(
    path.join(nextStubDir, "link.js"),
    `const React = require("react");
     module.exports = function Link(props) {
       return React.createElement("a", { href: props.href, className: props.className }, props.children);
     };
     module.exports.default = module.exports;`,
  );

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
    "lib/ssksApi.ts",
    "components/admin/ui/tokens.ts",
    "components/admin/ui/buttonStyles.ts",
    "components/admin/ui/Button.tsx",
    "components/admin/ui/StatusBadge.tsx",
    "components/admin/ui/PageHeader.tsx",
    "components/admin/ui/SectionHeader.tsx",
    "components/admin/ui/LoadingState.tsx",
    "components/admin/ui/EmptyState.tsx",
    "components/admin/ui/ErrorState.tsx",
    "components/admin/ui/paginationUtils.ts",
    "components/admin/ui/Pagination.tsx",
    "components/admin/ui/SearchFilterBar.tsx",
    "components/admin/ui/DataTable.tsx",
    "components/admin/ui/ConfirmationModal.tsx",
    "components/admin/ui/index.ts",
    "components/admin/candidateEntityHelpers.ts",
    "components/admin/CandidateEntityApproveNewForm.tsx",
    "components/admin/CandidateEntityMapExistingForm.tsx",
    "components/admin/CandidateEntityRejectForm.tsx",
    "components/admin/CandidateEntityAiPanel.tsx",
    "components/admin/CandidateEntityDetailPanel.tsx",
    "components/admin/CandidateEntityReviewView.tsx",
  ];

  for (const relFile of filesToCompile) {
    const srcPath = path.join(SRC_DIR, relFile);
    const sourceText = fs.readFileSync(srcPath, "utf8");
    const transpiled = ts.transpileModule(sourceText, {
      fileName: srcPath,
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
        jsx: ts.JsxEmit.ReactJSX,
        esModuleInterop: true,
        moduleResolution: ts.ModuleResolutionKind.Node10,
      },
    });
    const outPath = path.join(tmpBuildDir, relFile.replace(/\.tsx?$/, ".js"));
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    const rewritten = transpiled.outputText.replace(
      /require\((['"])@\/([^'"]+)\1\)/g,
      (_m, _q, importPath) => `require(${JSON.stringify(path.join(tmpBuildDir, importPath))})`,
    );
    fs.writeFileSync(outPath, rewritten, "utf8");
  }

  return {
    ssksApi: require(path.join(tmpBuildDir, "lib", "ssksApi.js")),
    helpers: require(path.join(tmpBuildDir, "components", "admin", "candidateEntityHelpers.js")),
    aiPanel: require(path.join(tmpBuildDir, "components", "admin", "CandidateEntityAiPanel.js")),
    approveForm: require(path.join(tmpBuildDir, "components", "admin", "CandidateEntityApproveNewForm.js")),
    rejectForm: require(path.join(tmpBuildDir, "components", "admin", "CandidateEntityRejectForm.js")),
    reviewView: require(path.join(tmpBuildDir, "components", "admin", "CandidateEntityReviewView.js")),
  };
}

function makeCandidate(overrides = {}) {
  return {
    candidate_entity_id: "11111111-1111-4111-8111-111111111111",
    entity_type: "SKILL",
    submitted_name: "Fast API",
    normalized_name: "fast api",
    description: "Async Python web framework",
    proposed_skill_type: "SOFTWARE_OR_TOOL",
    proposed_skill_nature: "TECHNICAL",
    proposed_domain_ids: ["DOM-IT"],
    source_component: "C01",
    source_reference: "job-123",
    submission_context: "Backend role",
    normalization_context: null,
    review_status: "PENDING",
    resolution_outcome: null,
    matched_entity_id: null,
    canonical_id: null,
    canonical_preferred_name: null,
    resolved_name: null,
    created_alias_id: null,
    review_note: null,
    reviewed_by: null,
    reviewed_at: null,
    submission_count: 1,
    submitted_by: null,
    is_quarantined: false,
    quarantine_reason: null,
    created_at: "2026-12-16T08:00:00Z",
    updated_at: "2026-12-16T08:00:00Z",
    submissions: [],
    ...overrides,
  };
}

function makeAnalysis(overrides = {}) {
  return {
    analysis_id: "22222222-2222-4222-8222-222222222222",
    candidate_entity_id: "11111111-1111-4111-8111-111111111111",
    entity_type: "SKILL",
    content_hash: "a".repeat(64),
    prompt_version: "v1",
    model_id: "gemini-2.5-flash",
    analysis_status: "COMPLETED",
    recommended_outcome: "MAP_EXISTING",
    suggested_canonical_id: "SK-000002",
    confidence_score: 0.92,
    explanation: "Spacing variation of FastAPI.",
    supporting_evidence: {
      evidence: ["Matches FastAPI canonical skill"],
      suggested_domains: ["DOM-IT"],
      uncertainty_notes: null,
    },
    retrieved_candidates: [
      { canonical_id: "SK-000002", preferred_name: "FastAPI", score: 0.94, match_source: "FUZZY" },
    ],
    analyzed_at: "2026-12-16T09:00:00Z",
    completed_at: "2026-12-16T09:00:02Z",
    ...overrides,
  };
}

before(() => {
  mods = compileAndLoadModules();
});

after(() => {
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("ssksApi AI analysis methods route through /api/ssks without exposing Gemini keys", async () => {
  const originalFetch = globalThis.fetch;
  const originalWindow = globalThis.window;
  const calls = [];
  globalThis.window = { location: { origin: "http://localhost:3000" } };
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), method: init?.method || "GET", body: init?.body || null });
    if (String(url).includes("/analyses/latest")) {
      return new Response("Not found", { status: 404 });
    }
    return new Response(JSON.stringify({ total_requested: 1, completed_count: 1, reused_count: 0, failed_count: 0, skipped_count: 0, quota_exhausted: false, results: [] }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  try {
    await mods.ssksApi.analyzeCandidateEntitiesBatch(["11111111-1111-4111-8111-111111111111"]);
    await mods.ssksApi.fetchCandidateEntityAnalyses("11111111-1111-4111-8111-111111111111", { limit: 10 });
    const latest = await mods.ssksApi.fetchLatestCandidateEntityAnalysis("11111111-1111-4111-8111-111111111111");
    assert.equal(latest, null);
    assert.equal(calls[0].url, "/api/ssks/candidates/entities/analyze-batch");
    assert.equal(calls[0].method, "POST");
    assert.equal(calls[1].url, "/api/ssks/candidates/entities/11111111-1111-4111-8111-111111111111/analyses?limit=10");
    assert.equal(calls[2].url, "/api/ssks/candidates/entities/11111111-1111-4111-8111-111111111111/analyses/latest");
  } finally {
    globalThis.fetch = originalFetch;
    globalThis.window = originalWindow;
  }

  const ssksApiSource = fs.readFileSync(path.join(SRC_DIR, "lib", "ssksApi.ts"), "utf8");
  assert.equal(ssksApiSource.includes("GEMINI_API_KEY"), false);
});

test("analysis helpers enforce batch limit of 5, eligibility, status labels, and quota feedback", () => {
  assert.equal(mods.helpers.MAX_AI_BATCH_SIZE, 5);
  assert.equal(mods.helpers.isCandidateEligibleForAnalysis(makeCandidate()), true);
  assert.equal(mods.helpers.isCandidateEligibleForAnalysis(makeCandidate({ review_status: "APPROVED" })), false);
  assert.equal(mods.helpers.isCandidateEligibleForAnalysis(makeCandidate({ is_quarantined: true })), false);

  assert.equal(mods.helpers.formatAiAnalysisStatusLabel(null), "Not Analysed");
  assert.equal(mods.helpers.formatAiAnalysisStatusLabel(makeAnalysis({ analysis_status: "PENDING" })), "Analysis Pending");
  assert.equal(mods.helpers.formatAiAnalysisStatusLabel(makeAnalysis({ analysis_status: "COMPLETED" })), "Analysed");
  assert.equal(mods.helpers.formatAiAnalysisStatusLabel(makeAnalysis({ analysis_status: "FAILED" })), "Analysis Failed");

  const quotaMsg = mods.helpers.buildBatchAnalysisSummaryMessage({
    total_requested: 5,
    completed_count: 2,
    reused_count: 1,
    failed_count: 1,
    skipped_count: 1,
    quota_exhausted: true,
    results: [],
  });
  assert.match(quotaMsg, /quota exhausted/i);
  assert.match(quotaMsg, /2 analysed, 1 reused, 1 failed, 1 skipped/);
});

test("CandidateEntityAiPanel renders all four outcomes, history, and advisory disclaimer", () => {
  for (const outcome of ["MAP_EXISTING", "NEW_ENTITY", "REJECT", "NEEDS_REVIEW"]) {
    const html = ReactDOMServer.renderToStaticMarkup(
      React.createElement(mods.aiPanel.CandidateEntityAiPanel, {
        latestAnalysis: makeAnalysis({
          recommended_outcome: outcome,
          suggested_canonical_id: outcome === "MAP_EXISTING" ? "SK-000002" : null,
        }),
        history: [
          makeAnalysis({ analysis_id: "older-1", prompt_version: "v0", recommended_outcome: "NEEDS_REVIEW" }),
        ],
        isLoadingHistory: false,
        isAnalyzing: false,
        canAnalyze: true,
        isPendingCandidate: true,
        analysisError: null,
        onTriggerAnalyze: () => {},
        onUseSuggestion: () => {},
      }),
    );
    assert.match(html, /AI Recommendation \(Advisory Only\)/);
    assert.match(html, /Human review remains required/);
    assert.match(html, /Previous AI Analyses \(1\)/);
    if (outcome === "NEEDS_REVIEW") {
      assert.equal(html.includes("Use AI Suggestion"), false);
    } else {
      assert.match(html, /Use AI Suggestion/);
    }
  }
});

test("buildAiPrefillState and review forms pre-fill without auto-submitting", () => {
  const mapPrefill = mods.helpers.buildAiPrefillState(makeAnalysis({ recommended_outcome: "MAP_EXISTING" }));
  assert.equal(mapPrefill.mode, "MAP_EXISTING");
  assert.equal(mapPrefill.suggestedCanonicalId, "SK-000002");

  const newPrefill = mods.helpers.buildAiPrefillState(
    makeAnalysis({ recommended_outcome: "NEW_ENTITY", suggested_canonical_id: null }),
  );
  assert.equal(newPrefill.mode, "APPROVE_NEW");

  const rejectPrefill = mods.helpers.buildAiPrefillState(
    makeAnalysis({ recommended_outcome: "REJECT", suggested_canonical_id: null }),
  );
  assert.equal(rejectPrefill.mode, "REJECT");

  assert.equal(
    mods.helpers.buildAiPrefillState(
      makeAnalysis({ recommended_outcome: "NEEDS_REVIEW", suggested_canonical_id: null }),
    ),
    null,
  );

  const approveHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.approveForm.CandidateEntityApproveNewForm, {
      candidate: makeCandidate({ proposed_domain_ids: [] }),
      domains: [{ domain_id: "DOM-IT", name: "IT", code: "IT", status: "ACTIVE" }],
      sources: [],
      initialDomainIds: ["DOM-IT"],
      initialReviewNote: "AI suggestion note: Distinct skill.",
      onCancel: () => {},
      onSuccess: () => {},
    }),
  );
  assert.match(approveHtml, /AI suggestion note: Distinct skill\./);

  const rejectHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.rejectForm.CandidateEntityRejectForm, {
      candidate: makeCandidate(),
      initialReviewNote: "Noisy extraction",
      onCancel: () => {},
      onSuccess: () => {},
    }),
  );
  assert.match(rejectHtml, /Noisy extraction/);
});

test("CandidateEntityReviewView renders AI batch button with 0/5 counter", () => {
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.reviewView.CandidateEntityReviewView, {
      initialCandidates: [makeCandidate()],
      initialDomains: [{ domain_id: "DOM-IT", name: "IT", code: "IT", status: "ACTIVE" }],
      initialSources: [],
    }),
  );
  assert.match(html, /Analyse Pending Candidates \(0\/5\)/);
  assert.match(html, /Not Analysed/);
});
