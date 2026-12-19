// Explicit runner output only. Match compiler records incrementally (cf. Code
// - OSS Tasks problem matchers); a reported path is never a file capability.
export type RunProblem = {
  message: string;
  severity: "error" | "warning";
  path?: string;
  line?: number;
  column?: number;
  code?: string;
};
export type RunProblemStream = "stdout" | "stderr";
type Place = {path: string; line: number; column?: number};
type StreamState = {
  tail: string;
  discard: boolean;
  frame?: Place;
  caret?: number;
  pending?: RunProblem;
};
const LINE_LIMIT = 4096, PROBLEM_LIMIT = 120;
const profiles = new Set(["python","node","rust","dotnet","cpp","java","lua","msbuild","powershell","cmd"]);
const compilerProfiles = new Set(["rust","dotnet","cpp","java","msbuild"]);
const level = (value: string): RunProblem["severity"] => value.toLowerCase() === "warning" ? "warning" : "error";
const number = (value: string | undefined) => /^[1-9][0-9]{0,7}$/.test(value ?? "") ? Number(value) : undefined;
const basename = (value: string) => value.replace(/\\/g, "/").split("/").at(-1) || "";
const projectSuffix = /\s+\[[^\r\n\[\]]+\.(?:csproj|vbproj|vcxproj|fsproj|slnx?)\]$/i;
const summary = /^(?:aborting due to|could not compile |(?:\x60.*?\x60 )?generated \d+ warning|\d+ (?:errors?|warnings?)$)/i;
function sourcePath(raw: string) {
  const path = raw.trim();
  if (!path || path.length > 1024 || /[\x00-\x1f<>]/.test(path)) return undefined;
  return path;
}
function location(raw: string, line: string, column?: string): Place | undefined {
  const path = sourcePath(raw), n = number(line);
  return path && n ? {path,line:n,column:number(column)} : undefined;
}
function streamState(discard = false): StreamState { return {tail:"",discard}; }
const severity = "(fatal error|error|warning)";
const microsoft = new RegExp(`^\\s*(?:\\d+>)?(.+?)\\((\\d+)(?:,(\\d+))?(?:,\\d+,\\d+)?\\)\\s*:\\s*${severity}\\s+([A-Z]+\\d+)\\s*:\\s*(.+)$`,"i");
const gnu = new RegExp(`^\\s*(.+?):(\\d+)(?::(\\d+))?\\s*:\\s*${severity}\\s*:\\s*(.+)$`,"i");
const globalTool = new RegExp(`^\\s*(?:(?:\\d+>)?(?:MSBUILD|CSC|LINK|CL|VBC|FSC)\\s*:\\s*)?${severity}(?:\\[([A-Z]+\\d+)\\]|\\s+([A-Z]+\\d+))?\\s*:\\s*(.+)$`,"i");
const pyFrame = /^\s*File "([^"]+)", line (\d+)(?:, in .*)?$/;
const pyException = /^[\w.]+(?::\s*.+)?$/u;
const caretLine = /^(\s*)[~^]*\^[~^]*\s*$/;
const javaStack = /^\s*at\s+[^(]+\(([^():]+\.java):(\d+)\)\s*$/i;
const nodeStack = /^\s*at\s+(?:[^()]+\()?(.+?):(\d+):(\d+)\)?\s*$/;
const luaLine = /^(?:(?:.*[\\/])?lua[0-9.]*(?:\.exe)?:\s*)?(.+?\.lua):(\d+):\s*(.+)$/i;

export class RunProblemMatcher {
  private streams = {stdout:streamState(),stderr:streamState()};
  private keys = new Set<string>();
  private rows: readonly RunProblem[] = [];
  private readonly profile: string;
  constructor(profile: string) { this.profile = profile; }
  get problems(): readonly RunProblem[] { return this.rows; }
  breakGap() { this.streams = {stdout:streamState(true),stderr:streamState(true)}; }
  push(text: string, stream: RunProblemStream) {
    if (!profiles.has(this.profile) || this.keys.size >= PROBLEM_LIMIT) return;
    const state = this.streams[stream];
    let start = 0;
    while (start < text.length && this.keys.size < PROBLEM_LIMIT) {
      const newline = text.indexOf("\n",start);
      const end = newline === -1 ? text.length : newline;
      if (!state.discard && state.tail.length + end - start <= LINE_LIMIT)
        state.tail += text.slice(start,end);
      else { state.tail = ""; state.discard = true; }
      if (newline === -1) break;
      if (!state.discard) this.match(state,state.tail.replace(/\r$/,""),stream);
      else { state.frame = undefined; state.pending = undefined; state.caret = undefined; }
      state.tail = ""; state.discard = false; start = newline + 1;
    }
  }
  finish() {
    for (const stream of ["stdout","stderr"] as const) {
      const state = this.streams[stream];
      if (!state.discard && state.tail) this.match(state,state.tail.replace(/\r$/,""),stream);
      this.flush(state);
    }
    this.streams = {stdout:streamState(),stderr:streamState()};
  }
  private emit(row: RunProblem) {
    if (!row.message.trim() || this.keys.size >= PROBLEM_LIMIT) return;
    const value = {...row, message:row.message.trim().slice(0,1400)};
    const key = JSON.stringify([value.path?.replace(/\\/g,"/"),value.line,value.column,value.severity,value.code,value.message]);
    if (!this.keys.has(key)) {
      this.keys.add(key);
      this.rows = [...this.rows,value];
    }
  }
  private flush(state: StreamState) {
    if (state.pending) this.emit(state.pending);
    state.pending = undefined; state.frame = undefined; state.caret = undefined;
  }
  private match(state: StreamState, text: string, stream: RunProblemStream) {
    const profile = this.profile, isCompiler = compilerProfiles.has(profile);
    let m: RegExpMatchArray | null;
    if ((profile === "cpp" || profile === "dotnet" || profile === "msbuild") && (m = text.match(microsoft))) {
      this.emit({...location(m[1],m[2],m[3]),severity:level(m[4]),code:m[5],message:m[6].replace(projectSuffix,"")});
      return;
    }
    if (isCompiler && (m = text.match(gnu))) {
      this.flush(state);
      const row = {...location(m[1],m[2],m[3]),severity:level(m[4]),message:m[5]};
      if (profile === "java" && !row.column && row.line) state.pending = row;
      else this.emit(row);
      return;
    }
    if (profile === "rust" && state.pending && (m = text.match(/^\s*-->\s*(.+?):(\d+):(\d+)\s*$/))) {
      const place = location(m[1],m[2],m[3]);
      if (place) { state.pending = {...state.pending,...place}; this.flush(state); }
      return;
    }
    if (profile === "python" && stream === "stderr") {
      if (text.startsWith("Traceback (most recent call last)")) { this.flush(state); return; }
      if ((m = text.match(pyFrame))) {
        state.frame = location(m[1],m[2]); state.caret = undefined; return;
      }
      if (state.frame && (m = text.match(caretLine))) {
        // CPython prefixes the displayed source and caret with four spaces.
        state.caret = Math.max(1,m[1].length + m[0].slice(m[1].length).indexOf("^") - 3);
        return;
      }
      if (state.frame && pyException.test(text)) {
        this.emit({...state.frame,column:state.caret,severity:"error",message:text});
        this.flush(state); return;
      }
      if ((m = text.match(/^(.+?\.pyw?):(\d+):\s*([\w.]*Warning):\s*(.+)$/))) {
        this.emit({...location(m[1],m[2]),severity:"warning",message:m[3]+": "+m[4]}); return;
      }
    }
    if (profile === "node" && stream === "stderr") {
      if (!state.pending && (m = text.match(/^(.+?\.(?:js|cjs|mjs)):(\d+)\s*$/i))) {
        state.frame = location(m[1],m[2]); return;
      }
      if (state.frame && (m = text.match(caretLine))) { state.caret = text.indexOf("^")+1; return; }
      if ((m = text.match(/^([\w.]*Error|DOMException):\s*(.+)$/))) {
        this.flushError(state,{severity:"error",message:text.trim()});
        return;
      }
      if (state.pending && (m = text.match(nodeStack))) {
        const place = location(m[1],m[2],m[3]);
        if (place) { state.pending = {...state.pending,...place}; this.flush(state); }
        return;
      }
    }
    if (profile === "java") {
      if (state.pending?.path && (m = text.match(caretLine))) {
        state.pending.column = text.indexOf("^")+1; this.flush(state); return;
      }
      if ((m = text.match(/^Exception in thread "[^"]+" (.+)$/))) {
        this.flush(state); state.pending = {severity:"error",message:m[1]}; return;
      }
      if (state.pending && !state.pending.path && (m = text.match(javaStack))) {
        state.pending = {...state.pending,...location(m[1],m[2])}; this.flush(state); return;
      }
    }
    if (profile === "lua" && stream === "stderr" && (m = text.match(luaLine))) {
      this.emit({...location(m[1],m[2]),severity:"error",message:m[3]}); return;
    }
    if (profile === "powershell" && stream === "stderr" && (m = text.match(/^\s*At (.+):(\d+) char:(\d+)\s*$/))) {
      this.flush(state); state.pending = {...location(m[1],m[2],m[3]),severity:"error",message:""}; return;
    }
    if (profile === "powershell" && state.pending && (m = text.match(/^\s*\+\s*CategoryInfo\s*:\s*(.+)$/))) {
      state.pending.message = m[1]; this.flush(state); return;
    }
    if ((isCompiler || stream === "stderr") && (m = text.match(globalTool))) {
      this.flush(state);
      const message = m[4].replace(projectSuffix,"");
      if (summary.test(message) && this.keys.size > 0) return;
      const row = {severity:level(m[1]),code:m[2]||m[3],message};
      if (profile === "rust") state.pending = row;
      else this.emit(row);
    }
  }
  private flushError(state: StreamState, row: RunProblem) {
    const frame = state.frame, caret = state.caret;
    this.flush(state);
    if (frame) this.emit({...row,...frame,column:caret ?? frame.column});
    else state.pending = row;
  }
}

export function runProblemFile(path: string | undefined) { return path ? basename(path) || undefined : undefined; }

/** Display paths can come from arbitrary program output. Only an exact existing
 * source identity can make a result linkable; no search by loose basename. */
function canonical(raw: string) {
  let value = raw.trim();
  if (/^file:\/\/\//i.test(value)) {
    try { value = decodeURIComponent(new URL(value).pathname); } catch { return ""; }
    if (/^\/[a-z]:/i.test(value)) value = value.slice(1);
  } else if (/^[a-z][\w+.-]*:/i.test(value) && !/^[a-z]:[\\/]/i.test(value)) return "";
  value = value.replace(/\\/g,"/").replace(/^\.\//,"");
  if (/^\/\/|(^|\/)\.\.(?:\/|$)/.test(value)) return "";
  return value;
}
export function belongsToRunSource(path: string | undefined, identity: {absolute: string; relative: string | null} | undefined) {
  if (!path || !identity) return false;
  const found = canonical(path), absolute = canonical(identity.absolute), relative = identity.relative ? canonical(identity.relative) : "";
  if (!found || !absolute) return false;
  const windows = /^[a-z]:\//i.test(absolute);
  const equal = (a: string, b: string) => windows ? a.toLowerCase() === b.toLowerCase() : a === b;
  if (/^(?:[a-z]:)?\//i.test(found)) return equal(found,absolute);
  return Boolean(relative && equal(found,relative));
}
