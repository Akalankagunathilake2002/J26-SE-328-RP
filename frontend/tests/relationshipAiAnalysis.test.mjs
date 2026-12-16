import test, { after, before } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-rel-ai-test-"));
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

  const nextDir = path.join(tmpBuildDir, "node_modules", "next");
  fs.mkdirSync(nextDir, { recursive: true });
  fs.writeFileSync(
    path.join(nextDir, "link.js"),
    `const React = require("react");
module.exports = function Link(props) {
  return React.createElement("a", { href: props.href, className: props.className }, props.children);
};`,
  );

  const uiFiles = fs
    .readdirSync(path.join(SRC_DIR, "components/admin/ui"))
    .filter((f) => f.endsWith(".ts") || f.endsWith(".tsx"))
    .map((f) => `components/admin/ui/${f}`);

  const filesToCompile = [
    "lib/ssksApi.ts",
    ...uiFiles,
    "components/admin/knowledge/knowledgeHelpers.ts",
    "components/admin/knowledge/AsyncSkillCombobox.tsx",
    "components/admin/candidateEntityHelpers.ts",
    "components/admin/CandidateRefineModal.tsx",
    "components/admin/CandidateRelationshipAiPanel.tsx",
    "components/admin/CandidateRelationshipDetailDrawer.tsx",
    "components/admin/AdminCandidatesView.tsx",
  ];

  for (const rel of filesToCompile) {
    const srcPath = path.join(SRC_DIR, rel);
    const sourceText = fs.readFileSync(srcPath, "utf8");
    const rewritten = sourceText.replace(/from\s+["']@\/([^"']+)["']/g, (_m, targetPath) => {
      const fromDir = path.dirname(path.join(tmpBuildDir, rel));
      const toFile = path.join(tmpBuildDir, targetPath);
      let relImport = path.relative(fromDir, toFile).replace(/\\/g, "/");
      if (!relImport.startsWith(".")) relImport = `./${relImport}`;
      return `from ${JSON.stringify(relImport)}`;
    });

    const out = ts.transpileModule(rewritten, {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
        jsx: ts.JsxEmit.ReactJSX,
        esModuleInterop: true,
      },
      fileName: srcPath,
    });

    const outPath = path.join(tmpBuildDir, rel).replace(/\.tsx?$/, ".js");
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, out.outputText);
  }

  return {
    ssksApi: require(path.join(tmpBuildDir, "lib/ssksApi.js")),
    candidateEntityHelpers: require(
      path.join(tmpBuildDir, "components/admin/candidateEntityHelpers.js"),
    ),
    CandidateRelationshipAiPanel: require(
      path.join(tmpBuildDir, "components/admin/CandidateRelationshipAiPanel.js"),
    ),
    AdminCandidatesView: require(path.join(tmpBuildDir, "components/admin/AdminCandidatesView.js")),
  };
}

before(() => {
  mods = compileModules();
});

after(() => {
  globalThis.fetch = originalFetch;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("CandidateRelationshipAiPanel renders PROPOSE_RELATIONSHIP with Use AI Suggestion and metadata", () => {
  const { CandidateRelationshipAiPanel } = mods.CandidateRelationshipAiPanel;
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(CandidateRelationshipAiPanel, {
      isPending: true,
      latestAnalysis: {
        analysis_id: "a1",
        candidate_relationship_id: "r1",
        content_hash: "h".repeat(64),
        prompt_version: "v1",
        model_id: "gemini-3.5-flash-lite",
        analysis_status: "COMPLETED",
        assessment_outcome: "PROPOSE_RELATIONSHIP",
        suggested_relationship_type: "PREREQUISITE_OF",
        confidence_score: 0.89,
        explanation: "Python is a prerequisite for FastAPI.",
        supporting_evidence: {
          evidence: ["FastAPI builds on Python"],
          uncertainty_notes: null,
        },
        retrieved_context: null,
        analyzed_at: "2026-12-16T00:00:00Z",
        updated_at: "2026-12-16T00:00:00Z",
        completed_at: "2026-12-16T00:00:00Z",
      },
      history: [],
      isLoadingHistory: false,
      isAnalyzing: false,
      analysisError: null,
      onTriggerAnalyze: () => {},
      onUseSuggestion: () => {},
    }),
  );

  assert.match(html, /Advisory AI Assessment/);
  assert.match(html, /Propose Relationship/);
  assert.match(html, /Prerequisite Of/);
  assert.match(html, /Confidence: 89%/);
  assert.match(html, /Use AI Suggestion/);
  assert.match(html, /gemini-3\.5-flash-lite/);
  assert.match(html, /Re-analyse/);
});

test("CandidateRelationshipAiPanel suppresses Use AI Suggestion on NEEDS_REVIEW and shows error state", () => {
  const { CandidateRelationshipAiPanel } = mods.CandidateRelationshipAiPanel;
  const needsReviewHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(CandidateRelationshipAiPanel, {
      isPending: true,
      latestAnalysis: {
        analysis_id: "a2",
        candidate_relationship_id: "r1",
        content_hash: "h".repeat(64),
        prompt_version: "v1",
        model_id: "gemini-3.5-flash-lite",
        analysis_status: "COMPLETED",
        assessment_outcome: "NEEDS_REVIEW",
        suggested_relationship_type: null,
        confidence_score: 0.4,
        explanation: "Ambiguous relationship.",
        supporting_evidence: null,
        retrieved_context: null,
        analyzed_at: "2026-12-16T00:00:00Z",
        updated_at: "2026-12-16T00:00:00Z",
        completed_at: "2026-12-16T00:00:00Z",
      },
      history: [],
      isLoadingHistory: false,
      isAnalyzing: false,
      analysisError: "Gemini quota exceeded",
      onTriggerAnalyze: () => {},
      onUseSuggestion: () => {},
    }),
  );

  assert.match(needsReviewHtml, /Needs Review/);
  assert.match(needsReviewHtml, /Gemini quota exceeded/);
  assert.doesNotMatch(needsReviewHtml, /Use AI Suggestion/);
});

test("AdminCandidatesView renders AI batch button, checkboxes, Assessed tab, and existing review actions", () => {
  const { AdminCandidatesView } = mods.AdminCandidatesView;
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(AdminCandidatesView, {
      initialCandidates: [
        {
          candidate_relationship_id: "r-pending-1",
          source_skill_id: "SK-1",
          target_skill_id: "SK-2",
          proposed_relationship_type: "RELATED_TO",
          confidence_score: 0.78,
          review_status: "PENDING",
          source_id: null,
          review_note: null,
          created_at: "2026-12-16T00:00:00Z",
          reviewed_at: null,
        },
      ],
      initialSkillNames: { "SK-1": "Python", "SK-2": "FastAPI" },
    }),
  );

  assert.match(html, /Analyse Pending Relationships \(0\/5\)/);
  assert.match(html, /AI Advisory/);
  assert.match(html, /Assessed/);
  assert.match(html, /Review/);
});

test("extractRelationshipAnalysisMaxBatchSize enforces configured limits and ceiling", () => {
  const { extractRelationshipAnalysisMaxBatchSize, MAX_AI_BATCH_SIZE } =
    mods.candidateEntityHelpers;
  assert.equal(extractRelationshipAnalysisMaxBatchSize(null), MAX_AI_BATCH_SIZE);
  assert.equal(
    extractRelationshipAnalysisMaxBatchSize({
      settings: [{ setting_key: "RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE", value: 14 }],
    }),
    14,
  );
  assert.equal(
    extractRelationshipAnalysisMaxBatchSize({
      settings: [{ setting_key: "RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE", value: 99 }],
    }),
    20,
  );
});

test("ssksApi relationship analysis methods call /api/ssks endpoints", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), method: init?.method ?? "GET", body: init?.body });
    return new Response(JSON.stringify({ ok: true, items: [], results: [] }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  };

  try {
    await mods.ssksApi.analyzeCandidateRelationshipsBatch(["rel-1"]);
    await mods.ssksApi.fetchCandidateRelationshipAnalyses("rel-1", { limit: 10 });
    await mods.ssksApi.fetchLatestCandidateRelationshipAnalysis("rel-1");
  } finally {
    if (prevWindow === undefined) delete globalThis.window;
    else globalThis.window = prevWindow;
  }

  assert.equal(calls.length, 3);
  assert.equal(calls[0].url, "/api/ssks/candidates/relationships/analyze-batch");
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[1].url, "/api/ssks/candidates/relationships/rel-1/analyses?limit=10");
  assert.equal(calls[2].url, "/api/ssks/candidates/relationships/rel-1/analyses/latest");
});
