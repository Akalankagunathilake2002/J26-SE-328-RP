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

function compileModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-phase7-stage1-test-"));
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
       const { href, className, children, title, "aria-current": ariaCurrent } = props;
       return React.createElement("a", { href, className, title, "aria-current": ariaCurrent }, children);
     };
     module.exports.default = module.exports;`,
  );
  fs.writeFileSync(
    path.join(nextDir, "image.js"),
    `const React = require("react");
     module.exports = function Image(props) {
       return React.createElement("img", { src: props.src, alt: props.alt, className: props.className });
     };
     module.exports.default = module.exports;`,
  );
  fs.writeFileSync(
    path.join(nextDir, "navigation.js"),
    `module.exports = {
       usePathname: () => globalThis.__TEST_PATHNAME__ || "/admin",
     };`,
  );

  // Stub auth, server actions, jobs, and ssksServer for layout/page SSR tests
  const writeStub = (relPath, body) => {
    const abs = path.join(tmpBuildDir, relPath);
    fs.mkdirSync(path.dirname(abs), { recursive: true });
    fs.writeFileSync(abs, body, "utf8");
  };

  writeStub(
    "app/actions/auth.js",
    `module.exports = { logout: async () => {} };`,
  );
  writeStub(
    "lib/auth.js",
    `module.exports = {
       requireAdmin: async (path) => {
         globalThis.__TEST_ADMIN_GUARD_CALLS__ = globalThis.__TEST_ADMIN_GUARD_CALLS__ || [];
         globalThis.__TEST_ADMIN_GUARD_CALLS__.push(path);
         return { id: "admin-1", full_name: "Akalanka Admin", email: "admin@skillaro.test", role: "admin", created_at: "2026-01-01T00:00:00Z" };
       },
     };`,
  );
  writeStub(
    "lib/ssksServer.js",
    `module.exports = {
       fetchServerSsksCandidateEntities: async () => globalThis.__TEST_CANDIDATE_ENTITIES__ ? globalThis.__TEST_CANDIDATE_ENTITIES__() : [],
       fetchServerSsksCandidateRelationships: async () => globalThis.__TEST_CANDIDATE_RELS__ ? globalThis.__TEST_CANDIDATE_RELS__() : [],
       fetchServerSsksSkillsPage: async () => ({ items: [], totalCount: 0, hasNextPage: false }),
       fetchServerSsksRolesPage: async () => ({ items: [], totalCount: 0, hasNextPage: false }),
       fetchServerSsksRelationshipsPage: async () => ({ items: [], totalCount: 0, hasNextPage: false }),
       fetchServerSsksSkillById: async () => null,
       fetchServerSsksDomains: async () => [],
       fetchServerSsksSources: async () => [],
     };`,
  );
  writeStub(
    "lib/readinessServer.js",
    `module.exports = {
       fetchServerReadinessHealth: async () => ({ status: "healthy", service: "readiness-engine" }),
       fetchServerReadinessIndustryProfiles: async () => [],
       fetchServerReadinessIndustryProfileById: async () => null,
       fetchServerReadinessAnalyses: async () => ({ items: [], total: 0, limit: 10, offset: 0 }),
       fetchServerReadinessAnalysisById: async () => null,
       fetchServerReadinessAnalysisReport: async () => null,
       fetchServerCandidateDiscoveryRuns: async () => [],
       fetchServerEmbeddingConsumptionDiagnostics: async () => null,
       fetchServerDiscoveryDiagnostics: async () => null,
       fetchServerReadinessSyncStatus: async () => null,
       fetchServerReadinessSettings: async () => ({ active_config_version: "1.0", settings: [] }),
       fetchServerAdminStudentDirectory: async () => ({}),
       fetchServerReadinessConfigSnapshot: async () => null,
     };`,
  );
  writeStub(
    "lib/jobs.js",
    `module.exports = {
       jobsJson: async () => globalThis.__TEST_COMPANIES__ ? globalThis.__TEST_COMPANIES__() : [],
     };`,
  );

  const filesToCompile = [
    "lib/ssksProxy.ts",
    "lib/ssksApi.ts",
    "lib/readinessSyncProxy.ts",
    "lib/readinessApi.ts",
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
    "components/admin/knowledge/knowledgeHelpers.ts",
    "components/admin/knowledge/usePaginatedCatalogue.ts",
    "components/admin/knowledge/EntityDetailDrawer.tsx",
    "components/admin/knowledge/ReadOnlyMetadataSections.tsx",
    "components/admin/knowledge/AsyncSkillCombobox.tsx",
    "components/admin/knowledge/ManageableAliasesSection.tsx",
    "components/admin/knowledge/SkillDomainsSection.tsx",
    "components/admin/knowledge/SkillDetailDrawer.tsx",
    "components/admin/knowledge/RoleDetailDrawer.tsx",
    "components/admin/knowledge/SkillsManagementView.tsx",
    "components/admin/knowledge/RolesManagementView.tsx",
    "components/admin/knowledge/RelationshipFormModal.tsx",
    "components/admin/knowledge/RelationshipDetailDrawer.tsx",
    "components/admin/knowledge/RelationshipsManagementView.tsx",
    "components/admin/knowledge/DomainsManagementView.tsx",
    "components/admin/knowledge/EmbeddingManagementSection.tsx",
    "components/admin/knowledge/index.ts",
    "components/admin/navigation.ts",
    "components/admin/AdminSidebar.tsx",
    "components/admin/AdminHeader.tsx",
    "components/admin/AdminShell.tsx",
    "components/admin/IndustryProfileSyncCard.tsx",
    "components/admin/readiness/ReadinessOverviewView.tsx",
    "components/admin/readiness/ReadinessProfileDetailDrawer.tsx",
    "components/admin/readiness/ReadinessProfilesView.tsx",
    "components/admin/readiness/ReadinessSyncView.tsx",
    "components/admin/readiness/ReadinessSettingsView.tsx",
    "components/admin/readiness/ReadinessAnalysisDetailDrawer.tsx",
    "components/admin/readiness/ReadinessAnalysesView.tsx",
    "components/admin/readiness/ReadinessDiscoveryView.tsx",
    "components/admin/readiness/index.ts",
    "components/admin/AdminStageShell.tsx",
    "app/admin/layout.tsx",
    "app/admin/page.tsx",
    "app/admin/knowledge/skills/page.tsx",
    "app/admin/knowledge/roles/page.tsx",
    "app/admin/knowledge/relationships/page.tsx",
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
    ui: cjsRequire("./components/admin/ui/index.js"),
    nav: cjsRequire("./components/admin/navigation.js"),
    AdminSidebar: cjsRequire("./components/admin/AdminSidebar.js").AdminSidebar,
    AdminHeader: cjsRequire("./components/admin/AdminHeader.js").AdminHeader,
    AdminShell: cjsRequire("./components/admin/AdminShell.js").AdminShell,
    AdminLayout: cjsRequire("./app/admin/layout.js").default,
    AdminDashboardPage: cjsRequire("./app/admin/page.js").default,
    SkillsPage: cjsRequire("./app/admin/knowledge/skills/page.js").default,
    RolesPage: cjsRequire("./app/admin/knowledge/roles/page.js").default,
    RelationshipsPage: cjsRequire("./app/admin/knowledge/relationships/page.js").default,
    ReadinessOverviewPage: cjsRequire("./app/admin/readiness/page.js").default,
    ReadinessProfilesPage: cjsRequire("./app/admin/readiness/profiles/page.js").default,
    ReadinessSyncPage: cjsRequire("./app/admin/readiness/sync/page.js").default,
    ReadinessAnalysesPage: cjsRequire("./app/admin/readiness/analyses/page.js").default,
    ReadinessDiscoveryPage: cjsRequire("./app/admin/readiness/discovery/page.js").default,
  };
}

before(() => {
  compileModules();
});

after(() => {
  delete globalThis.__TEST_PATHNAME__;
  delete globalThis.__TEST_ADMIN_GUARD_CALLS__;
  delete globalThis.__TEST_CANDIDATE_ENTITIES__;
  delete globalThis.__TEST_CANDIDATE_RELS__;
  delete globalThis.__TEST_COMPANIES__;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("navigation active-route matching distinguishes exact overview routes from sub-routes", () => {
  const { isAdminNavItemActive, resolveAdminRouteContext } = mods.nav;

  assert.equal(isAdminNavItemActive("/admin", { href: "/admin", exact: true }), true);
  assert.equal(isAdminNavItemActive("/admin/knowledge", { href: "/admin", exact: true }), false);

  assert.equal(isAdminNavItemActive("/admin/knowledge", { href: "/admin/knowledge", exact: true }), true);
  assert.equal(isAdminNavItemActive("/admin/knowledge/skills", { href: "/admin/knowledge", exact: true }), false);
  assert.equal(isAdminNavItemActive("/admin/knowledge/skills", { href: "/admin/knowledge/skills" }), true);

  assert.equal(isAdminNavItemActive("/admin/candidates", { href: "/admin/candidates", exact: true }), true);
  assert.equal(isAdminNavItemActive("/admin/candidates/entities", { href: "/admin/candidates", exact: true }), false);
  assert.equal(isAdminNavItemActive("/admin/candidates/entities", { href: "/admin/candidates/entities" }), true);

  const ctx = resolveAdminRouteContext("/admin/readiness/sync");
  assert.equal(ctx.sectionLabel, "Readiness Engine");
  assert.equal(ctx.pageLabel, "Synchronisation");
});

test("badge formatting avoids inventing counts when data is missing or zero", () => {
  const { formatBadgeCount, combineCandidatePendingCount } = mods.nav;

  assert.equal(formatBadgeCount(null), null);
  assert.equal(formatBadgeCount(undefined), null);
  assert.equal(formatBadgeCount({ count: 0 }), null);
  assert.equal(formatBadgeCount({ count: 14 }), "14");
  assert.equal(formatBadgeCount({ count: 100, capped: true }), "100+");

  assert.equal(combineCandidatePendingCount({ candidateEntities: null, candidateRelationships: null }), null);
  assert.deepEqual(
    combineCandidatePendingCount({
      candidateEntities: { count: 4, capped: false },
      candidateRelationships: { count: 7, capped: false },
    }),
    { count: 11, capped: false },
  );
  assert.deepEqual(
    combineCandidatePendingCount({
      candidateEntities: { count: 100, capped: true },
      candidateRelationships: { count: 2, capped: false },
    }),
    { count: 102, capped: true },
  );
});

test("Pagination defaults to 10 rows and supports both X-Total-Count and offset-only modes", () => {
  const { DEFAULT_ADMIN_PAGE_SIZE, computePaginationMeta, Pagination } = mods.ui;
  assert.equal(DEFAULT_ADMIN_PAGE_SIZE, 10);

  const known = computePaginationMeta({ page: 2, pageSize: 10, totalCount: 35 });
  assert.equal(known.offset, 10);
  assert.equal(known.totalPages, 4);
  assert.equal(known.rangeStart, 11);
  assert.equal(known.rangeEnd, 20);
  assert.equal(known.hasPreviousPage, true);
  assert.equal(known.hasNextPage, true);

  const offsetOnlyLast = computePaginationMeta({ page: 2, pageSize: 10, itemCount: 4 });
  assert.equal(offsetOnlyLast.totalPages, null);
  assert.equal(offsetOnlyLast.rangeStart, 11);
  assert.equal(offsetOnlyLast.rangeEnd, 14);
  assert.equal(offsetOnlyLast.hasPreviousPage, true);
  assert.equal(offsetOnlyLast.hasNextPage, false);

  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(Pagination, {
      page: 1,
      pageSize: 10,
      totalCount: 35,
      itemLabel: "skills",
      onPageChange: () => {},
    }),
  );
  assert.equal(html.includes("Showing 1–10 of 35 skills"), true);
  assert.equal(html.includes("Page 1 of 4"), true);
});

test("Reusable UI foundation components render cleanly across loading, empty, error, table, and modal states", () => {
  const {
    PageHeader,
    SectionHeader,
    Button,
    StatusBadge,
    DataTable,
    FilterBar,
    ConfirmationModal,
    resolveStatusTone,
  } = mods.ui;

  assert.equal(resolveStatusTone("ACTIVE"), "success");
  assert.equal(resolveStatusTone("PENDING"), "warning");
  assert.equal(resolveStatusTone("REJECTED"), "danger");
  assert.equal(resolveStatusTone("NEW_CANONICAL"), "violet");

  const headerHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(PageHeader, {
      eyebrow: "Shared Knowledge",
      title: "Canonical Skills",
      description: "Manage taxonomy skills.",
      breadcrumbs: [{ label: "Control Centre", href: "/admin" }, { label: "Skills" }],
      actions: React.createElement(Button, { variant: "primary", loading: true }, "Saving"),
    }),
  );
  assert.equal(headerHtml.includes("font-editorial"), true);
  assert.equal(headerHtml.includes("Canonical Skills"), true);
  assert.equal(headerHtml.includes('aria-busy="true"'), true);

  const sectionHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SectionHeader, { title: "Aliases", count: 3 }),
  );
  assert.equal(sectionHtml.includes("Aliases"), true);
  assert.equal(sectionHtml.includes(">3<"), true);

  const tableHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(DataTable, {
      columns: [
        { key: "name", header: "Skill", render: (r) => r.name },
        { key: "status", header: "Status", render: (r) => React.createElement(StatusBadge, { status: r.status }) },
      ],
      rows: [{ id: "1", name: "TypeScript", status: "ACTIVE" }],
      getRowKey: (r) => r.id,
      toolbar: React.createElement(FilterBar, { searchValue: "", onSearchChange: () => {}, searchPlaceholder: "Filter skills..." }),
    }),
  );
  assert.equal(tableHtml.includes("TypeScript"), true);
  assert.equal(tableHtml.includes("ACTIVE"), true);
  assert.equal(tableHtml.includes("Filter skills..."), true);

  const loadingHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(DataTable, {
      columns: [{ key: "name", header: "Skill", render: (r) => r.name }],
      rows: [],
      getRowKey: (r) => r.id,
      isLoading: true,
      loadingMessage: "Fetching skills...",
    }),
  );
  assert.equal(loadingHtml.includes("Fetching skills..."), true);

  const errorHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(DataTable, {
      columns: [{ key: "name", header: "Skill", render: (r) => r.name }],
      rows: [],
      getRowKey: (r) => r.id,
      error: "Gateway timeout",
      onRetry: () => {},
    }),
  );
  assert.equal(errorHtml.includes("Gateway timeout"), true);
  assert.equal(errorHtml.includes("Try again"), true);

  const closedModalHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(ConfirmationModal, {
      open: false,
      title: "Retire skill",
      description: "Cannot be seen when closed.",
      onConfirm: () => {},
      onCancel: () => {},
    }),
  );
  assert.equal(closedModalHtml, "");

  const openModalHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(ConfirmationModal, {
      open: true,
      variant: "destructive",
      title: "Retire canonical skill?",
      description: "Historical readiness references will remain intact.",
      confirmLabel: "Retire skill",
      isLoading: true,
      onConfirm: () => {},
      onCancel: () => {},
    }),
  );
  assert.equal(openModalHtml.includes('role="dialog"'), true);
  assert.equal(openModalHtml.includes("Retire canonical skill?"), true);
  assert.equal(openModalHtml.includes("disabled"), true);
});

test("AdminSidebar and AdminHeader render sections, active route, user details, and verified counts only", () => {
  globalThis.__TEST_PATHNAME__ = "/admin/candidates/entities";

  const sidebarHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.AdminSidebar, {
      badgeCounts: {
        candidateEntities: { count: 6 },
        candidateRelationships: { count: 2 },
        companies: null,
      },
    }),
  );

  for (const label of [
    "Shared Knowledge",
    "Overview",
    "Skills",
    "Roles",
    "Relationships",
    "Candidate Reviews",
    "Candidate Entities",
    "Candidate Relationships",
    "Readiness Engine",
    "Role Profiles",
    "Synchronisation",
    "Analysis History",
    "Discovery",
    "Users",
    "Companies",
  ]) {
    assert.equal(sidebarHtml.includes(label), true, `Expected sidebar to include ${label}`);
  }
  assert.equal(sidebarHtml.includes('aria-expanded="true"'), true);
  assert.equal(sidebarHtml.includes('aria-current="page"'), true);
  assert.equal(sidebarHtml.includes(">6<"), true);
  assert.equal(sidebarHtml.includes(">2<"), true);
  assert.equal(sidebarHtml.includes(">8<"), true);

  const headerHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.AdminHeader, {
      user: { full_name: "Akalanka Admin", email: "admin@skillaro.test", role: "admin" },
    }),
  );
  assert.equal(headerHtml.includes("Candidate Reviews"), true);
  assert.equal(headerHtml.includes("Candidate Entities"), true);
  assert.equal(headerHtml.includes("Akalanka Admin"), true);
  assert.equal(headerHtml.includes("ADMIN"), true);
  assert.equal(headerHtml.includes("Log out"), true);
});

test("AdminLayout handles backend count failures gracefully and Stage 1 pages enforce requireAdmin without neo-brutalism", async () => {
  globalThis.__TEST_ADMIN_GUARD_CALLS__ = [];
  globalThis.__TEST_CANDIDATE_ENTITIES__ = async () => [{ id: "e1" }, { id: "e2" }];
  globalThis.__TEST_CANDIDATE_RELS__ = async () => {
    throw new Error("SSKS unavailable");
  };
  globalThis.__TEST_COMPANIES__ = async () => [{ company_id: "c1", status: "PENDING" }];
  globalThis.__TEST_PATHNAME__ = "/admin";

  const layoutEl = await mods.AdminLayout({
    children: React.createElement("div", null, "Child body"),
  });
  const layoutHtml = ReactDOMServer.renderToStaticMarkup(layoutEl);
  assert.equal(layoutHtml.includes("Child body"), true);
  assert.equal(layoutHtml.includes(">2<"), true);
  assert.equal(layoutHtml.includes(">1<"), true);
  assert.equal(layoutHtml.includes("shadow-[4px_4px_0px_#0d0d0d]"), false);

  const pages = [
    mods.AdminDashboardPage,
    mods.SkillsPage,
    mods.RolesPage,
    mods.RelationshipsPage,
    mods.ReadinessOverviewPage,
    mods.ReadinessProfilesPage,
    mods.ReadinessSyncPage,
    mods.ReadinessAnalysesPage,
    mods.ReadinessDiscoveryPage,
  ];
  for (const PageComponent of pages) {
    const el = await PageComponent();
    const html = ReactDOMServer.renderToStaticMarkup(el);
    assert.equal(html.includes("<h1"), true);
    assert.equal(html.includes("border-2 border-ink"), false);
    assert.equal(html.includes("shadow-[4px_4px_0px_#0d0d0d]"), false);
  }
  assert.equal(globalThis.__TEST_ADMIN_GUARD_CALLS__.length >= 10, true);
});

test("buttonClasses and DEFAULT_ADMIN_PAGE_SIZE live in server-safe modules without use client directives", async () => {
  const buttonStylesSrc = fs.readFileSync(path.join(SRC_DIR, "components/admin/ui/buttonStyles.ts"), "utf8");
  const paginationUtilsSrc = fs.readFileSync(path.join(SRC_DIR, "components/admin/ui/paginationUtils.ts"), "utf8");
  const indexSrc = fs.readFileSync(path.join(SRC_DIR, "components/admin/ui/index.ts"), "utf8");
  const buttonSrc = fs.readFileSync(path.join(SRC_DIR, "components/admin/ui/Button.tsx"), "utf8");
  const paginationSrc = fs.readFileSync(path.join(SRC_DIR, "components/admin/ui/Pagination.tsx"), "utf8");

  assert.doesNotMatch(buttonStylesSrc, /["']use client["']/);
  assert.doesNotMatch(paginationUtilsSrc, /["']use client["']/);
  assert.doesNotMatch(indexSrc, /["']use client["']/);
  assert.match(buttonSrc, /^["']use client["']/);
  assert.match(paginationSrc, /^["']use client["']/);

  const { buttonClasses } = mods.ui;
  const primaryMd = buttonClasses({ variant: "primary", size: "md", className: "custom-cta" });
  assert.match(primaryMd, /bg-\[#5b3df5\]/);
  assert.match(primaryMd, /min-h-10/);
  assert.match(primaryMd, /custom-cta/);
  assert.match(primaryMd, /disabled:pointer-events-none/);

  // Verify /admin dashboard renders Candidate Queue link using server-safe buttonClasses
  const dashboardEl = await mods.AdminDashboardPage();
  const dashboardHtml = ReactDOMServer.renderToStaticMarkup(dashboardEl);
  assert.match(dashboardHtml, /Open Candidate Queue/);
  assert.match(dashboardHtml, /bg-\[#5b3df5\]/);
});
