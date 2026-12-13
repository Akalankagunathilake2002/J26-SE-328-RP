/**
 * Watching a company's interview live over WebRTC. The candidate's browser sends the picture the recorder
 * composes (Elena, the candidate, captions, both voices) straight to the company's browser. The interview
 * service only passes the two session descriptions between them (services/live_monitor.py), through
 * /api/interview-live, which adds the user's login.
 */

const POLL_MS = 3000;
const GATHER_MS = 2500; // the slowest network candidate worth waiting for
const ANSWER_TIMEOUT_MS = 20_000;
const MAX_VIEWERS = 3; // each viewer is a separate upload from the candidate's connection

const url = (invitationId: string, path: string) => `/api/interview-live/${encodeURIComponent(invitationId)}/${path}`;

async function call<T>(input: string, body?: unknown, keepalive = false): Promise<T> {
  const res = await fetch(input, {
    cache: "no-store",
    keepalive,
    ...(body !== undefined && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "The live view can't be reached right now.");
  return data as T;
}

/** The description including its network candidates, so one message each way is enough */
async function describe(pc: RTCPeerConnection): Promise<string> {
  if (pc.iceGatheringState !== "complete") {
    await new Promise<void>((resolve) => {
      const timer = setTimeout(resolve, GATHER_MS);
      pc.addEventListener("icegatheringstatechange", () => {
        if (pc.iceGatheringState !== "complete") return;
        clearTimeout(timer);
        resolve();
      });
    });
  }
  return pc.localDescription?.sdp ?? "";
}

/** Candidate's side: answers each viewer with the interview's stream until stopped */
export class LiveBroadcaster {
  private peers = new Map<string, RTCPeerConnection>();
  private answers: Record<string, string> = {};
  private timer: ReturnType<typeof setTimeout> | null = null;
  private stopped = false;

  constructor(
    private invitationId: string,
    private stream: MediaStream,
  ) {
    void this.poll();
  }

  private async poll() {
    if (this.stopped) return;
    const answers = this.answers;
    this.answers = {};
    let next = POLL_MS;
    try {
      const { offers, ice_servers } = await call<{ offers: { viewer_id: string; sdp: string }[]; ice_servers: RTCIceServer[] }>(
        url(this.invitationId, "host"),
        { answers },
      );
      await Promise.all(offers.map((o) => this.answer(o.viewer_id, o.sdp, ice_servers).catch(() => this.drop(o.viewer_id))));
      if (Object.keys(this.answers).length) next = 0; // someone is waiting for this
    } catch {
      this.answers = { ...answers, ...this.answers }; // the interview never depends on this; try again
    }
    if (!this.stopped) this.timer = setTimeout(() => void this.poll(), next);
  }

  private async answer(viewerId: string, offer: string, iceServers: RTCIceServer[]) {
    if (this.stopped) return;
    while (this.peers.size >= MAX_VIEWERS) this.drop(this.peers.keys().next().value!);
    const pc = new RTCPeerConnection({ iceServers });
    this.peers.set(viewerId, pc);
    pc.onconnectionstatechange = () => {
      if (pc.connectionState === "failed" || pc.connectionState === "closed") this.drop(viewerId);
    };
    await pc.setRemoteDescription({ type: "offer", sdp: offer });
    const senders = this.stream.getTracks().map((track) => pc.addTrack(track, this.stream));
    await pc.setLocalDescription(await pc.createAnswer());
    // On a slow connection drop frames rather than resolution, so the captions stay readable
    const video = senders.find((s) => s.track?.kind === "video");
    if (video) {
      const params = video.getParameters() as RTCRtpSendParameters & { degradationPreference?: string };
      params.degradationPreference = "maintain-resolution";
      for (const e of params.encodings) e.maxBitrate = 1_500_000;
      await video.setParameters(params).catch(() => {});
    }
    this.answers[viewerId] = await describe(pc);
  }

  private drop(viewerId: string) {
    this.peers.get(viewerId)?.close();
    this.peers.delete(viewerId);
  }

  stop() {
    if (this.stopped) return;
    this.stopped = true;
    if (this.timer) clearTimeout(this.timer);
    for (const id of [...this.peers.keys()]) this.drop(id);
    void call(url(this.invitationId, "host"), { ended: true }, true).catch(() => {});
  }
}

export type LiveStatus = { live: boolean; status: string; ice_servers: RTCIceServer[] };
export const liveStatus = (invitationId: string) => call<LiveStatus>(url(invitationId, "status"));

/** Company's side: connects and resolves with the live stream. onEnd fires if the connection is lost later. */
export async function watchLive(
  invitationId: string,
  iceServers: RTCIceServer[],
  onEnd: () => void,
  signal: AbortSignal,
): Promise<MediaStream> {
  const pc = new RTCPeerConnection({ iceServers });
  signal.addEventListener("abort", () => pc.close());
  try {
    const stream = new MediaStream();
    pc.ontrack = (e) => stream.addTrack(e.track);
    const connected = new Promise<void>((resolve, reject) => {
      pc.onconnectionstatechange = () => {
        if (pc.connectionState === "connected") resolve();
        if (pc.connectionState === "failed")
          reject(new Error("Your network and the candidate's can't connect directly. Try another network, such as a phone hotspot."));
      };
    });
    connected.catch(() => {}); // may fail before it is awaited below
    pc.addTransceiver("video", { direction: "recvonly" });
    pc.addTransceiver("audio", { direction: "recvonly" });
    await pc.setLocalDescription(await pc.createOffer());
    const { viewer_id } = await call<{ viewer_id: string }>(url(invitationId, "watch"), { sdp: await describe(pc) });

    const deadline = Date.now() + ANSWER_TIMEOUT_MS;
    let answer: string | null = null;
    while (!answer) {
      if (signal.aborted) throw new DOMException("Stopped", "AbortError");
      if (Date.now() > deadline) throw new Error("The candidate's browser didn't answer. They may have left the interview.");
      await new Promise((r) => setTimeout(r, 1000));
      answer = (await call<{ sdp: string | null }>(url(invitationId, `answer?viewer=${viewer_id}`))).sdp;
    }
    await pc.setRemoteDescription({ type: "answer", sdp: answer });
    await Promise.race([
      connected,
      new Promise((_, reject) => setTimeout(() => reject(new Error("Connecting took too long. Try again.")), ANSWER_TIMEOUT_MS)),
    ]);
    pc.onconnectionstatechange = () => {
      if (pc.connectionState === "failed" || pc.connectionState === "disconnected") {
        pc.close();
        onEnd();
      }
    };
    return stream;
  } catch (e) {
    pc.close();
    throw e;
  }
}
