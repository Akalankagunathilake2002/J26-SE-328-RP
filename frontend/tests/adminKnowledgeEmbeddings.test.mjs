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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "ssks-stage2-1-emb-test-"));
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
    "lib/ssksProxy.ts",
    "lib/ssksApi.ts",
    "components/admin/navigation.ts",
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
    "components/admin/knowledge/EmbeddingManagementSection.tsx",
    "components/admin/SharedKnowledgeView.tsx",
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
    ssksApi: cjsRequire("./lib/ssksApi.js"),
    navigation: cjsRequire("./components/admin/navigation.js"),
    EmbeddingManagementSection: cjsRequire("./components/admin/knowledge/EmbeddingManagementSection.js").EmbeddingManagementSection,
    SharedKnowledgeView: cjsRequire("./components/admin/SharedKnowledgeView.js").SharedKnowledgeView,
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

test("standalone /admin/knowledge/embeddings route and nav entry are removed", () => {
  const allHrefs = mods.navigation.ADMIN_NAV_GROUPS.flatMap((g) => g.items.map((i) => i.href));
  assert.equal(allHrefs.includes("/admin/knowledge/embeddings"), false);
  assert.equal(
    fs.existsSync(path.join(SRC_DIR, "app", "admin", "knowledge", "embeddings", "page.tsx")),
    false,
  );
  assert.equal(
    fs.existsSync(path.join(SRC_DIR, "components", "admin", "knowledge", "EmbeddingsManagementView.tsx")),
    false,
  );
});

test("EmbeddingManagementSection renders summary counts, model info, readiness, and action buttons", () => {
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.EmbeddingManagementSection, {
      summary: {
        embedding_model: "sentence-transformers/all-MiniLM-L6-v2",
        model_revision: "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        embedding_dimension: 384,
        total_active_skills: 10,
        ready_count: 7,
        pending_count: 1,
        stale_count: 1,
        failed_count: 1,
        not_required_count: 2,
        missing_status_count: 0,
        last_synced_at: "2026-12-13T10:00:00Z",
        last_failure_at: "2026-12-13T10:05:00Z",
        latest_job: {
          job_id: "11111111-1111-1111-1111-111111111111",
          embedding_model: "sentence-transformers/all-MiniLM-L6-v2",
          model_revision: "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
          trigger_type: "PENDING_STALE",
          status: "PARTIAL",
          batch_size: 32,
          total_eligible: 3,
          processed_count: 3,
          success_count: 2,
          failed_count: 1,
          remaining_count: 0,
          progress_percent: 100,
          created_at: "2026-12-13T10:00:00Z",
          started_at: "2026-12-13T10:00:01Z",
          completed_at: "2026-12-13T10:00:05Z",
          updated_at: "2026-12-13T10:00:05Z",
        },
      },
      error: null,
      onRefreshSummary: async () => {},
    }),
  );

  assert.match(html, /Canonical Vector Index/);
  assert.match(html, /sentence-transformers\/all-MiniLM-L6-v2/);
  assert.match(html, /1110a243fdf4/);
  assert.match(html, /70%/);
  assert.match(html, /Batch: PARTIAL/);
  assert.match(html, /Generate Pending \/ Stale/);
  assert.match(html, /Retry Failed \(1\)/);
  assert.match(html, /View Generation Details/);
  assert.match(html, /Inspect Failures \(1\)/);
});

test("EmbeddingManagementSection renders empty and error states without fabricating zero counts", () => {
  const emptyHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.EmbeddingManagementSection, {
      summary: {
        embedding_model: "sentence-transformers/all-MiniLM-L6-v2",
        model_revision: "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        embedding_dimension: 384,
        total_active_skills: 5,
        ready_count: 5,
        pending_count: 0,
        stale_count: 0,
        failed_count: 0,
        not_required_count: 0,
        missing_status_count: 0,
        last_synced_at: null,
        last_failure_at: null,
        latest_job: null,
      },
      error: null,
      onRefreshSummary: async () => {},
    }),
  );
  assert.match(emptyHtml, /All eligible active skills are up to date/);
  assert.match(emptyHtml, /100%/);

  const errorHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.EmbeddingManagementSection, {
      summary: null,
      error: "SSKS backend unreachable (503)",
      onRefreshSummary: async () => {},
    }),
  );
  assert.match(errorHtml, /Embedding lifecycle summary unavailable/);
  assert.match(errorHtml, /SSKS backend unreachable \(503\)/);
  assert.doesNotMatch(errorHtml, /Canonical Vector Index/);
});

test("embedding batch and failure API clients call expected routes and propagate 409 errors", async () => {
  const calls = [];
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method || "GET" });
    const u = String(url);
    if (u.endsWith("/ssks/embeddings/jobs/generate")) {
      return new Response(JSON.stringify({ detail: "An embedding generation job is already in progress." }), {
        status: 409,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (u.includes("/ssks/embeddings/skills/failures")) {
      return new Response(
        JSON.stringify([
          {
            skill_id: "SK-000010",
            skill_name: "BadSkill",
            sync_status: "FAILED",
            embedding_model: "sentence-transformers/all-MiniLM-L6-v2",
            model_revision: "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
            retry_count: 1,
            last_error: "Vector dimension mismatch",
            requested_at: "2026-12-13T10:00:00Z",
          },
        ]),
        {
          status: 200,
          headers: { "Content-Type": "application/json", "X-Total-Count": "1" },
        },
      );
    }
    if (u.endsWith("/ssks/embeddings/skills/SK-000010/retry")) {
      return new Response(JSON.stringify({ job_id: "job-1", status: "QUEUED", trigger_type: "SINGLE_RETRY" }), {
        status: 202,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify({ job_id: "job-2", status: "QUEUED", trigger_type: "RETRY_FAILED" }), {
      status: 202,
      headers: { "Content-Type": "application/json" },
    });
  };

  await assert.rejects(
    () => mods.ssksApi.startSsksEmbeddingGenerationJob(),
    (err) => err.status === 409 && /already in progress/i.test(err.detail || err.message),
  );

  const failures = await mods.ssksApi.fetchSsksEmbeddingFailuresPage({ limit: 10, offset: 0 });
  assert.equal(failures.totalCount, 1);
  assert.equal(failures.items[0].skill_id, "SK-000010");

  const singleRetry = await mods.ssksApi.retrySsksSingleSkillEmbedding("SK-000010");
  assert.equal(singleRetry.trigger_type, "SINGLE_RETRY");

  const bulkRetry = await mods.ssksApi.startSsksRetryFailedEmbeddingsJob();
  assert.equal(bulkRetry.trigger_type, "RETRY_FAILED");
});
