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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "c03-stage2-2-diag-test-"));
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

  fs.writeFileSync(
    path.join(tmpBuildDir, "node_modules", "server-only.js"),
    "module.exports = {};",
  );
  const nextDir = path.join(tmpBuildDir, "node_modules", "next");
  fs.mkdirSync(nextDir, { recursive: true });
  fs.writeFileSync(
    path.join(nextDir, "headers.js"),
    `module.exports = { cookies: async () => ({ get: () => undefined }) };`,
  );
  fs.writeFileSync(
    path.join(nextDir, "link.js"),
    `const React = require("react");
     module.exports = function Link(props) {
       return React.createElement("a", { href: props.href, className: props.className }, props.children);
     };`,
  );

  const filesToCompile = [
    "lib/readinessApi.ts",
    "lib/readinessProxy.ts",
    "lib/readinessAdminApi.ts",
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
    "components/admin/readiness/ReadinessOverviewView.tsx",
    "components/admin/readiness/ReadinessDiscoveryView.tsx",
  ];

  for (const relFile of filesToCompile) {
    const absInput = path.join(SRC_DIR, relFile);
    const sourceText = fs.readFileSync(absInput, "utf8");
    const result = ts.transpileModule(sourceText, {
      fileName: absInput,
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        moduleResolution: ts.ModuleResolutionKind.Node10,
        target: ts.ScriptTarget.ES2020,
        jsx: ts.JsxEmit.ReactJSX,
        esModuleInterop: true,
        allowSyntheticDefaultImports: true,
      },
    });
    const outRel = relFile.replace(/\.tsx?$/, ".js");
    const absOut = path.join(tmpBuildDir, outRel);
    fs.mkdirSync(path.dirname(absOut), { recursive: true });
    const depth = relFile.split("/").length - 1;
    const relPrefix = depth === 0 ? "./" : "../".repeat(depth);
    const rewritten = result.outputText.replace(/require\("@\/([^"]+)"\)/g, `require("${relPrefix}$1")`);
    fs.writeFileSync(absOut, rewritten, "utf8");
  }

  const cjsRequire = createRequire(pathToFileURL(path.join(tmpBuildDir, "index.js")).href);
  mods = {
    readinessAdminApi: cjsRequire("./lib/readinessAdminApi.js"),
    ReadinessOverviewView: cjsRequire("./components/admin/readiness/ReadinessOverviewView.js").ReadinessOverviewView,
    ReadinessDiscoveryView: cjsRequire("./components/admin/readiness/ReadinessDiscoveryView.js").ReadinessDiscoveryView,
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

test("ReadinessOverviewView renders C03 embedding consumption health and error state cleanly", () => {
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessOverviewView, {
      health: { status: "healthy", service: "readiness-engine" },
      eligibleRoleCount: 4,
      eligibleVacancyCount: 2,
      totalAnalysesCount: 12,
      recentAnalyses: [],
      recentDiscoveryRuns: [],
      embeddingDiagnostics: {
        embedding_model: "sentence-transformers/all-MiniLM-L6-v2",
        expected_dimension: 384,
        scope: "all",
        total_relevant_skills: 20,
        ready_compatible_count: 15,
        excluded_from_discovery_count: 5,
        missing_embedding_count: 2,
        pending_count: 1,
        stale_count: 1,
        failed_count: 1,
        inactive_or_retired_count: 0,
        revision_mismatch_count: 0,
        hash_mismatch_count: 0,
        dimension_mismatch_count: 0,
        excluded_skills: [],
        excluded_total: 5,
        limit: 5,
        offset: 0,
      },
    }),
  );

  assert.match(html, /C03 Embedding Consumption Health/);
  assert.match(html, /Manage Embeddings in SSKS/);
  assert.match(html, /\/admin\/knowledge/);
  assert.match(html, /READY \(Usable\)/);
  assert.match(html, /15/);

  const errorHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessOverviewView, {
      health: { status: "healthy", service: "readiness-engine" },
      eligibleRoleCount: 4,
      eligibleVacancyCount: 2,
      totalAnalysesCount: 12,
      recentAnalyses: [],
      recentDiscoveryRuns: [],
      embeddingDiagnostics: null,
      embeddingDiagnosticsError: "SSKS tables unavailable (503)",
    }),
  );
  assert.match(errorHtml, /C03 embedding consumption health unavailable/);
  assert.match(errorHtml, /SSKS tables unavailable \(503\)/);
});

test("ReadinessDiscoveryView renders aggregated telemetry and excluded skills diagnostics", () => {
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessDiscoveryView, {
      initialRuns: [],
      recentAnalyses: [],
      initialDiagnostics: {
        summary: {
          total_runs: 3,
          completed_runs: 2,
          partial_runs: 0,
          failed_runs: 1,
          total_skills_requested: 18,
          total_missing_embeddings: 2,
          total_unready_embeddings: 3,
          total_pairs_evaluated: 14,
          total_pairs_above_threshold: 5,
          total_pairs_below_threshold: 9,
          total_candidates_submitted: 4,
          total_duplicates_suppressed: 1,
          total_failed_submissions: 1,
        },
        items: [],
        total: 3,
        limit: 10,
        offset: 0,
      },
      initialEmbeddingDiagnostics: {
        embedding_model: "sentence-transformers/all-MiniLM-L6-v2",
        expected_dimension: 384,
        scope: "all",
        total_relevant_skills: 10,
        ready_compatible_count: 9,
        excluded_from_discovery_count: 1,
        missing_embedding_count: 0,
        pending_count: 0,
        stale_count: 1,
        failed_count: 0,
        inactive_or_retired_count: 0,
        revision_mismatch_count: 0,
        hash_mismatch_count: 0,
        dimension_mismatch_count: 0,
        excluded_skills: [
          {
            skill_id: "SK-000099",
            preferred_name: "GraphQL",
            skill_status: "ACTIVE",
            sync_status: "STALE",
            exclusion_reason: "STALE",
            exclusion_detail: "Canonical skill text or model revision changed; existing vector is marked STALE.",
            embedding_model: "sentence-transformers/all-MiniLM-L6-v2",
          },
        ],
        excluded_total: 1,
        limit: 10,
        offset: 0,
      },
    }),
  );

  assert.match(html, /Pairs Evaluated/);
  assert.match(html, /Filtered \(&lt; Threshold\)/);
  assert.match(html, /Duplicates Suppressed/);
  assert.match(html, /C03 Embedding Consumption &amp; Excluded Skills/);
  assert.match(html, /GraphQL/);
  assert.match(html, /SK-000099/);
  assert.match(html, /STALE/);
});

test("readinessAdminApi diagnostics clients call exact endpoints and propagate 503", async () => {
  globalThis.fetch = async (url) => {
    const u = String(url);
    if (u.includes("/readiness/diagnostics/embeddings")) {
      return new Response(JSON.stringify({ detail: "SSKS unavailable" }), {
        status: 503,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(
      JSON.stringify({
        summary: { total_runs: 1 },
        items: [],
        total: 1,
        limit: 10,
        offset: 0,
      }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    );
  };

  await assert.rejects(
    () => mods.readinessAdminApi.fetchAdminEmbeddingConsumptionDiagnostics({ scope: "profiles" }),
    (err) => err.statusCode === 503 && /SSKS unavailable/.test(err.message),
  );

  const disc = await mods.readinessAdminApi.fetchAdminDiscoveryDiagnostics({ status: "FAILED" });
  assert.equal(disc.summary.total_runs, 1);
});
