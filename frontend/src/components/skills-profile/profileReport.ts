// A printable report of the student's skill profile. It opens in a new tab with the browser's print
// dialog, where the student chooses "Save as PDF", so no PDF library is needed.

import {
  COMPLETION_LABELS,
  EVIDENCE_LABELS,
  EXPERIENCE_TYPE_LABELS,
  QUALIFICATION_LEVELS,
  SOURCE_LABELS,
  type EducationEntry,
  type ExperienceEntry,
  type ProfileSkill,
  type SkillProfile,
} from "@/lib/profileApi";

const LEVEL_LABELS = { strong: "Strong", moderate: "Moderate", weak: "Weak" } as const;

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);
}

// "2025-01-01" -> "Jan 2025"
function month(date: string | null): string {
  if (!date) return "";
  const [year, monthNumber] = date.split("-").map(Number);
  return new Date(year, (monthNumber || 1) - 1, 1).toLocaleDateString(undefined, { month: "short", year: "numeric" });
}

function period(start: string | null, end: string | null, current: boolean | null = null): string {
  const to = current ? "Present" : month(end);
  if (!start && !to) return "";
  return [month(start) || "?", to || "?"].join(" – ");
}

function joinKnown(parts: (string | null | undefined)[], separator = " · "): string {
  return parts.filter((part): part is string => !!part && part.trim() !== "").map(escapeHtml).join(separator);
}

function educationRow(entry: EducationEntry): string {
  const level = entry.qualification_level ? QUALIFICATION_LEVELS[entry.qualification_level] : null;
  const title = joinKnown([level, entry.field_of_study], " in ") || "Qualification";
  const status = entry.completion_status ? COMPLETION_LABELS[entry.completion_status] : null;
  return `<li><strong>${title}</strong><br><span class="muted">${joinKnown([
    entry.institution, period(entry.start_date, entry.end_date), status,
  ])}</span></li>`;
}

function experienceRow(entry: ExperienceEntry): string {
  const title = joinKnown([entry.position, entry.organisation], " — ") || "Experience";
  const kind = entry.experience_type ? EXPERIENCE_TYPE_LABELS[entry.experience_type] : null;
  const description = entry.description ? `<br>${escapeHtml(entry.description)}` : "";
  return `<li><strong>${title}</strong><br><span class="muted">${joinKnown([
    kind, period(entry.start_date, entry.end_date, entry.is_current),
  ])}</span>${description}</li>`;
}

function skillRow(skill: ProfileSkill): string {
  const proof = skill.evidence
    .map((item) => `${SOURCE_LABELS[item.source]} (${EVIDENCE_LABELS[item.evidence_type]})`)
    .join(", ");
  const hint = skill.confidence_level === "weak"
    ? '<br><span class="hint">Add a project report or certificate to strengthen this skill.</span>'
    : "";
  return `<tr>
    <td><strong>${escapeHtml(skill.name)}</strong></td>
    <td class="num">${Math.round(skill.confidence * 100)}%</td>
    <td><span class="level ${skill.confidence_level}">${LEVEL_LABELS[skill.confidence_level]}</span></td>
    <td>${escapeHtml(proof)}${hint}</td>
  </tr>`;
}

function section(title: string, body: string): string {
  return `<h2>${title}</h2>${body}`;
}

export function profileReportHtml(profile: SkillProfile, studentName: string): string {
  const skills = [...profile.skills].sort((a, b) => b.confidence - a.confidence || a.name.localeCompare(b.name));
  const education = profile.education.filter((entry) => entry.confirmed);
  const experience = profile.experience.filter((entry) => entry.confirmed);
  const saved = profile.saved_at
    ? new Date(profile.saved_at).toLocaleDateString(undefined, { dateStyle: "medium" })
    : new Date().toLocaleDateString(undefined, { dateStyle: "medium" });
  const counts = { strong: 0, moderate: 0, weak: 0 };
  skills.forEach((skill) => (counts[skill.confidence_level] += 1));

  const body = [
    `<header>
      <div><h1>Skill Profile</h1><p class="name">${escapeHtml(studentName)}</p></div>
      <p class="muted right">Saved ${escapeHtml(saved)}<br>Skillaro · Evidence-based skill profile</p>
    </header>`,
    `<p class="summary">${skills.length} skills · ${counts.strong} strong · ${counts.moderate} moderate · ${counts.weak} weak</p>`,
    education.length ? section("Education", `<ul>${education.map(educationRow).join("")}</ul>`) : "",
    experience.length ? section("Experience", `<ul>${experience.map(experienceRow).join("")}</ul>`) : "",
    skills.length
      ? section("Skills (strongest first)", `<table>
          <thead><tr><th>Skill</th><th class="num">Confidence</th><th>Level</th><th>Proof</th></tr></thead>
          <tbody>${skills.map(skillRow).join("")}</tbody>
        </table>`)
      : "",
    profile.documents.length
      ? section("Documents used", `<ul>${profile.documents
          .map((doc) => `<li>${escapeHtml(doc.name)} <span class="muted">(${SOURCE_LABELS[doc.source_type]})</span></li>`)
          .join("")}</ul>`)
      : "",
    `<footer>Confidence shows how much proof supports each skill (Strong ≥ 70%, Moderate 40–69%, Weak &lt; 40%).
      It is not a measure of how good you are at the skill.</footer>`,
  ].join("\n");

  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Skill Profile — ${escapeHtml(studentName)}</title>
<style>
  * { box-sizing: border-box; }
  body { font-family: Arial, Helvetica, sans-serif; color: #111; margin: 32px; font-size: 13px; line-height: 1.45; }
  header { display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 3px solid #111; padding-bottom: 10px; }
  h1 { margin: 0; font-size: 26px; }
  h2 { font-size: 15px; margin: 22px 0 8px; border-bottom: 1px solid #ccc; padding-bottom: 4px; text-transform: uppercase; letter-spacing: .04em; }
  .name { margin: 4px 0 0; font-size: 16px; font-weight: bold; }
  .muted { color: #555; }
  .right { text-align: right; margin: 0; }
  .summary { margin: 12px 0 0; font-weight: bold; }
  ul { margin: 0; padding-left: 18px; }
  li { margin-bottom: 6px; }
  table { width: 100%; border-collapse: collapse; }
  th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid #ddd; vertical-align: top; }
  th { background: #f2f2f2; font-size: 12px; }
  .num { text-align: right; white-space: nowrap; }
  .level { font-size: 11px; font-weight: bold; padding: 1px 6px; border: 1px solid #111; border-radius: 4px; }
  .level.strong { background: #d8f5c4; } .level.moderate { background: #ffe7a8; } .level.weak { background: #fff; }
  .hint { color: #8a5a00; font-size: 12px; }
  tr { page-break-inside: avoid; }
  footer { margin-top: 24px; font-size: 11px; color: #555; border-top: 1px solid #ccc; padding-top: 8px; }
  @page { margin: 14mm; }
  @media print { body { margin: 0; } }
</style></head>
<body>${body}
<script>window.addEventListener("load", function () { window.print(); });</script>
</body></html>`;
}

/** Opens the report in a new tab and starts printing. False when the browser blocked the new tab. */
export function openProfileReport(profile: SkillProfile, studentName: string): boolean {
  const url = URL.createObjectURL(new Blob([profileReportHtml(profile, studentName)], { type: "text/html" }));
  const opened = window.open(url, "_blank");
  // The tab keeps its own copy once loaded; free the link after it has had time to load.
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
  return opened !== null;
}
