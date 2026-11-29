"use client";

import { Building2, CalendarClock, Loader2, Play, Video } from "lucide-react";
import { useEffect, useState } from "react";

import { startInvitedInterview } from "@/app/actions/invitations";
import { recordingSupported } from "@/lib/interviewRecorder";
import type { Invitation } from "@/lib/invitations";
import type { InterviewProfile } from "./InterviewSetup";

const STATUS: Record<Invitation["status"], { label: string; className: string }> = {
  scheduled: { label: "Scheduled", className: "bg-lavender/70" },
  open: { label: "Open now", className: "bg-lime" },
  in_progress: { label: "In progress", className: "bg-butter" },
  completed: { label: "Done", className: "bg-cyan/50" },
  missed: { label: "Missed", className: "bg-pink/50" },
  cancelled: { label: "Cancelled", className: "bg-white" },
};

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
    timeZone: "Asia/Colombo",
  });

/** Interviews companies scheduled for this student: details, Meet link, and starting the AI interview */
export default function ScheduledInterviews({
  invitations,
  highlight,
  candidateName,
  onStart,
}: {
  invitations: Invitation[];
  highlight?: string;
  candidateName: string;
  onStart: (profile: InterviewProfile) => void;
}) {
  const [openId, setOpenId] = useState<string | null>(() => {
    const h = invitations.find((i) => i.id === highlight && (i.status === "open" || i.status === "in_progress"));
    return h?.id ?? null;
  });
  if (invitations.length === 0) return null;

  return (
    <section className="space-y-3 border-2 border-ink bg-white p-5 shadow-[5px_5px_0_var(--color-ink)]">
      <h2 className="flex items-center gap-2 font-condensed text-lg font-bold uppercase tracking-wider text-ink">
        <CalendarClock className="size-5" /> Interviews companies scheduled for you
      </h2>
      <ul className="space-y-3">
        {invitations.map((i) => {
          const s = STATUS[i.status];
          const startable = i.status === "open" || i.status === "in_progress";
          return (
            <li
              key={i.id}
              className={`space-y-2.5 border-2 p-3.5 ${i.id === highlight ? "border-brand-blue bg-cyan/10" : "border-ink/30 bg-cream"}`}
            >
              <div className="flex flex-wrap items-center gap-2">
                <Building2 className="size-4" aria-hidden="true" />
                <span className="font-bold text-ink">
                  {i.job_title} · {i.company_name}
                </span>
                <span className={`border border-ink px-2 py-0.5 text-[11px] font-bold uppercase ${s.className}`}>{s.label}</span>
              </div>
              <p className="text-sm text-ink">
                {when(i.scheduled_at)} (Sri Lanka time) · about {i.duration_minutes} min · AI interview: {i.experience_level}{" "}
                {i.target_role}
              </p>
              {i.note && <p className="text-sm text-muted">&ldquo;{i.note}&rdquo;</p>}
              <div className="flex flex-wrap items-center gap-2">
                {startable && openId !== i.id && (
                  <button
                    onClick={() => setOpenId(i.id)}
                    className="hard-shadow flex items-center gap-2 bg-lime px-4 py-2 font-condensed text-sm font-bold uppercase tracking-wider text-ink"
                  >
                    <Play className="size-4" /> {i.status === "in_progress" ? "Continue interview" : "Start interview"}
                  </button>
                )}
                {i.status === "scheduled" && <span className="text-xs text-muted">You can start it from 15 minutes before the time.</span>}
                {i.meet_link && i.status !== "cancelled" && (
                  <a
                    href={i.meet_link}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-1.5 border-2 border-ink bg-white px-3 py-1.5 text-xs font-bold uppercase text-ink"
                  >
                    <Video className="size-4" /> Google Meet with {i.company_name}
                  </a>
                )}
              </div>
              {openId === i.id && (
                <StartPanel invitation={i} candidateName={candidateName} onStart={onStart} onCancel={() => setOpenId(null)} />
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function StartPanel({
  invitation: i,
  candidateName,
  onStart,
  onCancel,
}: {
  invitation: Invitation;
  candidateName: string;
  onStart: (profile: InterviewProfile) => void;
  onCancel: () => void;
}) {
  const [analysis, setAnalysis] = useState(false);
  const [agreed, setAgreed] = useState(false);
  const [canRecord, setCanRecord] = useState(true);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setCanRecord(recordingSupported());
  }, []);

  const start = async () => {
    setStarting(true);
    setError("");
    const result = await startInvitedInterview(i.id);
    if (result.error || !result.session) {
      setError(result.error ?? "The interview couldn't start.");
      setStarting(false);
      return;
    }
    onStart({
      name: candidateName,
      role: result.session.target_role,
      level: result.session.experience_level,
      skills: [],
      summary: "",
      analysisConsent: analysis,
      durationMinutes: result.session.duration_minutes,
      // A company's interview is always recorded (the candidate agreed above); only the company watches it
      record: canRecord,
      invitation: {
        id: i.id,
        sessionId: result.session.session_id,
        companyName: i.company_name,
        companyEmail: i.company_email,
        jobTitle: i.job_title,
      },
    });
  };

  return (
    <div className="space-y-3 border-t-2 border-ink/20 pt-3">
      <p className="text-sm text-ink">
        Elena interviews you for about {i.duration_minutes} minutes. {i.company_name} sees your scores, feedback and the
        recording when you finish. Find a quiet place, and allow the camera and microphone when the browser asks.
      </p>
      <label className="flex cursor-pointer items-start gap-2 border-2 border-ink bg-white p-3 text-sm text-ink">
        <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} className="mt-1 size-4 accent-brand-blue" />
        <span>
          <b>I agree that this interview is recorded</b> (my camera and microphone, and Elena&apos;s questions) and that the
          recording is shared only with {i.company_name}, who watch it in their Skillaro dashboard. Skillaro stores it
          privately; I won&apos;t get a copy.
        </span>
      </label>
      {!canRecord && (
        <p className="text-sm font-bold text-ink">
          This browser can&apos;t record the interview. Use Chrome or Edge on a computer so {i.company_name} gets the recording.
        </p>
      )}
      <label className="flex cursor-pointer items-start gap-2 text-sm text-ink">
        <input type="checkbox" checked={analysis} onChange={(e) => setAnalysis(e.target.checked)} className="mt-1 size-4 accent-brand-blue" />
        <span>Also give me delivery feedback from the camera (eye contact, pace; analysed in this browser only)</span>
      </label>
      {error && <p className="text-sm font-bold text-ink">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <button
          onClick={start}
          disabled={starting || !agreed}
          title={agreed ? undefined : "Tick the box above to agree to the recording"}
          className="hard-shadow flex items-center gap-2 bg-lime px-5 py-2.5 font-condensed text-sm font-bold uppercase tracking-wider text-ink disabled:opacity-50"
        >
          {starting ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />} Begin interview
        </button>
        <button onClick={onCancel} className="border-2 border-ink bg-white px-4 py-2 text-xs font-bold uppercase text-ink">
          Not now
        </button>
      </div>
    </div>
  );
}
