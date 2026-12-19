import { useI18n } from "./i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import { bridge, result, type GameConfiguration, type ProjectRunChoice, type RunAction } from "./bridge";
import { RunProblemMatcher, type RunProblem } from "./run-diagnostics";

export type LocalProfile = {
  id: string;
  label: string;
  available: boolean;
  kind: string;
};
export type AutomaticSessionSlot = "run" | "build" | "task";
export type LocalSession = {
  id: string;
  profile: string;
  label: string;
  kind: string;
  folder: string | null;
  transport?: "conpty" | "pipes";
  slot?: AutomaticSessionSlot;
  replacesId?: string;
  interactive?: boolean;
};
export type LocalDebugAction = "pause" | "continue" | "step_over" | "step_into" | "step_out";
export type LocalDebugState = {
  connected: boolean;
  paused: boolean;
  reason?: string | null;
  file?: string | null;
  line?: number | null;
};
export type LocalPort = { host: string; port: number; kind: string };
type Chunk = { seq: number; stream: "stdout" | "stderr"; text: string };
type RawChunk = Chunk & { raw?: string };
type TerminalScreen = { logs: Chunk[]; clipped: boolean; version: number; reset: "gap" | "clear" };
export type LocalSnapshot = {
  chunks: RawChunk[];
  next_cursor: number;
  running: boolean;
  has_more?: boolean;
  exit_code: number | null;
  dropped: boolean;
  ports: LocalPort[];
};
type TerminalSession = LocalSession & {
  cursor: number;
  running: boolean;
  draining: boolean;
  exitCode: number | null;
  debugState?: LocalDebugState | null;
  logs: Chunk[];
  clipped: boolean;
  screen?: TerminalScreen;
  ports: LocalPort[];
  surface?: "editor";
  runSourceId?: string;
  runSourcePath?: {absolute: string; relative: string | null};
  runProblems?: readonly RunProblem[];
};
export type WorkbenchEvent = {
  id: number;
  time: number;
  channel: "terminal" | "debug" | "application";
  text: string;
  kind?: "error";
};

type LineMode = "text" | "esc" | "esc-sequence" | "csi" | "string" | "string-esc";
export type PlainTextState = { mode: LineMode; cr: boolean };

// A pipe-backed log isn't a terminal emulator. Strip ANSI control sequences, even
// split ones; React displays the remaining output as text, never links or HTML.
export function plainTerminalText(input: string, state: PlainTextState) {
  let out = "";
  for (const ch of input) {
    const code = ch.charCodeAt(0);
    if (state.mode === "string" || state.mode === "string-esc") {
      if (code === 7 || code === 0x9c || (state.mode === "string-esc" && code === 92))
        state.mode = "text";
      else state.mode = code === 27 ? "string-esc" : "string";
      continue;
    }
    if (code === 27) {
      state.mode = "esc";
      continue;
    }
    if (state.mode === "esc") {
      state.mode = ch === "[" ? "csi" : "]PX^_".includes(ch) ? "string"
        : code >= 0x20 && code <= 0x2f ? "esc-sequence" : "text";
      continue;
    }
    if (state.mode === "esc-sequence") {
      if (code < 0x20 || code >= 0x30) state.mode = "text";
      continue;
    }
    if (state.mode === "csi") {
      if (code < 0x20 || code >= 0x40) state.mode = "text";
      continue;
    }
    if (code === 0x9b) {
      state.mode = "csi";
      continue;
    }
    if ([0x90, 0x98, 0x9d, 0x9e, 0x9f].includes(code)) {
      state.mode = "string";
      continue;
    }
    if (ch === "\r") {
      out += "\n";
      state.cr = true;
      continue;
    }
    if (!(state.cr && ch === "\n") && (ch === "\t" || ch === "\n" || code >= 0xa0 || (code >= 32 && code < 127)))
      out += ch;
    state.cr = false;
  }
  return out;
}

const TEXT_LIMIT = 192 * 1024;
const MAX_SESSIONS = 16;

function boundedLogs(old: Chunk[], next: Chunk[]) {
  const logs = [...old, ...next];
  let i = logs.length, length = 0;
  while (i > 0 && logs.length - i < 640 && length + logs[i - 1].text.length <= TEXT_LIMIT) {
    length += logs[--i].text.length;
  }
  return { logs: i === 0 ? logs : logs.slice(i), clipped: i > 0 };
}
const failText = (error: unknown) => error instanceof Error ? error.message : String(error);
const isDebug = (kind: string) => kind === "debug";

export function shellDisplayName(profile: string, label: string, t: (source: string) => string) {
  // Only the built-in CMD title is UI copy, never user-defined session names.
  return profile === "cmd" && label === "Prompt de Comando" ? t("Prompt de Comando") : label;
}

export function useWorkbenchSessions(open: boolean, ready: boolean) {
  const { t } = useI18n();
  const [sessions, setSessions] = useState<TerminalSession[]>([]);
  const current = useRef(sessions);
  const [profiles, setProfiles] = useState<LocalProfile[]>([]);
  const [profilesStatus, setProfilesStatus] = useState<"idle"|"loading"|"ready"|"failed">("idle");
  const [events, setEvents] = useState<WorkbenchEvent[]>([]);
  const [error, setError] = useState("");
  const [pending, setPending] = useState("");
  const actionLock = useRef(false);
  const parsers = useRef(new Map<string, Record<Chunk["stream"], PlainTextState>>());
  const pollFailed = useRef(new Set<string>());
  const problemMatchers = useRef(new Map<string, RunProblemMatcher>());
  const inFlight = useRef(new Set<string>());
  const stoppingIds = useRef(new Set<string>());
  const eventSequence = useRef(0);
  const refreshToken = useRef(0);

  const update = useCallback((fn: (state: TerminalSession[]) => TerminalSession[]) => {
    const next = fn(current.current);
    if (next !== current.current) {
      current.current = next;
      for (const id of stoppingIds.current)
        if (!next.some(row=>row.id===id && row.running)) stoppingIds.current.delete(id);
      setSessions(next);
    }
  }, []);

  const emit = useCallback((channel: WorkbenchEvent["channel"], text: string, kind?: "error") => {
    const item = { id: ++eventSequence.current, time: Date.now(), channel, text, kind };
    setEvents((items) => [...items.slice(-199), item]);
  }, []);

  const refresh = useCallback(async () => {
    const token = ++refreshToken.current;
    setProfilesStatus("loading");
    try {
      const data = await result(bridge().session_profiles());
      if (token !== refreshToken.current) return;
      setProfiles(data);
      setProfilesStatus("ready");
    } catch (e) {
      if (token !== refreshToken.current) return;
      const msg = failText(e);
      setProfilesStatus("failed");
      setError(msg);
      emit("application", t("Não foi possível carregar os perfis: {error}", { error: msg }), "error");
    }
  }, [emit, t]);

  useEffect(() => {
    if (open && ready && profilesStatus === "idle") void refresh();
  }, [open, ready, profilesStatus, refresh]);

  const perform = useCallback(async <T,>(
    key: string,
    channel: WorkbenchEvent["channel"],
    work: () => Promise<T>,
    onError?: (message: string) => void,
  ): Promise<T | undefined> => {
    if (actionLock.current) return undefined;
    actionLock.current = true;
    setPending(key);
    setError("");
    try {
      return await work();
    } catch (e) {
      const msg = failText(e);
      setError(msg);
      emit(channel, msg, "error");
      onError?.(msg);
      return undefined;
    } finally {
      actionLock.current = false;
      setPending("");
    }
  }, [emit]);

  const add = useCallback((session: LocalSession, fileId?: string, surface?: "editor") => {
    const channel = isDebug(session.kind) ? "debug" : "terminal";
    update((xs) => {
      if (xs.some((entry) => entry.id === session.id)) return xs;
      const previous = fileId ? xs.map(row => {
        if (row.runSourceId !== fileId) return row;
        problemMatchers.current.delete(row.id);
        return {...row,runProblems:undefined};
      }) : xs;
      const row = { ...session, surface, runSourceId: fileId, cursor: 0, running: true, draining: false, exitCode: null, logs: [], clipped: false, ports: [] };
      // Only the matching automatic slot is reused. Never discard a manual
      // shell or another slot, and retain a unique ID for each invocation.
      const next: TerminalSession[] = [];
      let replaced = false;
      for (const old of previous) {
        if (session.slot && old.slot === session.slot &&
            (old.id === session.replacesId || (!old.running && !old.draining))) {
          parsers.current.delete(old.id);
          problemMatchers.current.delete(old.id);
          pollFailed.current.delete(old.id);
          if (!replaced) { next.push(row); replaced = true; }
        } else next.push(old);
      }
      if (!replaced) next.push(row);
      const removable = next.find((item) => !item.running && !item.draining);
      if (next.length > MAX_SESSIONS && removable) {
        parsers.current.delete(removable.id);
        problemMatchers.current.delete(removable.id);
        return next.filter((item) => item.id !== removable.id);
      }
      return next;
    });
    if (fileId) {
      problemMatchers.current.set(session.id, new RunProblemMatcher(session.profile));
      const api = bridge();
      // Resolve only the capability used to run the file, never paths emitted
      // by a subprocess. Missing metadata leaves the problem informational.
      if (typeof api.entry_paths === "function")
        void result(api.entry_paths(fileId)).then(runSourcePath => {
          update(xs => xs.map(row => row.id === session.id ? {...row,runSourcePath} : row));
        }, () => {});
    }
    emit(channel, t("{name} iniciada.", { name: shellDisplayName(session.profile, session.label, t) }));
    return session;
  }, [emit, update, t]);

  const start = (profile: string, folder: string | null) => perform("start", "terminal", async () =>
    add(await result(bridge().session_start(profile, folder))),
  );
  const startDebug = (id: string) => perform("debug", "debug", async () => {
    const api = bridge();
    if (!api.session_debug_start) throw Error(t("Inicialização de depuração indisponível."));
    const session = await result(api.session_debug_start(id));
    return session ? add(session) : null;
  });
  const runFile = useCallback((file: string, onError?: (message: string) => void, action?: RunAction, surface?: "editor") =>
    perform("run-file", action === "debug" ? "debug" : "terminal", async () => {
      const api = bridge();
      const request = action ? api.session_file_action?.(action, file) : api.session_run_file?.(null, file);
      if (!request) throw Error(t("Execução de arquivo indisponível."));
      const session = await result(request);
      return session ? add(session, file, session.kind === "run" ? surface : undefined) : null;
    }, onError), [perform, add, t]);
  const runGame = useCallback((file: string, choice: GameConfiguration, onError: (text: string) => void) =>
    perform("run-game", "terminal", async () => {
      const request = bridge().session_game_build_and_run?.(file, choice.configuration, choice.platform);
      if (!request) throw Error(t("Compilar e executar não está disponível para este projeto."));
      const session = await result(request);
      return session ? add(session, file) : null;
    }, onError), [perform, add, t]);
  const launchExecutable = useCallback((file: string | null, onError: (text: string) => void) =>
    perform("launch-exe", "terminal", async () => {
      const request = bridge().session_launch_executable?.(file);
      if (!request) throw Error(t("Executar .exe não está disponível."));
      const session = await result(request);
      // Executable output is plain terminal output, not source-file diagnostics.
      return session ? add(session) : null;
    }, onError), [perform, add, t]);
  const launchProject = useCallback((file: string, choice: ProjectRunChoice, onError: (text: string) => void) =>
    perform("run-project", "terminal", async () => {
      const request = bridge().session_project_run?.(file, choice.targetId, choice.configuration, choice.platform);
      if (!request) throw Error(t("A execução deste projeto não está disponível."));
      const session = await result(request);
      return session ? add(session) : null;
    }, onError), [perform, add, t]);
  const buildProject = useCallback((file: string, choice: GameConfiguration, onError: (text: string) => void) =>
    perform("build-project", "terminal", async () => {
      const request = bridge().session_project_build?.(file, choice.configuration, choice.platform);
      if (!request) throw Error(t("A compilação deste projeto não está disponível."));
      const session = await result(request);
      return session ? add(session, file) : null;
    }, onError), [perform, add, t]);
  const runSelected = (id: string, text: string) => perform("run-selected", "terminal", async () => {
    const api = bridge();
    if (!api.session_run_selected) throw Error(t("Execução de seleção indisponível."));
    return await result(api.session_run_selected(id, text));
  });
  const listTasks = (folder: string) => perform("list-tasks", "terminal", async () => {
    const api = bridge();
    if (!api.session_list_tasks) throw Error(t("Lista de tarefas indisponível."));
    return await result(api.session_list_tasks(folder));
  });
  const runTask = (folder: string, id: string) => perform("run-task", "terminal", async () => {
    const api = bridge();
    if (!api.session_run_task) throw Error(t("Execução de tarefa indisponível."));
    const session = await result(api.session_run_task(folder, id));
    return session ? add(session) : null;
  });
  const send = (id: string, text: string) => perform("send", "terminal", async () => {
    if (/[\r\n\0]/.test(text)) throw Error(t("Envie apenas uma linha por vez."));
    if (new TextEncoder().encode(text).length > 4096) throw Error(t("A linha excede 4096 bytes."));
    return await result(bridge().session_input(id, text));
  });
  const stop = useCallback(async (session: TerminalSession, onError?: (text: string) => void) => {
    const id=session.id;
    if (stoppingIds.current.has(id) || !current.current.some(row=>row.id===id && row.running)) return;
    stoppingIds.current.add(id);
    const channel = isDebug(session.kind) ? "debug" : "terminal";
    let accepted = false;
    try {
      const reply = await result(bridge().session_stop(id));
      accepted = reply.stopped;
      if (accepted && current.current.some(row=>row.id===id))
        emit(channel, t("Encerramento solicitado: {name}.", { name: shellDisplayName(session.profile, session.label, t) }));
      return reply;
    } catch (cause) {
      if (current.current.some(row=>row.id===id)) {
        const message = failText(cause);
        setError(message);
        emit(channel,message,"error");
        onError?.(message);
      }
    } finally {
      // One Stop request per live token; never touches the unrelated action lock.
      if (!accepted) stoppingIds.current.delete(id);
    }
  }, [emit, t]);
  const stopRun = useCallback(async (id:string, onError:(text:string)=>void) => {
    const session = current.current.find(row=>row.id===id && row.slot==="run" && row.running);
    return !!session && (await stop(session,onError))?.stopped === true;
  }, [stop]);
  const debugAction = (id: string, action: LocalDebugAction) => perform("debug-action", "debug", async () => {
    const api = bridge();
    if (!api.session_debug_action) throw Error(t("Controles de depuração indisponíveis."));
    return await result(api.session_debug_action(id, action));
  });
  const resize = useCallback(async (id: string, cols: number, rows: number) => {
    try {
      const api = bridge();
      if (api.session_resize) await result(api.session_resize(id, cols, rows));
    } catch {
      // A session may exit while its last resize is in flight.
    }
  }, []);
  const remove = (id: string) => {
    const row = current.current.find((s) => s.id === id);
    if (!row || row.running || row.draining) return;
    parsers.current.delete(id);
    problemMatchers.current.delete(id);
    pollFailed.current.delete(id);
    update((xs) => xs.filter((x) => x.id !== id));
  };

  const hasRunning = sessions.some((x) => x.running || x.draining);
  useEffect(() => {
    if (!hasRunning || !ready) return;
    let disposed = false, timer = 0;
    const consume = (id: string, after: number, data: LocalSnapshot, state?: LocalDebugState | null) => {
      const old = current.current.find((s) => s.id === id);
      if (!old || old.cursor !== after) return;
      if (pollFailed.current.delete(id)) {
        emit(isDebug(old.kind) ? "debug" : "terminal", t("Saída restabelecida: {name}.", { name: shellDisplayName(old.profile, old.label, t) }));
      }
      let parser = parsers.current.get(id);
      if (!parser || data.dropped) {
        parser = { stdout: { mode: "text", cr: false }, stderr: { mode: "text", cr: false } };
        parsers.current.set(id, parser);
      }
      const matcher = problemMatchers.current.get(id);
      if (data.dropped) matcher?.breakGap();
      const batch: Chunk[] = [], raw: Chunk[] = [];
      const interactive = old.interactive === true && old.transport === "conpty";
      let seen = after;
      for (const chunk of data.chunks) {
        if (chunk.seq <= seen) continue;
        seen = chunk.seq;
        const text = plainTerminalText(chunk.text, parser[chunk.stream] ?? parser.stdout);
        const tty = interactive && (chunk.raw ?? chunk.text);
        if (tty) raw.push({ seq:chunk.seq, stream:chunk.stream, text:tty.slice(-TEXT_LIMIT) });
        if (text) {
          batch.push({ seq:chunk.seq, stream:chunk.stream, text: text.slice(-TEXT_LIMIT) });
          matcher?.push(text, chunk.stream);
        }
      }
      const cursor = Math.max(after, data.next_cursor);
      const running = data.running;
      const draining = !running && data.has_more === true;
      if (matcher && !running && !draining) {
        matcher.finish();
        problemMatchers.current.delete(id);
      }
      const runProblems = matcher?.problems ?? old.runProblems;
      const debugState = running ? state === undefined ? old.debugState : state : null;
      const sameDebug = debugState === old.debugState || (
        debugState?.connected === old.debugState?.connected && debugState?.paused === old.debugState?.paused
        && debugState?.file === old.debugState?.file && debugState?.line === old.debugState?.line
        && debugState?.reason === old.debugState?.reason);
      const ports = running ? (data.ports || []) : [];
      const samePorts = old.ports.length === ports.length && old.ports.every((p, i) =>
        p.host === ports[i].host && p.port === ports[i].port && p.kind === ports[i].kind);
      if (cursor === after && !batch.length && !raw.length && old.running === running && old.draining === draining && old.exitCode === data.exit_code && samePorts && sameDebug && runProblems === old.runProblems && (!data.dropped || old.clipped))
        return;
      if (!running && old.running)
        emit(
          isDebug(old.kind) ? "debug" : "terminal",
          data.exit_code === null
            ? t("{name} encerrada.", { name: shellDisplayName(old.profile, old.label, t) })
            : t("{name} encerrada · código {code}.", { name: shellDisplayName(old.profile, old.label, t), code: data.exit_code }),
          typeof data.exit_code === "number" && data.exit_code !== 0 ? "error" : undefined,
        );
      const retained = batch.length ? boundedLogs(old.logs, batch) : { logs: old.logs, clipped: false };
      let screen = old.screen;
      if (interactive && (raw.length || data.dropped)) {
        const dataForScreen = boundedLogs(data.dropped ? [] : screen?.logs ?? [], raw);
        screen = {
          logs: dataForScreen.logs, clipped: !!screen?.clipped || dataForScreen.clipped || data.dropped,
          version: (screen?.version ?? 0) + (data.dropped ? 1 : 0),
          reset: data.dropped ? "gap" : screen?.reset ?? "clear",
        };
      }
      update((xs) => xs.map((s) => s.id === id ? {
        ...s, cursor, running, draining, ports, debugState, exitCode: data.exit_code, logs: retained.logs, runProblems, screen,
        clipped: old.clipped || retained.clipped || data.dropped,
      } : s));
    };
    const tick = async () => {
      await Promise.all(current.current.filter((s) => s.running || s.draining).map(async (s) => {
        if (inFlight.current.has(s.id)) return;
        inFlight.current.add(s.id);
        try {
          const api = bridge();
          const [data, state] = await Promise.all([
            result(api.session_poll(s.id, s.cursor)),
            isDebug(s.kind) && s.running && api.session_debug_state
              ? result(api.session_debug_state(s.id)).catch(() => undefined)
              : undefined,
          ]);
          if (!disposed) consume(s.id, s.cursor, data, state);
        } catch (e) {
          if (!disposed && current.current.some(row=>row.id===s.id) && !pollFailed.current.has(s.id)) {
            pollFailed.current.add(s.id);
            emit(isDebug(s.kind) ? "debug" : "terminal", t("A saída de {name} não pôde ser lida: {error}", { name: shellDisplayName(s.profile, s.label, t), error: failText(e) }), "error");
          }
        } finally {
          inFlight.current.delete(s.id);
        }
      }));
      if (!disposed) {
        const interactive = current.current.some(row => row.running && row.interactive);
        timer = window.setTimeout(tick, open ? interactive ? 90 : 320 : 900);
      }
    };
    void tick();
    return () => {
      disposed = true;
      window.clearTimeout(timer);
    };
  }, [open, ready, hasRunning, emit, update, t]);

  return {
    profiles, profilesStatus, sessions, events, error, pending, refresh,
    start, startDebug, send, stop, stopRun, remove, resize, debugAction, runFile, runGame, launchExecutable, launchProject, buildProject, runSelected, listTasks, runTask,
    dismissError: () => setError(""),
    clearEvents: () => setEvents([]),
    clearLog: (id: string) => update((xs) => xs.map((item) => item.id === id ? {
      ...item, logs: [], clipped: false,
      screen: item.screen ? {logs:[], clipped:false, version:item.screen.version+1, reset:"clear"} : undefined,
    } : item)),
  };
}

export type WorkbenchSession = ReturnType<typeof useWorkbenchSessions>["sessions"][number];
export type SessionTools = ReturnType<typeof useWorkbenchSessions>;
