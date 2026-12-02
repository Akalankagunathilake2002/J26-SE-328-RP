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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "ssks-knowledge-ui-test-"));
  fs.writeFileSync(path.join(tmpBuildDir, "package.json"), JSON.stringify({ type: "commonjs" }));

  // Lightweight Next.js navigation & Link stubs for SSR rendering outside Next runtime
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
  fs.writeFileSync(
    path.join(nextStubDir, "navigation.js"),
    `module.exports = {
       usePathname: () => "/admin/knowledge/skills",
       useRouter: () => ({ push: () => {}, replace: () => {}, refresh: () => {} }),
       useSearchParams: () => new URLSearchParams(),
     };`,
  );

  // Re-export shims avoiding symlinks on Windows sandboxes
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
    "components/admin/knowledge/knowledgeHelpers.ts",
    "components/admin/knowledge/KnowledgeWorkspaceNav.tsx",
    "components/admin/knowledge/KnowledgeConfirmDialog.tsx",
    "components/admin/knowledge/AsyncSkillPicker.tsx",
    "components/admin/knowledge/EntityDomainsSection.tsx",
    "components/admin/knowledge/EntityAliasSection.tsx",
    "components/admin/knowledge/EntityExternalIdsSection.tsx",
    "components/admin/knowledge/KnowledgeModals.tsx",
    "components/admin/knowledge/KnowledgeOverviewView.tsx",
    "components/admin/knowledge/SkillsManagerView.tsx",
    "components/admin/knowledge/SkillProfileView.tsx",
    "components/admin/knowledge/RolesManagerView.tsx",
    "components/admin/knowledge/RoleProfileView.tsx",
    "components/admin/knowledge/RelationshipsManagerView.tsx",
    "components/admin/knowledge/RelationshipDetailView.tsx",
    "components/admin/knowledge/DomainsManagerView.tsx",
    "components/admin/knowledge/DomainProfileView.tsx",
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
  return {
    ssksApi: cjsRequire("./lib/ssksApi.js"),
    helpers: cjsRequire("./components/admin/knowledge/knowledgeHelpers.js"),
    EntityDomainsSection: cjsRequire("./components/admin/knowledge/EntityDomainsSection.js").EntityDomainsSection,
    EntityAliasSection: cjsRequire("./components/admin/knowledge/EntityAliasSection.js").EntityAliasSection,
    EntityExternalIdsSection: cjsRequire("./components/admin/knowledge/EntityExternalIdsSection.js").EntityExternalIdsSection,
    KnowledgeOverviewView: cjsRequire("./components/admin/knowledge/KnowledgeOverviewView.js").KnowledgeOverviewView,
    SkillsManagerView: cjsRequire("./components/admin/knowledge/SkillsManagerView.js").SkillsManagerView,
    SkillProfileView: cjsRequire("./components/admin/knowledge/SkillProfileView.js").SkillProfileView,
    RolesManagerView: cjsRequire("./components/admin/knowledge/RolesManagerView.js").RolesManagerView,
    RoleProfileView: cjsRequire("./components/admin/knowledge/RoleProfileView.js").RoleProfileView,
    RelationshipsManagerView: cjsRequire("./components/admin/knowledge/RelationshipsManagerView.js").RelationshipsManagerView,
    RelationshipDetailView: cjsRequire("./components/admin/knowledge/RelationshipDetailView.js").RelationshipDetailView,
    DomainsManagerView: cjsRequire("./components/admin/knowledge/DomainsManagerView.js").DomainsManagerView,
    DomainProfileView: cjsRequire("./components/admin/knowledge/DomainProfileView.js").DomainProfileView,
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

const SAMPLE_DOMAIN = {
  domain_id: "DOM-SE",
  code: "SE",
  name: "Software Engineering",
  description: "Software systems and engineering domains",
  status: "ACTIVE",
};

const SAMPLE_SOURCE = {
  source_id: "SRC-1",
  source_code: "ESCO",
  source_name: "European Skills Taxonomy",
};

const SAMPLE_SKILL = {
  skill_id: "SK-PY",
  preferred_name: "Python",
  normalized_name: "python",
  skill_type: "PROGRAMMING_LANGUAGE",
  skill_nature: "TECHNICAL",
  description: "General purpose language",
  status: "ACTIVE",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-12-01T10:00:00Z",
};

const SAMPLE_ROLE = {
  role_id: "RL-BE",
  preferred_name: "Backend Engineer",
  normalized_name: "backend engineer",
  role_category: "Engineering",
  description: "Builds APIs and data systems",
  status: "ACTIVE",
  created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-12-01T11:00:00Z",
};

const SAMPLE_REL = {
  relationship_id: "REL-1",
  source_skill_id: "SK-FASTAPI",
  target_skill_id: "SK-PY",
  relationship_type: "DEPENDS_ON",
  weight: 0.9,
  verification_status: "VERIFIED",
  evidence_source_id: "SRC-1",
  evidence_url: "https://fastapi.tiangolo.com/",
  notes: "FastAPI requires Python",
  created_at: "2026-02-01T00:00:00Z",
  updated_at: "2026-12-01T12:00:00Z",
};

test("ssksApi routes all Shared Knowledge CRUD endpoints through /api/ssks and handles 204/errors", async () => {
  const originalFetch = globalThis.fetch;
  const originalWindow = globalThis.window;
  const calls = [];
  let nextStatus = 200;
  let nextBody = {};

  globalThis.window = { location: { origin: "http://localhost:3000" } };
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), method: init?.method ?? "GET", body: init?.body ? JSON.parse(init.body) : undefined });
    if (nextStatus === 204) {
      return {
        ok: true,
        status: 204,
        text: async () => "",
        json: async () => undefined,
      };
    }
    return {
      ok: nextStatus >= 200 && nextStatus < 300,
      status: nextStatus,
      statusText: nextStatus === 409 ? "Conflict" : "OK",
      text: async () => JSON.stringify(nextBody),
      json: async () => nextBody,
    };
  };

  try {
    nextStatus = 200;
    nextBody = [SAMPLE_SKILL];
    const skills = await mods.ssksApi.fetchSsksSkills({
      limit: 11,
      offset: 0,
      status: "ACTIVE",
      skill_type: "PROGRAMMING_LANGUAGE",
      skill_nature: "TECHNICAL",
      domain_id: "DOM-SE",
      search: "Python",
    });
    assert.equal(skills.length, 1);
    assert.ok(calls[0].url.startsWith("/api/ssks/skills?"));
    assert.ok(calls[0].url.includes("limit=11"));
    assert.ok(calls[0].url.includes("domain_id=DOM-SE"));
    assert.ok(calls[0].url.includes("search=Python"));

    nextBody = SAMPLE_SKILL;
    await mods.ssksApi.updateSsksSkill("SK-PY", { preferred_name: "Python 3" });
    await mods.ssksApi.retireSsksSkill("SK-PY");
    assert.equal(calls[1].url, "/api/ssks/skills/SK-PY");
    assert.equal(calls[1].method, "PATCH");
    assert.equal(calls[2].url, "/api/ssks/skills/SK-PY/retire");
    assert.equal(calls[2].method, "POST");

    nextStatus = 204;
    const removed = await mods.ssksApi.removeSsksSkillDomain("SK-PY", "DOM-SE");
    assert.equal(removed, undefined);
    assert.equal(calls[3].url, "/api/ssks/skills/SK-PY/domains/DOM-SE");
    assert.equal(calls[3].method, "DELETE");

    await mods.ssksApi.deleteSsksRelationship("REL-1");
    assert.equal(calls[4].url, "/api/ssks/relationships/REL-1");
    assert.equal(calls[4].method, "DELETE");

    nextStatus = 200;
    nextBody = SAMPLE_REL;
    await mods.ssksApi.updateSsksRelationship("REL-1", { weight: 0.8 });
    assert.equal(calls[5].url, "/api/ssks/relationships/REL-1");
    assert.equal(calls[5].method, "PATCH");

    nextBody = { alias_id: "AL-1", alias_text: "Py3", verification_status: "VERIFIED" };
    await mods.ssksApi.verifySsksSkillAlias("AL-1", "SRC-1");
    assert.equal(calls[6].url, "/api/ssks/aliases/skills/AL-1/verify");
    assert.equal(calls[6].method, "PATCH");

    // Verify 409 Conflict preserves structured SsksApiError detail
    nextStatus = 409;
    nextBody = { detail: "Duplicate relationship edge already exists" };
    await assert.rejects(
      () =>
        mods.ssksApi.createSsksRelationship({
          source_skill_id: "SK-FASTAPI",
          target_skill_id: "SK-PY",
          relationship_type: "DEPENDS_ON",
        }),
      (err) => err instanceof mods.ssksApi.SsksApiError && err.status === 409 && err.detail.includes("Duplicate"),
    );
  } finally {
    globalThis.fetch = originalFetch;
    globalThis.window = originalWindow;
  }
});

test("knowledgeHelpers validators enforce required IDs/names, non-self relationships, and valid URLs", () => {
  assert.match(
    mods.helpers.validateSkillFormInput({
      isCreate: true,
      skillId: "S".repeat(51),
      preferredName: "Python",
      skillType: "PROGRAMMING_LANGUAGE",
    }) ?? "",
    /50 characters/,
  );

  assert.match(
    mods.helpers.validateSkillFormInput({
      isCreate: true,
      skillId: "SK-NEW",
      preferredName: "",
      skillType: "PROGRAMMING_LANGUAGE",
    }) ?? "",
    /Preferred name/,
  );

  assert.equal(
    mods.helpers.validateRoleFormInput({
      isCreate: true,
      roleId: "RL-NEW",
      preferredName: "Platform Engineer",
    }),
    null,
  );

  assert.match(
    mods.helpers.validateDomainFormInput({
      isCreate: true,
      domainId: "DOM-CLOUD",
      name: "Cloud",
      code: "",
    }) ?? "",
    /Domain code/,
  );

  assert.match(
    mods.helpers.validateRelationshipFormInput({
      isCreate: true,
      sourceSkillId: "SK-PY",
      targetSkillId: "SK-PY",
      relationshipType: "DEPENDS_ON",
      evidenceUrl: "https://example.com",
    }) ?? "",
    /cannot be identical/,
  );

  assert.match(
    mods.helpers.validateRelationshipFormInput({
      isCreate: false,
      sourceSkillId: "SK-A",
      targetSkillId: "SK-B",
      relationshipType: "RELATED_TO",
      evidenceUrl: "ftp://invalid.local",
    }) ?? "",
    /http:\/\//,
  );

  assert.equal(
    mods.helpers.validateRelationshipFormInput({
      isCreate: true,
      sourceSkillId: "SK-FASTAPI",
      targetSkillId: "SK-PY",
      relationshipType: "DEPENDS_ON",
      evidenceUrl: "https://fastapi.tiangolo.com/",
    }),
    null,
  );
});

test("KnowledgeOverviewView renders live SSKS totals and explicit error state without fake zero counts", () => {
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.KnowledgeOverviewView, {
      initialSkills: [SAMPLE_SKILL],
      initialRoles: [SAMPLE_ROLE],
      initialDomains: [SAMPLE_DOMAIN],
      initialRelationships: [SAMPLE_REL],
      initialSources: [SAMPLE_SOURCE],
      initialError: null,
    }),
  );

  assert.ok(html.includes("Active Skills"));
  assert.ok(html.includes("Active Roles"));
  assert.ok(html.includes("Domains"));
  assert.ok(html.includes("Skill Relationships"));
  assert.ok(html.includes("Python"));
  assert.ok(html.includes("Backend Engineer"));
  assert.ok(html.includes("Recently Updated Records"));

  const errHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.KnowledgeOverviewView, {
      initialSkills: [],
      initialRoles: [],
      initialDomains: [],
      initialRelationships: [],
      initialError: "SSKS Gateway returned 503",
    }),
  );
  assert.ok(errHtml.includes("SSKS Gateway returned 503"));
  assert.ok(errHtml.includes("Retry"));
  assert.ok(!errHtml.includes("Active Skills"));
});

test("SkillProfileView and sub-sections render metadata, domains, aliases, relationships, and read-only external IDs notice", () => {
  const profileHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.SkillProfileView, {
      skillId: "SK-PY",
      initialSkill: SAMPLE_SKILL,
      initialDomains: [SAMPLE_DOMAIN],
      allDomains: [SAMPLE_DOMAIN],
      initialAliases: [
        {
          alias_id: "AL-1",
          skill_id: "SK-PY",
          alias_text: "Py3",
          normalized_alias: "py3",
          source_id: "SRC-1",
          verification_status: "VERIFIED",
        },
      ],
      initialExternalIds: [
        {
          external_id: "EXT-1",
          skill_id: "SK-PY",
          source_id: "SRC-1",
          external_identifier: "esco:py",
        },
      ],
      initialOutgoing: [],
      initialIncoming: [SAMPLE_REL],
      initialCounterpartNames: { "SK-FASTAPI": "FastAPI" },
      sources: [SAMPLE_SOURCE],
      initialError: null,
    }),
  );

  assert.ok(profileHtml.includes("Python"));
  assert.ok(profileHtml.includes("SK-PY"));
  assert.ok(profileHtml.includes("Domains (1) &amp; Aliases (1)"));
  assert.ok(profileHtml.includes("Relationships (1)"));
  assert.ok(profileHtml.includes("External IDs (1)"));

  const domainsHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.EntityDomainsSection, {
      entityKind: "SKILL",
      entityId: "SK-PY",
      assignedDomains: [SAMPLE_DOMAIN],
      allDomains: [SAMPLE_DOMAIN],
      onRefresh: async () => {},
    }),
  );
  assert.ok(domainsHtml.includes("Software Engineering"));

  const aliasHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.EntityAliasSection, {
      entityKind: "SKILL",
      entityId: "SK-PY",
      aliases: [
        {
          alias_id: "AL-1",
          skill_id: "SK-PY",
          alias_text: "Py3",
          normalized_alias: "py3",
          source_id: "SRC-1",
          verification_status: "UNVERIFIED",
        },
      ],
      sources: [SAMPLE_SOURCE],
      onRefresh: async () => {},
    }),
  );
  assert.ok(aliasHtml.includes("Py3"));
  assert.ok(aliasHtml.includes("Verify"));

  const extHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.EntityExternalIdsSection, {
      externalIds: [
        {
          external_id: "EXT-1",
          skill_id: "SK-PY",
          source_id: "SRC-1",
          external_identifier: "esco:py",
        },
      ],
      sources: [SAMPLE_SOURCE],
    }),
  );
  assert.ok(extHtml.includes("read-only in current SSKS API"));
  assert.ok(extHtml.includes("esco:py"));
});

test("RoleProfileView excludes skill-specific fields and renders role metadata", () => {
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.RoleProfileView, {
      roleId: "RL-BE",
      initialRole: SAMPLE_ROLE,
      initialDomains: [SAMPLE_DOMAIN],
      allDomains: [SAMPLE_DOMAIN],
      initialAliases: [],
      initialExternalIds: [],
      sources: [SAMPLE_SOURCE],
      initialError: null,
    }),
  );

  assert.ok(html.includes("Backend Engineer"));
  assert.ok(html.includes("RL-BE"));
  assert.ok(html.includes("Builds APIs and data systems"));
  assert.ok(!html.includes("Skill Type"));
  assert.ok(!html.includes("Skill Nature"));
  assert.ok(!html.includes("Relationships ("));
});

test("DomainProfileView renders associated canonical skills and roles with unlink controls", () => {
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.DomainProfileView, {
      domainId: "DOM-SE",
      initialDomain: SAMPLE_DOMAIN,
      initialSkills: [SAMPLE_SKILL],
      initialRoles: [SAMPLE_ROLE],
      initialError: null,
    }),
  );

  assert.ok(html.includes("Software Engineering"));
  assert.ok(html.includes("DOM-SE"));
  assert.ok(html.includes("Associated Canonical Skills"));
  assert.ok(html.includes("Python"));
  assert.ok(html.includes("Associated Canonical Roles"));
  assert.ok(html.includes("Backend Engineer"));
  assert.ok(html.includes("Unlink"));
});

test("Manager views and RelationshipDetailView render tables, filters, pagination controls, and detail metadata", () => {
  const skillsHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.SkillsManagerView, { initialDomains: [SAMPLE_DOMAIN] }),
  );
  assert.ok(skillsHtml.includes("Canonical Skills"));
  assert.ok(skillsHtml.includes("All Skill Types"));
  assert.ok(skillsHtml.includes("Page 1"));

  const rolesHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.RolesManagerView, { initialDomains: [SAMPLE_DOMAIN] }),
  );
  assert.ok(rolesHtml.includes("Canonical Roles"));
  assert.ok(rolesHtml.includes("Create Role"));

  const relsHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.RelationshipsManagerView, {}),
  );
  assert.ok(relsHtml.includes("Skill Relationships"));
  assert.ok(relsHtml.includes("Create Relationship"));

  const relDetailHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.RelationshipDetailView, {
      relationshipId: "REL-1",
      initialRelationship: SAMPLE_REL,
      initialSourceSkill: { ...SAMPLE_SKILL, skill_id: "SK-FASTAPI", preferred_name: "FastAPI" },
      initialTargetSkill: SAMPLE_SKILL,
      sources: [SAMPLE_SOURCE],
      initialError: null,
    }),
  );
  assert.ok(relDetailHtml.includes("REL-1"));
  assert.ok(relDetailHtml.includes("FastAPI"));
  assert.ok(relDetailHtml.includes("DEPENDS_ON"));
  assert.ok(relDetailHtml.includes("Delete"));

  const domainsHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.DomainsManagerView, { initialDomains: [SAMPLE_DOMAIN] }),
  );
  assert.ok(domainsHtml.includes("Canonical Industry Domains"));
  assert.ok(domainsHtml.includes("Software Engineering"));
});
