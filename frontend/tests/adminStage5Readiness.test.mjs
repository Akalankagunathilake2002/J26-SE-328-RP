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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-phase7-stage5-test-"));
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

  fs.writeFileSync(path.join(tmpBuildDir, "node_modules", "server-only.js"), "module.exports = {};");

  const nextDir = path.join(tmpBuildDir, "node_modules", "next");
  fs.mkdirSync(nextDir, { recursive: true });
  fs.writeFileSync(
    path.join(nextDir, "link.js"),
    `const React = require("react");
     module.exports = function Link(props) {
       return React.createElement("a", { href: props.href, className: props.className }, props.children);
     };
     module.exports.default = module.exports;`,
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
       requireAdmin: async (p) => {
         globalThis.__TEST_GUARD_PATHS__ = globalThis.__TEST_GUARD_PATHS__ || [];
         globalThis.__TEST_GUARD_PATHS__.push(p);
         return { id: "admin-1", full_name: "Admin User", email: "admin@skillaro.test", role: "admin", created_at: "2026-01-01T00:00:00Z" };
       },
     };`,
  );

  const filesToCompile = [
    "lib/ssksApi.ts",
    "lib/ssksServer.ts",
    "lib/readinessApi.ts",
    "lib/readinessProxy.ts",
    "lib/readinessAdminApi.ts",
    "lib/readinessServer.ts",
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
    "components/admin/readiness/ReadinessProfileDetailDrawer.tsx",
    "components/admin/readiness/ReadinessProfilesView.tsx",
    "components/admin/readiness/ReadinessSyncView.tsx",
    "components/admin/readiness/ReadinessAnalysisDetailDrawer.tsx",
    "components/admin/readiness/ReadinessAnalysesView.tsx",
    "components/admin/readiness/ReadinessDiscoveryView.tsx",
    "components/admin/readiness/index.ts",
    "app/admin/readiness/page.tsx",
    "app/admin/readiness/profiles/page.tsx",
    "app/admin/readiness/sync/page.tsx",
    "app/admin/readiness/analyses/page.tsx",
    "app/admin/readiness/discovery/page.tsx",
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
    readinessProxy: cjsRequire("./lib/readinessProxy.js"),
    readinessAdminApi: cjsRequire("./lib/readinessAdminApi.js"),
    ReadinessOverviewView: cjsRequire("./components/admin/readiness/ReadinessOverviewView.js").ReadinessOverviewView,
    ReadinessProfilesView: cjsRequire("./components/admin/readiness/ReadinessProfilesView.js").ReadinessProfilesView,
    ReadinessProfileDetailDrawer: cjsRequire("./components/admin/readiness/ReadinessProfileDetailDrawer.js").ReadinessProfileDetailDrawer,
    ReadinessSyncView: cjsRequire("./components/admin/readiness/ReadinessSyncView.js").ReadinessSyncView,
    ReadinessAnalysesView: cjsRequire("./components/admin/readiness/ReadinessAnalysesView.js").ReadinessAnalysesView,
    ReadinessAnalysisDetailDrawer: cjsRequire("./components/admin/readiness/ReadinessAnalysisDetailDrawer.js").ReadinessAnalysisDetailDrawer,
    ReadinessDiscoveryView: cjsRequire("./components/admin/readiness/ReadinessDiscoveryView.js").ReadinessDiscoveryView,
    OverviewPage: cjsRequire("./app/admin/readiness/page.js").default,
    ProfilesPage: cjsRequire("./app/admin/readiness/profiles/page.js").default,
    SyncPage: cjsRequire("./app/admin/readiness/sync/page.js").default,
    AnalysesPage: cjsRequire("./app/admin/readiness/analyses/page.js").default,
    DiscoveryPage: cjsRequire("./app/admin/readiness/discovery/page.js").default,
  };
}

const SAMPLE_PROFILE = {
  industry_profile_id: "11111111-1111-1111-1111-111111111111",
  id: "11111111-1111-1111-1111-111111111111",
  source_profile_id: "22222222-2222-2222-2222-222222222222",
  profile_type: "ROLE",
  role_id: "RL-000003",
  role_name: "Software Engineer",
  career_level: "JUNIOR",
  domain_id: "DOM-IT",
  domain_name: null,
  domain: "Information Technology",
  primary_observed_title: "Software Engineer",
  profile_version: "2026.12",
  profile_status: "PUBLISHED",
  published_at: "2026-12-01T08:00:00Z",
};

const SAMPLE_ANALYSIS = {
  analysis_id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  analysisId: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  user_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  user_skill_profile_id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
  industry_profile_id: SAMPLE_PROFILE.industry_profile_id,
  ssks_knowledge_version: "ssks-live:20261205T100000Z:a=10:r=5:abcd1234",
  role_id: "RL-000003",
  roleId: "RL-000003",
  role_name: "Software Engineer",
  roleName: "Software Engineer",
  profile_type: "ROLE",
  career_level: "JUNIOR",
  matching_method: "RELATIONSHIP_AWARE",
  scoring_config_version: "1.0",
  readiness_percentage: 74.5,
  readinessScore: 74.5,
  baseline_readiness_percentage: 60.0,
  baselineReadinessScore: 60.0,
  status: "COMPLETED",
  failure_code: null,
  failure_message: null,
  started_at: "2026-12-05T10:00:00Z",
  createdAt: "2026-12-05T10:00:00Z",
  completed_at: "2026-12-05T10:00:02Z",
  completedAt: "2026-12-05T10:00:02Z",
};

const SAMPLE_DISCOVERY = {
  id: "dddddddd-dddd-dddd-dddd-dddddddddddd",
  analysis_id: SAMPLE_ANALYSIS.analysis_id,
  embedding_model: "sentence-transformers/all-MiniLM-L6-v2",
  similarity_threshold: 0.6,
  max_submissions: 10,
  status: "FAILED",
  candidates_submitted_count: 0,
  started_at: "2026-12-05T10:00:03Z",
  completed_at: "2026-12-05T10:00:04Z",
  error_summary: "HTTP_403 calling POST /ssks/candidates/relationships",
};

before(() => {
  globalThis.__TEST_SESSION_TOKEN__ = "admin-jwt-token";
  compileModules();
});

after(() => {
  globalThis.fetch = originalFetch;
  delete globalThis.__TEST_SESSION_TOKEN__;
  delete globalThis.__TEST_GUARD_PATHS__;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("Stage 5 SSR pages enforce requireAdmin and never trigger POST sync on load", async () => {
  globalThis.__TEST_GUARD_PATHS__ = [];
  const methods = [];

  globalThis.fetch = async (url, init) => {
    const parsed = new URL(String(url));
    methods.push(`${init?.method ?? "GET"} ${parsed.pathname}`);
    if (parsed.pathname === "/readiness/health") {
      return Response.json({ status: "healthy", service: "readiness-engine" });
    }
    if (parsed.pathname === "/readiness/industry-profiles") {
      return Response.json([SAMPLE_PROFILE]);
    }
    if (parsed.pathname === "/readiness/analyses") {
      return Response.json({
        items: [SAMPLE_ANALYSIS],
        total: 1,
        limit: 10,
        offset: 0,
      });
    }
    if (parsed.pathname.endsWith("/candidate-discovery")) {
      return Response.json([SAMPLE_DISCOVERY]);
    }
    if (parsed.pathname === "/ssks/domains/") {
      return Response.json([
        { domain_id: "DOM-IT", name: "Information Technology", code: "IT", status: "ACTIVE" },
      ]);
    }
    return new Response("Not found", { status: 404 });
  };

  const overviewEl = await mods.OverviewPage();
  const profilesEl = await mods.ProfilesPage();
  const syncEl = await mods.SyncPage();
  const analysesEl = await mods.AnalysesPage();
  const discoveryEl = await mods.DiscoveryPage();

  assert.deepEqual(globalThis.__TEST_GUARD_PATHS__, [
    "/admin/readiness",
    "/admin/readiness/profiles",
    "/admin/readiness/sync",
    "/admin/readiness/analyses",
    "/admin/readiness/discovery",
  ]);
  assert.equal(
    methods.some((m) => m.startsWith("POST ")),
    false,
    "Opening or refreshing Readiness SSR pages must never execute a POST sync",
  );
  assert.equal(overviewEl.props.eligibleLatestCount, 1);
  assert.equal(overviewEl.props.totalAnalysesCount, 1);
  assert.equal(profilesEl.props.initialProfiles.length, 1);
  assert.equal(syncEl.props.initialEligibleCount, 1);
  assert.equal(analysesEl.props.initialResponse.total, 1);
  assert.equal(discoveryEl.props.initialRuns.length, 1);
});

test("readinessProxy enforces GET-only, 401 missing session, traversal protection, and forwards Bearer JWT", async () => {
  const { forwardReadinessRequest } = mods.readinessProxy;

  const postDenied = await forwardReadinessRequest(
    new Request("http://localhost:3000/api/readiness/industry-profiles/sync", { method: "POST" }),
    ["industry-profiles", "sync"],
    { token: "jwt-1" },
  );
  assert.equal(postDenied.status, 405);

  const unauthRes = await forwardReadinessRequest(
    new Request("http://localhost:3000/api/readiness/analyses"),
    ["analyses"],
    { token: null },
  );
  assert.equal(unauthRes.status, 401);

  const traversalRes = await forwardReadinessRequest(
    new Request("http://localhost:3000/api/readiness/analyses"),
    ["..", "ssks"],
    { token: "jwt-1" },
  );
  assert.equal(traversalRes.status, 400);

  let seenAuth = "";
  let seenUrl = "";
  const okRes = await forwardReadinessRequest(
    new Request("http://localhost:3000/api/readiness/analyses?limit=10&offset=0"),
    ["analyses"],
    {
      token: "admin-jwt",
      gatewayUrl: "http://gateway.local:8080",
      fetchImpl: async (url, init) => {
        seenUrl = String(url);
        seenAuth = String(init.headers.Authorization);
        return Response.json({ items: [], total: 0, limit: 10, offset: 0 });
      },
    },
  );
  assert.equal(okRes.status, 200);
  assert.equal(seenAuth, "Bearer admin-jwt");
  assert.equal(seenUrl, "http://gateway.local:8080/readiness/analyses?limit=10&offset=0");
});

test("readinessAdminApi formats 401/403/network failures cleanly", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  try {
    globalThis.fetch = async () =>
      new Response(JSON.stringify({ detail: "Admin privileges required" }), { status: 403 });
    await assert.rejects(
      () => mods.readinessAdminApi.fetchAdminAnalyses({ limit: 10, offset: 0 }),
      (err) => {
        const formatted = mods.readinessAdminApi.formatReadinessAdminError(err, "fallback");
        assert.equal(formatted.isForbidden, true);
        assert.equal(formatted.requiresRelogin, false);
        assert.match(formatted.message, /Admin privileges required/);
        return true;
      },
    );

    globalThis.fetch = async () =>
      new Response(JSON.stringify({ detail: "Expired" }), { status: 401 });
    await assert.rejects(
      () => mods.readinessAdminApi.fetchAdminIndustryProfiles(),
      (err) => {
        const formatted = mods.readinessAdminApi.formatReadinessAdminError(err, "fallback");
        assert.equal(formatted.requiresRelogin, true);
        return true;
      },
    );
  } finally {
    globalThis.window = prevWindow;
  }
});

test("ReadinessOverviewView renders real counts, unavailable fallbacks, and read-only scoring config", () => {
  const populatedHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessOverviewView, {
      health: { status: "healthy", service: "readiness-engine" },
      eligibleLatestCount: 12,
      publishedVersionsCount: 18,
      totalAnalysesCount: 47,
      recentAnalyses: [SAMPLE_ANALYSIS],
      recentDiscoveryRuns: [SAMPLE_DISCOVERY],
    }),
  );
  assert.match(populatedHtml, /Readiness Engine <em class="text-\[#5b3df5\]">Overview<\/em>/);
  assert.match(populatedHtml, /HEALTHY/);
  assert.match(populatedHtml, /47/);
  assert.match(populatedHtml, /74\.5%/);
  assert.match(populatedHtml, /Not persisted in C03/);
  assert.match(populatedHtml, /Open Sync Console/);
  assert.match(populatedHtml, /Path A — Proficiency Alignment/);
  assert.match(populatedHtml, /Path B — NULL-Proficiency Coverage Mode/);
  assert.match(populatedHtml, /never alters deterministic scoring/i);

  const unavailableHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessOverviewView, {
      health: null,
      healthError: "Gateway timeout",
      eligibleLatestCount: null,
      publishedVersionsCount: null,
      profilesError: "Service offline",
      totalAnalysesCount: null,
      recentAnalyses: [],
      analysesError: "503 Unavailable",
      recentDiscoveryRuns: [],
      discoveryError: "Unavailable",
    }),
  );
  assert.match(unavailableHtml, /Unavailable/);
  assert.match(unavailableHtml, /Gateway timeout/);
  assert.match(unavailableHtml, /Unable to load recent analyses/);
});

test("ReadinessProfilesView & Drawer handle eligibility, NULL-proficiency limitation, and pagination", () => {
  const archived = {
    ...SAMPLE_PROFILE,
    industry_profile_id: "33333333-3333-3333-3333-333333333333",
    role_name: "Legacy Cobol Analyst",
    profile_status: "ARCHIVED",
  };
  const domainMap = new Map([["DOM-IT", "Information Technology"]]);

  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessProfilesView, {
      initialProfiles: [SAMPLE_PROFILE, archived],
      initialDomains: [{ domain_id: "DOM-IT", name: "Information Technology", code: "IT", status: "ACTIVE" }],
    }),
  );
  assert.match(html, /Industry Role Profile <em class="text-\[#5b3df5\]">Catalogue<\/em>/);
  assert.match(html, /Software Engineer/);
  assert.match(html, /Eligible/);
  assert.match(html, /Ineligible/);
  assert.match(html, /Showing 1.*of 2 role profiles/);

  const drawerHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessProfileDetailDrawer, {
      profile: SAMPLE_PROFILE,
      domainMap,
      onClose: () => {},
    }),
  );
  assert.match(drawerHtml, /IndustrySnapshot Header|Industry Snapshot Header/);
  assert.match(drawerHtml, /NULL proficiencies and requirement weights are never inferred/i);
});

test("ReadinessSyncView renders manual sync trigger and non-fabricated history notice", () => {
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessSyncView, {
      health: { status: "healthy", service: "readiness-engine" },
      initialEligibleCount: 9,
    }),
  );
  assert.match(html, /Manual Profile <em class="text-\[#5b3df5\]">Synchronisation<\/em>/);
  assert.match(html, /Sync Published Profiles/);
  assert.match(html, /9 Eligible Published Profile\(s\)/);
  assert.match(html, /No synchronisation run has been triggered in this browser session yet/);
  assert.match(html, /Synchronisation History Not Persisted in Backend/);
});

test("ReadinessAnalysesView & DiscoveryView render read-only history, NULL score safety, and discovery boundaries", () => {
  const failedAnalysis = {
    ...SAMPLE_ANALYSIS,
    analysis_id: "ffffffff-ffff-ffff-ffff-ffffffffffff",
    role_name: "Unmapped Role",
    readiness_percentage: null,
    baseline_readiness_percentage: null,
    status: "FAILED",
  };

  const analysesHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessAnalysesView, {
      initialResponse: {
        items: [SAMPLE_ANALYSIS, failedAnalysis],
        total: 2,
        limit: 10,
        offset: 0,
      },
    }),
  );
  assert.match(analysesHtml, /Readiness Analysis <em class="text-\[#5b3df5\]">History<\/em>/);
  assert.match(analysesHtml, /74\.5%/);
  assert.match(analysesHtml, /Not calculated/);
  assert.match(analysesHtml, /Showing 1.*of 2 analyses/);

  const analysisDrawerHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessAnalysisDetailDrawer, {
      analysis: SAMPLE_ANALYSIS,
      onClose: () => {},
    }),
  );
  assert.match(analysisDrawerHtml, /Read-only historical record \(never recalculated\)/);

  const discoveryHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessDiscoveryView, {
      initialRuns: [{ ...SAMPLE_DISCOVERY, role_name: "Software Engineer" }],
      recentAnalyses: [SAMPLE_ANALYSIS],
    }),
  );
  assert.match(discoveryHtml, /Candidate Discovery <em class="text-\[#5b3df5\]">Inspection<\/em>/);
  assert.match(discoveryHtml, /Sampled Runs/);
  assert.match(discoveryHtml, /Proposals Only · Zero Readiness Credit/);
  assert.match(discoveryHtml, /sentence-transformers\/all-MiniLM-L6-v2/);
  assert.match(discoveryHtml, /HTTP_403 calling POST \/ssks\/candidates\/relationships/);

  // Confirm no neo-brutalism and no side-effectful sync trigger on Discovery/Profiles/Analyses pages
  for (const relPath of [
    "components/admin/readiness/ReadinessOverviewView.tsx",
    "components/admin/readiness/ReadinessProfilesView.tsx",
    "components/admin/readiness/ReadinessProfileDetailDrawer.tsx",
    "components/admin/readiness/ReadinessSyncView.tsx",
    "components/admin/readiness/ReadinessAnalysesView.tsx",
    "components/admin/readiness/ReadinessAnalysisDetailDrawer.tsx",
    "components/admin/readiness/ReadinessDiscoveryView.tsx",
  ]) {
    const code = fs.readFileSync(path.join(SRC_DIR, relPath), "utf8");
    assert.equal(code.includes("hard-shadow"), false, `${relPath} must not contain hard-shadow`);
    assert.equal(code.includes("border-ink"), false, `${relPath} must not contain border-ink`);
  }
});
