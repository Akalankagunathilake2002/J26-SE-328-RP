"use client";

import { type ReactNode, useEffect, useState } from "react";
import { Briefcase, CheckCircle2, GraduationCap, Loader2, Pencil, Plus, Save, Trash2 } from "lucide-react";

import {
  COMPLETION_LABELS,
  EXPERIENCE_TYPE_LABELS,
  QUALIFICATION_LEVELS,
  profileApi,
  type CompletionStatus,
  type EducationEntry,
  type ExperienceEntry,
  type ExperienceType,
  type SkillProfile,
} from "@/lib/profileApi";

import { RolePicker } from "./RolePicker";

// C02 (TAF task 9): the student's education and work experience. Records found in a CV are
// suggestions until the student saves them; unknown details stay empty, never guessed.

interface BackgroundEditorProps {
  userId: string;
  profile: SkillProfile | null;
  onSaved: (profile: SkillProfile) => void;
}

type Editing = { kind: "education" | "experience"; index: number } | null;

const EMPTY_EDUCATION: EducationEntry = {
  source: "student",
  confirmed: true,
  document: null,
  qualification_level: null,
  field_of_study: null,
  institution: null,
  completion_status: null,
  start_date: null,
  end_date: null,
};

const EMPTY_EXPERIENCE: ExperienceEntry = {
  source: "student",
  confirmed: true,
  document: null,
  position: null,
  organisation: null,
  experience_type: null,
  is_current: null,
  description: null,
  role_id: null,
  role_name: null,
  start_date: null,
  end_date: null,
};

const INPUT =
  "h-10 w-full rounded-lg border-2 border-ink bg-white px-3 text-sm focus:outline-none focus:ring-2 focus:ring-[#b4c2fe]";
const BUTTON =
  "inline-flex h-9 items-center justify-center gap-1.5 rounded-full border-2 border-ink bg-white px-3 text-sm font-bold shadow-[2px_2px_0px_#000] transition-transform hover:-translate-y-0.5 disabled:cursor-wait disabled:opacity-70";

// "2025-06-01" <-> "2025-06" for a month input
const toMonth = (value: string | null) => (value ? value.slice(0, 7) : "");
const fromMonth = (value: string) => (value ? `${value}-01` : null);
const text = (value: string) => (value.trim() ? value : null);

function monthLabel(value: string | null): string {
  if (!value) return "?";
  return new Date(`${value}T00:00:00`).toLocaleDateString(undefined, { month: "short", year: "numeric" });
}

function period(start: string | null, end: string | null, current: boolean | null = null): string | null {
  if (!start && !end && !current) return null;
  return `${monthLabel(start)} – ${current ? "Present" : monthLabel(end)}`;
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block text-xs font-bold">
      {label}
      <div className="mt-1 font-normal">{children}</div>
    </label>
  );
}

function SuggestionBadge({ entry }: { entry: { confirmed: boolean; document: string | null } }) {
  if (entry.confirmed) return null;
  return (
    <span className="rounded-md border-2 border-ink bg-sun px-2 py-0.5 text-[11px] font-bold">
      From {entry.document ?? "your CV"}, please check
    </span>
  );
}

export function BackgroundEditor({ userId, profile, onSaved }: BackgroundEditorProps) {
  const [education, setEducation] = useState<EducationEntry[]>(profile?.education ?? []);
  const [experience, setExperience] = useState<ExperienceEntry[]>(profile?.experience ?? []);
  const [editing, setEditing] = useState<Editing>(null);
  const [changed, setChanged] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // A new build or a reload brings new records (and suggestions) from the service
  useEffect(() => {
    setEducation(profile?.education ?? []);
    setExperience(profile?.experience ?? []);
    setEditing(null);
    setChanged(false);
  }, [profile]);

  const suggestions = [...education, ...experience].filter((entry) => !entry.confirmed).length;

  function updateEducation(index: number, patch: Partial<EducationEntry>) {
    setEducation((list) => list.map((entry, i) => (i === index ? { ...entry, ...patch } : entry)));
    setChanged(true);
  }

  function updateExperience(index: number, patch: Partial<ExperienceEntry>) {
    setExperience((list) => list.map((entry, i) => (i === index ? { ...entry, ...patch } : entry)));
    setChanged(true);
  }

  function remove(kind: "education" | "experience", index: number) {
    if (kind === "education") setEducation((list) => list.filter((_, i) => i !== index));
    else setExperience((list) => list.filter((_, i) => i !== index));
    setEditing(null);
    setChanged(true);
  }

  function add(kind: "education" | "experience") {
    if (kind === "education") {
      setEducation((list) => [...list, { ...EMPTY_EDUCATION }]);
      setEditing({ kind, index: education.length });
    } else {
      setExperience((list) => [...list, { ...EMPTY_EXPERIENCE }]);
      setEditing({ kind, index: experience.length });
    }
    setChanged(true);
  }

  async function save() {
    setSaving(true);
    setError(null);
    try {
      onSaved(await profileApi.saveBackground(userId, education, experience));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Saving failed.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#000] sm:p-6">
      <h2 className="text-lg font-extrabold sm:text-xl">Education and experience</h2>
      <p className="mt-1 text-[13px] text-muted">
        Used to check how ready you are for jobs. We read these from your CV: check them, fix anything wrong and add
        what is missing. Leave a detail empty if you are not sure.
      </p>

      {/* Education */}
      <h3 className="mt-5 flex items-center gap-2 font-extrabold">
        <GraduationCap className="size-4" /> Education ({education.length})
      </h3>
      <ul className="mt-3 space-y-2">
        {education.map((entry, index) => (
          <li key={index} className="rounded-xl border-2 border-ink bg-cream p-3">
            {editing?.kind === "education" && editing.index === index ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Qualification">
                  <select
                    className={INPUT}
                    value={entry.qualification_level ?? ""}
                    onChange={(e) => updateEducation(index, { qualification_level: e.target.value || null })}
                  >
                    <option value="">Not sure</option>
                    {Object.entries(QUALIFICATION_LEVELS).map(([code, label]) => (
                      <option key={code} value={code}>
                        {label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Status">
                  <select
                    className={INPUT}
                    value={entry.completion_status ?? ""}
                    onChange={(e) =>
                      updateEducation(index, { completion_status: (e.target.value || null) as CompletionStatus | null })
                    }
                  >
                    <option value="">Not sure</option>
                    {Object.entries(COMPLETION_LABELS).map(([code, label]) => (
                      <option key={code} value={code}>
                        {label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Field of study">
                  <input
                    className={INPUT}
                    value={entry.field_of_study ?? ""}
                    placeholder="e.g. Information Technology"
                    onChange={(e) => updateEducation(index, { field_of_study: text(e.target.value) })}
                  />
                </Field>
                <Field label="Institution">
                  <input
                    className={INPUT}
                    value={entry.institution ?? ""}
                    placeholder="e.g. SLIIT"
                    onChange={(e) => updateEducation(index, { institution: text(e.target.value) })}
                  />
                </Field>
                <Field label="Started">
                  <input
                    type="month"
                    className={INPUT}
                    value={toMonth(entry.start_date)}
                    onChange={(e) => updateEducation(index, { start_date: fromMonth(e.target.value) })}
                  />
                </Field>
                <Field label="Finished (or expected)">
                  <input
                    type="month"
                    className={INPUT}
                    value={toMonth(entry.end_date)}
                    onChange={(e) => updateEducation(index, { end_date: fromMonth(e.target.value) })}
                  />
                </Field>
                <div className="flex gap-2 sm:col-span-2">
                  <button type="button" className={BUTTON} onClick={() => setEditing(null)}>
                    <CheckCircle2 className="size-4" /> Done
                  </button>
                  <button type="button" className={`${BUTTON} hover:bg-[#ffe1e1]`} onClick={() => remove("education", index)}>
                    <Trash2 className="size-4" /> Remove
                  </button>
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="text-sm">
                  <p className="font-bold">
                    {entry.qualification_level ? QUALIFICATION_LEVELS[entry.qualification_level] : "Qualification not set"}
                    {entry.field_of_study && ` in ${entry.field_of_study}`}
                  </p>
                  <p className="text-muted">
                    {[
                      entry.institution,
                      entry.completion_status && COMPLETION_LABELS[entry.completion_status],
                      period(entry.start_date, entry.end_date),
                    ]
                      .filter(Boolean)
                      .join(" · ") || "No other details"}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <SuggestionBadge entry={entry} />
                  <button type="button" className={BUTTON} onClick={() => setEditing({ kind: "education", index })}>
                    <Pencil className="size-3.5" /> Edit
                  </button>
                  <button type="button" className={`${BUTTON} hover:bg-[#ffe1e1]`} onClick={() => remove("education", index)}>
                    <Trash2 className="size-3.5" />
                    <span className="sr-only">Remove</span>
                  </button>
                </div>
              </div>
            )}
          </li>
        ))}
      </ul>
      <button type="button" className={`${BUTTON} mt-3`} onClick={() => add("education")}>
        <Plus className="size-4" /> Add qualification
      </button>

      {/* Experience */}
      <h3 className="mt-6 flex items-center gap-2 font-extrabold">
        <Briefcase className="size-4" /> Work experience ({experience.length})
      </h3>
      <p className="mt-1 text-[13px] text-muted">Jobs, internships, freelance work, volunteering. No experience yet is fine.</p>
      <ul className="mt-3 space-y-2">
        {experience.map((entry, index) => (
          <li key={index} className="rounded-xl border-2 border-ink bg-cream p-3">
            {editing?.kind === "experience" && editing.index === index ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Position">
                  <input
                    className={INPUT}
                    value={entry.position ?? ""}
                    placeholder="e.g. Software Engineering Intern"
                    onChange={(e) => updateExperience(index, { position: text(e.target.value) })}
                  />
                </Field>
                <Field label="Organisation">
                  <input
                    className={INPUT}
                    value={entry.organisation ?? ""}
                    placeholder="e.g. ABC Technologies"
                    onChange={(e) => updateExperience(index, { organisation: text(e.target.value) })}
                  />
                </Field>
                {/* Not a <label>: it holds several buttons */}
                <div className="text-xs font-bold sm:col-span-2">
                  Matching role (optional)
                  <p className="mt-0.5 font-normal text-muted">
                    Your position stays as you wrote it. Choosing the standard role it belongs to helps match this job
                    with job profiles.
                  </p>
                  <div className="mt-1 font-normal">
                    <RolePicker
                      position={entry.position}
                      roleId={entry.role_id}
                      roleName={entry.role_name}
                      onChange={(role) =>
                        updateExperience(index, { role_id: role?.role_id ?? null, role_name: role?.role_name ?? null })
                      }
                    />
                  </div>
                </div>
                <Field label="Type">
                  <select
                    className={INPUT}
                    value={entry.experience_type ?? ""}
                    onChange={(e) =>
                      updateExperience(index, { experience_type: (e.target.value || null) as ExperienceType | null })
                    }
                  >
                    <option value="">Not sure</option>
                    {Object.entries(EXPERIENCE_TYPE_LABELS).map(([code, label]) => (
                      <option key={code} value={code}>
                        {label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Started">
                  <input
                    type="month"
                    className={INPUT}
                    value={toMonth(entry.start_date)}
                    onChange={(e) => updateExperience(index, { start_date: fromMonth(e.target.value) })}
                  />
                </Field>
                <Field label="Finished">
                  <input
                    type="month"
                    className={INPUT}
                    value={toMonth(entry.end_date)}
                    disabled={entry.is_current === true}
                    onChange={(e) => updateExperience(index, { end_date: fromMonth(e.target.value) })}
                  />
                </Field>
                <label className="flex items-center gap-2 self-end pb-2 text-sm font-bold">
                  <input
                    type="checkbox"
                    className="size-4 accent-black"
                    checked={entry.is_current === true}
                    onChange={(e) =>
                      updateExperience(index, {
                        is_current: e.target.checked,
                        end_date: e.target.checked ? null : entry.end_date,
                      })
                    }
                  />
                  I still work here
                </label>
                <div className="sm:col-span-2">
                  <Field label="What you did (optional)">
                    <textarea
                      className={`${INPUT} h-20 py-2`}
                      value={entry.description ?? ""}
                      maxLength={2000}
                      onChange={(e) => updateExperience(index, { description: text(e.target.value) })}
                    />
                  </Field>
                </div>
                <div className="flex gap-2 sm:col-span-2">
                  <button type="button" className={BUTTON} onClick={() => setEditing(null)}>
                    <CheckCircle2 className="size-4" /> Done
                  </button>
                  <button type="button" className={`${BUTTON} hover:bg-[#ffe1e1]`} onClick={() => remove("experience", index)}>
                    <Trash2 className="size-4" /> Remove
                  </button>
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="text-sm">
                  <p className="font-bold">
                    {entry.position ?? "Position not set"}
                    {entry.organisation && ` at ${entry.organisation}`}
                  </p>
                  {entry.role_id && <p className="text-muted">Role: {entry.role_name ?? entry.role_id}</p>}
                  <p className="text-muted">
                    {[
                      entry.experience_type && EXPERIENCE_TYPE_LABELS[entry.experience_type],
                      period(entry.start_date, entry.end_date, entry.is_current),
                    ]
                      .filter(Boolean)
                      .join(" · ") || "No other details"}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <SuggestionBadge entry={entry} />
                  <button type="button" className={BUTTON} onClick={() => setEditing({ kind: "experience", index })}>
                    <Pencil className="size-3.5" /> Edit
                  </button>
                  <button type="button" className={`${BUTTON} hover:bg-[#ffe1e1]`} onClick={() => remove("experience", index)}>
                    <Trash2 className="size-3.5" />
                    <span className="sr-only">Remove</span>
                  </button>
                </div>
              </div>
            )}
          </li>
        ))}
      </ul>
      <button type="button" className={`${BUTTON} mt-3`} onClick={() => add("experience")}>
        <Plus className="size-4" /> Add experience
      </button>

      {/* Save */}
      <div className="mt-6 flex flex-col gap-2 border-t-2 border-dashed border-ink pt-4 sm:flex-row sm:items-center">
        <p className="flex-1 text-[13px] text-muted">
          {suggestions > 0
            ? `${suggestions} ${suggestions === 1 ? "record was" : "records were"} read from your CV. Saving confirms everything listed here.`
            : changed
              ? "You have unsaved changes."
              : "Everything here is saved."}
        </p>
        <button
          type="button"
          onClick={save}
          disabled={saving || (!changed && suggestions === 0)}
          className="inline-flex h-10 items-center justify-center gap-2 rounded-full border-2 border-ink bg-lime px-5 text-sm font-bold shadow-[3px_3px_0px_#000] transition-transform hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {saving ? <Loader2 className="size-4 animate-spin" /> : <Save className="size-4" />}
          Save education and experience
        </button>
      </div>
      {error && <p className="mt-2 text-sm font-semibold text-[#c0392b]">{error}</p>}
    </section>
  );
}
