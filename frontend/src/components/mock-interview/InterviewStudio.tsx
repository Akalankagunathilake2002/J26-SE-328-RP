"use client";

import React, { useState, useRef, useEffect, useCallback } from "react";
import {
  Mic,
  MicOff,
  Video,
  VideoOff,
  Send,
  Square,
  Sparkles,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  Award,
  ArrowRight,
  FileText,
  PhoneOff,
  Eye,
  Smile,
  Gauge,
  MessageSquare,
  Clock,
} from "lucide-react";
import AIInterviewerAvatar from "./AIInterviewerAvatar";
import CandidateWebcam from "./CandidateWebcam";
import InterviewReport from "./InterviewReport";
import RecordingPanel from "./RecordingPanel";
import { InterviewRecorder, type Recording } from "@/lib/interviewRecorder";
import { LiveBroadcaster } from "@/lib/liveInterview";
import { useDeliveryAnalysis, type DeliveryMetrics } from "./useDeliveryAnalysis";
import type { InterviewProfile } from "./InterviewSetup";
import {
  ragApi,
  type InterviewSession,
  type InterviewQuestionResponse,
  type InterviewPhase,
  type EvaluationResponse,
  type DeliveryTelemetry,
  type InterviewReport as Report,
} from "@/lib/ragApi";

interface InterviewStudioProps {
  studentId: string;
  profile: InterviewProfile;
  /** Back to setup for a new interview */
  onExit: () => void;
}

const SILENCE_RMS = 0.015; // mic level below which a 100 ms slice counts as a pause

const PHASES: { phase: InterviewPhase; label: string }[] = [
  { phase: "intro", label: "Introduction" },
  { phase: "core", label: "Role questions" },
  { phase: "closing", label: "Closing" },
];

const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

export default function InterviewStudio({ studentId, profile, onExit }: InterviewStudioProps) {
  const { role: targetRole, level, skills, summary } = profile;
  const studentName = profile.name || "Candidate";
  // An interview a company scheduled: a plain conversation. Scores, feedback and the report go to the company
  // only (the server never sends them here), so nothing about the answers is shown to the candidate.
  const company = profile.invitation;

  const [session, setSession] = useState<InterviewSession | null>(null);
  const [questionData, setQuestionData] = useState<InterviewQuestionResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [nextLoading, setNextLoading] = useState(false);
  const [interviewState, setInterviewState] = useState<"idle" | "speaking" | "listening" | "thinking">("idle");

  // Candidate controls
  const [videoOn, setVideoOn] = useState(true);
  const [micOn, setMicOn] = useState(true);
  const [videoEl, setVideoEl] = useState<HTMLVideoElement | null>(null);
  const analysis = useDeliveryAnalysis(videoEl, profile.analysisConsent && videoOn);

  // Answer recording
  const [isRecording, setIsRecording] = useState(false);
  const [transcript, setTranscript] = useState("");
  const [transcribing, setTranscribing] = useState(false);
  const [recordedDuration, setRecordedDuration] = useState<number>(0);
  const [waitingForMic, setWaitingForMic] = useState(false);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const activeMsRef = useRef(0);                 // speaking time excluding muted pauses
  const segmentStartRef = useRef(0);
  const levelRef = useRef<{ ctx: AudioContext; timer?: ReturnType<typeof setInterval>; quiet: number; total: number } | null>(null);
  const discardRecordingRef = useRef(false);

  // Evaluation (role questions) or Elena's reply (introduction and closing, not scored)
  const [evaluation, setEvaluation] = useState<EvaluationResponse | null>(null);
  const [reply, setReply] = useState<string | null>(null);
  const [evaluating, setEvaluating] = useState(false);
  const [answerError, setAnswerError] = useState("");
  const [evaluationError, setEvaluationError] = useState("");
  const pendingDeliveryRef = useRef<DeliveryTelemetry>({});
  const [deliveryByTurn, setDeliveryByTurn] = useState<Record<string, DeliveryTelemetry>>({});

  // End of interview
  const [report, setReport] = useState<Report | null>(null);
  const [finished, setFinished] = useState(false);          // a company's interview ended (no report here)
  const [typedAnswer, setTypedAnswer] = useState("");
  const [ending, setEnding] = useState(false);
  const endedRef = useRef(false);
  const finishingRef = useRef(false);

  // Elapsed time against the planned length (the server uses the same budget to decide when to close)
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!startedAt || report || finished) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [startedAt, report, finished]);

  // The interviewer avatar is the single voice source. It speaks either the question or, after an
  // answer, its spoken feedback; bumping speakRequest asks it to speak `speech`.
  const [speakRequest, setSpeakRequest] = useState(0);
  // "farewell" is the goodbye after the closing answer; the report follows it
  type SpeechKind = "question" | "feedback" | "farewell";
  const [speech, setSpeech] = useState<{ text: string; jobIds: string[]; kind: SpeechKind }>({
    text: "",
    jobIds: [],
    kind: "question",
  });
  // ---------------------------------------------------------------- whole-interview recording (opt-in)
  const recorderRef = useRef<InterviewRecorder | null>(null);
  const liveRef = useRef<LiveBroadcaster | null>(null);     // lets the company watch while it runs
  const [recState, setRecState] = useState<"off" | "recording" | "finalising" | "done">("off");
  const [recording, setRecording] = useState<Recording | null>(null);
  const [recNote, setRecNote] = useState("");
  const playersRef = useRef<(HTMLVideoElement | null)[]>([]);
  const onPlayers = useCallback((els: (HTMLVideoElement | null)[]) => {
    playersRef.current = els;
  }, []);
  const captionRef = useRef("");
  const camRef = useRef<HTMLVideoElement | null>(null);
  useEffect(() => {
    camRef.current = videoEl;
  }, [videoEl]);

  // Recording starts with the interview (Elena's welcome) and stops when the report is shown
  useEffect(() => {
    if (!profile.record || !startedAt || recorderRef.current) return;
    const rec = new InterviewRecorder({
      interviewer: () => playersRef.current,
      candidate: () => camRef.current,
      caption: () => captionRef.current,
      candidateName: studentName,
      title: profile.invitation
        ? `${profile.invitation.companyName} · ${profile.invitation.jobTitle} interview`
        : `${targetRole} · ${level} mock interview`,
    });
    recorderRef.current = rec;
    rec
      .start()
      .then(({ micCaptured }) => {
        setRecState("recording");
        if (profile.invitation && rec.stream && !endedRef.current)
          liveRef.current = new LiveBroadcaster(profile.invitation.id, rec.stream);
        if (!micCaptured) setRecNote("your microphone couldn't be recorded");
      })
      .catch((e) => {
        recorderRef.current = null;
        setRecNote(`recording couldn't start: ${e instanceof Error ? e.message : e}`);
      });
  }, [profile.record, profile.invitation, startedAt, studentName, targetRole, level]);

  useEffect(() => {
    recorderRef.current?.setMicEnabled(micOn);
  }, [micOn, recState]);


  const sayAsInterviewer = (text: string, kind: SpeechKind, jobIds: string[] = []) => {
    captionRef.current = text;
    setSpeech({ text, kind, jobIds });
    setSpeakRequest((n) => n + 1);
  };
  const speakQuestion = (q: InterviewQuestionResponse) => sayAsInterviewer(q.question, "question", q.avatar_job_ids ?? []);

  // Hands-free prefetch: the next question is requested as soon as an answer is evaluated, so its
  // video renders while the interviewer gives feedback and it can start the moment she finishes.
  const prefetchRef = useRef<Promise<InterviewQuestionResponse | null> | null>(null);
  // The prefetch waits until the feedback starts playing: generating the next question (Gemma) and
  // rendering its video while the feedback's first clip is still rendering makes both slower on one GPU.
  const deferredPrefetchRef = useRef<{ run: () => void; timer: ReturnType<typeof setTimeout> } | null>(null);
  const prefetchAfterFeedbackStarts = (fetchNext: () => Promise<InterviewQuestionResponse | null>) => {
    discardPrefetch();
    const run = () => {
      if (deferredPrefetchRef.current?.run !== run) return;
      clearTimeout(deferredPrefetchRef.current.timer);
      deferredPrefetchRef.current = null;
      if (!endedRef.current) prefetchRef.current = fetchNext();
    };
    deferredPrefetchRef.current = { run, timer: setTimeout(run, 8000) };   // in case speech never starts
  };
  const discardPrefetch = () => {
    if (deferredPrefetchRef.current) {
      clearTimeout(deferredPrefetchRef.current.timer);
      deferredPrefetchRef.current = null;
    }
    const stale = prefetchRef.current;
    prefetchRef.current = null;
    stale
      ?.then((q) => {
        if (q?.avatar_job_ids?.length) return ragApi.cancelAvatarClips(q.avatar_job_ids);
      })
      .catch(() => {});
  };

  // Hands-free: the mic opens when the question ends, Submit Answer evaluates straight away, and the
  // next question follows the interviewer's spoken feedback, like a real interview.
  const [handsFree, setHandsFree] = useState(true);
  const handsFreeRef = useRef(handsFree);
  const submitAnswerRef = useRef<((answer?: string, spokenSeconds?: number) => Promise<void>) | null>(null);
  const startRecordingRef = useRef<(() => Promise<void>) | null>(null);

  const questionContext = (prev?: { question: string; answer: string; missing: string[] }) => ({
    candidate_background: summary || undefined,
    ...(prev && {
      previous_question: prev.question,
      previous_answer: prev.answer,
      previous_missing_concepts: prev.missing,
    }),
  });

  const handleSpeechEnd = () => {
    setInterviewState((s) => (s === "speaking" ? "idle" : s));
    if (speech.kind === "farewell") {
      setTimeout(() => finishInterview(), 800);
      return;
    }
    if (!handsFree || endedRef.current) return;
    if (speech.kind === "question" && !isRecording && !transcript.trim() && !evaluation && !reply) {
      if (micOn) startRecording();
      else setWaitingForMic(true);                 // starts as soon as the candidate unmutes
    } else if (speech.kind === "feedback") {
      setTimeout(() => !endedRef.current && handleNextQuestion(), 1200);
    }
  };

  // ---------------------------------------------------------------- session
  const resetAnswer = () => {
    setTranscript("");
    setEvaluation(null);
    setReply(null);
    setAnswerError("");
    setEvaluationError("");
    setRecordedDuration(0);
    setWaitingForMic(false);
    setTypedAnswer("");
    pendingDeliveryRef.current = {};
  };

  const handleStartSession = async () => {
    setLoading(true);
    try {
      // A company's scheduled interview already has its session; a practice interview starts a new one
      const sess: InterviewSession = profile.invitation
        ? {
            session_id: profile.invitation.sessionId,
            student_id: studentId,
            target_role: targetRole,
            experience_level: level,
            duration_minutes: profile.durationMinutes,
          }
        : await ragApi.startInterview(studentId, targetRole, level, skills, studentName, profile.durationMinutes);
      setSession(sess);
      setStartedAt(Date.now());
      discardPrefetch();
      // The first turn is Elena's welcome and "tell me about yourself"
      const q = await ragApi.getInterviewQuestion(sess.session_id, studentId, targetRole, level, skills, questionContext());
      setQuestionData({ ...q, question_number: q.phase === "core" ? 1 : 0 });
      resetAnswer();
      speakQuestion(q);
    } catch (err) {
      console.warn("Couldn't start the interview:", err);
      setAnswerError(
        `${err instanceof Error ? err.message : "The interview service is unreachable."} Check that the backend is running, then try again.`
      );
    } finally {
      setLoading(false);
    }
  };

  const startedRef = useRef(false);
  useEffect(() => {
    // Once per mount, even under React Strict Mode's double effect
    if (startedRef.current) return;
    startedRef.current = true;
    handleStartSession();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleNextQuestion = async () => {
    if (!session || endedRef.current) return;
    setNextLoading(true);
    try {
      // Prefetched during the interviewer's feedback (hands-free), so usually already rendering
      const prefetched = prefetchRef.current ? await prefetchRef.current : null;
      prefetchRef.current = null;
      const prev =
        questionData && transcript.trim()
          ? { question: questionData.question, answer: transcript.trim(), missing: evaluation?.missing_concepts ?? [] }
          : undefined;
      const q =
        prefetched ??
        (await ragApi.getInterviewQuestion(session.session_id, studentId, targetRole, level, skills, questionContext(prev)));
      if (endedRef.current) return;
      const asked = questionData?.question_number || 0;
      setQuestionData({ ...q, question_number: q.phase === "core" ? asked + 1 : asked });
      resetAnswer();
      speakQuestion(q);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Couldn't get the next question.";
      if (message.includes("has ended")) return finishInterview();
      setAnswerError(`${message} Try Next question again.`);
    } finally {
      setNextLoading(false);
    }
  };

  // ---------------------------------------------------------------- recording
  const stopLevelMeter = () => {
    const m = levelRef.current;
    levelRef.current = null;
    if (!m) return null;
    clearInterval(m.timer);
    m.ctx.close().catch(() => {});
    return m.total ? m.quiet / m.total : null;
  };

  const startRecording = async () => {
    if (!micOn) {
      setWaitingForMic(true);
      return;
    }
    setWaitingForMic(false);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      // Chrome/Firefox record WebM/Opus, Safari MP4/AAC; use whatever this browser supports
      const preferred = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"];
      const mimeType = preferred.find((t) => typeof MediaRecorder.isTypeSupported === "function" && MediaRecorder.isTypeSupported(t));
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;
      audioChunksRef.current = [];
      activeMsRef.current = 0;
      segmentStartRef.current = Date.now();
      discardRecordingRef.current = false;

      // Pauses: share of 100 ms slices (while unmuted) that were near-silent
      try {
        const ctx = new AudioContext();
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        ctx.createMediaStreamSource(stream).connect(analyser);
        const buf = new Float32Array(analyser.fftSize);
        const meter: { ctx: AudioContext; timer?: ReturnType<typeof setInterval>; quiet: number; total: number } =
          { ctx, quiet: 0, total: 0 };
        meter.timer = setInterval(() => {
          if (recorder.state !== "recording") return;       // muted slices don't count as pauses
          analyser.getFloatTimeDomainData(buf);
          const rms = Math.sqrt(buf.reduce((a, v) => a + v * v, 0) / buf.length);
          meter.total++;
          if (rms < SILENCE_RMS) meter.quiet++;
        }, 100);
        levelRef.current = meter;
      } catch {
        levelRef.current = null;
      }

      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) audioChunksRef.current.push(event.data);
      };

      recorder.onstop = async () => {
        if (recorder.state !== "inactive") return;
        const pauseRatio = stopLevelMeter();
        const camera: DeliveryMetrics | null = analysis.stopCollecting();
        stream.getTracks().forEach((track) => track.stop());
        if (discardRecordingRef.current) return;      // interview ended mid-answer

        const durationSec = Math.max(1, Math.round(activeMsRef.current / 1000));
        setRecordedDuration(durationSec);
        pendingDeliveryRef.current = {
          pause_ratio: pauseRatio == null ? undefined : Math.round(pauseRatio * 100) / 100,
          ...(camera && {
            face_visible_ratio: camera.face_visible_ratio,
            eye_contact_ratio: camera.eye_contact_ratio ?? undefined,
            smile_ratio: camera.smile_ratio ?? undefined,
            brow_tension_ratio: camera.brow_tension_ratio ?? undefined,
            blink_rate_per_min: camera.blink_rate_per_min ?? undefined,
            head_steadiness: camera.head_steadiness ?? undefined,
          }),
        };

        const recordedType = recorder.mimeType || "audio/webm";
        const audioBlob = new Blob(audioChunksRef.current, { type: recordedType.split(";")[0] });
        setTranscribing(true);
        try {
          const res = await ragApi.transcribeAudio(audioBlob);
          setTranscript(res.transcript);
          // Hands-free: Submit Answer goes straight to evaluation (or to Elena's reply)
          if (company && !res.transcript.trim()) setAnswerError("I couldn't hear an answer. Please answer again.");
          else if (handsFreeRef.current) submitAnswerRef.current?.(res.transcript, durationSec);
        } catch (err) {
          // Never put words in the candidate's mouth: the transcript is what gets scored
          setAnswerError(
            company
              ? "Your answer didn't come through. Please answer again, or type it below."
              : `${err instanceof Error ? err.message : "Transcription failed."} Your recording wasn't transcribed. Record again or type your answer.`
          );
        } finally {
          setTranscribing(false);
          setInterviewState("idle");
        }
      };

      recorder.start();
      analysis.startCollecting();
      setAnswerError("");
      setIsRecording(true);
      setInterviewState("listening");
    } catch (err) {
      console.warn("Microphone unavailable:", err);
      setIsRecording(false);
      setInterviewState("idle");
      setAnswerError(
        "Microphone access was blocked or no microphone was found. Allow microphone access in your browser, or type your answer below."
      );
    }
  };

  /** Submit Answer (hands-free) / Stop recording (manual) */
  const stopRecording = () => {
    const recorder = mediaRecorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      if (recorder.state === "recording") activeMsRef.current += Date.now() - segmentStartRef.current;
      recorder.stop();
    }
    setIsRecording(false);
  };

  // Mic toggle: muting pauses the answer recording; unmuting resumes it (or starts a pending one)
  const toggleMic = () => {
    const next = !micOn;
    setMicOn(next);
    const recorder = mediaRecorderRef.current;
    if (recorder && isRecording) {
      if (!next && recorder.state === "recording") {
        activeMsRef.current += Date.now() - segmentStartRef.current;
        recorder.pause();
      } else if (next && recorder.state === "paused") {
        segmentStartRef.current = Date.now();
        recorder.resume();
      }
    }
  };

  useEffect(() => {
    // Hands-free question ended while muted: start the answer the moment the mic comes back
    if (micOn && waitingForMic && !isRecording && !endedRef.current) startRecordingRef.current?.();
  }, [micOn, waitingForMic, isRecording]);

  // ---------------------------------------------------------------- evaluation
  // Only measured values: pace needs a real recording; camera cues only if the candidate opted in
  const measureDelivery = (answer: string, spokenSeconds: number): DeliveryTelemetry => {
    const words = answer.trim().split(/\s+/).length;
    const fillers = (answer.match(/\b(um+|uh+|erm+|hmm+|you know|i mean)\b/gi) || []).length;
    return {
      filler_words_count: fillers,
      ...(spokenSeconds > 0 && {
        speaking_duration_seconds: spokenSeconds,
        words_per_minute: Math.round(words / (spokenSeconds / 60)),
      }),
      ...pendingDeliveryRef.current,
    };
  };

  const handleEvaluate = async (answer: string = transcript, spokenSeconds: number = recordedDuration) => {
    if (!questionData || !answer.trim() || endedRef.current) return;
    setEvaluating(true);
    setEvaluationError("");
    setInterviewState("thinking");

    const telemetry = measureDelivery(answer, spokenSeconds);

    try {
      const res = await ragApi.evaluateAnswer(questionData.turn_id, answer, studentId, telemetry);
      if (endedRef.current) return;
      setEvaluation(res);
      setDeliveryByTurn((d) => ({ ...d, [questionData.turn_id]: telemetry }));
      // The interviewer reacts out loud, as in a real interview (rendered on the avatar)
      if (res.spoken_feedback) sayAsInterviewer(res.spoken_feedback, "feedback", res.avatar_job_ids ?? []);
      // Ask for the follow-up question now: its clips queue right behind the feedback clips
      if (handsFreeRef.current && session) {
        const context = questionContext({ question: questionData.question, answer: answer.trim(), missing: res.missing_concepts ?? [] });
        const fetchNext = () =>
          ragApi.getInterviewQuestion(session.session_id, studentId, targetRole, level, skills, context).catch(() => null);
        if (res.spoken_feedback) prefetchAfterFeedbackStarts(fetchNext);
        else {
          discardPrefetch();
          prefetchRef.current = fetchNext();
        }
      }
    } catch (err) {
      // No made-up scores: a fabricated 4.8/5 would mislead the candidate about their readiness
      setEvaluation(null);
      setEvaluationError(
        `${err instanceof Error ? err.message : "Evaluation failed."} Your answer is kept. Try evaluating again in a moment.`
      );
    } finally {
      setEvaluating(false);
      setInterviewState("idle");
    }
  };

  // Introduction and closing answers aren't scored: Elena replies, and the closing reply is her goodbye.
  // In a company's interview every answer goes this way; role answers are scored for the company afterwards.
  const handleRespond = async (answer: string = transcript, spokenSeconds: number = recordedDuration) => {
    if (!questionData || !answer.trim() || endedRef.current) return;
    setEvaluating(true);
    setEvaluationError("");
    setInterviewState("thinking");
    try {
      const pace = company && questionData.phase === "core" ? measureDelivery(answer, spokenSeconds) : undefined;
      const res = await ragApi.respondToAnswer(questionData.turn_id, answer.trim(), studentId, pace);
      if (endedRef.current) return;
      setReply(res.reply);
      if (res.interview_complete) {
        sayAsInterviewer(res.reply, "farewell", res.avatar_job_ids ?? []);
        return;
      }
      sayAsInterviewer(res.reply, "feedback", res.avatar_job_ids ?? []);
      if (handsFreeRef.current && session) {
        const context = questionContext(
          questionData.phase === "core" ? { question: questionData.question, answer: answer.trim(), missing: [] } : undefined
        );
        prefetchAfterFeedbackStarts(() =>
          ragApi.getInterviewQuestion(session.session_id, studentId, targetRole, level, skills, context).catch(() => null)
        );
      }
    } catch (err) {
      setEvaluationError(`${err instanceof Error ? err.message : "Elena couldn't reply."} Your answer is kept. Try sending it again.`);
    } finally {
      setEvaluating(false);
      setInterviewState("idle");
    }
  };

  const handleSubmitAnswer = (answer?: string, spokenSeconds?: number) =>
    questionData?.phase === "core" && !company ? handleEvaluate(answer, spokenSeconds) : handleRespond(answer, spokenSeconds);

  useEffect(() => {
    handsFreeRef.current = handsFree;
    submitAnswerRef.current = handleSubmitAnswer;
    startRecordingRef.current = startRecording;
  });

  // ---------------------------------------------------------------- end
  const handleEnd = async () => {
    if (!session || ending) return;
    if (!window.confirm(company ? "End the interview? You can't restart it." : "End the interview and see your report?")) return;
    await finishInterview();
  };

  /** Stops any recording and shows the report: after Elena's goodbye, or when the candidate ends early */
  const finishInterview = async () => {
    if (!session || finishingRef.current) return;
    finishingRef.current = true;
    endedRef.current = true;
    setEnding(true);
    discardRecordingRef.current = true;
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") mediaRecorderRef.current.stop();
    setIsRecording(false);
    stopLevelMeter();
    analysis.stopCollecting();
    discardPrefetch();
    liveRef.current?.stop();
    const rec = recorderRef.current;
    if (rec) {
      setRecState("finalising");
      rec.stop().then((r) => {
        setRecording(r);
        setRecState("done");
      });
    }
    try {
      if (company) {
        await ragApi.closeInterview(session.session_id);
        setFinished(true);
      } else setReport(await ragApi.endInterview(session.session_id));
    } catch (err) {
      setAnswerError(`${err instanceof Error ? err.message : company ? "The interview couldn't be closed. Please try again." : "Couldn't load the report."}`);
      endedRef.current = false;
      finishingRef.current = false;
    } finally {
      setEnding(false);
    }
  };

  useEffect(() => () => {
    // Leaving the page mid-answer: release the mic
    discardRecordingRef.current = true;
    const r = mediaRecorderRef.current;
    if (r && r.state !== "inactive") r.stop();
    // Leaving mid-interview: the whole-interview recording is thrown away, never uploaded
    if (recorderRef.current?.active) recorderRef.current.discard();
    liveRef.current?.stop();
  }, []);

  if (company && finished) {
    return (
      <div className="mx-auto max-w-3xl space-y-6">
        <section className="space-y-3 border-2 border-ink bg-white p-6 shadow-[5px_5px_0_var(--color-ink)]">
          <h2 className="flex items-center gap-2 font-display text-2xl uppercase tracking-wide text-ink">
            <CheckCircle2 className="size-6" /> Interview finished
          </h2>
          <p className="text-sm text-ink">
            Thank you{studentName === "Candidate" ? "" : `, ${studentName.split(" ")[0]}`}. Your interview for{" "}
            <b>{company.jobTitle}</b> is with {company.companyName} now.
          </p>
        </section>
        {profile.record && (
          <RecordingPanel
            recording={recording}
            finalising={recState === "finalising"}
            fileName=""
            note={recNote}
            uploadFor={{ invitationId: company.id, companyName: company.companyName }}
          />
        )}
        <button onClick={onExit} className="hard-shadow-sm bg-white px-4 py-2 text-xs font-bold uppercase text-ink">
          Back to interviews
        </button>
      </div>
    );
  }

  if (report) {
    return (
      <div className="space-y-6">
        {profile.record && (
          <RecordingPanel
            recording={recording}
            finalising={recState === "finalising"}
            fileName={`Skillaro interview - ${targetRole} - ${new Date(startedAt ?? 0).toISOString().slice(0, 16).replace("T", " ").replace(":", "-")}`}
            note={recNote}
          />
        )}
        <InterviewReport report={report} role={targetRole} level={level} delivery={deliveryByTurn} onRestart={onExit} studentId={studentId} />
      </div>
    );
  }

  const current = questionData ? deliveryByTurn[questionData.turn_id] : undefined;
  const pct = (x?: number) => (x == null ? null : `${Math.round(x * 100)}%`);
  const phase = questionData?.phase ?? "intro";
  const scored = phase === "core";
  const planned = (session?.duration_minutes ?? profile.durationMinutes) * 60;
  const elapsed = startedAt ? Math.max(0, (now - startedAt) / 1000) : 0;
  const goodbyeGiven = phase === "closing" && !!reply;

  return (
    <div className="space-y-6">
      {/* Studio header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-2 border-ink bg-white p-4 shadow-[4px_4px_0_var(--color-ink)]">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="border border-ink bg-pink px-2 py-0.5 font-condensed text-xs font-bold uppercase tracking-wider text-ink">
              {company ? company.jobTitle : targetRole}
            </span>
            {!company && <span className="border border-ink bg-lime px-2 py-0.5 text-xs font-bold text-ink">{level}</span>}
            {profile.analysisConsent && (
              <span className="border border-ink bg-cyan px-2 py-0.5 text-xs font-bold text-ink">Delivery analysis on</span>
            )}
            {recState === "recording" && (
              <span className="flex items-center gap-1 border border-ink bg-white px-2 py-0.5 text-xs font-bold text-red-600" title={company ? `Recorded for ${company.companyName}, who may also watch live` : "This interview is being recorded in your browser"}>
                <span className="size-2 animate-pulse rounded-full bg-red-600" /> REC
              </span>
            )}
          </div>
          <h2 className="font-display text-2xl uppercase tracking-wide text-ink mt-1">
            {company ? `Interview with ${company.companyName}` : "AI Mock Interview Studio"}
          </h2>
          <p className="text-xs text-muted">
            {company
              ? `Your interviewer is Elena, an AI. The interview is recorded, and ${company.companyName} may watch it live.`
              : "Face-to-face interview with Elena Vance (AI Lead Interviewer)."}
          </p>
          {session && (
            <div className="mt-2 flex flex-wrap items-center gap-1.5" aria-label="Interview progress">
              {PHASES.map((p, i) => {
                const reached = PHASES.findIndex((x) => x.phase === phase) >= i;
                return (
                  <span
                    key={p.phase}
                    aria-current={p.phase === phase ? "step" : undefined}
                    className={`border border-ink px-2 py-0.5 text-[11px] font-bold text-ink ${
                      p.phase === phase ? "bg-sun" : reached ? "bg-lime/50" : "bg-white text-muted"
                    }`}
                  >
                    {i + 1}. {p.label}
                    {p.phase === "core" && questionData?.question_number ? ` (${questionData.question_number})` : ""}
                  </span>
                );
              })}
              <span
                className={`ml-1 flex items-center gap-1 border border-ink px-2 py-0.5 font-mono text-[11px] font-bold tabular-nums ${
                  elapsed > planned ? "bg-pink" : "bg-cream"
                } text-ink`}
                title="Time so far / planned length"
              >
                <Clock className="size-3" /> {clock(elapsed)} / {clock(planned)}
              </span>
            </div>
          )}
        </div>
        {!handsFree && session && !goodbyeGiven && (
          <button
            onClick={handleNextQuestion}
            disabled={nextLoading || evaluating || isRecording}
            className="hard-shadow flex items-center gap-2 bg-butter px-4 py-2.5 font-condensed text-sm font-bold uppercase tracking-wider text-ink transition-transform hover:-translate-y-0.5 disabled:opacity-50"
          >
            {nextLoading ? <RefreshCw className="size-4 animate-spin" /> : <ArrowRight className="size-4" />}
            Next question
          </button>
        )}
      </div>

      {loading && !questionData && (
        <div className="flex items-center justify-center gap-2 border-2 border-ink bg-cream p-10 text-sm font-bold text-ink shadow-[5px_5px_0_var(--color-ink)]">
          <RefreshCw className="size-4 animate-spin" /> Elena is getting ready to welcome you…
        </div>
      )}

      {!loading && !questionData && answerError && (
        <div className="space-y-3 border-2 border-ink bg-pink/40 p-5 text-sm font-bold text-ink">
          <p className="flex items-start gap-2"><AlertCircle className="size-4 shrink-0" /> {answerError}</p>
          <div className="flex gap-2">
            <button onClick={handleStartSession} className="hard-shadow-sm bg-lime px-4 py-2 text-xs font-bold uppercase">Try again</button>
            <button onClick={onExit} className="hard-shadow-sm bg-white px-4 py-2 text-xs font-bold uppercase">Back to setup</button>
          </div>
        </div>
      )}

      {session && questionData && (
        <div className="space-y-6">
          {/* Interviewer + candidate */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
            <AIInterviewerAvatar
              onPlayers={onPlayers}
              currentTextToSpeak={speech.text || questionData.question}
              speakRequest={speakRequest}
              avatarJobIds={speech.jobIds}
              interviewState={interviewState}
              onSpeechEnd={handleSpeechEnd}
              onSpeechStart={() => {
                setInterviewState("speaking");
                deferredPrefetchRef.current?.run();
              }}
              topic={company ? company.jobTitle : questionData.topic}
              difficulty={company ? company.companyName : questionData.difficulty}
            />
            <CandidateWebcam
              candidateName={`${studentName} (Candidate)`}
              candidateId={studentId}
              isRecordingAnswer={isRecording}
              videoOn={videoOn}
              micOn={micOn}
              onVideoElement={setVideoEl}
              analysisStatus={profile.analysisConsent ? analysis.status : "off"}
              liveCues={analysis.live}
            />
          </div>

          {/* Candidate controls */}
          <div className="flex flex-wrap items-center justify-center gap-3 border-2 border-ink bg-white p-3 shadow-[4px_4px_0_var(--color-ink)]">
            <button
              onClick={() => setVideoOn(!videoOn)}
              aria-pressed={videoOn}
              className={`hard-shadow-sm flex items-center gap-2 px-4 py-2.5 text-xs font-bold uppercase text-ink transition-transform hover:-translate-y-0.5 ${videoOn ? "bg-white" : "bg-pink"}`}
            >
              {videoOn ? <Video className="size-4" /> : <VideoOff className="size-4" />}
              {videoOn ? "Camera on" : "Camera off"}
            </button>
            <button
              onClick={toggleMic}
              aria-pressed={micOn}
              className={`hard-shadow-sm flex items-center gap-2 px-4 py-2.5 text-xs font-bold uppercase text-ink transition-transform hover:-translate-y-0.5 ${micOn ? "bg-white" : "bg-pink"}`}
            >
              {micOn ? <Mic className="size-4" /> : <MicOff className="size-4" />}
              {micOn ? "Mic on" : "Mic muted"}
            </button>

            {isRecording ? (
              <button
                onClick={stopRecording}
                className="hard-shadow flex items-center gap-2 bg-lime px-6 py-2.5 font-condensed text-sm font-bold uppercase tracking-wider text-ink transition-transform hover:-translate-y-0.5"
              >
                {handsFree ? <Send className="size-4" /> : <Square className="size-4" />}
                {company ? "I've finished answering" : handsFree ? "Submit answer" : "Stop recording"}
              </button>
            ) : (
              <button
                onClick={startRecording}
                disabled={transcribing || evaluating || interviewState === "speaking" || (!!company && !!reply)}
                className="hard-shadow flex items-center gap-2 bg-sun px-6 py-2.5 font-condensed text-sm font-bold uppercase tracking-wider text-ink transition-transform hover:-translate-y-0.5 disabled:opacity-50"
              >
                <Mic className="size-4" /> {transcript.trim() && !company ? "Answer again" : "Start answer"}
              </button>
            )}

            <button
              onClick={handleEnd}
              disabled={ending}
              className="hard-shadow-sm flex items-center gap-2 bg-pink px-4 py-2.5 text-xs font-bold uppercase text-ink transition-transform hover:-translate-y-0.5 disabled:opacity-50"
            >
              {ending ? <RefreshCw className="size-4 animate-spin" /> : <PhoneOff className="size-4" />}
              End interview
            </button>

            {!company && (
              <label className="flex cursor-pointer items-center gap-1.5 border border-ink bg-cream px-2 py-1 text-xs font-bold text-ink">
                <input type="checkbox" checked={handsFree} onChange={(e) => setHandsFree(e.target.checked)} className="accent-brand-blue" />
                Hands-free
              </label>
            )}

            <p className="w-full text-center text-[11px] font-medium text-muted">
              {waitingForMic
                ? "Your mic is muted. Unmute to start answering."
                : company && (transcribing || evaluating)
                ? "Elena is listening…"
                : transcribing
                ? "Transcribing your answer…"
                : evaluating
                ? scored
                  ? "Elena is evaluating your answer…"
                  : "Elena is listening…"
                : goodbyeGiven
                ? company
                  ? "That's the end of the interview."
                  : "That's the end of the interview. Your report opens next."
                : isRecording
                ? company
                  ? "Take your time. Click I've finished answering when you're done."
                  : handsFree
                  ? "Speak your answer, then click Submit answer."
                  : "Speak your answer, then click Stop recording to review it."
                : handsFree
                ? "Your mic opens automatically when Elena finishes the question."
                : "Click Start answer, or type your answer below."}
            </p>
          </div>

          {company && (
            <div className="space-y-4 border-2 border-ink bg-white p-5 shadow-[5px_5px_0_var(--color-ink)]">
              <p aria-live="polite" className="text-base font-bold leading-relaxed text-ink sm:text-lg">
                <span className="mr-2 font-condensed text-xs font-bold uppercase tracking-wider text-muted">Elena</span>
                {speech.text || questionData.question}
              </p>
              {(answerError || evaluationError) && (
                <div role="alert" className="flex flex-wrap items-center gap-3 border-2 border-ink bg-pink/40 p-3 text-sm font-bold text-ink">
                  <AlertCircle className="size-4 shrink-0" />
                  <span className="flex-1">{evaluationError ? "That didn't go through. Your answer is kept." : answerError}</span>
                  {evaluationError ? (
                    <button onClick={() => handleSubmitAnswer()} className="hard-shadow-sm bg-white px-3 py-1.5 text-xs uppercase">Send again</button>
                  ) : reply && !goodbyeGiven ? (
                    <button onClick={handleNextQuestion} disabled={nextLoading} className="hard-shadow-sm bg-white px-3 py-1.5 text-xs uppercase disabled:opacity-50">Continue</button>
                  ) : goodbyeGiven ? (
                    <button onClick={() => finishInterview()} className="hard-shadow-sm bg-white px-3 py-1.5 text-xs uppercase">Finish</button>
                  ) : null}
                </div>
              )}
              {!reply && !goodbyeGiven && (
                <details className="text-sm">
                  <summary className="cursor-pointer font-bold text-muted hover:text-ink">Microphone not working? Type your answer</summary>
                  <form
                    className="mt-2 flex flex-col gap-2 sm:flex-row"
                    onSubmit={(e) => {
                      e.preventDefault();
                      const answer = typedAnswer.trim();
                      if (!answer || evaluating || transcribing) return;
                      if (isRecording) {
                        discardRecordingRef.current = true;
                        stopRecording();
                      }
                      pendingDeliveryRef.current = {};
                      setTranscript(answer);
                      void handleSubmitAnswer(answer, 0);
                    }}
                  >
                    <textarea
                      aria-label="Your answer"
                      rows={3}
                      value={typedAnswer}
                      onChange={(e) => setTypedAnswer(e.target.value)}
                      className="flex-1 border-2 border-ink bg-cream p-3 text-sm text-ink focus:bg-white focus:outline-none"
                    />
                    <button disabled={evaluating || transcribing || !typedAnswer.trim()} className="hard-shadow-sm self-end bg-lime px-4 py-2 text-xs font-bold uppercase text-ink disabled:opacity-50">
                      Send
                    </button>
                  </form>
                </details>
              )}
            </div>
          )}

          {/* Question & rubric (practice) */}
          {!company && (
          <div className="border-2 border-ink bg-white p-5 sm:p-6 shadow-[5px_5px_0_var(--color-ink)] space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b-2 border-ink pb-3">
              <div className="flex items-center gap-2">
                <span className="border border-ink bg-sun px-2.5 py-1 text-xs font-bold text-ink">
                  {scored
                    ? `${questionData.follow_up ? "Follow-up" : "Question"} #${questionData.question_number} • ${questionData.topic}`
                    : questionData.topic}
                </span>
                {scored && (
                  <span className="border border-ink bg-lavender px-2 py-1 text-xs font-bold text-ink">
                    Difficulty: {questionData.difficulty}
                  </span>
                )}
              </div>
              {questionData.context_or_reason && (
                <span className="text-xs font-medium italic text-muted">{questionData.context_or_reason}</span>
              )}
            </div>
            <div className="border-2 border-ink bg-cream p-4 shadow-[2px_2px_0_var(--color-ink)]">
              <span className="font-condensed text-xs font-bold uppercase tracking-wider text-muted block mb-1">
                {scored ? "Elena's question:" : "Elena says:"}
              </span>
              <p className="text-base sm:text-lg font-bold text-ink leading-relaxed">{questionData.question}</p>
            </div>
            {questionData.rubric_criteria && questionData.rubric_criteria.length > 0 && (
              <div className="border border-ink bg-sand/60 p-4 space-y-2">
                <span className="font-condensed text-xs font-bold uppercase tracking-wider text-ink block">
                  What a strong answer covers:
                </span>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                  {questionData.rubric_criteria.map((crit, idx) => (
                    <div
                      key={idx}
                      className="border border-ink bg-white p-2.5 text-xs font-medium text-ink shadow-[2px_2px_0_var(--color-ink)] flex items-start gap-2"
                    >
                      <span className="size-2 rounded-full bg-brand-blue mt-1 shrink-0" />
                      <span>{crit}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          )}

          {/* Answer & feedback (practice) */}
          {!company && (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
            <div className="border-2 border-ink bg-white p-5 sm:p-6 shadow-[5px_5px_0_var(--color-ink)] space-y-4">
              <h3 className="border-b-2 border-ink pb-3 font-condensed text-lg font-bold uppercase tracking-wider text-ink flex items-center gap-2">
                <Mic className="size-4 text-brand-blue" /> Your answer
              </h3>

              {answerError && (
                <div className="flex items-start gap-2 border-2 border-ink bg-pink/40 p-3 text-xs font-bold text-ink">
                  <AlertCircle className="size-4 shrink-0" />
                  <span>{answerError}</span>
                </div>
              )}

              <div>
                <div className="flex items-center justify-between mb-1.5 text-xs font-semibold text-muted">
                  <label htmlFor="answer-transcript">Transcript (you can edit it before evaluating)</label>
                  <span>{transcript.length} characters</span>
                </div>
                <textarea
                  id="answer-transcript"
                  rows={5}
                  value={transcript}
                  onChange={(e) => setTranscript(e.target.value)}
                  placeholder="Your spoken answer appears here after you submit it, or type it…"
                  className="w-full border-2 border-ink bg-cream p-3 text-xs font-medium text-ink leading-relaxed shadow-[2px_2px_0_var(--color-ink)] focus:outline-none focus:bg-white"
                />
              </div>

              <button
                onClick={() => handleSubmitAnswer()}
                disabled={evaluating || !transcript.trim() || !!evaluation || !!reply}
                className="hard-shadow w-full flex items-center justify-center gap-2 bg-lime py-3 font-condensed text-sm font-bold uppercase tracking-wider text-ink transition-transform hover:-translate-y-0.5 disabled:opacity-50"
              >
                {evaluating ? (
                  <>
                    <RefreshCw className="size-4 animate-spin" /> {scored ? "Evaluating…" : "Sending…"}
                  </>
                ) : scored ? (
                  <>
                    <Sparkles className="size-4" /> {evaluation ? "Evaluated" : "Evaluate answer"}
                  </>
                ) : (
                  <>
                    <Send className="size-4" /> {reply ? "Sent" : "Send answer"}
                  </>
                )}
              </button>

              {evaluationError && (
                <div className="flex items-start gap-2 border-2 border-ink bg-pink/40 p-3 text-xs font-bold text-ink">
                  <AlertCircle className="size-4 shrink-0" />
                  <span>{evaluationError}</span>
                </div>
              )}
            </div>

            <div className="border-2 border-ink bg-white p-5 sm:p-6 shadow-[5px_5px_0_var(--color-ink)] space-y-5">
              <div className="flex items-center justify-between border-b-2 border-ink pb-3">
                <h3 className="font-condensed text-lg font-bold uppercase tracking-wider text-ink flex items-center gap-2">
                  <Award className="size-4 text-brand-blue" /> Feedback
                </h3>
                {evaluation?.overall_score != null && (
                  <span className="border border-ink bg-butter px-2 py-0.5 text-xs font-bold text-ink">
                    Overall {evaluation.overall_score} / 5
                  </span>
                )}
              </div>

              {!scored ? (
                <div className="space-y-3">
                  {reply ? (
                    <div className="border-2 border-ink bg-cream p-3 shadow-[2px_2px_0_var(--color-ink)]">
                      <span className="font-condensed text-[11px] font-bold uppercase tracking-wider text-muted block mb-1">Elena says:</span>
                      <p className="text-sm font-semibold italic text-ink">&ldquo;{reply}&rdquo;</p>
                    </div>
                  ) : (
                    <div className="flex flex-col items-center justify-center p-8 text-center space-y-2 border border-dashed border-ink/40 bg-sand/30">
                      <MessageSquare className="size-8 text-muted" />
                      <p className="text-sm font-bold text-ink">This part isn&apos;t scored</p>
                      <p className="text-xs text-muted max-w-[300px]">
                        {phase === "intro"
                          ? "Elena wants to get to know you. Answer naturally; she uses it to tailor the role questions."
                          : "Ask Elena anything about the role or the interview, or just say you have no questions."}
                      </p>
                    </div>
                  )}
                  {goodbyeGiven && (
                    <button
                      onClick={() => finishInterview()}
                      disabled={ending}
                      className="hard-shadow w-full flex items-center justify-center gap-2 bg-butter py-3 font-condensed text-sm font-bold uppercase tracking-wider text-ink transition-transform hover:-translate-y-0.5 disabled:opacity-50"
                    >
                      {ending ? <RefreshCw className="size-4 animate-spin" /> : <Award className="size-4" />} See my report
                    </button>
                  )}
                </div>
              ) : evaluation ? (
                <div className="space-y-4">
                  {evaluation.spoken_feedback && (
                    <div className="border-2 border-ink bg-cream p-3 shadow-[2px_2px_0_var(--color-ink)]">
                      <span className="font-condensed text-[11px] font-bold uppercase tracking-wider text-muted block mb-1">Elena says:</span>
                      <p className="text-sm font-semibold italic text-ink">&ldquo;{evaluation.spoken_feedback}&rdquo;</p>
                    </div>
                  )}
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                    {([
                      ["Knowledge", evaluation.technical_accuracy],
                      ["Relevance", evaluation.relevance],
                      ["Explanation", evaluation.explanation_quality],
                      ["Clarity", evaluation.clarity],
                    ] as const).map(([label, value]) => (
                      <div key={label} className="border-2 border-ink bg-cream p-2.5 text-center shadow-[2px_2px_0_var(--color-ink)]">
                        <span className="text-[10px] font-bold uppercase text-muted block">{label}</span>
                        <span className="font-display text-2xl font-bold text-ink">{value}</span>
                        <span className="text-[10px] font-bold text-muted block">/ 5.0</span>
                      </div>
                    ))}
                  </div>

                  {/* Delivery: measured values only */}
                  {current && (
                    <div className="border border-ink bg-cyan/15 p-3 text-xs space-y-2">
                      <span className="font-bold text-ink uppercase text-[10px] tracking-wider font-condensed">Delivery (measured)</span>
                      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                        {[
                          current.words_per_minute != null && { icon: MessageSquare, label: "Pace", value: `${current.words_per_minute} wpm` },
                          current.pause_ratio != null && { icon: Gauge, label: "Pauses", value: pct(current.pause_ratio) },
                          { icon: MessageSquare, label: "Fillers", value: String(current.filler_words_count ?? 0) },
                          current.eye_contact_ratio != null && { icon: Eye, label: "Eye contact", value: pct(current.eye_contact_ratio) },
                          current.smile_ratio != null && { icon: Smile, label: "Smiling", value: pct(current.smile_ratio) },
                          current.head_steadiness != null && { icon: Gauge, label: "Head steadiness", value: pct(current.head_steadiness) },
                        ]
                          .filter(Boolean)
                          .map((m) => {
                            const { icon: Icon, label, value } = m as { icon: typeof Eye; label: string; value: string | null };
                            return (
                              <div key={label} className="border border-ink bg-white p-1.5 text-center">
                                <span className="text-[9px] uppercase text-muted flex items-center justify-center gap-1 font-condensed">
                                  <Icon className="size-3" /> {label}
                                </span>
                                <span className="font-bold text-xs text-ink">{value}</span>
                              </div>
                            );
                          })}
                      </div>
                      {current.eye_contact_ratio == null && profile.analysisConsent && (
                        <p className="text-[10px] text-muted">Camera cues weren&apos;t available for this answer (camera off or face not detected).</p>
                      )}
                    </div>
                  )}

                  <div className="border border-ink bg-cream p-3 text-xs">
                    <span className="font-bold text-ink block mb-1">Technical assessment:</span>
                    <p className="text-muted leading-relaxed font-medium">{evaluation.technical_feedback}</p>
                  </div>
                  <div className="border border-ink bg-cream p-3 text-xs">
                    <span className="font-bold text-ink block mb-1">Communication &amp; delivery:</span>
                    <p className="text-muted leading-relaxed font-medium">{evaluation.communication_feedback}</p>
                  </div>

                  {evaluation.strengths && evaluation.strengths.length > 0 && (
                    <div className="space-y-1.5">
                      <span className="text-xs font-bold uppercase text-ink flex items-center gap-1.5">
                        <CheckCircle2 className="size-3.5 text-brand-blue" /> Strengths:
                      </span>
                      {evaluation.strengths.map((str, idx) => (
                        <div key={idx} className="border border-ink bg-lime/30 p-2 text-xs font-medium text-ink shadow-[2px_2px_0_var(--color-ink)]">
                          ✓ {str}
                        </div>
                      ))}
                    </div>
                  )}
                  {evaluation.missing_concepts && evaluation.missing_concepts.length > 0 && (
                    <div className="space-y-1.5">
                      <span className="text-xs font-bold uppercase text-ink flex items-center gap-1.5">
                        <AlertCircle className="size-3.5 text-pink" /> To cover next time:
                      </span>
                      {evaluation.missing_concepts.map((item, idx) => (
                        <div key={idx} className="border border-ink bg-sun/40 p-2 text-xs font-medium text-ink shadow-[2px_2px_0_var(--color-ink)]">
                          • {item}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <div className="flex flex-col items-center justify-center p-8 text-center space-y-2 border border-dashed border-ink/40 bg-sand/30">
                  <FileText className="size-8 text-muted" />
                  <p className="text-sm font-bold text-ink">No answer evaluated yet</p>
                  <p className="text-xs text-muted max-w-[280px]">
                    Answer the question and submit it; Elena&apos;s scores and feedback appear here.
                  </p>
                </div>
              )}
            </div>
          </div>
          )}
        </div>
      )}
    </div>
  );
}
