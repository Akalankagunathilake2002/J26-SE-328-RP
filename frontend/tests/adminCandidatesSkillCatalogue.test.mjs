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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "ssks-phase4-skills-test-"));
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
  fs.writeFileSync(
    path.join(nextStubDir, "headers.js"),
    `module.exports = {
      cookies: async () => ({
        get: (name) => (name === "session" && globalThis.__TEST_SESSION_TOKEN__ ? { value: globalThis.__TEST_SESSION_TOKEN__ } : undefined),
      }),
    };`,
  );
  fs.writeFileSync(
    path.join(tmpBuildDir, "node_modules", "server-only.js"),
    "module.exports = {};",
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

  const authOut = path.join(tmpBuildDir, "lib", "auth.js");
  fs.mkdirSync(path.dirname(authOut), { recursive: true });
  fs.writeFileSync(
    authOut,
    `module.exports = {
      SESSION_COOKIE: "session",
      requireAdmin: async () => ({ id: "admin-1", full_name: "Admin User", email: "admin@skillaro.test", role: "admin", created_at: "2026-01-01T00:00:00Z" }),
    };`,
  );

  const filesToCompile = [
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
    "components/admin/knowledge/AsyncSkillCombobox.tsx",
    "components/admin/candidateEntityHelpers.ts",
    "components/admin/CandidateRelationshipDetailDrawer.tsx",
    "components/admin/CandidateRefineModal.tsx",
    "components/admin/AdminCandidatesView.tsx",
    "app/admin/candidates/page.tsx",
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
    ssksServer: cjsRequire("./lib/ssksServer.js"),
    AdminCandidatesView: cjsRequire("./components/admin/AdminCandidatesView.js").AdminCandidatesView,
    AdminCandidatesPage: cjsRequire("./app/admin/candidates/page.js").default,
  };
}

function makeSkills(count) {
  return Array.from({ length: count }, (_, idx) => {
    const num = idx + 1;
    const id = `SK-${String(num).padStart(6, "0")}`;
    return {
      skill_id: id,
      preferred_name:
        num === 1
          ? "First Page Skill"
          : num === 501
            ? "Second Page Skill"
            : num === 1847
              ? "Agricultural Biotechnology"
              : `Canonical Skill ${num}`,
      description: null,
      skill_type: "KNOWLEDGE",
      skill_nature: "TECHNICAL",
      status: "ACTIVE",
      created_at: "2026-12-01T00:00:00Z",
      updated_at: "2026-12-01T00:00:00Z",
    };
  });
}

function makeCandidateRel(sourceId, targetId, id = "cand-rel-1") {
  return {
    candidate_relationship_id: id,
    source_skill_id: sourceId,
    target_skill_id: targetId,
    proposed_relationship_type: "RELATED_TO",
    confidence_score: 0.9,
    review_status: "PENDING",
    source_id: null,
    review_note: null,
    evidence_description: "Observed in job market profiles",
    evidence_url: null,
    reviewed_by: null,
    canonical_relationship_id: null,
    canonical_relationship: null,
    created_at: "2026-12-01T00:00:00Z",
    reviewed_at: null,
  };
}

before(() => {
  globalThis.__TEST_SESSION_TOKEN__ = "admin-jwt-token";
  compileModules();
});

after(() => {
  globalThis.fetch = originalFetch;
  delete globalThis.__TEST_SESSION_TOKEN__;
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

test("AdminCandidatesPage uses targeted server-side skill lookups without loading the full skill catalogue", async () => {
  const pageSource = fs.readFileSync(path.join(SRC_DIR, "app/admin/candidates/page.tsx"), "utf8");
  assert.match(pageSource, /fetchServerSsksCandidateRelationshipsPage/);
  assert.match(pageSource, /fetchServerSsksSkillById/);
  assert.doesNotMatch(pageSource, /fetchServerSsksSkillsAll/);

  const allSkills = makeSkills(1847);
  const skillsById = new Map(allSkills.map((s) => [s.skill_id, s]));
  const lookedUpIds = [];
  let requestedFullCatalogue = false;
  const candidateRels = [
    makeCandidateRel("SK-000001", "SK-000501", "cand-rel-p1-p2"),
    makeCandidateRel("SK-000501", "SK-001847", "cand-rel-p2-p4"),
  ];

  globalThis.fetch = async (url) => {
    const parsed = new URL(String(url));
    if (parsed.pathname === "/ssks/skills/" || parsed.pathname === "/ssks/skills") {
      requestedFullCatalogue = true;
      return Response.json([]);
    }
    if (parsed.pathname.startsWith("/ssks/skills/SK-")) {
      const id = decodeURIComponent(parsed.pathname.replace("/ssks/skills/", ""));
      lookedUpIds.push(id);
      const found = skillsById.get(id);
      return found ? Response.json(found) : new Response("Not found", { status: 404 });
    }
    if (parsed.pathname === "/ssks/candidates/relationships") {
      return Response.json(candidateRels);
    }
    if (parsed.pathname === "/ssks/sources") {
      return Response.json([]);
    }
    return new Response("Not found", { status: 404 });
  };

  const element = await mods.AdminCandidatesPage({});
  assert.equal(requestedFullCatalogue, false);
  assert.deepEqual(lookedUpIds.sort(), ["SK-000001", "SK-000501", "SK-001847"]);
  assert.equal(element.props.initialPage.items.length, 2);
  assert.equal(element.props.initialSkillNames["SK-001847"], "Agricultural Biotechnology");

  const html = ReactDOMServer.renderToStaticMarkup(element);
  assert.match(html, /First Page Skill/);
  assert.match(html, /Second Page Skill/);
  assert.match(html, /Agricultural Biotechnology/);
  assert.doesNotMatch(html, /Unknown skill \(SK-001847\)/);
  assert.doesNotMatch(html, /Unknown skill \(SK-000501\)/);
  assert.doesNotMatch(html, /Loading skill\.\.\./);

  const viewSource = fs.readFileSync(
    path.join(SRC_DIR, "components/admin/AdminCandidatesView.tsx"),
    "utf8",
  );
  assert.doesNotMatch(viewSource, /fetchSsksSkillsAll/);
  assert.match(viewSource, /fetchSsksSkillById/);
});

test("AdminCandidatesPage and AdminCandidatesView handle missing targeted skill lookups safely", async () => {
  globalThis.fetch = async (url) => {
    const parsed = new URL(String(url));
    if (parsed.pathname === "/ssks/candidates/relationships") {
      return Response.json([makeCandidateRel("SK-000001", "SK-001847", "cand-rel-missing")]);
    }
    if (parsed.pathname.startsWith("/ssks/skills/")) {
      return new Response("Not found", { status: 404 });
    }
    return Response.json([]);
  };

  const element = await mods.AdminCandidatesPage({});
  assert.deepEqual(element.props.initialSkillNames, {});

  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.AdminCandidatesView, {
      initialPage: {
        items: [makeCandidateRel("SK-000001", "SK-009999")],
        totalCount: null,
        hasNextPage: false,
      },
      initialSkillNames: {},
      initialSources: [],
    }),
  );
  assert.match(html, /SK-000001/);
  assert.match(html, /SK-009999/);
});
