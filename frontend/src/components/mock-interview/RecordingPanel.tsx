"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, CircleDot, Download, Loader2, RotateCcw } from "lucide-react";

import type { Recording } from "@/lib/interviewRecorder";

interface RecordingPanelProps {
  recording: Recording | null;
  /** Still finishing the file */
  finalising: boolean;
  fileName: string;
  /** Why parts are missing, e.g. the microphone couldn't be recorded */
  note?: string;
  /**
   * A company's scheduled interview: the recording is sent to Skillaro (stored in Skillaro's Google Drive) and
   * only that company can watch it, in their dashboard. The candidate doesn't get a copy.
   */
  uploadFor?: { invitationId: string; companyName: string };
}

const size = (bytes: number) => `${(bytes / 1024 / 1024).toFixed(1)} MB`;

/** Sends the recording to the interview service through the Next.js route that adds the user's login. */
function upload(invitationId: string, recording: Recording, onProgress: (f: number) => void): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `/api/interview-recordings/${encodeURIComponent(invitationId)}?seconds=${recording.seconds}`);
    xhr.setRequestHeader("Content-Type", recording.mimeType);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) return resolve();
      let detail = `Upload failed (${xhr.status}).`;
      try {
        detail = JSON.parse(xhr.responseText).detail ?? detail;
      } catch {
        /* not JSON */
      }
      reject(new Error(detail));
    };
    xhr.onerror = () => reject(new Error("The connection dropped while sending the recording."));
    xhr.send(recording.blob);
  });
}

export default function RecordingPanel({ recording, finalising, fileName, note, uploadFor }: RecordingPanelProps) {
  if (uploadFor) return <CompanyUpload recording={recording} finalising={finalising} note={note} {...uploadFor} />;
  return <PracticeRecording recording={recording} finalising={finalising} fileName={fileName} note={note} />;
}

/** Scheduled interview: sent to Skillaro for the company; no preview or download for the candidate */
function CompanyUpload({
  recording,
  finalising,
  note,
  invitationId,
  companyName,
}: {
  recording: Recording | null;
  finalising: boolean;
  note?: string;
  invitationId: string;
  companyName: string;
}) {
  const [progress, setProgress] = useState<number | null>(null);
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");
  const startedRef = useRef(false);

  const send = useCallback(async () => {
    if (!recording) return;
    setError("");
    setProgress(0);
    try {
      await upload(invitationId, recording, setProgress);
      setDone(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed.");
    } finally {
      setProgress(null);
    }
  }, [invitationId, recording]);

  // Sent automatically as soon as the recording is ready
  useEffect(() => {
    if (recording && !startedRef.current) {
      startedRef.current = true;
      void send();
    }
  }, [recording, send]);

  // Leaving before the upload finishes would lose the recording
  useEffect(() => {
    if (done || !recording) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [done, recording]);

  return (
    <section className="space-y-3 border-2 border-ink bg-white p-5 shadow-[5px_5px_0_var(--color-ink)]">
      <h3 className="flex items-center gap-2 font-condensed text-lg font-bold uppercase tracking-wider text-ink">
        <CircleDot className="size-5 text-pink" /> Interview recording
      </h3>
      {finalising && (
        <p className="flex items-center gap-2 text-sm text-muted">
          <Loader2 className="size-4 animate-spin" /> Finishing the recording…
        </p>
      )}
      {!finalising && !recording && <p className="text-sm text-muted">Nothing was recorded.</p>}
      {recording && (
        <>
          {done ? (
            <p className="flex items-center gap-2 text-sm font-bold text-[#1f6a33]">
              <CheckCircle2 className="size-4" /> Sent. {companyName} can watch your interview in their Skillaro dashboard.
            </p>
          ) : progress != null ? (
            <>
              <p className="flex items-center gap-2 text-sm font-bold text-ink">
                <Loader2 className="size-4 animate-spin" /> Sending your recording to {companyName}… {Math.round(progress * 100)}%
              </p>
              <div className="h-2 w-full max-w-xl border border-ink bg-cream">
                <div className="h-full bg-lime transition-all" style={{ width: `${progress * 100}%` }} />
              </div>
              <p className="text-xs font-bold text-ink">Keep this page open until it&apos;s sent.</p>
            </>
          ) : null}
          {error && (
            <div className="flex flex-wrap items-center gap-2">
              <p className="flex items-center gap-1.5 text-sm font-bold text-ink">
                <AlertCircle className="size-4" /> {error}
              </p>
              <button onClick={() => void send()} className="hard-shadow-sm flex items-center gap-1.5 bg-butter px-3 py-1.5 text-xs font-bold uppercase text-ink">
                <RotateCcw className="size-3.5" /> Try again
              </button>
            </div>
          )}
          <p className="text-xs text-muted">
            {Math.floor(recording.seconds / 60)} min {recording.seconds % 60} s · {size(recording.blob.size)}
            {note ? ` · ${note}` : ""}. Only {companyName} sees this recording.
          </p>
        </>
      )}
    </section>
  );
}

/** Practice interview: watch it back here, or download it */
function PracticeRecording({
  recording,
  finalising,
  fileName,
  note,
}: {
  recording: Recording | null;
  finalising: boolean;
  fileName: string;
  note?: string;
}) {
  // Made and revoked in the same effect: with useMemo, React's double effects in development revoked it at once
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!recording) return;
    const objectUrl = URL.createObjectURL(recording.blob);
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [recording]);
  const name = recording ? `${fileName}.${recording.extension}` : fileName;

  return (
    <section className="space-y-3 border-2 border-ink bg-white p-5 shadow-[5px_5px_0_var(--color-ink)]">
      <h3 className="flex items-center gap-2 font-condensed text-lg font-bold uppercase tracking-wider text-ink">
        <CircleDot className="size-5 text-pink" /> Interview recording
      </h3>
      {finalising && (
        <p className="flex items-center gap-2 text-sm text-muted">
          <Loader2 className="size-4 animate-spin" /> Finishing the recording…
        </p>
      )}
      {!finalising && !recording && <p className="text-sm text-muted">Nothing was recorded.</p>}
      {recording && url && (
        <>
          <video src={url} controls playsInline className="w-full max-w-3xl border-2 border-ink bg-black" />
          <p className="text-xs text-muted">
            {Math.floor(recording.seconds / 60)} min {recording.seconds % 60} s · {size(recording.blob.size)}
            {note ? ` · ${note}` : ""}
          </p>
          <a
            href={url}
            download={name}
            className="inline-flex items-center gap-1.5 border-2 border-ink bg-white px-3.5 py-2 text-xs font-bold uppercase text-ink hover:bg-cream"
          >
            <Download className="size-4" /> Download
          </a>
          <p className="text-[11px] text-muted">The recording is only in this browser tab until you download it. Leaving the page discards it.</p>
        </>
      )}
    </section>
  );
}
