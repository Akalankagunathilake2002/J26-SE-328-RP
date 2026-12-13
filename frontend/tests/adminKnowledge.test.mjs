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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-phase7-stage2-test-"));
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
         return { id: "admin-1", full_name: "Admin", email: "admin@skillaro.test", role: "admin", created_at: "2026-01-01T00:00:00Z" };
       },
     };`,
  );

  const filesToCompile = [
    "lib/ssksProxy.ts",
    "lib/ssksApi.ts",
    "lib/ssksServer.ts",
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
    "app/admin/knowledge/skills/page.tsx",
    "app/admin/knowledge/roles/page.tsx",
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
    ssksProxy: cjsRequire("./lib/ssksProxy.js"),
    ssksApi: cjsRequire("./lib/ssksApi.js"),
    ssksServer: cjsRequire("./lib/ssksServer.js"),
    knowledge: cjsRequire("./components/admin/knowledge/index.js"),
    ui: cjsRequire("./components/admin/ui/index.js"),
    SkillsPage: cjsRequire("./app/admin/knowledge/skills/page.js").default,
    RolesPage: cjsRequire("./app/admin/knowledge/roles/page.js").default,
  };
}

function makeSkill(idx, overrides = {}) {
  return {
    skill_id: `SK-${String(idx).padStart(6, "0")}`,
    preferred_name: `Skill ${idx}`,
    description: `Description for skill ${idx}`,
    skill_type: "PROGRAMMING_SKILL",
    skill_nature: "TECHNICAL",
    status: "ACTIVE",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-02T00:00:00Z",
    ...overrides,
  };
}

function makeRole(idx, overrides = {}) {
  return {
    role_id: `RL-${String(idx).padStart(6, "0")}`,
    preferred_name: `Role ${idx}`,
    description: `Description for role ${idx}`,
    domain_id: "DOM-IT",
    status: "ACTIVE",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-02T00:00:00Z",
    ...overrides,
  };
}

const SAMPLE_DOMAINS = [
  { domain_id: "DOM-IT", name: "Information Technology", code: "IT", description: null, status: "ACTIVE" },
  { domain_id: "DOM-OLD", name: "Legacy Domain", code: "OLD", description: null, status: "RETIRED" },
];

const SAMPLE_SOURCES = [
  {
    source_id: "src-1",
    source_code: "ESCO",
    source_name: "ESCO Taxonomy",
    source_version: "1.2.1",
    last_synced_at: null,
  },
];

before(() => {
  globalThis.__TEST_SESSION_TOKEN__ = "admin-jwt-stage2";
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

test("proxy forwards X-Total-Count when provided by upstream", async () => {
  const res = await mods.ssksProxy.forwardSsksRequest(
    new Request("http://localhost:3000/api/ssks/skills?limit=11&offset=0"),
    ["skills"],
    {
      token: "jwt-1",
      fetchImpl: async () =>
        new Response("[]", {
          status: 200,
          headers: { "Content-Type": "application/json", "X-Total-Count": "42" },
        }),
    },
  );
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("X-Total-Count"), "42");
});

test("skills and roles paginated API clients send server-side filters, limit+1 lookahead, and parse X-Total-Count", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  try {
    const calls = [];
    globalThis.fetch = async (url) => {
      calls.push(String(url));
      if (String(url).includes("/skills?")) {
        return new Response(JSON.stringify(Array.from({ length: 11 }, (_, i) => makeSkill(i + 1))), {
          status: 200,
          headers: { "Content-Type": "application/json", "X-Total-Count": "28" },
        });
      }
      return new Response(JSON.stringify([makeRole(1), makeRole(2)]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    };

    const skillsRes = await mods.ssksApi.fetchSsksSkillsPage({
      limit: 10,
      offset: 10,
      status: "ACTIVE",
      skill_type: "KNOWLEDGE",
      skill_nature: "TECHNICAL",
      domain_id: "DOM-IT",
      search: "python",
    });
    assert.equal(skillsRes.items.length, 10);
    assert.equal(skillsRes.hasNextPage, true);
    assert.equal(skillsRes.totalCount, 28);
    assert.equal(calls[0].includes("/api/ssks/skills?"), true);
    assert.equal(calls[0].includes("limit=11"), true);
    assert.equal(calls[0].includes("offset=10"), true);
    assert.equal(calls[0].includes("status=ACTIVE"), true);
    assert.equal(calls[0].includes("skill_type=KNOWLEDGE"), true);
    assert.equal(calls[0].includes("skill_nature=TECHNICAL"), true);
    assert.equal(calls[0].includes("domain_id=DOM-IT"), true);
    assert.equal(calls[0].includes("search=python"), true);

    const rolesRes = await mods.ssksApi.fetchSsksRolesPage({
      limit: 10,
      offset: 0,
      domain_id: "DOM-IT",
      search: "Engineer",
    });
    assert.equal(rolesRes.items.length, 2);
    assert.equal(rolesRes.hasNextPage, false);
    assert.equal(rolesRes.totalCount, null);
    assert.equal(calls[1].includes("/api/ssks/roles?"), true);
    assert.equal(calls[1].includes("limit=11"), true);
  } finally {
    if (prevWindow === undefined) delete globalThis.window;
    else globalThis.window = prevWindow;
  }
});

test("detail, update, and retire API clients use exact SSKS routes and propagate 409/422 errors", async () => {
  const prevWindow = globalThis.window;
  globalThis.window = {};
  try {
    const calls = [];
    globalThis.fetch = async (url, init) => {
      const u = String(url);
      const method = init?.method ?? "GET";
      calls.push({ url: u, method, body: init?.body ? JSON.parse(String(init.body)) : null });

      if (u.includes("/relationships?") && u.includes("source_skill_id=")) {
        return Response.json([
          {
            relationship_id: "rel-1",
            source_skill_id: "SK-000001",
            target_skill_id: "SK-000002",
            relationship_type: "RELATED_TO",
            verification_status: "VERIFIED",
            source_id: null,
            evidence_note: null,
            created_at: "2026-01-01T00:00:00Z",
            updated_at: "2026-01-01T00:00:00Z",
          },
        ]);
      }
      if (u.includes("/relationships?") && u.includes("target_skill_id=")) {
        return Response.json([
          {
            relationship_id: "rel-1",
            source_skill_id: "SK-000001",
            target_skill_id: "SK-000002",
            relationship_type: "RELATED_TO",
            verification_status: "VERIFIED",
            source_id: null,
            evidence_note: null,
            created_at: "2026-01-01T00:00:00Z",
            updated_at: "2026-01-01T00:00:00Z",
          },
          {
            relationship_id: "rel-2",
            source_skill_id: "SK-000003",
            target_skill_id: "SK-000001",
            relationship_type: "PART_OF",
            verification_status: "VERIFIED",
            source_id: null,
            evidence_note: null,
            created_at: "2026-01-01T00:00:00Z",
            updated_at: "2026-01-01T00:00:00Z",
          },
        ]);
      }
      if (u === "/api/ssks/skills/SK-000001" && method === "GET") {
        return Response.json(makeSkill(1));
      }
      if (u === "/api/ssks/skills/SK-000001/domains" && method === "GET") {
        return Response.json([SAMPLE_DOMAINS[0]]);
      }
      if (u.startsWith("/api/ssks/skills/SK-000001/aliases") && method === "GET") {
        return Response.json([{ alias_id: "a1", skill_id: "SK-000001", alias_text: "Py", normalized_alias: "py", source_id: "src-1", verification_status: "VERIFIED" }]);
      }
      if (u.startsWith("/api/ssks/skills/SK-000001/external-ids") && method === "GET") {
        return Response.json([{ external_id: "e1", skill_id: "SK-000001", source_id: "src-1", external_identifier: "http://data.europa.eu/esco/skill/1" }]);
      }
      if (u === "/api/ssks/roles/RL-000001" && method === "GET") {
        return Response.json(makeRole(1));
      }
      if (u.startsWith("/api/ssks/roles/RL-000001/aliases") && method === "GET") {
        return Response.json([{ alias_id: "ra1", role_id: "RL-000001", alias_text: "SWE", normalized_alias: "swe", source_id: null, verification_status: "UNVERIFIED" }]);
      }
      if (u.startsWith("/api/ssks/roles/RL-000001/external-ids") && method === "GET") {
        return Response.json([]);
      }
      if (u === "/api/ssks/skills/SK-000001" && method === "PATCH") {
        if (init?.body && String(init.body).includes("Duplicate")) {
          return Response.json({ detail: "A canonical skill with normalized name 'Duplicate' already exists" }, { status: 409 });
        }
        return Response.json(makeSkill(1, { preferred_name: "Python 3" }));
      }
      if (u === "/api/ssks/skills/SK-000001/retire" && method === "POST") {
        return Response.json(makeSkill(1, { status: "RETIRED" }));
      }
      if (u === "/api/ssks/roles/RL-000001" && method === "PATCH") {
        return Response.json(
          { detail: "Domain 'DOM-OLD' is not ACTIVE (status: RETIRED)" },
          { status: 422 },
        );
      }
      if (u === "/api/ssks/roles/RL-000001/retire" && method === "POST") {
        return Response.json(makeRole(1, { status: "RETIRED" }));
      }
      return Response.json([]);
    };

    const skillDetail = await mods.ssksApi.fetchSsksSkillById("SK-000001");
    assert.equal(skillDetail.skill_id, "SK-000001");
    const skillDomains = await mods.ssksApi.fetchSsksSkillDomains("SK-000001");
    assert.equal(skillDomains.length, 1);
    const skillAliases = await mods.ssksApi.fetchSsksSkillAliases("SK-000001");
    assert.equal(skillAliases[0].alias_text, "Py");
    const skillExternalIds = await mods.ssksApi.fetchSsksSkillExternalIds("SK-000001");
    assert.equal(skillExternalIds[0].source_id, "src-1");

    const roleDetail = await mods.ssksApi.fetchSsksRoleById("RL-000001");
    assert.equal(roleDetail.role_id, "RL-000001");
    const roleAliases = await mods.ssksApi.fetchSsksRoleAliases("RL-000001");
    assert.equal(roleAliases[0].alias_text, "SWE");
    const roleExternalIds = await mods.ssksApi.fetchSsksRoleExternalIds("RL-000001");
    assert.equal(roleExternalIds.length, 0);

    const rels = await mods.ssksApi.fetchSsksRelationshipsForSkill("SK-000001");
    assert.equal(rels.length, 2);

    const updatedSkill = await mods.ssksApi.updateSsksSkill("SK-000001", { preferred_name: "Python 3" });
    assert.equal(updatedSkill.preferred_name, "Python 3");

    await assert.rejects(
      () => mods.ssksApi.updateSsksSkill("SK-000001", { preferred_name: "Duplicate" }),
      (err) => err instanceof mods.ssksApi.SsksApiError && err.status === 409 && /already exists/.test(err.message),
    );

    const retiredSkill = await mods.ssksApi.retireSsksSkill("SK-000001");
    assert.equal(retiredSkill.status, "RETIRED");

    await assert.rejects(
      () => mods.ssksApi.updateSsksRole("RL-000001", { domain_id: "DOM-OLD" }),
      (err) => err instanceof mods.ssksApi.SsksApiError && err.status === 422 && /not ACTIVE/.test(err.message),
    );

    const retiredRole = await mods.ssksApi.retireSsksRole("RL-000001");
    assert.equal(retiredRole.status, "RETIRED");
  } finally {
    if (prevWindow === undefined) delete globalThis.window;
    else globalThis.window = prevWindow;
  }
});

test("edit validation and update payload builders enforce field rules and immutability", () => {
  const {
    validateSkillEditInput,
    buildSkillUpdatePayload,
    validateRoleEditInput,
    buildRoleUpdatePayload,
  } = mods.knowledge;

  assert.equal(
    Boolean(
      validateSkillEditInput({
        preferred_name: "   ",
        description: "",
        skill_type: "KNOWLEDGE",
        skill_nature: "TECHNICAL",
        status: "ACTIVE",
      }).preferred_name,
    ),
    true,
  );
  assert.equal(
    Boolean(
      validateSkillEditInput({
        preferred_name: "x".repeat(256),
        description: "",
        skill_type: "KNOWLEDGE",
        skill_nature: "TECHNICAL",
        status: "ACTIVE",
      }).preferred_name,
    ),
    true,
  );

  const skillPayload = buildSkillUpdatePayload(makeSkill(1), {
    preferred_name: "  Skill 1 Updated  ",
    description: "",
    skill_type: "PROGRAMMING_SKILL",
    skill_nature: "",
    status: "ACTIVE",
  });
  assert.deepEqual(skillPayload, {
    preferred_name: "Skill 1 Updated",
    description: null,
    skill_nature: null,
  });
  assert.equal("skill_id" in skillPayload, false);

  assert.equal(
    Boolean(
      validateRoleEditInput({
        preferred_name: "",
        description: "",
        domain_id: "",
        status: "ACTIVE",
      }).preferred_name,
    ),
    true,
  );

  const rolePayload = buildRoleUpdatePayload(makeRole(1), {
    preferred_name: "Role 1",
    description: "Description for role 1",
    domain_id: "",
    status: "INACTIVE",
  });
  assert.deepEqual(rolePayload, {
    domain_id: null,
    status: "INACTIVE",
  });
  assert.equal("role_id" in rolePayload, false);
});

test("SSR skills and roles pages fetch only 10-row page + reference data and handle API errors", async () => {
  globalThis.__TEST_GUARD_PATHS__ = [];
  const requestedUrls = [];
  globalThis.fetch = async (url) => {
    const u = String(url);
    requestedUrls.push(u);
    if (u.includes("/ssks/skills/")) {
      return Response.json(Array.from({ length: 10 }, (_, i) => makeSkill(i + 1)));
    }
    if (u.includes("/ssks/roles/")) {
      return Response.json(Array.from({ length: 3 }, (_, i) => makeRole(i + 1)));
    }
    if (u.includes("/ssks/domains/")) {
      return Response.json(SAMPLE_DOMAINS);
    }
    if (u.includes("/ssks/sources")) {
      return Response.json(SAMPLE_SOURCES);
    }
    return Response.json([]);
  };

  const skillsPageEl = await mods.SkillsPage();
  const skillsHtml = ReactDOMServer.renderToStaticMarkup(skillsPageEl);
  assert.equal(skillsHtml.includes("Skill 1"), true);
  assert.equal(skillsHtml.includes("SK-000010"), true);
  assert.equal(skillsHtml.includes("Showing 1–10 skills"), true);

  const rolesPageEl = await mods.RolesPage();
  const rolesHtml = ReactDOMServer.renderToStaticMarkup(rolesPageEl);
  assert.equal(rolesHtml.includes("Role 1"), true);
  assert.equal(rolesHtml.includes("Information Technology"), true);
  assert.equal(rolesHtml.includes("Showing 1–3 roles"), true);

  // Confirm no full-catalogue limit=500 calls were triggered
  assert.equal(requestedUrls.some((u) => u.includes("limit=500")), false);
  assert.equal(requestedUrls.some((u) => u.includes("/ssks/skills/?limit=11&offset=0")), true);
  assert.equal(requestedUrls.some((u) => u.includes("/ssks/roles/?limit=11&offset=0")), true);
  assert.deepEqual(globalThis.__TEST_GUARD_PATHS__, [
    "/admin/knowledge/skills",
    "/admin/knowledge/roles",
  ]);
});

test("SkillsManagementView and RolesManagementView render empty, error, detail drawer, and edit forms cleanly", () => {
  const { SkillsManagementView, RolesManagementView, SkillDetailDrawer, RoleDetailDrawer } = mods.knowledge;

  const emptySkillsHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SkillsManagementView, {
      initialPage: { items: [], totalCount: 0, hasNextPage: false },
      initialDomains: SAMPLE_DOMAINS,
      initialSources: SAMPLE_SOURCES,
    }),
  );
  assert.equal(emptySkillsHtml.includes("No canonical skills found"), true);

  const errorRolesHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(RolesManagementView, {
      initialError: "SSKS gateway unreachable (503)",
      initialDomains: SAMPLE_DOMAINS,
      initialSources: SAMPLE_SOURCES,
    }),
  );
  assert.equal(errorRolesHtml.includes("Unable to load canonical roles"), true);
  assert.equal(errorRolesHtml.includes("SSKS gateway unreachable (503)"), true);

  const sourcesMap = new Map(SAMPLE_SOURCES.map((s) => [s.source_id, s]));
  const domainsMap = new Map(SAMPLE_DOMAINS.map((d) => [d.domain_id, d]));

  const skillDrawerViewHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SkillDetailDrawer, {
      skill: makeSkill(1),
      initialEditMode: false,
      sourcesMap,
      onClose: () => {},
      onUpdated: () => {},
      onRequestRetire: () => {},
    }),
  );
  assert.equal(skillDrawerViewHtml.includes("Canonical Skill Details"), true);
  assert.equal(skillDrawerViewHtml.includes("Associated Domains"), true);
  assert.equal(skillDrawerViewHtml.includes("Aliases"), true);
  assert.equal(skillDrawerViewHtml.includes("External Identifiers"), true);
  assert.equal(skillDrawerViewHtml.includes("Skill Relationships"), true);

  const skillDrawerEditHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SkillDetailDrawer, {
      skill: makeSkill(1),
      initialEditMode: true,
      sourcesMap,
      onClose: () => {},
      onUpdated: () => {},
      onRequestRetire: () => {},
    }),
  );
  assert.equal(skillDrawerEditHtml.includes("Edit Skill Metadata"), true);
  assert.equal(skillDrawerEditHtml.includes("Save changes"), true);

  const roleDrawerEditHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(RoleDetailDrawer, {
      role: makeRole(1, { domain_id: "DOM-OLD" }),
      initialEditMode: true,
      domains: SAMPLE_DOMAINS,
      domainsMap,
      sourcesMap,
      onClose: () => {},
      onUpdated: () => {},
      onRequestRetire: () => {},
    }),
  );
  assert.equal(roleDrawerEditHtml.includes("Edit Role Metadata"), true);
  assert.equal(roleDrawerEditHtml.includes("Assigned Domain (Single)"), true);
  assert.equal(roleDrawerEditHtml.includes("Legacy Domain (OLD) — RETIRED"), true);
});
