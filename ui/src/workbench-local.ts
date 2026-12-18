import { useEffect, useState } from "react";
import { javascript } from "@codemirror/lang-javascript";
import { bridge, result, type Folder, type Tab, type Page } from "./bridge";
import type { WorkbenchDiagnostic } from "./components/BottomPanel";

export async function readNpmScripts(folder: Folder) {
  let offset: number | null = 0;
  for (let page = 0; offset !== null && page < 30; page++) {
    const listing: Page = await result(bridge().list_folder(folder.id, offset));
    const entry = listing.items.find(
      (x) => x.kind === "file" && x.name === "package.json",
    );
    if (entry) {
      const doc = await result(bridge().read_file(entry.id));
      if (doc.text.length > 250_000)
        throw Error("O package.json excede o limite de visualização.");
      const parsed = JSON.parse(doc.text) as {
        scripts?: Record<string, unknown>;
      };
      return Object.entries(parsed.scripts || {})
        .filter(([, v]) => typeof v === "string")
        .slice(0, 100)
        .map(([name, value]) => ({ name, command: String(value) }));
    }
    offset = listing.next_offset;
  }
  return [];
}
function fromParse(doc: Tab): WorkbenchDiagnostic[] | null {
  const ext = doc.name.toLowerCase().split(".").pop() || "";
  if (!["js", "jsx", "mjs", "cjs", "ts", "tsx", "mts", "cts"].includes(ext))
    return null;
  const tree = javascript({
    typescript: ext.endsWith("ts") || ext === "tsx",
    jsx: ext === "jsx" || ext === "tsx",
  }).language.parser.parse(doc.text);
  const lines = [0];
  for (let i = 0; i < doc.text.length; i++)
    if (doc.text[i] === "\n") lines.push(i + 1);
  const out: WorkbenchDiagnostic[] = [];
  tree.iterate({
    enter(node) {
      if (!node.type.isError || out.length >= 40) return;
      let lo = 0,
        hi = lines.length;
      while (lo + 1 < hi) {
        const mid = (lo + hi) >> 1;
        if (lines[mid] > node.from) hi = mid;
        else lo = mid;
      }
      if (
        !out.some(
          (x) => x.line === lo + 1 && x.column === node.from - lines[lo] + 1,
        )
      )
        out.push({
          line: lo + 1,
          column: node.from - lines[lo] + 1,
          message: "Revise a sintaxe neste ponto.",
          severity: "error",
          source: "JavaScript/TypeScript",
        });
    },
  });
  return out;
}
export function useLocalDiagnostics(doc: Tab | undefined, ready: boolean) {
  const [diagnostics, setDiagnostics] = useState<
      WorkbenchDiagnostic[] | undefined
    >(undefined),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    setDiagnostics(undefined);
    setBusy(false);
    if (!doc || doc.readonlyMode || doc.hexView || doc.text.length > 600_000)
      return;
    setBusy(true);
    const timer = window.setTimeout(() => {
      try {
        const local = fromParse(doc);
        if (local !== null) {
          if (active) {
            setDiagnostics(local);
            setBusy(false);
          }
          return;
        }
        if (
          !["python", "json", "xml"].includes(doc.language.toLowerCase()) ||
          !ready ||
          !window.pywebview?.api.diagnose_text
        ) {
          if (active) setBusy(false);
          return;
        }
        void result(bridge().diagnose_text(doc.language, doc.text))
          .then((rows) => {
            if (active) setDiagnostics(rows || []);
          })
          .catch(() => {
            if (active)
              setDiagnostics([
                {
                  line: 1,
                  column: 1,
                  severity: "info",
                  message:
                    "A análise local não está disponível para este documento.",
                },
              ]);
          })
          .finally(() => {
            if (active) setBusy(false);
          });
      } catch {
        if (active) setBusy(false);
      }
    }, 300);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [
    doc?.uid,
    doc?.text,
    doc?.name,
    doc?.language,
    doc?.readonlyMode,
    doc?.hexView,
    ready,
  ]);
  return { diagnostics, busy };
}
