"use client";

import { ArrowLeft, ArrowRight, Check, ChevronDown, ScanSearch, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, useTransition, type KeyboardEvent, type ReactNode, type RefObject } from "react";

import { findJobSkills, saveJob } from "@/app/actions/jobs";
import type { Importance, Job, JobFormOptions, JobInput, MarketData, RoleOption, SkillOption, SkillType } from "@/lib/jobs";

// The company's job post form ("Role first, with what the market asks for"), in two steps:
// 1. The title, then the field, role and level, picked from Skillaro's lists (SSKS). For that role and level the
//    form shows the skills other employers ask for (C01's job ads of the last 90 days), and the company marks
//    each one Must have, Nice to have or Skip. Other skills come from Skillaro's list, or are typed as new: those
//    (and a typed role) go to Skillaro's team for review, and the company doesn't wait for it.
// 2. The rest of the job: type, location, closing date, own application page, description, education, years
//    and certificates. Then publish.
// The browser looks roles, skills and ads up through /api/company/... (app/api/company/[kind]/route.ts).

type Choice = Importance | "SKIP";
type Pick = { name: string; skill_type: SkillType; importance: Importance; skill_id: string | null; isNew: boolean };
type RolePick = { name: string; role_id: string | null; also_called: string | null; domain_id: string | null; isNew: boolean };
type MarketSkill = MarketData["skills"][number];
type Kind = "roles" | "skill-search" | "market";
type Params = Record<string, string | null>;
type Answer<T> = { key: string; data: T | null; error: string | null };
type RolesAnswer = { roles: RoleOption[]; exact: boolean; lists: string };
type SkillsAnswer = { skills: SkillOption[]; exact: boolean; lists: string };

const MAX_SKILLS = 40;
const FIRST_ROWS = 15;
const MOST_ASKED = 6;
const FAILED = "Something went wrong. Please try again.";
const UNREACHABLE = "The jobs service can't be reached right now. Please try again shortly.";
const EMPLOYMENT_TYPES = [
  ["FULL_TIME", "Full time"],
  ["PART_TIME", "Part time"],
  ["CONTRACT", "Contract"],
  ["INTERNSHIP", "Internship"],
];

const focusRing = "focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/30";
const inputClass =
  "min-h-11 w-full rounded-[10px] border border-[#d9d3c6] bg-white px-3 py-2.5 text-sm text-[#1d1b24] outline-none focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15";
const selectClass = `${inputClass} appearance-none pr-9 font-semibold`;
const labelClass = "text-[13px] font-bold text-[#3b3845]";
const noteClass = "text-xs leading-normal text-[#5a5663]";
const cardClass = "rounded-[20px] border border-[#e4dfd5] bg-white";
const ghostButton = `inline-flex min-h-9 items-center justify-center rounded-[10px] border border-[#ddd7cb] bg-white px-3 text-[13px] font-bold text-[#24212c] hover:border-[#b9b1a2] ${focusRing}`;
const linkButton = `rounded text-[13px] font-semibold text-[#4a2fd0] underline underline-offset-4 hover:text-[#2e1a99] ${focusRing}`;
const CHOICE_TONE: Record<Choice, string> = {
  REQUIRED: "bg-[#5b3df5] text-white",
  PREFERRED: "bg-[#17161d] text-[#d0ffa4]",
  SKIP: "bg-[#efebe3] text-[#3b3845]",
};
const CHIP_TONE = {
  must: "border-[#cfc6fb] bg-[#efe8ff] text-[#2e1a99]",
  nice: "border-[#e4dfd5] bg-[#f4f2ee] text-[#3b3845]",
  new: "border-[#e0b25c] bg-[#fff6e5] text-[#8a5300]",
};

/** Text for comparing names: case and punctuation (except + # .) ignored. */
function fold(text: string): string {
  return text.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}_+#.]+/gu, " ").trim();
}

function oneLine(text: string): string {
  return text.trim().replace(/\s+/g, " ");
}

function words(text: string): number {
  return text.trim() ? text.trim().split(/\s+/).length : 0;
}

/** One skill: the same name, or the same Skillaro (SSKS) id under another name. */
function sameSkill(a: { name: string; skill_id: string | null }, b: { name: string; skill_id: string | null }): boolean {
  return fold(a.name) === fold(b.name) || (a.skill_id !== null && a.skill_id === b.skill_id);
}

function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** "A", "A and B", "A, B and C". */
function listOf(items: string[]): string {
  return items.length <= 1 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

/** The skills employers ask for most: those in at least half of the ads (at least the top 3), at most 6. */
function mostAsked(skills: MarketSkill[]): MarketSkill[] {
  const half = skills.filter((s) => s.share >= 0.5);
  return (half.length >= 3 ? half : skills.slice(0, 3)).slice(0, MOST_ASKED);
}

function coverText(most: MarketSkill[], skipped: string[]): string {
  const total = most.length;
  const covered = total - skipped.length;
  if (total === 1) {
    return covered ? "Your job asks for the skill employers ask for most in this role." : `${most[0].name} is the skill employers ask for most in this role. You skipped it.`;
  }
  if (!skipped.length) return `Your job asks for all ${total} skills employers ask for most in this role.`;
  const missed =
    skipped.length === 1
      ? `${skipped[0]} is the one you skipped.`
      : skipped.length <= 3
        ? `${listOf(skipped)} are the ones you skipped.`
        : `You skipped ${skipped.slice(0, 2).join(", ")} and ${skipped.length - 2} more.`;
  return `Your job asks for ${covered} of the ${total} skills employers ask for most in this role. ${missed}`;
}

async function lookup<T>(kind: Kind, params: Params, signal: AbortSignal): Promise<T> {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) if (value) query.set(name, value);
  let response: Response;
  try {
    response = await fetch(`/api/company/${kind}?${query}`, { signal, cache: "no-store" });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new Error(UNREACHABLE);
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof body?.detail === "string" ? body.detail : FAILED);
  return body as T;
}

/** A look-up that follows `params` (none while null), `delay` ms after they last changed. `current` answers the
 * present params; `last` is the latest answer, perhaps for earlier params. */
function useLookup<T>(kind: Kind, params: Params | null, delay: number, retry = 0) {
  const key = params ? JSON.stringify([kind, params, retry]) : null;
  const [answer, setAnswer] = useState<Answer<T> | null>(null);
  useEffect(() => {
    if (key === null) return;
    const [, query] = JSON.parse(key) as [Kind, Params, number];
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      lookup<T>(kind, query, controller.signal).then(
        (data) => setAnswer({ key, data, error: null }),
        (error: unknown) => {
          if (!controller.signal.aborted) setAnswer({ key, data: null, error: error instanceof Error ? error.message : FAILED });
        },
      );
    }, delay);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [key, kind, delay]);
  const current = answer !== null && answer.key === key ? answer : null;
  return { current, last: answer, loading: key !== null && current === null };
}

function initialField(job: Job | undefined, options: JobFormOptions): string {
  const listed = (id: string) => options.fields.length === 0 || options.fields.some((f) => f.domain_id === id);
  if (job?.domain_id && listed(job.domain_id)) return job.domain_id;
  return options.suggested_field ?? "";
}

function initialRole(job: Job | undefined): RolePick | null {
  if (!job?.role_picked) return null;
  return {
    name: job.role_name,
    role_id: job.role_id,
    also_called: null,
    domain_id: job.role_id ? job.domain_id : null,
    isNew: job.role_status !== "VERIFIED",
  };
}

function initialPicks(job: Job | undefined, knownSkills: string[]): Pick[] {
  if (!job) return [];
  const known = new Set(knownSkills);
  return job.skills.map((s) => ({
    name: s.name,
    skill_type: s.skill_type,
    importance: s.importance,
    skill_id: s.skill_id ?? null,
    isNew: !s.skill_id && !known.has(s.name.toLowerCase()),
  }));
}

export function JobForm({
  job,
  options,
  knownSkills = [],
  companyVerified,
}: {
  job?: Job;
  options: JobFormOptions;
  /** C01's skill names in lower case: a saved skill in no list is marked new. */
  knownSkills?: string[];
  companyVerified: boolean;
}) {
  const ids = useId();
  const router = useRouter();
  const levelLabels: Record<string, string> = Object.fromEntries(options.levels.map((l) => [l.value, l.label]));
  const fieldNames: Record<string, string> = Object.fromEntries(options.fields.map((f) => [f.domain_id, f.name]));

  const [step, setStep] = useState<1 | 2>(1);
  const [title, setTitle] = useState(job?.title ?? "");
  const [field, setField] = useState(() => initialField(job, options));
  const [role, setRole] = useState<RolePick | null>(() => initialRole(job));
  const [level, setLevel] = useState(job?.career_level ?? "JUNIOR");
  const [picks, setPicks] = useState<Pick[]>(() => initialPicks(job, knownSkills));
  const [showAll, setShowAll] = useState(false);
  const [retry, setRetry] = useState(0);
  const [type, setType] = useState(job?.employment_type ?? "FULL_TIME");
  const [location, setLocation] = useState(job?.location ?? "");
  const [closing, setClosing] = useState(job?.closing_date ?? "");
  const [apply, setApply] = useState(job?.apply_url ?? "");
  const [description, setDescription] = useState(job?.description ?? "");
  const [education, setEducation] = useState(job?.education ?? "");
  const [years, setYears] = useState(job?.minimum_years != null ? String(job.minimum_years) : "");
  const [certs, setCerts] = useState<string[]>(job?.certifications ?? []);
  const [newCert, setNewCert] = useState("");
  const [notice, setNotice] = useState<{ text: string; error: boolean } | null>(null);
  const [detecting, startDetect] = useTransition();
  const [saving, startSave] = useTransition();
  const [savingAs, setSavingAs] = useState<"DRAFT" | "PUBLISHED" | null>(null);
  const noticeRef = useRef<HTMLDivElement>(null);
  const stepRef = useRef<HTMLButtonElement>(null);
  const addRef = useRef<HTMLInputElement>(null);
  const stepMoved = useRef(false);

  useEffect(() => {
    if (notice?.error) noticeRef.current?.scrollIntoView({ block: "nearest" });
  }, [notice]);

  useEffect(() => {
    if (!stepMoved.current) return;
    stepMoved.current = false;
    stepRef.current?.focus();
    stepRef.current?.scrollIntoView({ block: "nearest" });
  }, [step]);

  // What employers ask for in the role at the level. While another level of the same role loads, the last
  // answer stays (dimmed).
  const marketParams = role ? { role_id: role.role_id, role_name: role.role_id ? null : role.name, career_level: level } : null;
  const marketLookup = useLookup<MarketData>("market", marketParams, 0, retry);
  const lastMarket = marketLookup.last?.data ?? null;
  const sameRole = lastMarket !== null && role !== null && (role.role_id ? lastMarket.role_id === role.role_id : lastMarket.role_name === role.name);
  const market = marketLookup.current ? marketLookup.current.data : sameRole ? lastMarket : null;
  const marketError = marketLookup.current?.error ?? null;
  const levelAds = sameRole ? lastMarket.levels : null;

  const marketSkills = market?.skills ?? [];
  const pickOf = (skill: { name: string; skill_id: string | null }) => picks.find((p) => sameSkill(p, skill));
  const rows = showAll ? marketSkills : marketSkills.filter((s, i) => i < FIRST_ROWS || pickOf(s));
  const added = picks.filter((p) => !marketSkills.some((s) => sameSkill(p, s)));
  const most = mostAsked(marketSkills);
  const skipped = most.filter((s) => !pickOf(s)).map((s) => s.name);
  const must = picks.filter((p) => p.importance === "REQUIRED");
  const nice = picks.filter((p) => p.importance === "PREFERRED");
  const levelName = levelLabels[level] ?? level;

  function say(text: string, error = false) {
    setNotice({ text, error });
  }

  function pickRole(next: RolePick) {
    setRole(next);
    setShowAll(false);
    if (next.domain_id && next.domain_id !== field && fieldNames[next.domain_id]) setField(next.domain_id);
    setNotice(null);
  }

  function changeField(next: string) {
    setField(next);
    if (role?.domain_id && next && role.domain_id !== next) {
      setRole(null);
      say(`${role.name} is in another field, so pick the role again.`);
    }
  }

  function choose(skill: { name: string; skill_type: SkillType; skill_id: string | null }, choice: Choice) {
    if (choice === "SKIP") {
      setPicks((list) => list.filter((p) => !sameSkill(p, skill)));
    } else if (picks.some((p) => sameSkill(p, skill))) {
      setPicks((list) => list.map((p) => (sameSkill(p, skill) ? { ...p, importance: choice } : p)));
    } else if (picks.length >= MAX_SKILLS) {
      say(`A job can list up to ${MAX_SKILLS} skills.`, true);
    } else {
      setPicks((list) => [...list, { name: skill.name, skill_type: skill.skill_type, importance: choice, skill_id: skill.skill_id, isNew: false }]);
    }
  }

  function addSkill(next: Pick): boolean {
    const there = pickOf(next);
    if (there) {
      say(fold(there.name) === fold(next.name) ? `${there.name} is already in your list.` : `${next.name} is already in your list as ${there.name}.`, true);
      return false;
    }
    if (picks.length >= MAX_SKILLS) {
      say(`A job can list up to ${MAX_SKILLS} skills.`, true);
      return false;
    }
    setPicks((list) => [...list, next]);
    setNotice(null);
    return true;
  }

  function removeSkill(skill: Pick) {
    setPicks((list) => list.filter((p) => p !== skill));
    addRef.current?.focus();
  }

  function goTo(next: 1 | 2) {
    if (next === step) return;
    if (next === 2) {
      if (oneLine(title).length < 2) return say("Add the job title first.", true);
      if (!role) return say("Pick the job’s role first: search the list, or type its name and choose “Use as a new role”.", true);
    }
    setNotice(null);
    stepMoved.current = true;
    setStep(next);
  }

  function findSkills() {
    if (words(description) < 5) {
      say("Write the job description first, then Skillaro can find the skills in it.", true);
      return;
    }
    startDetect(async () => {
      const result = await findJobSkills(title, description);
      if ("error" in result && result.error) {
        say(result.error, true);
        return;
      }
      if (!("skills" in result)) return;
      const fresh = result.skills.filter((s) => !picks.some((p) => sameSkill(p, { name: s.name, skill_id: null })));
      const adding = fresh.slice(0, Math.max(0, MAX_SKILLS - picks.length)).map((s) => ({
        name: s.name,
        skill_type: s.skill_type,
        importance: s.importance,
        skill_id: null,
        isNew: !s.in_skill_list,
      }));
      setPicks((list) => [...list, ...adding]);
      if (result.education && !education) setEducation(result.education);
      if (result.minimum_years != null && years === "") setYears(String(result.minimum_years));
      if (result.certifications.length) setCerts((old) => [...new Set([...old, ...result.certifications])].slice(0, 10));
      if (!result.skills.length) {
        say("No skills from Skillaro’s list were found in the description.");
      } else {
        const full = fresh.length > adding.length ? ` The list is full at ${MAX_SKILLS} skills.` : "";
        say(`Found ${plural(result.skills.length, "skill")} in the description: ${adding.length} added to your list, ${result.skills.length - fresh.length} already there.${full}`);
      }
    });
  }

  function addCert() {
    const raw = oneLine(newCert);
    if (!raw) return;
    if (certs.length >= 10) return say("A job can list up to 10 certificates.", true);
    if (!certs.some((c) => c.toLowerCase() === raw.toLowerCase())) setCerts([...certs, raw]);
    setNewCert("");
  }

  function save(status: "DRAFT" | "PUBLISHED") {
    const cleanTitle = oneLine(title);
    if (cleanTitle.length < 2) {
      setStep(1);
      return say("Add the job title first.", true);
    }
    if (status === "PUBLISHED") {
      if (!role) {
        setStep(1);
        return say("Pick the job’s role first, so students and Skillaro’s reports match the job to the right role.", true);
      }
      if (!picks.length) {
        setStep(1);
        return say("Add at least one skill, so students can see what you need.", true);
      }
      if (words(description) < 5) {
        setStep(2);
        return say("Write the job description before publishing.", true);
      }
    }
    const input: JobInput = {
      title: cleanTitle,
      career_level: level,
      employment_type: type,
      location: oneLine(location) || null,
      closing_date: closing || null,
      apply_url: apply.trim() || null,
      description,
      status,
      skills: picks.map((p) => ({ name: p.name, importance: p.importance, skill_type: p.skill_type })),
      education: education || null,
      minimum_years: years === "" ? null : Math.max(0, Math.min(40, Number(years) || 0)),
      certifications: certs,
      role_name: role?.name ?? null,
      domain_id: field || null,
    };
    setSavingAs(status);
    startSave(async () => {
      const result = await saveJob(job?.vacancy_id ?? null, input);
      if (result?.error) say(result.error, true);
    });
  }

  const labels =
    job?.status === "PUBLISHED"
      ? { draft: "Move to drafts", publish: "Save changes" }
      : job?.status === "CLOSED"
        ? { draft: "Save, keep closed", publish: "Save and reopen" }
        : { draft: "Save draft", publish: "Publish job" };
  // Step 1 saves without changing the job's status.
  const quickSave = job?.status === "PUBLISHED" ? { status: "PUBLISHED" as const, text: labels.publish } : { status: "DRAFT" as const, text: labels.draft };

  const fieldNote =
    options.lists === "loading" ? (
      <>
        Skillaro is still loading its lists.{" "}
        <button type="button" onClick={() => router.refresh()} className={linkButton}>
          Try again
        </button>
      </>
    ) : !options.fields.length ? (
      "The list of fields can’t be reached now. You can still type the role."
    ) : field && fieldNames[field] ? (
      plural(options.fields.find((f) => f.domain_id === field)?.roles ?? 0, "role") + " in the list"
    ) : (
      "Roles of every field"
    );

  const roleNote = role
    ? role.also_called
      ? `Also called “${role.also_called}”`
      : role.isNew
        ? "New role: Skillaro’s team reviews it"
        : "In Skillaro’s role list"
    : job && !job.role_picked
      ? `Skillaro took “${job.role_name}” from the title. Pick the role to be sure.`
      : "Search by any name the job goes by";

  const levelCount = levelAds ? (levelAds[level] ?? 0) : null;
  const levelNote = !role
    ? "Pick the role to see the ads per level"
    : levelCount === null
      ? "Checking the ads…"
      : levelCount
        ? `${plural(levelCount, "ad")} in the last ${lastMarket?.window_days ?? 90} days`
        : "No ads at this level yet";

  const marketRow = (s: MarketSkill) => {
    const pick = pickOf(s);
    return (
      <div
        role="row"
        key={s.name}
        className="grid gap-x-3 gap-y-1.5 border-b border-[#f3f0ea] py-2 sm:grid-cols-[minmax(0,2fr)_minmax(0,2fr)_minmax(0,3fr)] sm:items-center sm:py-1.5"
      >
        <span role="cell" className="text-sm font-semibold">
          {s.name}
        </span>
        <span role="cell" className="flex items-center gap-2">
          <span aria-hidden="true" className="h-2 flex-1 overflow-hidden rounded-full bg-[#efebe3]">
            <span className="block h-full rounded-full bg-[#7c63f7]" style={{ width: `${Math.max(2, Math.round(s.share * 100))}%` }} />
          </span>
          <span className="w-16 shrink-0 text-[13px] font-semibold text-[#3b3845]">
            {s.ads} of {market?.ads}
          </span>
        </span>
        <span role="cell">
          <ChoiceGroup
            label={`${s.name}: your job`}
            value={pick?.importance ?? "SKIP"}
            choices={[
              ["REQUIRED", "Must have"],
              ["PREFERRED", "Nice to have"],
              ["SKIP", "Skip"],
            ]}
            onChange={(choice) => choose(s, choice)}
          />
        </span>
      </div>
    );
  };

  const addedRow = (p: Pick) => (
    <li
      key={p.name}
      className="grid gap-x-3 gap-y-1.5 border-b border-[#f3f0ea] py-2 sm:grid-cols-[minmax(0,2fr)_minmax(0,2fr)_minmax(0,3fr)] sm:items-center sm:py-1.5"
    >
      <span className="text-sm font-semibold">{p.name}</span>
      <span className="text-[13px] text-[#5a5663]">
        {p.isNew ? (
          <span className={`inline-flex rounded-full border px-2 py-0.5 text-xs font-semibold ${CHIP_TONE.new}`}>New: Skillaro’s team reviews it</span>
        ) : market?.ads ? (
          "Not in these ads"
        ) : null}
      </span>
      <span className="flex items-center gap-2">
        <span className="min-w-0 flex-[2_1_0]">
          <ChoiceGroup
            label={`${p.name}: your job`}
            value={p.importance}
            choices={[
              ["REQUIRED", "Must have"],
              ["PREFERRED", "Nice to have"],
            ]}
            onChange={(choice) => choose(p, choice)}
          />
        </span>
        <button
          type="button"
          onClick={() => removeSkill(p)}
          className={`inline-flex min-h-8 flex-[1_1_0] items-center justify-center gap-1 rounded-[10px] border border-[#d9d3c6] bg-white px-2 text-xs font-semibold text-[#3b3845] hover:border-[#e3b7b7] hover:text-[#842a2a] ${focusRing}`}
        >
          <X className="size-3.5" aria-hidden="true" />
          Remove<span className="sr-only"> {p.name}</span>
        </button>
      </span>
    </li>
  );

  let marketBody: ReactNode;
  if (!role) {
    marketBody = (
      <div className="rounded-2xl border border-dashed border-[#c9c2b3] bg-[#fbfaf7] p-5 text-sm leading-relaxed text-[#3b3845]">
        <p className="font-bold">Pick the role first</p>
        <p className="mt-1">Skillaro then shows the skills other employers ask for in that role, from the Sri Lankan job ads it read in the last 90 days. You tick what your job needs.</p>
      </div>
    );
  } else if (marketError) {
    marketBody = (
      <div role="alert" className="flex flex-wrap items-center gap-3 rounded-2xl border border-[#f5c2d6] bg-[#ffeef5] p-4 text-sm text-[#7a1048]">
        <span className="flex-1">{marketError}</span>
        <button type="button" onClick={() => setRetry((n) => n + 1)} className={ghostButton}>
          Try again
        </button>
      </div>
    );
  } else if (!market) {
    marketBody = (
      <div aria-busy="true" className="flex flex-col gap-2.5 py-1">
        <span className="sr-only">Loading what employers ask for…</span>
        {[78, 64, 70, 52, 60, 46].map((width) => (
          <div key={width} aria-hidden="true" className="flex items-center gap-3">
            <span className="h-3.5 animate-pulse rounded-full bg-[#efebe3] motion-reduce:animate-none" style={{ width: `${width / 3}%` }} />
            <span className="h-2 flex-1 animate-pulse rounded-full bg-[#f3f0ea] motion-reduce:animate-none" />
            <span className="h-7 w-[38%] animate-pulse rounded-[10px] bg-[#f3f0ea] motion-reduce:animate-none" />
          </div>
        ))}
      </div>
    );
  } else if (!market.ads) {
    marketBody = (
      <div className="rounded-2xl border border-dashed border-[#c9c2b3] bg-[#fbfaf7] p-5 text-sm leading-relaxed text-[#3b3845]">
        <p className="font-bold">No ads to compare with yet</p>
        <p className="mt-1">
          {role.isNew && !market.role_id
            ? `${role.name} is new to Skillaro, so it has no job ads for it yet.`
            : `Skillaro hasn’t read any ${role.name} ads in the last ${market.window_days} days.`}{" "}
          Add the skills your job needs below.
        </p>
      </div>
    );
  } else {
    marketBody = (
      <div className={`flex flex-col transition-opacity ${marketLookup.loading ? "opacity-60" : ""}`} aria-busy={marketLookup.loading}>
        <div role="table" aria-label={`Skills in ${role.name} ads`} className="flex flex-col">
          <div
            role="row"
            className="hidden gap-3 border-b border-[#efebe3] py-1.5 text-xs font-bold tracking-[0.06em] text-[#5a5663] uppercase sm:grid sm:grid-cols-[minmax(0,2fr)_minmax(0,2fr)_minmax(0,3fr)]"
          >
            <span role="columnheader">Skill</span>
            <span role="columnheader">Ads asking for it</span>
            <span role="columnheader">Your job</span>
          </div>
          {rows.map(marketRow)}
        </div>
        {marketSkills.length > FIRST_ROWS && (
          <button type="button" onClick={() => setShowAll((all) => !all)} className={`${linkButton} mt-2 self-start`}>
            {showAll ? "Show the top skills only" : `Show all ${marketSkills.length} skills`}
          </button>
        )}
      </div>
    );
  }

  const marketTitle =
    role && market?.ads ? `What employers ask for: ${role.name} · ${market.career_level ? (levelLabels[market.career_level] ?? market.career_level) : "all levels"}` : "What employers ask for";

  const stepOne = (
    <>
      <section aria-label="The job" className={`${cardClass} grid items-start gap-3 p-4 sm:grid-cols-2 sm:p-5 xl:grid-cols-4`}>
        <Labelled id={`${ids}-title`} label="Job title">
          <input
            id={`${ids}-title`}
            className={inputClass}
            value={title}
            maxLength={150}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="For example: Senior Software Engineer"
          />
        </Labelled>
        <Labelled id={`${ids}-field`} label="Field" note={fieldNote}>
          {options.fields.length ? (
            <div className="relative">
              <select id={`${ids}-field`} className={selectClass} value={field} onChange={(e) => changeField(e.target.value)} aria-describedby={`${ids}-field-note`}>
                <option value="">Any field</option>
                {options.fields.map((f) => (
                  <option key={f.domain_id} value={f.domain_id}>
                    {f.name}
                  </option>
                ))}
              </select>
              <ChevronDown className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-[#5a5663]" aria-hidden="true" />
            </div>
          ) : (
            <input id={`${ids}-field`} className={`${inputClass} text-[#5a5663]`} value="Not available now" readOnly aria-describedby={`${ids}-field-note`} />
          )}
        </Labelled>
        <Labelled id={`${ids}-role`} label="Role" note={roleNote}>
          <RolePicker id={`${ids}-role`} noteId={`${ids}-role-note`} field={field} fieldNames={fieldNames} value={role} onPick={pickRole} />
        </Labelled>
        <Labelled id={`${ids}-level`} label="Level" note={levelNote}>
          <div className="relative">
            <select id={`${ids}-level`} className={selectClass} value={level} onChange={(e) => setLevel(e.target.value)} aria-describedby={`${ids}-level-note`}>
              {options.levels.map((l) => {
                const ads = levelAds ? (levelAds[l.value] ?? 0) : null;
                return (
                  <option key={l.value} value={l.value}>
                    {ads === null ? l.label : `${l.label} · ${ads ? plural(ads, "ad") : "no ads yet"}`}
                  </option>
                );
              })}
            </select>
            <ChevronDown className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-[#5a5663]" aria-hidden="true" />
          </div>
        </Labelled>
      </section>

      <div className="flex flex-wrap items-start gap-4">
        <section aria-labelledby={`${ids}-market`} className={`${cardClass} flex min-w-0 flex-[999_1_560px] flex-col gap-3 p-4 sm:px-[22px] sm:py-5`}>
          <div className="flex max-w-[560px] flex-col gap-1">
            <span className="text-xs font-bold tracking-[0.08em] text-[#5b3df5] uppercase">From Market Pulse</span>
            <h2 id={`${ids}-market`} className="text-xl font-bold">
              {marketTitle}
            </h2>
            {role && market?.ads ? (
              <p className="text-sm leading-normal text-[#5a5663]">
                From {plural(market.ads, "Sri Lankan job ad")} Skillaro read in the last {market.window_days} days. Tick what your job needs.
                {market.career_level === null && ` There are no ${levelName} ads for this role yet, so these are all levels together.`}
              </p>
            ) : null}
          </div>
          {marketBody}
          {added.length > 0 && (
            <div className="flex flex-col">
              <h3 className="pt-2 pb-1 text-xs font-bold tracking-[0.06em] text-[#5a5663] uppercase">{market?.ads ? "Skills you added" : "Your skills"}</h3>
              <ul className="flex flex-col">{added.map(addedRow)}</ul>
            </div>
          )}
          <SkillAdder id={`${ids}-add`} inputRef={addRef} field={field} picks={picks} onAdd={addSkill} />
        </section>

        <aside aria-label="Your list" className="flex min-w-0 flex-[1_1_300px] flex-col gap-3.5">
          <YourList must={must} nice={nice} />
          {most.length > 0 && (
            <div className="flex flex-col gap-2 rounded-[20px] bg-[#17161d] p-[18px] text-white">
              <p className="font-display text-[30px] leading-none font-semibold text-[#d0ffa4]">
                {most.length - skipped.length} of {most.length}
              </p>
              <p className="text-[13px] leading-normal text-[#e7e4ef]">{coverText(most, skipped)}</p>
            </div>
          )}
          <button
            type="button"
            onClick={() => goTo(2)}
            className={`inline-flex min-h-12 items-center justify-center gap-2 rounded-[14px] bg-[#5b3df5] px-4 text-[15px] font-bold text-white shadow-[0_6px_16px_rgba(91,61,245,0.28)] hover:bg-[#4a2fd0] ${focusRing}`}
          >
            Next: More details
            <ArrowRight className="size-4" aria-hidden="true" />
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => save(quickSave.status)}
            className={`inline-flex min-h-11 items-center justify-center rounded-[14px] border border-[#d9d3c6] bg-white px-4 text-sm font-semibold text-[#3b3845] hover:border-[#b9b1a2] disabled:cursor-wait disabled:opacity-60 ${focusRing}`}
          >
            {saving ? "Saving…" : quickSave.text}
          </button>
          {job && (
            <Link href="/company" className={`${linkButton} self-center`}>
              Cancel
            </Link>
          )}
        </aside>
      </div>
    </>
  );

  // What the ads for this role ask for, as hints beside education and years.
  const marketEducation = market?.education && options.education_options.includes(market.education.label) ? market.education : null;
  const eduNote = marketEducation ? (
    <>
      {marketEducation.ads} of {plural(market?.ads ?? 0, "ad")} for this role ask for {marketEducation.label}.{" "}
      {education !== marketEducation.label && (
        <button type="button" onClick={() => setEducation(marketEducation.label)} className={linkButton}>
          Use it
        </button>
      )}
    </>
  ) : undefined;
  const marketYears = market?.minimum_years ?? null;
  const yearsNote = marketYears ? (
    <>
      The {plural(marketYears.ads, "ad")} that state years ask for {marketYears.years} (the middle value).{" "}
      {years !== String(marketYears.years) && (
        <button type="button" onClick={() => setYears(String(marketYears.years))} className={linkButton}>
          Use it
        </button>
      )}
    </>
  ) : undefined;

  const stepTwo = (
    <div className="flex flex-wrap items-start gap-4">
      <section aria-labelledby={`${ids}-details`} className={`${cardClass} flex min-w-0 flex-[999_1_560px] flex-col gap-3.5 p-4 sm:px-[22px] sm:py-5`}>
        <h2 id={`${ids}-details`} className="text-xl font-bold">
          More details
        </h2>
        <div className="grid gap-3 sm:grid-cols-3">
          <Labelled id={`${ids}-type`} label="Job type">
            <div className="relative">
              <select id={`${ids}-type`} className={selectClass} value={type} onChange={(e) => setType(e.target.value)}>
                {EMPLOYMENT_TYPES.map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
              <ChevronDown className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-[#5a5663]" aria-hidden="true" />
            </div>
          </Labelled>
          <Labelled id={`${ids}-loc`} label="Location">
            <input id={`${ids}-loc`} className={inputClass} value={location} maxLength={120} onChange={(e) => setLocation(e.target.value)} placeholder="For example: Colombo 03 (hybrid)" />
          </Labelled>
          <Labelled id={`${ids}-close`} label="Closing date">
            <input id={`${ids}-close`} type="date" className={inputClass} value={closing} onChange={(e) => setClosing(e.target.value)} />
          </Labelled>
        </div>
        <Labelled
          id={`${ids}-apply`}
          label={
            <>
              Your own application page <span className="font-medium text-[#5a5663]">(optional)</span>
            </>
          }
          note="Students apply on Skillaro and you see them under Applicants. If you also use your own form, add its web link or email. Students see it after they apply."
        >
          <input
            id={`${ids}-apply`}
            className={inputClass}
            value={apply}
            maxLength={300}
            onChange={(e) => setApply(e.target.value)}
            placeholder="https://yourcompany.lk/careers or jobs@yourcompany.lk"
            aria-describedby={`${ids}-apply-note`}
          />
        </Labelled>
        <Labelled id={`${ids}-desc`} label="Job description">
          <textarea
            id={`${ids}-desc`}
            rows={12}
            maxLength={8000}
            className={`${inputClass} leading-relaxed`}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder={"What the job is, what the person will do, and what you need.\n\nTip: put extras under a heading such as “Nice to have:”, and Skillaro marks those skills Nice to have."}
          />
        </Labelled>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={findSkills}
            disabled={detecting}
            className={`inline-flex min-h-11 items-center gap-2 rounded-xl bg-[#d0ffa4] px-[18px] text-sm font-bold text-[#1f3a00] hover:bg-[#bff58a] disabled:cursor-wait disabled:opacity-70 ${focusRing}`}
          >
            <ScanSearch className="size-[18px]" aria-hidden="true" />
            {detecting ? "Finding skills…" : "Find skills in the description"}
          </button>
          <span className="text-[13px] text-[#5a5663]">Adds the skills it finds to your list. Your choices stay.</span>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Labelled id={`${ids}-edu`} label="Education" note={eduNote}>
            <div className="relative">
              <select
                id={`${ids}-edu`}
                className={selectClass}
                value={education}
                onChange={(e) => setEducation(e.target.value)}
                aria-describedby={eduNote ? `${ids}-edu-note` : undefined}
              >
                <option value="">Not needed</option>
                {options.education_options.map((e) => (
                  <option key={e} value={e}>
                    {e}
                  </option>
                ))}
              </select>
              <ChevronDown className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-[#5a5663]" aria-hidden="true" />
            </div>
          </Labelled>
          <Labelled id={`${ids}-years`} label="Minimum experience (years)" note={yearsNote}>
            <input
              id={`${ids}-years`}
              type="number"
              min={0}
              max={40}
              className={inputClass}
              value={years}
              onChange={(e) => setYears(e.target.value)}
              aria-describedby={yearsNote ? `${ids}-years-note` : undefined}
            />
          </Labelled>
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor={`${ids}-cert`} className={labelClass}>
            Certificates and licences <span className="font-medium text-[#5a5663]">(optional)</span>
          </label>
          {certs.length > 0 && (
            <ul className="flex flex-wrap gap-1.5">
              {certs.map((c) => (
                <li key={c} className="inline-flex items-center gap-1 rounded-full bg-[#f4f2ee] py-1 pr-1 pl-2.5 text-[12.5px] font-semibold">
                  {c}
                  <button
                    type="button"
                    onClick={() => setCerts(certs.filter((x) => x !== c))}
                    aria-label={`Remove ${c}`}
                    className={`grid size-6 place-items-center rounded-full hover:bg-[#e4dfd5] ${focusRing}`}
                  >
                    <X className="size-3.5" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="flex gap-2">
            <input
              id={`${ids}-cert`}
              className={inputClass}
              value={newCert}
              maxLength={120}
              onChange={(e) => setNewCert(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  addCert();
                }
              }}
              placeholder="For example: Driving licence"
            />
            <button type="button" onClick={addCert} className={`${ghostButton} min-h-11 px-4`}>
              Add
            </button>
          </div>
        </div>
      </section>

      <aside aria-label="Your job" className="flex min-w-0 flex-[1_1_300px] flex-col gap-3.5">
        <div className={`${cardClass} flex flex-col gap-2.5 p-[18px]`}>
          <h2 className="text-base font-bold">Your job</h2>
          <dl className="flex flex-col gap-1.5 text-[13px]">
            <div>
              <dt className="font-bold text-[#5a5663]">Title</dt>
              <dd className="font-semibold">{oneLine(title)}</dd>
            </div>
            <div>
              <dt className="font-bold text-[#5a5663]">Role and level</dt>
              <dd className="font-semibold">
                {role?.name ?? "Not picked"} · {levelName}
                {role?.isNew && <span className="font-medium text-[#8a5300]"> · new</span>}
              </dd>
            </div>
            {field && fieldNames[field] && (
              <div>
                <dt className="font-bold text-[#5a5663]">Field</dt>
                <dd className="font-semibold">{fieldNames[field]}</dd>
              </div>
            )}
          </dl>
          <SkillChips title={`Must have · ${must.length}`} items={must} tone="must" />
          <SkillChips title={`Nice to have · ${nice.length}`} items={nice} tone="nice" />
          <button type="button" onClick={() => goTo(1)} className={`${linkButton} self-start`}>
            Change the role or skills
          </button>
        </div>
        {!companyVerified && (
          <p className="text-[13px] leading-normal text-[#5a5663]">Your company isn’t verified yet, so students will see this job after verification.</p>
        )}
        <button
          type="button"
          disabled={saving}
          onClick={() => save("PUBLISHED")}
          className={`inline-flex min-h-12 items-center justify-center rounded-[14px] bg-[#5b3df5] px-4 text-[15px] font-bold text-white shadow-[0_6px_16px_rgba(91,61,245,0.28)] hover:bg-[#4a2fd0] disabled:cursor-wait disabled:opacity-60 ${focusRing}`}
        >
          {saving && savingAs === "PUBLISHED" ? "Publishing…" : labels.publish}
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={() => save("DRAFT")}
          className={`inline-flex min-h-11 items-center justify-center rounded-[14px] border border-[#d9d3c6] bg-white px-4 text-sm font-semibold text-[#3b3845] hover:border-[#b9b1a2] disabled:cursor-wait disabled:opacity-60 ${focusRing}`}
        >
          {saving && savingAs === "DRAFT" ? "Saving…" : labels.draft}
        </button>
        <button type="button" onClick={() => goTo(1)} className={`${linkButton} inline-flex items-center gap-1.5 self-center`}>
          <ArrowLeft className="size-3.5" aria-hidden="true" />
          Back: role and skills
        </button>
        {job && (
          <Link href="/company" className={`${linkButton} self-center`}>
            Cancel
          </Link>
        )}
      </aside>
    </div>
  );

  return (
    <div className="flex flex-col gap-4">
      <Steps step={step} onGo={goTo} currentRef={stepRef} />
      <p aria-live="polite" className="sr-only">
        {notice?.text}
      </p>
      {notice && (
        <div
          ref={noticeRef}
          className={`rounded-2xl border px-4 py-3 text-sm font-medium ${
            notice.error ? "border-[#f5c2d6] bg-[#ffeef5] text-[#7a1048]" : "border-[#d9cffd] bg-[#f6f3ff] text-[#2c2545]"
          }`}
        >
          {notice.text}
        </div>
      )}
      {step === 1 ? stepOne : stepTwo}
    </div>
  );
}

/** A label, its control and a note under it (the note's id is `${id}-note`). */
function Labelled({ id, label, note, children }: { id: string; label: ReactNode; note?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={id} className={labelClass}>
        {label}
      </label>
      {children}
      {note && (
        <span id={`${id}-note`} className={noteClass}>
          {note}
        </span>
      )}
    </div>
  );
}

function Steps({ step, onGo, currentRef }: { step: 1 | 2; onGo: (step: 1 | 2) => void; currentRef: RefObject<HTMLButtonElement | null> }) {
  const items: [1 | 2, string][] = [
    [1, "Role and skills"],
    [2, "More details"],
  ];
  return (
    <ol aria-label="Steps" className="flex flex-wrap items-center gap-2">
      {items.map(([n, text]) => {
        const current = n === step;
        return (
          <li key={n} className="flex items-center gap-2">
            {n === 2 && <span aria-hidden="true" className="h-px w-6 bg-[#d9d3c6]" />}
            <button
              type="button"
              ref={current ? currentRef : undefined}
              aria-current={current ? "step" : undefined}
              onClick={() => onGo(n)}
              className={`inline-flex min-h-9 scroll-mt-28 items-center gap-2 rounded-full border px-3 text-[13px] font-bold ${
                current ? "border-[#5b3df5] bg-[#efe8ff] text-[#2e1a99]" : "border-[#e4dfd5] bg-white text-[#3b3845] hover:border-[#b9b1a2]"
              } ${focusRing}`}
            >
              <span className={`grid size-5 place-items-center rounded-full text-[11px] ${current ? "bg-[#5b3df5] text-white" : "bg-[#efebe3] text-[#3b3845]"}`}>{n}</span>
              {text}
            </button>
          </li>
        );
      })}
    </ol>
  );
}

/** Must have / Nice to have (/ Skip) for one skill: a radio group, arrow keys move. */
function ChoiceGroup({ label, value, choices, onChange }: { label: string; value: Choice; choices: [Choice, string][]; onChange: (choice: Choice) => void }) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const move = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1 : event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 0;
    if (!move) return;
    event.preventDefault();
    const next = (index + move + choices.length) % choices.length;
    onChange(choices[next][0]);
    buttons.current[next]?.focus();
  }
  return (
    <div role="radiogroup" aria-label={label} className="flex overflow-hidden rounded-[10px] border border-[#d9d3c6]">
      {choices.map(([choice, text], index) => {
        const on = choice === value;
        return (
          <button
            key={choice}
            ref={(element) => {
              buttons.current[index] = element;
            }}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={on ? 0 : -1}
            onClick={() => onChange(choice)}
            onKeyDown={(event) => onKeyDown(event, index)}
            className={`min-h-8 flex-1 px-1.5 text-xs font-semibold focus-visible:relative focus-visible:z-10 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/40 ${
              index ? "border-l border-[#d9d3c6]" : ""
            } ${on ? CHOICE_TONE[choice] : "bg-white text-[#3b3845] hover:bg-[#f7f5f0]"}`}
          >
            {text}
          </button>
        );
      })}
    </div>
  );
}

function SkillChips({ title, items, tone }: { title: string; items: Pick[]; tone: "must" | "nice" }) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className={`text-[13px] font-bold ${tone === "must" ? "text-[#4a2fd0]" : "text-[#3b3845]"}`}>{title}</span>
      {items.length ? (
        <ul className="flex flex-wrap gap-1.5">
          {items.map((p) => (
            <li key={p.name} className={`rounded-full border px-2.5 py-1 text-xs font-semibold ${p.isNew ? CHIP_TONE.new : CHIP_TONE[tone]}`}>
              {p.name}
              {p.isNew && " · new"}
            </li>
          ))}
        </ul>
      ) : (
        <span className={noteClass}>None yet.</span>
      )}
    </div>
  );
}

function YourList({ must, nice }: { must: Pick[]; nice: Pick[] }) {
  return (
    <div className={`${cardClass} flex flex-col gap-2.5 p-[18px]`}>
      <h2 className="text-base font-bold">Your list</h2>
      {must.length + nice.length === 0 ? (
        <p className={noteClass}>Nothing yet. Mark skills Must have or Nice to have, or add one.</p>
      ) : (
        <>
          <SkillChips title={`Must have · ${must.length}`} items={must} tone="must" />
          <SkillChips title={`Nice to have · ${nice.length}`} items={nice} tone="nice" />
          {[...must, ...nice].some((p) => p.isNew) && (
            <p className={noteClass}>New: not in Skillaro’s list yet. Skillaro’s team reviews it; your job is saved straight away.</p>
          )}
        </>
      )}
    </div>
  );
}

/** The role: search Skillaro's roles by any name (a combobox), or use the typed name as a new role. */
function RolePicker({
  id,
  noteId,
  field,
  fieldNames,
  value,
  onPick,
}: {
  id: string;
  noteId: string;
  field: string;
  fieldNames: Record<string, string>;
  value: RolePick | null;
  onPick: (role: RolePick) => void;
}) {
  const listId = `${id}-list`;
  const [draft, setDraft] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const q = oneLine(draft ?? "");
  const search = useLookup<RolesAnswer>("roles", open ? { q, domain_id: field || null } : null, q ? 200 : 0);
  const shown = search.current ?? (open ? search.last : null);
  const roles = shown?.data?.roles ?? [];
  const fresh = search.current?.data ?? null;
  const canAdd = q.length >= 2 && fresh !== null && !fresh.exact && !fresh.roles.some((r) => fold(r.name) === fold(q));
  const count = roles.length + (canAdd ? 1 : 0);

  useEffect(() => {
    if (open && active >= 0) document.getElementById(`${listId}-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [open, active, listId]);

  function close() {
    setOpen(false);
    setDraft(null);
    setActive(-1);
  }

  function choose(index: number) {
    if (index < roles.length) {
      const r = roles[index];
      onPick({ name: r.name, role_id: r.role_id, also_called: r.also_called, domain_id: r.domain_id, isNew: r.waiting });
    } else if (canAdd) {
      onPick({ name: q, role_id: null, also_called: null, domain_id: null, isNew: true });
    }
    close();
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setOpen(true);
      setActive((i) => Math.min(i + 1, count - 1));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (open && search.current && active >= 0 && active < count) choose(active);
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      close();
    }
  }

  const tags = (r: RoleOption) =>
    [
      r.also_called && `also called “${r.also_called}”`,
      r.waiting && "waiting for review",
      r.domain_id && r.domain_id !== field && fieldNames[r.domain_id],
    ].filter(Boolean);

  return (
    <div className="relative">
      <input
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={open && active >= 0 && active < count ? `${listId}-${active}` : undefined}
        aria-describedby={noteId}
        autoComplete="off"
        maxLength={120}
        className={`${inputClass} pr-9 font-semibold`}
        value={draft ?? value?.name ?? ""}
        placeholder="Search roles"
        onFocus={(event) => {
          event.currentTarget.select();
          setOpen(true);
        }}
        onChange={(event) => {
          setDraft(event.target.value);
          setOpen(true);
          setActive(event.target.value.trim() ? 0 : -1);
        }}
        onKeyDown={onKeyDown}
        onBlur={close}
      />
      <ChevronDown className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-[#5a5663]" aria-hidden="true" />
      <p aria-live="polite" className="sr-only">
        {open && search.current ? `${plural(roles.length, "role")} found${canAdd ? ", or use your text as a new role" : ""}.` : ""}
      </p>
      {open && (
        <div
          onMouseDown={(event) => event.preventDefault()}
          className="absolute top-full left-0 z-30 mt-1 w-full min-w-[min(380px,calc(100vw-2rem))] rounded-xl border border-[#d9d3c6] bg-white p-1.5 shadow-[0_16px_32px_rgba(29,27,36,0.16)]"
        >
          <ul id={listId} role="listbox" aria-label="Roles" className="max-h-72 overflow-y-auto">
            {roles.map((r, index) => {
              const extra = tags(r);
              return (
                <li
                  key={`${r.role_id ?? "waiting"}|${r.name}`}
                  id={`${listId}-${index}`}
                  role="option"
                  aria-selected={index === active}
                  onMouseMove={() => setActive(index)}
                  onClick={() => choose(index)}
                  className={`flex cursor-pointer flex-col rounded-lg px-2.5 py-1.5 ${index === active ? "bg-[#efe8ff] text-[#2e1a99]" : "text-[#1d1b24]"}`}
                >
                  <span className="text-sm font-semibold">{r.name}</span>
                  {extra.length > 0 && <span className="text-xs text-[#5a5663]">{extra.join(" · ")}</span>}
                </li>
              );
            })}
            {canAdd && (
              <li
                id={`${listId}-${roles.length}`}
                role="option"
                aria-selected={active === roles.length}
                onMouseMove={() => setActive(roles.length)}
                onClick={() => choose(roles.length)}
                className={`mt-1 flex cursor-pointer flex-col rounded-lg border border-dashed border-[#e0b25c] px-2.5 py-1.5 ${
                  active === roles.length ? "bg-[#ffeccc]" : "bg-[#fff6e5]"
                } text-[#8a5300]`}
              >
                <span className="text-sm font-semibold">+ Use “{q}” as a new role</span>
                <span className="text-xs">Not in the list. Skillaro’s team reviews it; your job is saved straight away.</span>
              </li>
            )}
          </ul>
          {!count && (
            <p className="px-2.5 py-2 text-[13px] text-[#5a5663]">
              {shown?.error
                ? shown.error
                : search.loading
                  ? "Searching…"
                  : q
                    ? `No role in the list matches “${q}”.`
                    : "No roles in this field yet. Type the role’s name to search every field."}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

/** "Add another skill": search Skillaro's skills (Market Pulse's names too), or add the typed name as new. */
function SkillAdder({
  id,
  inputRef,
  field,
  picks,
  onAdd,
}: {
  id: string;
  inputRef: RefObject<HTMLInputElement | null>;
  field: string;
  picks: Pick[];
  onAdd: (pick: Pick) => boolean;
}) {
  const [text, setText] = useState("");
  const [hint, setHint] = useState<string | null>(null);
  const q = oneLine(text);
  const search = useLookup<SkillsAnswer>("skill-search", q ? { q, domain_id: field || null } : null, 200);
  const shown = q ? (search.current ?? search.last) : null;
  const options = shown?.data?.skills ?? [];
  const fresh = search.current?.data ?? null;
  const exactOption = fresh?.skills.find((s) => fold(s.name) === fold(q) || (s.also_called !== null && fold(s.also_called) === fold(q)));
  const canAdd = q.length >= 2 && fresh !== null && !fresh.exact && !exactOption;

  function add(option: SkillOption | null) {
    const pick: Pick = option
      ? { name: option.name, skill_type: option.skill_type, importance: "REQUIRED", skill_id: option.skill_id, isNew: option.waiting }
      : { name: q, skill_type: "TECHNICAL", importance: "REQUIRED", skill_id: null, isNew: true };
    if (onAdd(pick)) {
      setText("");
      setHint(null);
    }
    inputRef.current?.focus();
  }

  return (
    <div className="flex flex-col gap-1.5 pt-1.5">
      <label htmlFor={id} className={labelClass}>
        Add another skill
      </label>
      <div className="relative">
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-[#5a5663]" aria-hidden="true" />
        <input
          id={id}
          ref={inputRef}
          className={`${inputClass} pl-9`}
          value={text}
          maxLength={80}
          autoComplete="off"
          aria-describedby={`${id}-status`}
          placeholder="Search skills, for example Spring"
          onChange={(event) => {
            setText(event.target.value);
            setHint(null);
          }}
          onKeyDown={(event) => {
            if (event.key !== "Enter") return;
            event.preventDefault();
            if (exactOption) add(exactOption);
            else if (fresh) setHint(canAdd ? `Choose a skill below, or add “${q}” as new.` : "Choose a skill below.");
          }}
        />
      </div>
      <p id={`${id}-status`} aria-live="polite" className={noteClass}>
        {!q
          ? "Pick from Skillaro’s list. If a skill isn’t there, add it as new."
          : hint ??
            (shown?.error
              ? shown.error
              : fresh
                ? options.length
                  ? `${plural(options.length, "skill")} in the list.${fresh.lists !== "ready" ? " Only Market Pulse’s skills can be searched right now." : ""}`
                  : `No skill in the list matches “${q}”.`
                : "Searching…")}
      </p>
      {q && (options.length > 0 || canAdd) && (
        <div className="flex flex-wrap items-center gap-2 text-[13px] text-[#5a5663]">
          {options.length > 0 && <span>In the list:</span>}
          {options.map((o) => {
            const there = picks.some((p) => sameSkill(p, o));
            return (
              <button
                key={`${o.skill_id ?? ""}|${o.name}`}
                type="button"
                disabled={there}
                onClick={() => add(o)}
                className={`inline-flex min-h-8 items-center gap-1 rounded-full border px-2.5 text-[13px] font-semibold disabled:cursor-default ${focusRing} ${
                  there
                    ? "border-[#e4dfd5] bg-[#f4f2ee] text-[#5a5663]"
                    : o.waiting
                      ? "border-[#e0b25c] bg-[#fff6e5] text-[#8a5300] hover:bg-[#ffeccc]"
                      : "border-[#cfc6fb] bg-[#f6f4ff] text-[#4a2fd0] hover:bg-[#ece7ff]"
                }`}
              >
                {there ? <Check className="size-3.5" aria-hidden="true" /> : <span aria-hidden="true">+</span>}
                {o.name}
                {o.also_called && <span className="font-medium opacity-80">· {o.also_called}</span>}
                {o.waiting && <span className="font-medium">· waiting for review</span>}
                {there && <span className="sr-only">, already in your list</span>}
              </button>
            );
          })}
          {canAdd && (
            <button
              type="button"
              onClick={() => add(null)}
              className={`inline-flex min-h-8 items-center rounded-full border border-dashed border-[#e0b25c] bg-[#fff6e5] px-2.5 text-[13px] font-semibold text-[#8a5300] hover:bg-[#ffeccc] ${focusRing}`}
            >
              + Add “{q}” as new
            </button>
          )}
        </div>
      )}
    </div>
  );
}
