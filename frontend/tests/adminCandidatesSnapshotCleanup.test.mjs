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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "ssks-phase3-snapshot-test-"));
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
    CandidateRefineModal: cjsRequire("./components/admin/CandidateRefineModal.js").CandidateRefineModal,
    AdminCandidatesView: cjsRequire("./components/admin/AdminCandidatesView.js").AdminCandidatesView,
  };
}

function makeCandidateRel(overrides = {}) {
  return {
    candidate_relationship_id: "rel-cand-001",
    source_skill_id: "SK-000001",
    target_skill_id: "SK-000002",
    proposed_relationship_type: "RELATED_TO",
    confidence_score: 0.91,
    review_status: "PENDING",
    source_id: null,
    review_note: null,
    evidence_description: "Co-occurs across backend roles",
    evidence_url: null,
    reviewed_by: null,
    canonical_relationship_id: null,
    canonical_relationship: null,
    created_at: "2026-12-01T00:00:00Z",
    reviewed_at: null,
    ...overrides,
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

test("obsolete SSKS snapshot exports and references are completely removed from ssksApi and AdminCandidatesView", () => {
  assert.equal("fetchSsksSnapshotMetadata" in mods.ssksApi, false);

  const ssksApiSource = fs.readFileSync(path.join(SRC_DIR, "lib/ssksApi.ts"), "utf8");
  const adminCandidatesSource = fs.readFileSync(
    path.join(SRC_DIR, "components/admin/AdminCandidatesView.tsx"),
    "utf8",
  );

  for (const forbidden of [
    "fetchSsksSnapshotMetadata",
    "SnapshotMetadataItem",
    "SnapshotCounts",
    "snapshotMeta",
    "published_snapshot_version",
    "/snapshots/metadata",
  ]) {
    assert.equal(ssksApiSource.includes(forbidden), false, `ssksApi.ts must not contain ${forbidden}`);
    assert.equal(adminCandidatesSource.includes(forbidden), false, `AdminCandidatesView.tsx must not contain ${forbidden}`);
  }

  // Unrelated Readiness Engine and Market Pulse snapshot concepts must remain untouched.
  const readinessSource = fs.readFileSync(path.join(SRC_DIR, "lib/readinessApi.ts"), "utf8");
  const marketTeaserSource = fs.readFileSync(path.join(SRC_DIR, "components/home/MarketTeaser.tsx"), "utf8");
  assert.match(readinessSource, /snapshot_id/);
  assert.match(marketTeaserSource, /const SNAPSHOT/);
});

test("AdminCandidatesView and CandidateRefineModal render cleanly and preserve approval, rejection, and refresh flows without snapshots", async () => {
  const skills = [
    {
      skill_id: "SK-000001",
      preferred_name: "Python",
      description: null,
      skill_type: "PROGRAMMING_LANGUAGE",
      skill_nature: "TECHNICAL",
      status: "ACTIVE",
      created_at: "2026-12-01T00:00:00Z",
      updated_at: "2026-12-01T00:00:00Z",
    },
    {
      skill_id: "SK-000002",
      preferred_name: "FastAPI",
      description: null,
      skill_type: "SOFTWARE_OR_TOOL",
      skill_nature: "TECHNICAL",
      status: "ACTIVE",
      created_at: "2026-12-01T00:00:00Z",
      updated_at: "2026-12-01T00:00:00Z",
    },
  ];

  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.AdminCandidatesView, {
      initialCandidates: [makeCandidateRel()],
      initialSkills: skills,
      initialEntityCandidates: [],
      initialDomains: [],
      initialSources: [],
    }),
  );
  assert.match(html, /Candidate <em class="text-\[#5b3df5\]">Relationship Review<\/em>/);
  assert.match(html, /Python/);
  assert.match(html, /FastAPI/);
  assert.match(html, /Refresh Queue/);

  const modalHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(mods.CandidateRefineModal, {
      isOpen: true,
      candidate: makeCandidateRel(),
      initialMode: "REFINE_AND_VERIFY",
      skillsMap: new Map(skills.map((s) => [s.skill_id, s.preferred_name])),
      onClose: () => {},
      onSuccess: () => {},
    }),
  );
  assert.match(modalHtml, /Refine &amp; Verify Workbench/);

  // Verify refresh, approve, and reject API calls never request /snapshots/metadata.
  const requestedUrls = [];
  globalThis.fetch = async (url, init) => {
    const strUrl = String(url);
    requestedUrls.push(strUrl);
    assert.equal(strUrl.includes("/snapshots"), false);

    if (strUrl.includes("/candidates/relationships/rel-cand-001/review")) {
      const payload = JSON.parse(String(init.body));
      return Response.json(
        makeCandidateRel({
          review_status: payload.action === "APPROVE" ? "APPROVED" : "REJECTED",
          canonical_relationship_id: payload.action === "APPROVE" ? "rel-canon-1" : null,
        }),
      );
    }
    return Response.json([makeCandidateRel()]);
  };

  const refreshed = await mods.ssksApi.fetchSsksCandidateRelationships({ limit: 500 });
  assert.equal(refreshed.length, 1);

  const approved = await mods.ssksApi.reviewCandidateRelationship("rel-cand-001", { action: "APPROVE" });
  assert.equal(approved.review_status, "APPROVED");
  assert.equal(approved.canonical_relationship_id, "rel-canon-1");

  const rejected = await mods.ssksApi.reviewCandidateRelationship("rel-cand-001", {
    action: "REJECT",
    review_note: "Not equivalent",
  });
  assert.equal(rejected.review_status, "REJECTED");
  assert.equal(requestedUrls.some((u) => u.includes("/snapshots")), false);

  // Verify notification wording no longer references snapshots.
  const viewSource = fs.readFileSync(
    path.join(SRC_DIR, "components/admin/AdminCandidatesView.tsx"),
    "utf8",
  );
  assert.match(
    viewSource,
    /was successfully verified, promoted to canonical, and published into active knowledge\./,
  );
  assert.match(viewSource, /was rejected\./);
});
