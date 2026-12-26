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
  tmpBuildDir = fs.mkdtempSync(path.join(os.tmpdir(), "skillaro-skill-analysis-ux-test-"));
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

  // Stub Next.js router hooks and Server Actions used by CareerReadinessResultModal
  fs.mkdirSync(path.join(tmpBuildDir, "node_modules", "next"), { recursive: true });
  fs.writeFileSync(
    path.join(tmpBuildDir, "node_modules", "next", "navigation.js"),
    `module.exports = {
      useRouter() {
        return { push() {}, replace() {}, prefetch() {}, back() {}, forward() {}, refresh() {} };
      },
      usePathname() { return "/skill-analysis"; },
      useSearchParams() { return new URLSearchParams(); },
    };`,
  );
  fs.writeFileSync(
    path.join(tmpBuildDir, "actions_improvement_plans_stub.js"),
    `module.exports = {
      async improvementPlanFor() { return null; },
      async startImprovementPlan() { return {}; },
    };`,
  );

  const filesToCompile = [
    "lib/readinessApi.ts",
    "lib/improvementPlanSelection.ts",
    "lib/reportGenerator.ts",
    "lib/profileApi.ts",
    "lib/assessmentPresentation.ts",
    "lib/assessmentPresentation.ts",
    "lib/reportGenerator.ts",
    "components/student/ui.tsx",
    "components/skill-analysis/types.ts",
    "components/skill-analysis/HeroSection.tsx",
    "components/skill-analysis/OverviewCards.tsx",
    "components/skill-analysis/ProgressAndMatches.tsx",
    "components/skill-analysis/ProficiencyQuestionnaireModal.tsx",
    "components/skill-analysis/ComparisonPreviewModal.tsx",
    "components/skill-analysis/CareerReadinessLoadingModal.tsx",
    "components/skill-analysis/CareerReadinessResultModal.tsx",
    "components/skill-analysis/RecentAnalysisHistory.tsx",
    "components/skill-analysis/StartAnalysisPanel.tsx",
    "components/skill-analysis/SkillAnalysisDashboard.tsx",
  ];

  for (const relFile of filesToCompile) {
    const absInput = path.join(SRC_DIR, relFile);
    let sourceText = fs.readFileSync(absInput, "utf8");
    sourceText = sourceText.replace(/from\s+["']@\/([^"']+)["']/g, (_, subPath) => {
      if (subPath === "app/actions/improvementPlans") {
        const fromDir = path.dirname(path.join(tmpBuildDir, relFile));
        let rel = path.relative(fromDir, path.join(tmpBuildDir, "actions_improvement_plans_stub")).replace(/\\/g, "/");
        if (!rel.startsWith(".")) rel = `./${rel}`;
        return `from "${rel}"`;
      }
      const targetAbs = path.join(tmpBuildDir, subPath);
      const fromDir = path.dirname(path.join(tmpBuildDir, relFile));
      let rel = path.relative(fromDir, targetAbs).replace(/\\/g, "/");
      if (!rel.startsWith(".")) rel = `./${rel}`;
      return `from "${rel}"`;
    });

    const result = ts.transpileModule(sourceText, {
      fileName: absInput,
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        moduleResolution: ts.ModuleResolutionKind.Node10,
        target: ts.ScriptTarget.ES2020,
        jsx: ts.JsxEmit.ReactJSX,
        esModuleInterop: true,
      },
    });
    const outRel = relFile.replace(/\.tsx?$/, ".js");
    const absOut = path.join(tmpBuildDir, outRel);
    fs.mkdirSync(path.dirname(absOut), { recursive: true });
    fs.writeFileSync(absOut, result.outputText, "utf8");
  }

  const cjsRequire = createRequire(pathToFileURL(path.join(tmpBuildDir, "index.js")).href);
  mods = {
    ui: cjsRequire("./components/student/ui.js"),
    hero: cjsRequire("./components/skill-analysis/HeroSection.js"),
    history: cjsRequire("./components/skill-analysis/RecentAnalysisHistory.js"),
    startPanel: cjsRequire("./components/skill-analysis/StartAnalysisPanel.js"),
    readinessApi: cjsRequire("./lib/readinessApi.js"),
    profileApi: cjsRequire("./lib/profileApi.js"),
  };
}

function collectElements(node, predicate, out = []) {
  if (!node || typeof node !== "object") return out;
  if (Array.isArray(node)) {
    for (const child of node) collectElements(child, predicate, out);
    return out;
  }
  if (predicate(node)) out.push(node);
  if (node.props && node.props.children) {
    collectElements(node.props.children, predicate, out);
  }
  return out;
}

function createStatefulHarness(Component, initialProps) {
  const internals =
    React.__CLIENT_INTERNALS_DO_NOT_USE_OR_WARN_USERS_THEY_CANNOT_UPGRADE;
  const states = [];
  const effects = [];
  const refs = [];

  const runWithHooks = () => {
    let stateIdx = 0;
    let effectIdx = 0;
    let refIdx = 0;
    const prev = internals.H;
    internals.H = {
      useState(init) {
        const idx = stateIdx++;
        if (!(idx in states)) {
          states[idx] = typeof init === "function" ? init() : init;
        }
        const setState = (val) => {
          states[idx] = typeof val === "function" ? val(states[idx]) : val;
        };
        return [states[idx], setState];
      },
      useEffect(fn, deps) {
        const idx = effectIdx++;
        const prevEntry = effects[idx];
        const changed =
          !prevEntry ||
          !deps ||
          deps.length !== prevEntry.deps.length ||
          deps.some((d, i) => !Object.is(d, prevEntry.deps[i]));
        if (changed) {
          effects[idx] = { fn, deps };
        }
      },
      useMemo(fn) {
        return fn();
      },
      useCallback(fn) {
        return fn;
      },
      useRef(init) {
        const idx = refIdx++;
        if (!(idx in refs)) {
          refs[idx] = { current: init };
        }
        return refs[idx];
      },
      useId() {
        return "student-ui-id";
      },
    };
    try {
      return Component(initialProps);
    } finally {
      internals.H = prev;
    }
  };

  return {
    render() {
      return runWithHooks();
    },
    runEffects() {
      for (const e of effects) {
        if (e && typeof e.fn === "function" && !e.ran) {
          e.ran = true;
          e.fn();
        }
      }
    },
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

test("1. Removes numbered form labels and uses Home-aligned copy, dark Vacancy CTA, multi-accent surfaces, and responsive grid", async () => {
  const { HeroSection } = mods.hero;
  const { StartAnalysisPanel } = mods.startPanel;
  const { readinessApi } = mods.readinessApi;

  const origGetProfiles = readinessApi.getIndustryProfiles;
  try {
    readinessApi.getIndustryProfiles = async () => [
      {
        industry_profile_id: "prof-swe-jr",
        profile_type: "ROLE",
        profile_status: "PUBLISHED",
        is_eligible_for_readiness: true,
        domain_id: "DOM-IT",
        domain_name: "Information Technology",
        role_id: "RL-SWE",
        role_name: "Software Engineer",
        career_level: "JUNIOR",
      },
    ];

    const heroHtml = ReactDOMServer.renderToStaticMarkup(
      React.createElement(HeroSection, {
        firstName: "Salma",
        activeTab: "analysis",
      }),
    );

    const harness = createStatefulHarness(StartAnalysisPanel, {
      userId: "student-1",
      studentName: "Salma",
    });
    harness.render();
    harness.runEffects();
    await new Promise((r) => setTimeout(r, 10));
    const loadedTree = harness.render();
    const loadedText = JSON.stringify(loadedTree);

    // Verify clean unnumbered labels & associated accessibility controls once profiles load
    const labels = collectElements(loadedTree, (n) => n.type === "label");
    assert.deepEqual(
      labels.map((l) => ({ forId: l.props?.htmlFor, text: l.props?.children })),
      [
        { forId: "role-domain-select", text: "Domain" },
        { forId: "role-canonical-select", text: "Career Role" },
        { forId: "role-career-level-select", text: "Career Level" },
      ],
    );
    assert.doesNotMatch(loadedText, /1\.\s*Domain/i);
    assert.doesNotMatch(loadedText, /2\.\s*Career Role/i);
    assert.doesNotMatch(loadedText, /3\.\s*Career Level/i);
    assert.doesNotMatch(loadedText, /How your analysis works/i);
    assert.doesNotMatch(loadedText, /Looking for a specific vacancy\? Analyse from Jobs/i);

    const staticHtml = ReactDOMServer.renderToStaticMarkup(
      React.createElement(StartAnalysisPanel, {
        userId: "student-1",
        studentName: "Salma",
      }),
    );

    // Prominent dark obsidian + lime Vacancy CTA matching Home MarketTeaser
    assert.match(staticHtml, /bg-\[#17161d\]/);
    assert.match(staticHtml, /bg-\[#d0ffa4\]/);
    assert.match(staticHtml, /Analysing a specific/);
    assert.match(staticHtml, /job vacancy\?/);
    assert.match(staticHtml, /Explore Job Market/);
    assert.match(staticHtml, /href="\/jobs"/);

    // Clear natural distinction between ROLE and VACANCY analysis
    assert.match(staticHtml, /Start Career Role Analysis/);
    assert.match(staticHtml, /core industry requirements/);
    assert.match(staticHtml, /qualification and experience alignment/);
    assert.match(staticHtml, /learning priorities/);
    assert.match(staticHtml, /every required and preferred skill in that posting/);

    // Home editorial typography & high-contrast Hero active tab pill
    assert.match(heroHtml, /font-editorial/);
    assert.match(heroHtml, /aria-current="page"/);
    assert.match(heroHtml, /bg-\[#17161d\] text-white/);

    // Asymmetric desktop grid (~35% Vacancy LEFT / ~65% Role RIGHT, equal height) & 2-row controls (Row 1 Domain, Row 2 60/40 Role & Level)
    assert.match(staticHtml, /grid-cols-1 gap-5 lg:grid-cols-\[minmax\(280px,0\.35fr\)_minmax\(0,0\.65fr\)\] lg:items-stretch/);
    assert.match(staticHtml, /order-1[^>]*lg:order-2/);
    assert.match(staticHtml, /order-2[^>]*lg:order-1/);
    assert.doesNotMatch(staticHtml, /—/);
    assert.match(loadedText, /sm:grid-cols-\[minmax\(0,3fr\)_minmax\(0,2fr\)\]/);
    assert.match(staticHtml, /rounded-full bg-\[#5b3df5\]/);
    assert.match(staticHtml, /Preview &amp; Analyze Readiness/);
  } finally {
    readinessApi.getIndustryProfiles = origGetProfiles;
  }
});

test("2. Interactive Domain -> Role -> Career Level cascade clears downstream selections, toggles Primary CTA, and launches Comparison Preview", async () => {
  const { StartAnalysisPanel } = mods.startPanel;
  const { readinessApi } = mods.readinessApi;
  const { profileApi } = mods.profileApi;

  const origGetProfiles = readinessApi.getIndustryProfiles;
  const origGetProfile = readinessApi.getIndustryProfile;
  const origGetSaved = profileApi.getAuthenticatedSavedProfile;
  const origGetProf = profileApi.getAuthenticatedProficiency;

  try {
    const publishedProfiles = [
      {
        industry_profile_id: "prof-swe-jr",
        profile_type: "ROLE",
        profile_status: "PUBLISHED",
        is_eligible_for_readiness: true,
        domain_id: "DOM-IT",
        domain_name: "Information Technology",
        role_id: "RL-SWE",
        role_name: "Software Engineer",
        career_level: "JUNIOR",
      },
      {
        industry_profile_id: "prof-swe-sr",
        profile_type: "ROLE",
        profile_status: "PUBLISHED",
        is_eligible_for_readiness: true,
        domain_id: "DOM-IT",
        domain_name: "Information Technology",
        role_id: "RL-SWE",
        role_name: "Software Engineer",
        career_level: "SENIOR",
      },
      {
        industry_profile_id: "prof-data-jr",
        profile_type: "ROLE",
        profile_status: "PUBLISHED",
        is_eligible_for_readiness: true,
        domain_id: "DOM-IT",
        domain_name: "Information Technology",
        role_id: "RL-DATA",
        role_name: "Data Analyst",
        career_level: "JUNIOR",
      },
      {
        industry_profile_id: "prof-hr-jr",
        profile_type: "ROLE",
        profile_status: "PUBLISHED",
        is_eligible_for_readiness: true,
        domain_id: "DOM-HR",
        domain_name: "Human Resources",
        role_id: "RL-HR",
        role_name: "HR Executive",
        career_level: "JUNIOR",
      },
      {
        industry_profile_id: "prof-vac-1",
        profile_type: "VACANCY",
        profile_status: "PUBLISHED",
        is_eligible_for_readiness: true,
        domain_id: "DOM-IT",
        domain_name: "Information Technology",
        role_id: null,
        role_name: "Job Ad Leak Check",
        career_level: null,
      },
    ];

    readinessApi.getIndustryProfiles = async () => publishedProfiles;
    readinessApi.getIndustryProfile = async (id) => ({
      industry_profile_id: id,
      profile_type: "ROLE",
      profile_status: "PUBLISHED",
      role_id: "RL-HR",
      role_name: "HR Executive",
      domain_id: "DOM-HR",
      domain_name: "Human Resources",
      career_level: "JUNIOR",
      core_requirement_ids: ["req-1"],
      requirements: [
        {
          industry_requirement_id: "req-1",
          skill_id: "SK-PY",
          standard_name: "Python",
          demand_weight: 0.9,
        },
      ],
    });
    profileApi.getAuthenticatedSavedProfile = async () => ({
      user_id: "student-1",
      skills: [
        {
          skill_id: "SK-PY",
          standard_name: "Python",
          proficiency_level: "INTERMEDIATE",
          proficiency_source: "VERIFIED_PROJECT",
        },
      ],
      educations: [],
      experiences: [],
    });
    profileApi.getAuthenticatedProficiency = async () => ({
      user_id: "student-1",
      profile_id: "prof-v2",
      profile_version: "v2",
      skills: [
        {
          skill_id: "SK-PY",
          standard_name: "Python",
          proficiency_level: "INTERMEDIATE",
          proficiency_source: "VERIFIED_PROJECT",
        },
      ],
    });

    const harness = createStatefulHarness(StartAnalysisPanel, {
      userId: "student-1",
      studentName: "Salma",
    });

    // Mount & settle loaded profiles
    harness.render();
    harness.runEffects();
    await new Promise((r) => setTimeout(r, 10));

    let tree = harness.render();
    const findSelect = (t, id) =>
      collectElements(t, (n) => n.props?.id === id)[0];
    const findPrimaryBtn = (t) =>
      collectElements(
        t,
        (n) =>
          n.type === "button" &&
          JSON.stringify(n.props?.children || "").includes("Preview & Analyze Readiness"),
      )[0];

    // Clearing Domain resets Role & Career Level and disables downstream selects & CTA
    findSelect(tree, "role-domain-select").props.onChange("");
    tree = harness.render();
    assert.equal(findSelect(tree, "role-canonical-select").props.value, "");
    assert.equal(findSelect(tree, "role-canonical-select").props.disabled, true);
    assert.equal(findSelect(tree, "role-career-level-select").props.disabled, true);
    assert.equal(findPrimaryBtn(tree).props.disabled, true);

    // Selecting Domain IT enables Role (without VACANCY leaking in)
    findSelect(tree, "role-domain-select").props.onChange("DOM-IT");
    tree = harness.render();
    const roleSelect = findSelect(tree, "role-canonical-select");
    assert.equal(roleSelect.props.disabled, false);
    assert.doesNotMatch(JSON.stringify(roleSelect), /Job Ad Leak Check/);

    // Selecting Role RL-SWE enables Career Level
    roleSelect.props.onChange("RL-SWE");
    tree = harness.render();
    const levelSelect = findSelect(tree, "role-career-level-select");
    assert.equal(levelSelect.props.disabled, false);

    // Selecting Career Level SENIOR resolves target & enables Primary CTA
    levelSelect.props.onChange("SENIOR");
    tree = harness.render();
    assert.equal(findPrimaryBtn(tree).props.disabled, false);
    assert.match(JSON.stringify(tree), /Ready to compare:/);

    // Switching Role to RL-DATA clears Career Level and disables CTA until level chosen
    findSelect(tree, "role-canonical-select").props.onChange("RL-DATA");
    tree = harness.render();
    assert.equal(findSelect(tree, "role-career-level-select").props.value, "");
    assert.equal(findPrimaryBtn(tree).props.disabled, true);

    // Switching Domain to DOM-HR clears both Role and Career Level
    findSelect(tree, "role-domain-select").props.onChange("DOM-HR");
    tree = harness.render();
    assert.equal(findSelect(tree, "role-canonical-select").props.value, "");
    assert.equal(findSelect(tree, "role-career-level-select").props.value, "");
    assert.equal(findPrimaryBtn(tree).props.disabled, true);

    // Completing HR -> HR Executive -> JUNIOR enables Primary CTA and opens ComparisonPreviewModal
    findSelect(tree, "role-canonical-select").props.onChange("RL-HR");
    tree = harness.render();
    findSelect(tree, "role-career-level-select").props.onChange("JUNIOR");
    tree = harness.render();
    assert.equal(findPrimaryBtn(tree).props.disabled, false);

    await findPrimaryBtn(tree).props.onClick();
    tree = harness.render();

    const previewModal = collectElements(
      tree,
      (n) =>
        n.props &&
        typeof n.props.isOpen === "boolean" &&
        n.props.summary &&
        n.props.onConfirm,
    )[0];
    assert.ok(previewModal, "ComparisonPreviewModal should mount with summary");
    assert.equal(previewModal.props.isOpen, true);
  } finally {
    readinessApi.getIndustryProfiles = origGetProfiles;
    readinessApi.getIndustryProfile = origGetProfile;
    profileApi.getAuthenticatedSavedProfile = origGetSaved;
    profileApi.getAuthenticatedProficiency = origGetProf;
  }
});

test("3. StudentSelect supports keyboard navigation, Escape, outside-click dismissal, ARIA attributes, and unclipped long labels", () => {
  const { StudentSelect } = mods.ui;
  const listeners = new Map();
  const prevDoc = globalThis.document;
  globalThis.document = {
    addEventListener(type, fn) {
      listeners.set(type, fn);
    },
    removeEventListener(type) {
      listeners.delete(type);
    },
  };

  try {
    let selected = "";
    const longRoleName = "Senior Full-Stack Distributed Systems Architect";
    const harness = createStatefulHarness(StudentSelect, {
      id: "role-canonical-select",
      labelId: "role-canonical-label",
      value: selected,
      placeholder: "Select role...",
      onChange: (val) => {
        selected = val;
      },
      options: [
        { value: "RL-1", label: "Backend Engineer" },
        { value: "RL-2", label: longRoleName },
        { value: "RL-3", label: "Platform Engineer" },
      ],
    });

    let tree = harness.render();
    let trigger = collectElements(tree, (n) => n.type === "button")[0];
    assert.equal(trigger.props["aria-haspopup"], "listbox");
    assert.equal(trigger.props["aria-expanded"], false);
    assert.equal(trigger.props.title, "Select role...");
    assert.match(JSON.stringify(trigger), /truncate whitespace-nowrap/);

    // Open with ArrowDown -> highlights first option -> ArrowDown -> moves to longRoleName -> Enter selects
    trigger.props.onKeyDown({ key: "ArrowDown", preventDefault() {} });
    tree = harness.render();
    trigger = collectElements(tree, (n) => n.type === "button")[0];
    assert.equal(trigger.props["aria-expanded"], true);

    let listbox = collectElements(tree, (n) => n.props?.role === "listbox")[0];
    assert.ok(listbox, "Listbox should open");
    assert.match(listbox.props.className, /w-max min-w-full/);
    assert.match(JSON.stringify(listbox), new RegExp(longRoleName));

    trigger.props.onKeyDown({ key: "ArrowDown", preventDefault() {} });
    tree = harness.render();
    trigger = collectElements(tree, (n) => n.type === "button")[0];
    trigger.props.onKeyDown({ key: "Enter", preventDefault() {} });
    tree = harness.render();
    assert.equal(selected, "RL-2");
    assert.equal(collectElements(tree, (n) => n.type === "button")[0].props["aria-expanded"], false);

    // Controlled selected state exposes full label cleanly via title and single-line truncation
    const selectedMarkup = ReactDOMServer.renderToStaticMarkup(
      React.createElement(StudentSelect, {
        id: "role-canonical-select",
        labelId: "role-canonical-label",
        value: selected,
        placeholder: "Select role...",
        onChange: () => {},
        options: [
          { value: "RL-1", label: "Backend Engineer" },
          { value: "RL-2", label: longRoleName },
        ],
      }),
    );
    assert.match(selectedMarkup, new RegExp(`title="${longRoleName}"`));
    assert.match(selectedMarkup, /truncate whitespace-nowrap/);

    // Open again via Space, then Escape closes cleanly without changing selection
    collectElements(tree, (n) => n.type === "button")[0].props.onKeyDown({
      key: " ",
      preventDefault() {},
    });
    tree = harness.render();
    assert.equal(collectElements(tree, (n) => n.type === "button")[0].props["aria-expanded"], true);
    collectElements(tree, (n) => n.type === "button")[0].props.onKeyDown({
      key: "Escape",
      preventDefault() {},
    });
    tree = harness.render();
    assert.equal(collectElements(tree, (n) => n.type === "button")[0].props["aria-expanded"], false);
    assert.equal(selected, "RL-2");

    // Open via click, then verify inside click keeps open while outside click dismisses
    collectElements(tree, (n) => n.type === "button")[0].props.onClick();
    tree = harness.render();
    tree.props.ref.current = { contains: (target) => target === "inside" };
    harness.runEffects();
    const outsideHandler = listeners.get("mousedown");
    assert.ok(typeof outsideHandler === "function");
    outsideHandler({ target: "inside" });
    tree = harness.render();
    assert.equal(collectElements(tree, (n) => n.type === "button")[0].props["aria-expanded"], true);
    outsideHandler({ target: "outside" });
    tree = harness.render();
    assert.equal(collectElements(tree, (n) => n.type === "button")[0].props["aria-expanded"], false);
  } finally {
    globalThis.document = prevDoc;
  }
});

test("4. Analysis History page unifies container width, editorial typography, custom filters, and simplified actions", () => {
  const { HeroSection } = mods.hero;
  const { RecentAnalysisHistory } = mods.history;

  const historyPageSource = fs.readFileSync(
    path.join(SRC_DIR, "app/skill-analysis/history/page.tsx"),
    "utf8",
  );
  assert.match(historyPageSource, /bg-\[#f4f2ee\]/);
  assert.match(historyPageSource, /max-w-\[1180px\]/);

  const heroHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(HeroSection, {
      firstName: "Salma",
      activeTab: "history",
      subtitle: "History subtitle.",
    }),
  );
  assert.match(heroHtml, /font-editorial/);
  assert.match(heroHtml, /Analysis.*<em class="text-\[#5b3df5\]">History<\/em>/);
  assert.match(heroHtml, /aria-current="page"/);

  const historyHtml = ReactDOMServer.renderToStaticMarkup(
    React.createElement(RecentAnalysisHistory, {
      items: [
        {
          analysis_id: "ana-hist-1",
          user_id: "u-1",
          industry_profile_id: "p-1",
          role_name: "Principal Software Engineer",
          profile_type: "ROLE",
          career_level: "SENIOR",
          status: "COMPLETED",
          readiness_percentage: 82,
          created_at: "2026-12-17T10:00:00Z",
        },
      ],
      loading: false,
    }),
  );
  assert.match(historyHtml, /font-editorial/);
  assert.match(historyHtml, /bg-\[#17161d\] text-\[#d0ffa4\]/);
  assert.match(historyHtml, /aria-haspopup="listbox"/);
  assert.match(historyHtml, /md:py-2\.5/);
  assert.match(historyHtml, /flex-nowrap items-center gap-2 whitespace-nowrap/);
  assert.match(historyHtml, />View</);
  assert.match(historyHtml, />Download PDF</);
  assert.doesNotMatch(historyHtml, /View Report/);
  assert.doesNotMatch(historyHtml, /<select/);
  assert.doesNotMatch(historyHtml, /<section[^>]*overflow-hidden/);
});
