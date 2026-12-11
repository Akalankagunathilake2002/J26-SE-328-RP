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
    "lib/readinessSyncProxy.ts",
    "lib/readinessSettingsProxy.ts",
    "lib/jobsAdminProxy.ts",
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
    "components/admin/readiness/ReadinessSettingsView.tsx",
    "components/admin/readiness/ReadinessAnalysisDetailDrawer.tsx",
    "components/admin/readiness/ReadinessAnalysesView.tsx",
    "components/admin/readiness/ReadinessDiscoveryView.tsx",
    "components/admin/readiness/index.ts",
    "app/admin/readiness/page.tsx",
    "app/admin/readiness/profiles/page.tsx",
    "app/admin/readiness/profiles/roles/page.tsx",
    "app/admin/readiness/profiles/vacancies/page.tsx",
    "app/admin/readiness/sync/page.tsx",
    "app/admin/readiness/settings/page.tsx",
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
    readinessSyncProxy: cjsRequire("./lib/readinessSyncProxy.js"),
    readinessSettingsProxy: cjsRequire("./lib/readinessSettingsProxy.js"),
    jobsAdminProxy: cjsRequire("./lib/jobsAdminProxy.js"),
    readinessAdminApi: cjsRequire("./lib/readinessAdminApi.js"),
    ReadinessOverviewView: cjsRequire("./components/admin/readiness/ReadinessOverviewView.js").ReadinessOverviewView,
    ReadinessProfilesView: cjsRequire("./components/admin/readiness/ReadinessProfilesView.js").ReadinessProfilesView,
    ReadinessProfileDetailDrawer: cjsRequire("./components/admin/readiness/ReadinessProfileDetailDrawer.js").ReadinessProfileDetailDrawer,
    ReadinessSyncView: cjsRequire("./components/admin/readiness/ReadinessSyncView.js").ReadinessSyncView,
    ReadinessSettingsView: cjsRequire("./components/admin/readiness/ReadinessSettingsView.js").ReadinessSettingsView,
    ReadinessAnalysesView: cjsRequire("./components/admin/readiness/ReadinessAnalysesView.js").ReadinessAnalysesView,
    ReadinessAnalysisDetailDrawer: cjsRequire("./components/admin/readiness/ReadinessAnalysisDetailDrawer.js").ReadinessAnalysisDetailDrawer,
    ReadinessDiscoveryView: cjsRequire("./components/admin/readiness/ReadinessDiscoveryView.js").ReadinessDiscoveryView,
    OverviewPage: cjsRequire("./app/admin/readiness/page.js").default,
    ProfilesLandingPage: cjsRequire("./app/admin/readiness/profiles/page.js").default,
    RoleProfilesPage: cjsRequire("./app/admin/readiness/profiles/roles/page.js").default,
    VacancyProfilesPage: cjsRequire("./app/admin/readiness/profiles/vacancies/page.js").default,
    SyncPage: cjsRequire("./app/admin/readiness/sync/page.js").default,
    SettingsPage: cjsRequire("./app/admin/readiness/settings/page.js").default,
    AnalysesPage: cjsRequire("./app/admin/readiness/analyses/page.js").default,
    DiscoveryPage: cjsRequire("./app/admin/readiness/discovery/page.js").default,
  };
}

const SAMPLE_ROLE_PROFILE = {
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
  is_eligible_for_readiness: true,
  published_at: "2026-12-01T08:00:00Z",
  received_at: "2026-12-02T09:00:00Z",
};

const SAMPLE_VACANCY_PROFILE = {
  industry_profile_id: "44444444-4444-4444-4444-444444444444",
  id: "44444444-4444-4444-4444-444444444444",
  source_profile_id: "55555555-5555-5555-5555-555555555555",
  profile_type: "VACANCY",
  vacancy_id: "VAC-2026-01",
  role_id: "RL-000003",
  role_name: "Backend Platform Engineer",
  career_level: "MID_LEVEL",
  domain_id: "DOM-IT",
  domain_name: null,
  domain: "Information Technology",
  primary_observed_title: "Backend Platform Engineer",
  profile_version: "2026.12",
  profile_status: "PUBLISHED",
  is_eligible_for_readiness: true,
  published_at: "2026-12-03T08:00:00Z",
  received_at: "2026-12-03T09:00:00Z",
};

const SAMPLE_ANALYSIS = {
  analysis_id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  analysisId: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
  user_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
  user_skill_profile_id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
  industry_profile_id: SAMPLE_ROLE_PROFILE.industry_profile_id,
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
  error_summary: "Upstream relationship submission denied",
};

const SAMPLE_SETTINGS_RESPONSE = {
  active_config_version: "1.0",
  settings: [
    {
      setting_key: "NARROWER_THAN_CREDIT",
      display_name: "Narrower Than Credit",
      description:
        "Coverage credit applied when a verified student skill is narrower than an industry-required skill.",
      category: "SCORING",
      value: 0.75,
      value_type: "DECIMAL",
      default_value: 0.75,
      min_value: 0.0,
      max_value: 1.0,
      updated_at: "2026-12-05T10:00:00Z",
      updated_by: "system",
    },
    {
      setting_key: "CANDIDATE_SIMILARITY_THRESHOLD",
      display_name: "Candidate Similarity Threshold",
      description:
        "Minimum cosine similarity score required before proposing a missing skill candidate.",
      category: "DISCOVERY",
      value: 0.6,
      value_type: "DECIMAL",
      default_value: 0.6,
      min_value: 0.0,
      max_value: 1.0,
      updated_at: "2026-12-05T10:00:00Z",
      updated_by: "system",
    },
  ],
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

test("Stage 7 SSR pages enforce requireAdmin, separate ROLE/VACANCY catalogues, load persisted sync status/settings, and never trigger POST sync", async () => {
  globalThis.__TEST_GUARD_PATHS__ = [];
  const methods = [];

  globalThis.fetch = async (url, init) => {
    const parsed = new URL(String(url));
    methods.push(`${init?.method ?? "GET"} ${parsed.pathname}${parsed.search}`);
    if (parsed.pathname === "/readiness/health") {
      return Response.json({ status: "healthy", service: "readiness-engine" });
    }
    if (parsed.pathname === "/readiness/industry-profiles") {
      const profileType = parsed.searchParams.get("profile_type");
      if (profileType === "VACANCY") return Response.json([SAMPLE_VACANCY_PROFILE]);
      if (profileType === "ROLE") return Response.json([SAMPLE_ROLE_PROFILE]);
      return Response.json([SAMPLE_ROLE_PROFILE, SAMPLE_VACANCY_PROFILE]);
    }
    if (parsed.pathname === "/readiness/industry-profiles/sync/status") {
      return Response.json({
        last_successful_sync_at: "2026-12-06T09:30:00Z",
        last_successful_sync_by: "admin@skillaro.test",
        last_active_catalogue_count: 2,
        history_persisted: false,
      });
    }
    if (parsed.pathname === "/readiness/settings") {
      return Response.json(SAMPLE_SETTINGS_RESPONSE);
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
  const landingEl = await mods.ProfilesLandingPage();
  const roleProfilesEl = await mods.RoleProfilesPage();
  const vacancyProfilesEl = await mods.VacancyProfilesPage();
  const syncEl = await mods.SyncPage();
  const settingsEl = await mods.SettingsPage();
  const analysesEl = await mods.AnalysesPage();
  const discoveryEl = await mods.DiscoveryPage();

  assert.deepEqual(globalThis.__TEST_GUARD_PATHS__, [
    "/admin/readiness",
    "/admin/readiness/profiles",
    "/admin/readiness/profiles/roles",
    "/admin/readiness/profiles/vacancies",
    "/admin/readiness/sync",
    "/admin/readiness/settings",
    "/admin/readiness/analyses",
    "/admin/readiness/discovery",
  ]);
  assert.equal(
    methods.some((m) => m.startsWith("POST ")),
    false,
    "Opening or refreshing Readiness SSR pages must never execute a POST sync",
  );
  assert.equal(overviewEl.props.eligibleRoleCount, 1);
  assert.equal(overviewEl.props.eligibleVacancyCount, 1);
  assert.equal(overviewEl.props.totalAnalysesCount, 1);
  assert.equal(
    overviewEl.props.syncStatus.last_successful_sync_at,
    "2026-12-06T09:30:00Z",
  );

  const landingHtml = ReactDOMServer.renderToStaticMarkup(landingEl);
  assert.match(landingHtml, /\/admin\/readiness\/profiles\/roles/);
  assert.match(landingHtml, /\/admin\/readiness\/profiles\/vacancies/);

  assert.equal(roleProfilesEl.props.profileType, "ROLE");
  assert.equal(roleProfilesEl.props.initialProfiles.length, 1);
  assert.equal(vacancyProfilesEl.props.profileType, "VACANCY");
  assert.equal(vacancyProfilesEl.props.initialProfiles.length, 1);
  assert.equal(syncEl.props.initialEligibleCount, 2);
  assert.equal(syncEl.props.syncStatus.last_successful_sync_by, "admin@skillaro.test");
  assert.equal(settingsEl.props.initialSettingsResponse.active_config_version, "1.0");
  assert.equal(analysesEl.props.initialResponse.total, 1);
  assert.equal(discoveryEl.props.initialRuns.length, 1);
});

test("readinessProxy and readinessSettingsProxy enforce auth, HTTP methods, traversal protection, and Bearer JWT forwarding", async () => {
  const { forwardReadinessRequest } = mods.readinessProxy;
  const { forwardReadinessSettingsGet, forwardReadinessSettingUpdate } =
    mods.readinessSettingsProxy;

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

  let seenUrl = "";
  let seenAuth = "";
  const settingsGetRes = await forwardReadinessSettingsGet({
    token: "admin-jwt",
    gatewayUrl: "http://gateway.local:8080",
    fetchImpl: async (url, init) => {
      seenUrl = String(url);
      seenAuth = String(init.headers.Authorization);
      return Response.json(SAMPLE_SETTINGS_RESPONSE);
    },
  });
  assert.equal(settingsGetRes.status, 200);
  assert.equal(seenUrl, "http://gateway.local:8080/readiness/settings");
  assert.equal(seenAuth, "Bearer admin-jwt");

  const settingsPutRes = await forwardReadinessSettingUpdate(
    new Request("http://localhost:3000/api/readiness/settings/NARROWER_THAN_CREDIT", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value: 0.8 }),
    }),
    "NARROWER_THAN_CREDIT",
    {
      token: "admin-jwt",
      gatewayUrl: "http://gateway.local:8080",
      fetchImpl: async (url, init) => {
        seenUrl = String(url);
        assert.equal(init.method, "PUT");
        return Response.json({ active_config_version: "cfg-new", setting: SAMPLE_SETTINGS_RESPONSE.settings[0] });
      },
    },
  );
  assert.equal(settingsPutRes.status, 200);
  assert.equal(seenUrl, "http://gateway.local:8080/readiness/settings/NARROWER_THAN_CREDIT");

  const settingsBadKeyRes = await forwardReadinessSettingUpdate(
    new Request("http://localhost:3000/api/readiness/settings/bad-key", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value: 0.8 }),
    }),
    "bad-key",
    { token: "admin-jwt" },
  );
  assert.equal(settingsBadKeyRes.status, 400);

  const settingsUnauthRes = await forwardReadinessSettingsGet({ token: null });
  assert.equal(settingsUnauthRes.status, 401);

  const { forwardReadinessSettingSnapshotGet } = mods.readinessSettingsProxy;
  const snapRes = await forwardReadinessSettingSnapshotGet("cfg-1234", {
    token: "admin-jwt",
    gatewayUrl: "http://gateway.local:8080",
    fetchImpl: async (url) => {
      seenUrl = String(url);
      return Response.json({
        config_version: "cfg-1234",
        config_payload: { NARROWER_THAN_CREDIT: 0.8 },
        created_at: "2026-12-05T10:00:00Z",
        created_by: "admin@skillaro.test",
      });
    },
  });
  assert.equal(snapRes.status, 200);
  assert.equal(seenUrl, "http://gateway.local:8080/readiness/settings/snapshots/cfg-1234");

  const snapBadVersion = await forwardReadinessSettingSnapshotGet("..", { token: "admin-jwt" });
  assert.equal(snapBadVersion.status, 400);
  const snapUnauth = await forwardReadinessSettingSnapshotGet("1.0", { token: null });
  assert.equal(snapUnauth.status, 401);

  const { forwardC01ProfilePublicationRequest } = mods.jobsAdminProxy;
  assert.equal(
    (
      await forwardC01ProfilePublicationRequest({
        token: null,
        profileId: "22222222-2222-2222-2222-222222222222",
        action: "unpublish",
      })
    ).status,
    401,
  );
  assert.equal(
    (
      await forwardC01ProfilePublicationRequest({
        token: "admin-jwt",
        profileId: "../bad",
        action: "unpublish",
      })
    ).status,
    400,
  );
  assert.equal(
    (
      await forwardC01ProfilePublicationRequest({
        token: "admin-jwt",
        profileId: "22222222-2222-2222-2222-222222222222",
        action: "delete",
      })
    ).status,
    400,
  );

  let pubUrl = "";
  let pubAuth = "";
  const pubRes = await forwardC01ProfilePublicationRequest({
    token: "admin-jwt",
    profileId: "22222222-2222-2222-2222-222222222222",
    action: "unpublish",
    gatewayUrl: "http://gateway.local:8080",
    fetchImpl: async (url, init) => {
      pubUrl = String(url);
      pubAuth = init.headers.Authorization;
      return Response.json({
        profile_id: "22222222-2222-2222-2222-222222222222",
        profile_type: "ROLE",
        profile_version: "2026-12-10",
        profile_status: "DRAFT",
        previous_status: "PUBLISHED",
        archived_sibling_count: 0,
        published_at: "2026-12-10T00:00:00Z",
      });
    },
  });
  assert.equal(pubRes.status, 200);
  assert.equal(
    pubUrl,
    "http://gateway.local:8080/jobs/admin/role-profiles/22222222-2222-2222-2222-222222222222/unpublish",
  );
  assert.equal(pubAuth, "Bearer admin-jwt");
});

test("readinessAdminApi formats 401/403/503 failures cleanly", async () => {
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

    let callUrl = "";
    let callMethod = "";
    globalThis.fetch = async (url, init) => {
      callUrl = String(url);
      callMethod = init.method;
      return new Response(
        JSON.stringify({
          profile_id: "22222222-2222-2222-2222-222222222222",
          profile_type: "ROLE",
          profile_version: "2026-12-10",
          profile_status: "DRAFT",
          previous_status: "PUBLISHED",
          archived_sibling_count: 0,
          published_at: "2026-12-10T00:00:00Z",
        }),
        { status: 200 },
      );
    };
    const updatedPub = await mods.readinessAdminApi.updateAdminIndustryProfilePublication(
      "22222222-2222-2222-2222-222222222222",
      "unpublish",
    );
    assert.equal(callMethod, "POST");
    assert.equal(
      callUrl,
      "/api/jobs/admin/role-profiles/22222222-2222-2222-2222-222222222222/unpublish",
    );
    assert.equal(updatedPub.profile_status, "DRAFT");
  } finally {
    globalThis.window = prevWindow;
  }
});

test("ReadinessOverviewView renders business-friendly control dashboard without raw endpoint paths", () => {
  const populatedHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessOverviewView, {
      health: { status: "healthy", service: "readiness-engine" },
      eligibleRoleCount: 7,
      eligibleVacancyCount: 5,
      totalAnalysesCount: 47,
      syncStatus: {
        last_successful_sync_at: "2026-12-06T09:30:00Z",
        last_successful_sync_by: "admin@skillaro.test",
        last_active_catalogue_count: 12,
        history_persisted: false,
      },
      recentAnalyses: [SAMPLE_ANALYSIS],
      recentDiscoveryRuns: [SAMPLE_DISCOVERY],
    }),
  );
  assert.match(populatedHtml, /Readiness Engine <em class="text-\[#5b3df5\]">Overview<\/em>/);
  assert.match(populatedHtml, /Operational/);
  assert.match(populatedHtml, /Eligible Role Profiles/);
  assert.match(populatedHtml, /Eligible Vacancy Profiles/);
  assert.match(populatedHtml, /47/);
  assert.match(populatedHtml, /74\.5%/);
  assert.match(populatedHtml, /\/admin\/readiness\/profiles\/roles/);
  assert.match(populatedHtml, /\/admin\/readiness\/profiles\/vacancies/);
  assert.match(populatedHtml, /\/admin\/readiness\/sync/);
  assert.match(populatedHtml, /\/admin\/readiness\/settings/);
  assert.doesNotMatch(populatedHtml, /POST \/readiness/);
  assert.doesNotMatch(populatedHtml, /GET \/readiness/);

  const unavailableHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessOverviewView, {
      health: null,
      healthError: "Gateway timeout",
      eligibleRoleCount: null,
      eligibleVacancyCount: null,
      profilesError: "Service offline",
      totalAnalysesCount: null,
      syncStatus: null,
      recentAnalyses: [],
      analysesError: "Service unavailable",
      recentDiscoveryRuns: [],
      discoveryError: "Unavailable",
    }),
  );
  assert.match(unavailableHtml, /Unavailable/);
  assert.match(unavailableHtml, /Gateway timeout/);
  assert.match(unavailableHtml, /Not recorded yet/);

  const syncErrorHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessOverviewView, {
      health: { status: "healthy", service: "readiness-engine" },
      eligibleRoleCount: 4,
      eligibleVacancyCount: 2,
      totalAnalysesCount: 10,
      syncStatus: null,
      syncStatusError: "Synchronisation checkpoint storage is not initialized (migration 005 pending).",
      recentAnalyses: [],
      recentDiscoveryRuns: [],
    }),
  );
  assert.match(syncErrorHtml, /Unavailable/);
  assert.match(syncErrorHtml, /migration 005 pending/);
  assert.doesNotMatch(syncErrorHtml, /Not recorded yet/);
});

test("ReadinessProfilesView separates Role & Vacancy catalogues, puts Career Level in column 2, and Drawer preserves NULLs and ownership", () => {
  const archived = {
    ...SAMPLE_ROLE_PROFILE,
    industry_profile_id: "33333333-3333-3333-3333-333333333333",
    role_name: "Legacy Cobol Analyst",
    profile_status: "ARCHIVED",
    is_eligible_for_readiness: false,
  };
  const domainMap = new Map([["DOM-IT", "Information Technology"]]);

  const rolesHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessProfilesView, {
      profileType: "ROLE",
      initialProfiles: [SAMPLE_ROLE_PROFILE, archived],
      initialDomains: [{ domain_id: "DOM-IT", name: "Information Technology", code: "IT", status: "ACTIVE" }],
    }),
  );
  assert.match(rolesHtml, /Role Profile <em class="text-\[#5b3df5\]">Catalogue<\/em>/);
  assert.match(
    rolesHtml,
    /<th[^>]*>Role Profile<\/th><th[^>]*>Career Level<\/th><th[^>]*>Domain<\/th>/,
  );
  assert.doesNotMatch(rolesHtml, /<th[^>]*>Type<\/th>/);
  assert.match(rolesHtml, /JUNIOR/);
  assert.match(rolesHtml, /Software Engineer/);
  assert.match(rolesHtml, /Eligible/);
  assert.match(rolesHtml, /Ineligible/);
  assert.match(rolesHtml, />Unpublish</);
  assert.match(rolesHtml, />Publish</);
  assert.match(rolesHtml, /Showing 1.*of 2 role profiles/);

  const draftRoleHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessProfilesView, {
      profileType: "ROLE",
      initialProfiles: [
        {
          ...SAMPLE_ROLE_PROFILE,
          profile_status: "DRAFT",
          is_eligible_for_readiness: false,
        },
      ],
      initialDomains: [{ domain_id: "DOM-IT", name: "Information Technology", code: "IT", status: "ACTIVE" }],
    }),
  );
  assert.match(draftRoleHtml, /UNPUBLISHED/);
  assert.match(draftRoleHtml, />Publish</);

  const vacanciesHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessProfilesView, {
      profileType: "VACANCY",
      initialProfiles: [{ ...SAMPLE_VACANCY_PROFILE, profile_version: "v1" }],
      initialDomains: [{ domain_id: "DOM-IT", name: "Information Technology", code: "IT", status: "ACTIVE" }],
    }),
  );
  assert.match(vacanciesHtml, /Vacancy Profile <em class="text-\[#5b3df5\]">Catalogue<\/em>/);
  assert.match(
    vacanciesHtml,
    /<th[^>]*>Vacancy Profile<\/th><th[^>]*>Career Level<\/th><th[^>]*>Domain<\/th>/,
  );
  assert.doesNotMatch(vacanciesHtml, /<th[^>]*>Type<\/th>/);
  assert.match(vacanciesHtml, />v1</);
  assert.doesNotMatch(vacanciesHtml, />vv1</);
  assert.match(vacanciesHtml, /MID LEVEL/);
  assert.match(vacanciesHtml, /Showing 1.*of 1 vacancy profile/);

  const richDetailProfile = {
    ...SAMPLE_ROLE_PROFILE,
    description: null,
    requirements: [
      {
        id: "req-1",
        source_requirement_id: "src-req-1",
        skill_id: "SK-001",
        candidate_skill_id: null,
        standard_name: "Python",
        primary_observed_term: "Python 3",
        observed_terms: ["Python 3"],
        mapping_status: "MAPPED",
        skill_type: "TECHNICAL",
        importance: "REQUIRED",
        demand_weight: 0.45,
        demand_frequency: 0.8,
        job_ads_containing_skill: 12,
        required_proficiency_level: null,
        required_proficiency_score: null,
        sample_evidence: [
          {
            id: "ev-1",
            site: "TopJobs",
            job_id: "JOB-99",
            text_excerpt: "Strong Python backend services experience",
          },
        ],
      },
    ],
    version_history: [
      {
        industry_profile_id: SAMPLE_ROLE_PROFILE.industry_profile_id,
        source_profile_id: SAMPLE_ROLE_PROFILE.source_profile_id,
        profile_version: "2026.12",
        profile_status: "PUBLISHED",
        is_eligible_for_readiness: true,
        published_at: "2026-12-01T08:00:00Z",
        source_created_at: "2026-12-01T07:00:00Z",
        received_at: "2026-12-02T09:00:00Z",
        is_current: true,
      },
    ],
    governance_capabilities: {
      owner_component: "Job Market Intelligence (C01)",
      snapshot_immutable: true,
      can_publish: true,
      can_unpublish_or_archive: true,
      can_edit_metadata: false,
      can_recover_version: false,
      can_inspect_history: true,
      missing_upstream_contracts: ["C01 lacks metadata edit and version recovery endpoints."],
    },
  };

  const drawerHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessProfileDetailDrawer, {
      profile: richDetailProfile,
      domainMap,
      onClose: () => {},
      onRequestPublicationChange: () => {},
    }),
  );
  assert.match(drawerHtml, /Python/);
  assert.match(drawerHtml, /Not specified \(NULL\)/);
  assert.match(drawerHtml, /Version History \(1\)/);
  assert.match(drawerHtml, /Job Market Intelligence \(C01\)/);
  assert.match(drawerHtml, /Supported via Job Market Intelligence \(C01\)/);
  assert.match(drawerHtml, />Unpublish</);
  assert.match(drawerHtml, /Missing Upstream Governance Contracts/);
});

test("ReadinessSyncView renders persisted sync timestamp cleanly without exposing raw endpoint paths", () => {
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessSyncView, {
      health: { status: "healthy", service: "readiness-engine" },
      initialEligibleCount: 9,
      syncStatus: {
        last_successful_sync_at: "2026-12-06T09:30:00Z",
        last_successful_sync_by: "admin@skillaro.test",
        last_active_catalogue_count: 9,
        history_persisted: false,
      },
    }),
  );
  assert.match(html, /Profile <em class="text-\[#5b3df5\]">Synchronisation<\/em>/);
  assert.match(html, /Career Readiness Engine Online/);
  assert.match(html, /Sync Published Profiles/);
  assert.match(html, /9 Eligible Profile\(s\)/);
  assert.match(html, /Last Successful Synchronisation:/);
  assert.match(html, /admin@skillaro\.test/);
  assert.doesNotMatch(html, /POST \/readiness\/industry-profiles\/sync/);

  const syncErrorHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessSyncView, {
      health: { status: "healthy", service: "readiness-engine" },
      initialEligibleCount: 9,
      syncStatus: null,
      syncStatusError: "Synchronisation checkpoint storage is not initialized (migration 005 pending).",
    }),
  );
  assert.match(syncErrorHtml, /Unavailable \(Synchronisation checkpoint storage is not initialized/);
  assert.doesNotMatch(syncErrorHtml, /No clean synchronisation recorded yet/);
});

test("ReadinessSettingsView renders grouped settings, types, bounds, and immutable safeguard", () => {
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessSettingsView, {
      initialSettingsResponse: SAMPLE_SETTINGS_RESPONSE,
    }),
  );
  assert.match(html, /Readiness Engine <em class="text-\[#5b3df5\]">Settings<\/em>/);
  assert.match(html, /Active Snapshot: 1\.0/);
  assert.match(html, /Scoring &amp; Relationship Coverage Credits/);
  assert.match(html, /Candidate Discovery Configuration/);
  assert.match(html, /Narrower Than Credit/);
  assert.match(html, /NARROWER_THAN_CREDIT/);
  assert.match(html, /0\.75/);
  assert.match(html, /Candidate Similarity Threshold/);
  assert.match(html, /Completed historical analyses are never recalculated/);
});

test("ReadinessAnalysesView & DiscoveryView render refined history, NULL safety, historical config refs, and governance without raw endpoints", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  try {
    globalThis.fetch = async () => new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    const missingSnap = await mods.readinessAdminApi.fetchAdminReadinessConfigSnapshot("v-legacy");
    assert.equal(missingSnap, null);
  } finally {
    globalThis.window = prevWindow;
  }

  const failedAnalysis = {
    ...SAMPLE_ANALYSIS,
    analysis_id: "ffffffff-ffff-ffff-ffff-ffffffffffff",
    role_name: "Unmapped Role",
    readiness_percentage: null,
    baseline_readiness_percentage: null,
    status: "FAILED",
    failure_code: "NO_ASSESSABLE_REQUIREMENTS",
    failure_message: "No assessable canonical skills found.",
  };
  const processingAnalysis = {
    ...SAMPLE_ANALYSIS,
    analysis_id: "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee",
    role_name: "Cloud Architect",
    readiness_percentage: null,
    baseline_readiness_percentage: null,
    status: "PROCESSING",
    completed_at: null,
  };
  const studentDirectory = {
    [SAMPLE_ANALYSIS.user_id]: {
      id: SAMPLE_ANALYSIS.user_id,
      full_name: "Kasun Perera",
      email: "kasun@skillaro.test",
    },
  };

  const analysesHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessAnalysesView, {
      initialResponse: {
        items: [SAMPLE_ANALYSIS, failedAnalysis, processingAnalysis],
        total: 3,
        limit: 10,
        offset: 0,
      },
      studentDirectory,
      roleOptions: [{ value: "RL-000003", label: "Software Engineer (JUNIOR)" }],
    }),
  );
  assert.match(analysesHtml, /Readiness Analysis <em class="text-\[#5b3df5\]">History<\/em>/);
  assert.match(analysesHtml, /AN-AAAAAAAA/);
  assert.match(analysesHtml, /Kasun Perera/);
  assert.match(analysesHtml, /74\.5%/);
  assert.match(analysesHtml, /Not calculated/);
  assert.match(analysesHtml, /v1\.0/);
  assert.match(analysesHtml, /Showing 1.*of 3 analyses/);
  assert.doesNotMatch(analysesHtml, /POST \/readiness/);

  const completedDrawerHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessAnalysisDetailDrawer, {
      analysis: SAMPLE_ANALYSIS,
      studentDirectory,
      onClose: () => {},
    }),
  );
  assert.match(completedDrawerHtml, /Read-only historical record \(never recalculated\)/);
  assert.match(completedDrawerHtml, /Kasun Perera/);
  assert.match(completedDrawerHtml, /Config v1\.0/);
  assert.match(completedDrawerHtml, /Explanation Report/);
  assert.match(completedDrawerHtml, /Does Not Modify Score/);

  const failedDrawerHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessAnalysisDetailDrawer, {
      analysis: failedAnalysis,
      onClose: () => {},
    }),
  );
  assert.match(failedDrawerHtml, /Evaluation Failed/);
  assert.match(failedDrawerHtml, /Not calculated/);
  assert.doesNotMatch(failedDrawerHtml, /Explanation Report/);

  const processingDrawerHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessAnalysisDetailDrawer, {
      analysis: processingAnalysis,
      onClose: () => {},
    }),
  );
  assert.match(processingDrawerHtml, /Evaluation In Progress \(PROCESSING\)/);

  const discoveryHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessDiscoveryView, {
      initialRuns: [
        {
          ...SAMPLE_DISCOVERY,
          role_name: "Software Engineer",
          error_summary: "HTTP_403 calling POST /ssks/candidates/relationships",
        },
      ],
      recentAnalyses: [SAMPLE_ANALYSIS],
    }),
  );
  assert.match(discoveryHtml, /Candidate Discovery <em class="text-\[#5b3df5\]">Inspection<\/em>/);
  assert.match(discoveryHtml, /Proposals Only · Zero Readiness Credit/);
  assert.match(discoveryHtml, /sentence-transformers\/all-MiniLM-L6-v2/);
  assert.match(discoveryHtml, /\/admin\/candidates/);
  assert.match(discoveryHtml, /Threshold ≥ 0\.60 · Limit 10/);
  assert.match(discoveryHtml, /Proposal submission to Shared Skill Knowledge Service/);
  assert.doesNotMatch(discoveryHtml, /POST \/ssks\/candidates\/relationships/);
  assert.doesNotMatch(discoveryHtml, /GET \/readiness\/analyses/);
  assert.doesNotMatch(discoveryHtml, /Auto[- ]?Approve/i);

  const emptyDiscoveryHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessDiscoveryView, {
      initialRuns: [],
      recentAnalyses: [],
    }),
  );
  assert.match(emptyDiscoveryHtml, /No candidate discovery activity recorded/);

  const partialDiscoveryHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.ReadinessDiscoveryView, {
      initialRuns: [
        {
          ...SAMPLE_DISCOVERY,
          status: "PARTIAL",
          candidates_submitted_count: 2,
          failed_submissions_count: 1,
          error_summary: "Partial submission failures: 2 created, 1 failed (MAX_RETRIES_EXCEEDED)",
        },
      ],
      recentAnalyses: [SAMPLE_ANALYSIS],
    }),
  );
  assert.match(partialDiscoveryHtml, /PARTIAL/);
  assert.match(partialDiscoveryHtml, /Partial submission failures: 2 created, 1 failed/);

  for (const relPath of [
    "components/admin/readiness/ReadinessOverviewView.tsx",
    "components/admin/readiness/ReadinessProfilesView.tsx",
    "components/admin/readiness/ReadinessProfileDetailDrawer.tsx",
    "components/admin/readiness/ReadinessSyncView.tsx",
    "components/admin/readiness/ReadinessSettingsView.tsx",
    "components/admin/readiness/ReadinessAnalysesView.tsx",
    "components/admin/readiness/ReadinessAnalysisDetailDrawer.tsx",
    "components/admin/readiness/ReadinessDiscoveryView.tsx",
  ]) {
    const code = fs.readFileSync(path.join(SRC_DIR, relPath), "utf8");
    assert.equal(code.includes("hard-shadow"), false, `${relPath} must not contain hard-shadow`);
    assert.equal(code.includes("border-ink"), false, `${relPath} must not contain border-ink`);
  }
});
