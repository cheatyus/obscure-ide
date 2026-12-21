export type CompletionKind = "done" | "error" | "attention";

export type NotificationOptions = {
  title?: string;
  kind?: "info" | CompletionKind;
  actionLabel?: string;
  onAction?: () => void;
};

let sharedAudioCtx: AudioContext | null = null;

function audioContext(): AudioContext | null {
  if (typeof window === "undefined") return null;
  const Ctor = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
  if (!Ctor) return null;
  if (!sharedAudioCtx) {
    try {
      sharedAudioCtx = new Ctor();
    } catch {
      return null;
    }
  }
  return sharedAudioCtx;
}

export function playCompletionChime(kind: CompletionKind = "done"): void {
  const ctx = audioContext();
  if (!ctx) return;
  try {
    if (ctx.state === "suspended") void ctx.resume().catch(() => {});
    const now = ctx.currentTime;
    const sequence = kind === "error"
      ? [{ freq: 440, at: 0, dur: 0.16 }, { freq: 349.23, at: 0.11, dur: 0.22 }]
      : kind === "attention"
        ? [{ freq: 587.33, at: 0, dur: 0.13 }, { freq: 783.99, at: 0.1, dur: 0.16 }]
        : [{ freq: 523.25, at: 0, dur: 0.14 }, { freq: 659.25, at: 0.08, dur: 0.16 }, { freq: 783.99, at: 0.16, dur: 0.26 }];
    for (const step of sequence) {
      const osc = ctx.createOscillator();
      const overtone = ctx.createOscillator();
      const gain = ctx.createGain();
      const start = now + step.at;
      osc.type = "sine";
      osc.frequency.setValueAtTime(step.freq, start);
      overtone.type = "triangle";
      overtone.frequency.setValueAtTime(step.freq * 2, start);
      const overtoneGain = ctx.createGain();
      overtoneGain.gain.setValueAtTime(0.18, start);
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.linearRampToValueAtTime(0.048, start + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + step.dur);
      osc.connect(gain);
      overtone.connect(overtoneGain);
      overtoneGain.connect(gain);
      gain.connect(ctx.destination);
      osc.start(start);
      overtone.start(start);
      osc.stop(start + step.dur + 0.02);
      overtone.stop(start + step.dur + 0.02);
    }
  } catch {
    // Ignore blocked audio contexts in headless/auto-play restricted runs.
  }
}

export function deliverCompletionNotification(options: {
  title: string;
  body: string;
  kind?: CompletionKind;
}): void {
  const kind = options.kind ?? "done";
  const body = options.body.trim();
  if (!body) return;
  const nativeKind = kind === "error" ? "error" : kind === "attention" ? "attention" : "info";
  const nativeNotify = window.pywebview?.api?.desktop_notify;
  if (nativeNotify) {
    // Win32 checks foreground HWND/process authoritatively so nothing fires inside Obscure.
    void nativeNotify(options.title, body, nativeKind, true, true).catch(() => {});
    return;
  }
  const unfocused = typeof document !== "undefined" && (document.hidden || !document.hasFocus());
  if (!unfocused) return;
  playCompletionChime(kind);
}
