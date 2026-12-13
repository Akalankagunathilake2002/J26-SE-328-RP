"use client";

import { CalendarPlus } from "lucide-react";
import { useActionState, useEffect, useRef, useState, useTransition } from "react";

import { cancelInvitation, scheduleInterview, type ScheduleState } from "@/app/actions/invitations";

const field =
  "min-h-11 w-full rounded-[10px] border border-[#d9d3c6] bg-white px-3 py-2 text-[15px] text-[#1d1b24] outline-none focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15";
const LEVELS = ["Entry Level", "Mid Level", "Senior Level"];
const DURATIONS = [15, 20, 25, 30];

/** The interview role that best matches a job title (shared words), for the dialog's default */
function guessRole(jobTitle: string, roles: string[]): string {
  const words = new Set(jobTitle.toLowerCase().split(/\W+/).filter((w) => w.length > 2));
  let best = "";
  let score = 0;
  for (const role of roles) {
    const s = role.toLowerCase().split(/\W+/).filter((w) => words.has(w)).length;
    if (s > score) [best, score] = [role, s];
  }
  return best;
}

/** Tomorrow's date in Sri Lanka, yyyy-mm-dd, for the date picker's default */
function tomorrowInColombo(): string {
  return new Date(Date.now() + 86_400_000).toLocaleDateString("en-CA", { timeZone: "Asia/Colombo" });
}

export function ScheduleInterviewButton({
  applicationId,
  firstName,
  jobTitle,
  roles,
}: {
  applicationId: string;
  firstName: string;
  jobTitle: string;
  roles: string[];
}) {
  const [open, setOpen] = useState(false);
  const [defaultDate, setDefaultDate] = useState("");
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [state, action, pending] = useActionState<ScheduleState, FormData>(async (previous, formData) => {
    const result = await scheduleInterview(previous, formData);
    if (result?.scheduled) setOpen(false);
    return result;
  }, undefined);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  const v = state?.values ?? {};
  const err = (name: string) => state?.errors?.[name] && <span className="text-xs font-medium text-[#c4231b]">{state.errors[name]}</span>;
  const suggested = guessRole(jobTitle, roles);

  return (
    <>
      <button
        type="button"
        onClick={() => {
          setDefaultDate(tomorrowInColombo());
          setOpen(true);
        }}
        className="inline-flex min-h-9 items-center gap-1.5 rounded-[10px] bg-[#5b3df5] px-3 text-[13px] font-bold text-white shadow-[0_8px_20px_-8px_rgba(91,61,245,0.6)] hover:bg-[#4a2fd0]"
      >
        <CalendarPlus className="size-4" aria-hidden="true" />
        Schedule interview
      </button>

      <dialog
        ref={dialogRef}
        onClose={() => setOpen(false)}
        onClick={(e) => e.target === dialogRef.current && setOpen(false)}
        aria-labelledby={`schedule-${applicationId}`}
        className="m-auto w-[min(600px,calc(100vw-32px))] rounded-[20px] border border-[#e4dfd5] bg-white p-0 text-[#1d1b24] shadow-2xl backdrop:bg-[#1d1b24]/40"
      >
        <form action={action} className="flex flex-col gap-4 p-6">
          <input type="hidden" name="applicationId" value={applicationId} />
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 id={`schedule-${applicationId}`} className="text-xl font-extrabold">
                Schedule an interview with {firstName}
              </h2>
              <p className="mt-1 text-[13px] leading-normal text-[#5a5663]">
                {firstName} gets an email and a calendar invite. At that time they do a Skillaro AI interview with Elena:
                watch it live or afterwards, and see the report here. Only you get the results. The invite includes a Google Meet link for a live conversation with you.
              </p>
            </div>
            <button type="button" onClick={() => setOpen(false)} aria-label="Close" className="grid size-8 shrink-0 place-items-center rounded-full text-[#5a5663] hover:bg-[#f4f1ea]">
              ✕
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <label className="flex flex-col gap-1 text-[13px] font-bold">
              Date
              <input type="date" name="date" key={defaultDate} defaultValue={v.date ?? defaultDate} required className={field} />
              {err("date")}
            </label>
            <label className="flex flex-col gap-1 text-[13px] font-bold">
              Time (Sri Lanka)
              <input type="time" name="time" defaultValue={v.time ?? "10:00"} required className={field} />
              {err("time")}
            </label>
            <label className="flex flex-col gap-1 text-[13px] font-bold">
              Length
              <select name="duration" defaultValue={v.duration ?? "25"} className={field}>
                {DURATIONS.map((m) => (
                  <option key={m} value={m}>
                    About {m} minutes
                  </option>
                ))}
              </select>
              {err("duration")}
            </label>
          </div>
          <div className="grid gap-3 sm:grid-cols-[2fr_1fr]">
            <label className="flex flex-col gap-1 text-[13px] font-bold">
              AI interview questions for
              <select name="role" defaultValue={v.role ?? suggested} required className={field}>
                <option value="" disabled>
                  Choose a role
                </option>
                {roles.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </select>
              {err("role")}
            </label>
            <label className="flex flex-col gap-1 text-[13px] font-bold">
              Level
              <select name="level" defaultValue={v.level ?? "Entry Level"} className={field}>
                {LEVELS.map((l) => (
                  <option key={l}>{l}</option>
                ))}
              </select>
              {err("level")}
            </label>
          </div>
          <label className="flex flex-col gap-1 text-[13px] font-bold">
            Message to {firstName} (optional)
            <textarea name="note" rows={3} maxLength={1000} defaultValue={v.note} className={`${field} py-2.5`} placeholder="Anything they should prepare or know." />
          </label>
          {state?.message && (
            <p role="alert" className="text-sm font-medium text-[#c4231b]">
              {state.message}
            </p>
          )}
          <div className="flex justify-end gap-2 border-t border-[#efebe3] pt-4">
            <button type="button" onClick={() => setOpen(false)} className="min-h-10 rounded-[12px] border border-[#ddd7cb] bg-white px-4 text-sm font-bold hover:border-[#b9b1a2]">
              Cancel
            </button>
            <button
              type="submit"
              disabled={pending}
              className="min-h-10 rounded-[12px] bg-[#5b3df5] px-4 text-sm font-bold text-white hover:bg-[#4a2fd0] disabled:cursor-wait disabled:opacity-60"
            >
              {pending ? "Scheduling…" : "Schedule and send invite"}
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}

export function CancelInvitationButton({ id, firstName }: { id: string; firstName: string }) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);
  return (
    <span className="inline-flex flex-col gap-1">
      <button
        type="button"
        disabled={pending}
        onClick={() => {
          if (!window.confirm(`Cancel this interview? ${firstName} gets an email saying it's cancelled.`)) return;
          setError(null);
          start(async () => {
            const result = await cancelInvitation(id);
            if (result.error) setError(result.error);
          });
        }}
        className="inline-flex min-h-8 items-center rounded-[10px] px-2.5 text-[13px] font-bold text-[#c4231b] hover:bg-[#fff1f0] disabled:cursor-wait disabled:opacity-60"
      >
        {pending ? "Cancelling…" : "Cancel interview"}
      </button>
      {error && (
        <span role="alert" className="text-xs font-medium text-[#c4231b]">
          {error}
        </span>
      )}
    </span>
  );
}
