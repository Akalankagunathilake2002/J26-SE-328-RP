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
const ReactDOMServer = require(path.join(FRONTEND_DIR, "node_modules", "react-dom/server"));

let tmpBuildDir;
let mods = {};

function compileModules() {
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-phase7-stage6-test-"));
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

  const writeStub = (relPath, content) => {
    const abs = path.join(tmpBuildDir, relPath);
    fs.mkdirSync(path.dirname(abs), { recursive: true });
    fs.writeFileSync(abs, content, "utf8");
  };

  writeStub(
    "lib/auth.js",
    `module.exports = {
       SESSION_COOKIE: "session",
       requireAdmin: async (p) => {
         globalThis.__STAGE6_GUARD_CALLS__ = globalThis.__STAGE6_GUARD_CALLS__ || [];
         globalThis.__STAGE6_GUARD_CALLS__.push(p);
         return { id: "admin-1", full_name: "Admin User", email: "admin@skillaro.test", role: "admin", created_at: "2026-01-01T00:00:00Z" };
       },
     };`,
  );
  writeStub(
    "lib/adminUsers.js",
    `module.exports = {
       ROLES: [
         { value: "user", label: "Student", plural: "Students", hint: "Students" },
         { value: "hr", label: "Company", plural: "Companies", hint: "Companies" },
         { value: "admin", label: "Admin", plural: "Admins", hint: "Admins" },
       ],
       listUsers: async () => globalThis.__STAGE6_USERS_MOCK__(),
     };`,
  );
  writeStub(
    "lib/jobs.js",
    `module.exports = {
       dayAgo: () => "2 days ago",
       jobsJson: async () => globalThis.__STAGE6_COMPANIES_MOCK__(),
     };`,
  );
  writeStub(
    "components/admin/UserActions.js",
    `const React = require("react");
     module.exports = {
       CreateUserForm: () => React.createElement("button", null, "Add account"),
       DeleteUserButton: () => React.createElement("button", null, "Delete"),
       ResetPasswordButton: () => React.createElement("button", null, "Reset"),
       RoleSelect: () => React.createElement("select", null),
     };`,
  );
  writeStub(
    "components/company/CompanyActions.js",
    `const React = require("react");
     module.exports = {
       CompanyReviewButtons: () => React.createElement("div", null, "Verify / Reject"),
     };`,
  );
  writeStub(
    "components/admin/IndustryProfileSyncCard.js",
    `const React = require("react");
     module.exports = {
       IndustryProfileSyncCard: () => React.createElement("div", null, "Sync Card"),
     };`,
  );
  writeStub(
    "components/jobs/ui.js",
    `const React = require("react");
     module.exports = {
       Avatar: ({ name }) => React.createElement("span", null, name),
       plural: (n, s, p) => n === 1 ? n + " " + s : n + " " + (p || s + "s"),
     };`,
  );

  const filesToCompile = [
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
    "app/admin/page.tsx",
    "app/admin/users/page.tsx",
    "app/admin/companies/page.tsx",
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
    navigation: cjsRequire("./components/admin/navigation.js"),
    AdminDashboardPage: cjsRequire("./app/admin/page.js").default,
    AdminUsersPage: cjsRequire("./app/admin/users/page.js").default,
    AdminCompaniesPage: cjsRequire("./app/admin/companies/page.js").default,
  };
}

before(() => {
  compileModules();
});

after(() => {
  delete globalThis.__STAGE6_GUARD_CALLS__;
  delete globalThis.__STAGE6_USERS_MOCK__;
  delete globalThis.__STAGE6_COMPANIES_MOCK__;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("All Admin navigation routes map cleanly to existing page files and resolve header context", () => {
  const allNavItems = [
    ...mods.navigation.ADMIN_TOP_ITEMS,
    ...mods.navigation.ADMIN_NAV_GROUPS.flatMap((g) => g.items),
  ];
  assert.equal(allNavItems.length, 15);

  for (const item of allNavItems) {
    const relPage = item.href === "/admin"
      ? "app/admin/page.tsx"
      : `app${item.href}/page.tsx`;
    assert.equal(fs.existsSync(path.join(SRC_DIR, relPage)), true, `Missing page file for ${item.href}`);
    const ctx = mods.navigation.resolveAdminRouteContext(item.href);
    assert.equal(ctx.pageLabel, item.label);
  }
});

test("AdminDashboardPage renders without buttonClasses() Server/Client boundary errors", async () => {
  globalThis.__STAGE6_GUARD_CALLS__ = [];
  const el = await mods.AdminDashboardPage();
  const html = ReactDOMServer.renderToStaticMarkup(el);
  assert.match(html, /Skillaro <em class="text-\[#5b3df5\]">Control Centre<\/em>/);
  assert.match(html, /Open Candidate Queue/);
  assert.deepEqual(globalThis.__STAGE6_GUARD_CALLS__, ["/admin"]);
});

test("AdminUsersPage aligns with PageHeader, StatusBadge, ErrorState, EmptyState, and enforces requireAdmin", async () => {
  globalThis.__STAGE6_GUARD_CALLS__ = [];
  globalThis.__STAGE6_USERS_MOCK__ = async () => ({
    users: [
      { id: "admin-1", full_name: "Admin User", email: "admin@skillaro.test", role: "admin", created_at: "2026-01-01T00:00:00Z" },
    ],
    total: 1,
    counts: { user: 4, hr: 2, admin: 1 },
  });

  const populatedEl = await mods.AdminUsersPage({ searchParams: Promise.resolve({}) });
  const populatedHtml = ReactDOMServer.renderToStaticMarkup(populatedEl);
  assert.match(populatedHtml, /<h1[^>]*font-editorial[^>]*>Manage <em class="text-\[#5b3df5\]">Users<\/em><\/h1>/);
  assert.match(populatedHtml, /Admin User/);
  assert.match(populatedHtml, /You/);
  assert.doesNotMatch(populatedHtml, /hard-shadow/);

  globalThis.__STAGE6_USERS_MOCK__ = async () => ({
    users: [],
    total: 0,
    counts: { user: 0, hr: 0, admin: 0 },
  });
  const emptyHtml = ReactDOMServer.renderToStaticMarkup(
    await mods.AdminUsersPage({ searchParams: Promise.resolve({ q: "nobody" }) }),
  );
  assert.match(emptyHtml, /No accounts match/);

  globalThis.__STAGE6_USERS_MOCK__ = async () => {
    throw new Error("Auth service unavailable");
  };
  const errHtml = ReactDOMServer.renderToStaticMarkup(
    await mods.AdminUsersPage({ searchParams: Promise.resolve({}) }),
  );
  assert.match(errHtml, /Unable to load accounts/);
  assert.match(errHtml, /Auth service unavailable/);
  assert.deepEqual(globalThis.__STAGE6_GUARD_CALLS__, ["/admin/users", "/admin/users", "/admin/users"]);
});

test("AdminCompaniesPage aligns with PageHeader, StatusBadge, ErrorState, EmptyState, and enforces requireAdmin", async () => {
  globalThis.__STAGE6_GUARD_CALLS__ = [];
  globalThis.__STAGE6_COMPANIES_MOCK__ = async () => [
    {
      company_id: "comp-1",
      name: "Acme Lanka",
      website: "https://acme.lk",
      sector: "IT",
      city: "Colombo",
      description: "Software consultancy",
      contact_name: "Nimal",
      contact_email: "nimal@acme.lk",
      status: "PENDING",
      created_at: "2026-12-01T00:00:00Z",
      verified_at: null,
      rejected_at: null,
      published: 1,
      drafts: 0,
    },
  ];

  const populatedEl = await mods.AdminCompaniesPage();
  const populatedHtml = ReactDOMServer.renderToStaticMarkup(populatedEl);
  assert.match(populatedHtml, /<h1[^>]*font-editorial[^>]*>Companies to <em class="text-\[#5b3df5\]">Verify<\/em><\/h1>/);
  assert.match(populatedHtml, /Acme Lanka/);
  assert.match(populatedHtml, /Waiting/);
  assert.doesNotMatch(populatedHtml, /hard-shadow/);

  globalThis.__STAGE6_COMPANIES_MOCK__ = async () => [];
  const emptyHtml = ReactDOMServer.renderToStaticMarkup(await mods.AdminCompaniesPage());
  assert.match(emptyHtml, /No companies awaiting verification/);

  globalThis.__STAGE6_COMPANIES_MOCK__ = async () => {
    throw new Error("C01 unreachable");
  };
  const errHtml = ReactDOMServer.renderToStaticMarkup(await mods.AdminCompaniesPage());
  assert.match(errHtml, /Unable to load companies/);
  assert.deepEqual(globalThis.__STAGE6_GUARD_CALLS__, [
    "/admin/companies",
    "/admin/companies",
    "/admin/companies",
  ]);
});
