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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-system-settings-test-"));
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

  const nextDir = path.join(tmpBuildDir, "node_modules", "next");
  fs.mkdirSync(nextDir, { recursive: true });
  fs.writeFileSync(
    path.join(nextDir, "link.js"),
    `const React = require("react");
module.exports = function Link(props) {
  return React.createElement("a", { href: props.href, className: props.className }, props.children);
};`,
  );

  const uiFiles = fs
    .readdirSync(path.join(SRC_DIR, "components/admin/ui"))
    .filter((f) => f.endsWith(".ts") || f.endsWith(".tsx"))
    .map((f) => `components/admin/ui/${f}`);

  const filesToCompile = [
    "lib/readinessApi.ts",
    "lib/readinessAdminApi.ts",
    "lib/ssksApi.ts",
    "components/admin/navigation.ts",
    "components/admin/candidateEntityHelpers.ts",
    ...uiFiles,
    "components/admin/readiness/ReadinessSettingsView.tsx",
    "components/admin/SsksSystemSettingsSection.tsx",
    "components/admin/SystemSettingsView.tsx",
  ];

  for (const rel of filesToCompile) {
    const srcPath = path.join(SRC_DIR, rel);
    const sourceText = fs.readFileSync(srcPath, "utf8");
    const rewritten = sourceText.replace(/from\s+["']@\/([^"']+)["']/g, (_m, targetPath) => {
      const fromDir = path.dirname(path.join(tmpBuildDir, rel));
      const toFile = path.join(tmpBuildDir, targetPath);
      let relImport = path.relative(fromDir, toFile).replace(/\\/g, "/");
      if (!relImport.startsWith(".")) relImport = `./${relImport}`;
      return `from ${JSON.stringify(relImport)}`;
    });

    const out = ts.transpileModule(rewritten, {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
        jsx: ts.JsxEmit.ReactJSX,
        esModuleInterop: true,
      },
      fileName: srcPath,
    });

    const outPath = path.join(tmpBuildDir, rel).replace(/\.tsx?$/, ".js");
    fs.mkdirSync(path.dirname(outPath), { recursive: true });
    fs.writeFileSync(outPath, out.outputText);
  }

  return {
    navigation: require(path.join(tmpBuildDir, "components/admin/navigation.js")),
    candidateEntityHelpers: require(
      path.join(tmpBuildDir, "components/admin/candidateEntityHelpers.js"),
    ),
    SystemSettingsView: require(path.join(tmpBuildDir, "components/admin/SystemSettingsView.js")),
    SsksSystemSettingsSection: require(
      path.join(tmpBuildDir, "components/admin/SsksSystemSettingsSection.js"),
    ),
  };
}

before(() => {
  mods = compileModules();
});

after(() => {
  if (tmpBuildDir && fs.existsSync(tmpBuildDir)) {
    fs.rmSync(tmpBuildDir, { recursive: true, force: true });
  }
});

const SAMPLE_SSKS_SETTINGS = {
  ai_provider_status: {
    provider: "Gemini",
    api_key_configured: true,
  },
  settings: [
    {
      setting_key: "AI_PROVIDER_MODEL",
      display_name: "Gemini Model",
      description: "Shared Gemini model identifier.",
      category: "AI_PROVIDER",
      value: "gemini-3.5-flash-lite",
      value_type: "STRING",
      min_value: null,
      max_value: null,
      updated_at: "2026-12-16T00:00:00Z",
      updated_by: "system",
    },
    {
      setting_key: "ENTITY_ANALYSIS_MAX_BATCH_SIZE",
      display_name: "Entity Batch Size",
      description: "Max pending candidate entities per batch.",
      category: "ENTITY_ANALYSIS",
      value: 5,
      value_type: "INTEGER",
      min_value: 1,
      max_value: 20,
      updated_at: "2026-12-16T00:00:00Z",
      updated_by: "system",
    },
    {
      setting_key: "RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE",
      display_name: "Relationship Batch Size",
      description: "Max pending candidate relationships per batch.",
      category: "RELATIONSHIP_ANALYSIS",
      value: 5,
      value_type: "INTEGER",
      min_value: 1,
      max_value: 20,
      updated_at: "2026-12-16T00:00:00Z",
      updated_by: "system",
    },
  ],
};

const SAMPLE_READINESS_SETTINGS = {
  active_config_version: "1.0",
  settings: [
    {
      setting_key: "CANDIDATE_SIMILARITY_THRESHOLD",
      display_name: "Candidate Similarity Threshold",
      description: "Minimum cosine similarity.",
      category: "DISCOVERY",
      value: 0.75,
      default_value: 0.6,
      value_type: "DECIMAL",
      min_value: 0,
      max_value: 1,
      updated_at: "2026-12-16T00:00:00Z",
      updated_by: "admin",
    },
  ],
};

test("admin navigation includes unified /admin/settings route", () => {
  const { ADMIN_NAV_GROUPS } = mods.navigation;
  const allHrefs = ADMIN_NAV_GROUPS.flatMap((g) => g.items.map((item) => item.href));
  assert.ok(allHrefs.includes("/admin/settings"));
});

test("SystemSettingsView renders all four category tabs and ReadinessSettingsView", () => {
  const { SystemSettingsView } = mods.SystemSettingsView;
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SystemSettingsView, {
      initialSection: "readiness",
      initialReadinessResponse: SAMPLE_READINESS_SETTINGS,
      initialSsksResponse: SAMPLE_SSKS_SETTINGS,
    }),
  );

  assert.match(html, /Skillaro System/);
  assert.match(html, /Readiness Engine/);
  assert.match(html, /AI Provider/);
  assert.match(html, /Candidate Entity Analysis/);
  assert.match(html, /Candidate Relationship Analysis/);
  assert.match(html, /CANDIDATE_SIMILARITY_THRESHOLD/);
});

test("SsksSystemSettingsSection renders AI_PROVIDER with api_key_configured status and no secret", () => {
  const { SsksSystemSettingsSection } = mods.SsksSystemSettingsSection;
  const html = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SsksSystemSettingsSection, {
      category: "AI_PROVIDER",
      initialResponse: SAMPLE_SSKS_SETTINGS,
    }),
  );

  assert.match(html, /Shared AI Provider Configuration/);
  assert.match(html, /API Key Configured/);
  assert.match(html, /AI_PROVIDER_MODEL/);
  assert.match(html, /gemini-3\.5-flash-lite/);
});

test("SsksSystemSettingsSection renders ENTITY_ANALYSIS and RELATIONSHIP_ANALYSIS categories", () => {
  const { SsksSystemSettingsSection } = mods.SsksSystemSettingsSection;
  const entityHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SsksSystemSettingsSection, {
      category: "ENTITY_ANALYSIS",
      initialResponse: SAMPLE_SSKS_SETTINGS,
    }),
  );
  assert.match(entityHtml, /ENTITY_ANALYSIS_MAX_BATCH_SIZE/);
  assert.match(entityHtml, /1 – 20/);

  const relHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(SsksSystemSettingsSection, {
      category: "RELATIONSHIP_ANALYSIS",
      initialResponse: SAMPLE_SSKS_SETTINGS,
    }),
  );
  assert.match(relHtml, /RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE/);
  assert.match(relHtml, /1 – 20/);
});

test("legacy /admin/readiness/settings page remains a compatible alias", () => {
  const legacyPage = fs.readFileSync(
    path.join(SRC_DIR, "app/admin/readiness/settings/page.tsx"),
    "utf8",
  );
  assert.match(legacyPage, /ReadinessSettingsView/);
  assert.match(legacyPage, /requireAdmin\(["']\/admin\/readiness\/settings["']\)/);
});

test("extractEntityAnalysisMaxBatchSize reads dynamic limit with safe bounds", () => {
  const { extractEntityAnalysisMaxBatchSize, MAX_AI_BATCH_SIZE } = mods.candidateEntityHelpers;
  assert.equal(extractEntityAnalysisMaxBatchSize(null), MAX_AI_BATCH_SIZE);
  assert.equal(
    extractEntityAnalysisMaxBatchSize({
      settings: [{ setting_key: "ENTITY_ANALYSIS_MAX_BATCH_SIZE", value: 12 }],
    }),
    12,
  );
  assert.equal(
    extractEntityAnalysisMaxBatchSize({
      settings: [{ setting_key: "ENTITY_ANALYSIS_MAX_BATCH_SIZE", value: 99 }],
    }),
    20,
  );
  assert.equal(
    extractEntityAnalysisMaxBatchSize({
      settings: [{ setting_key: "ENTITY_ANALYSIS_MAX_BATCH_SIZE", value: 0 }],
    }),
    MAX_AI_BATCH_SIZE,
  );
});
