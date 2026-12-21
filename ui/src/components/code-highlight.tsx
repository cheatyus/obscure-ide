import { Fragment, memo, useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import type { Language } from "@codemirror/language";
import { markdownLanguage } from "@codemirror/lang-markdown";
import { highlightTree, tagHighlighter, tags as t } from "@lezer/highlight";
import { cppDirectiveTag, languageForFence, languageForFilename } from "./editor-languages";

const chatHighlighter = tagHighlighter([
  { tag: [t.keyword, t.modifier, t.operatorKeyword, t.controlKeyword, t.definitionKeyword, t.moduleKeyword], class: "obs-syn-keyword" },
  { tag: [t.string, t.character, t.regexp, t.escape, t.special(t.string), t.monospace, t.color], class: "obs-syn-string" },
  { tag: [t.number, t.bool, t.null, t.atom], class: "obs-syn-number" },
  { tag: [t.comment, t.lineComment, t.blockComment, t.docComment, t.processingInstruction, t.contentSeparator], class: "obs-syn-comment" },
  { tag: [t.propertyName, t.attributeName, cppDirectiveTag], class: "obs-syn-property" },
  { tag: [t.typeName, t.className, t.tagName, t.namespace, t.labelName, t.unit], class: "obs-syn-type" },
  { tag: [t.function(t.variableName), t.function(t.propertyName), t.function(t.definition(t.variableName))], class: "obs-syn-function" },
  { tag: [t.heading, t.strong], class: "obs-syn-heading" },
  { tag: [t.link, t.url], class: "obs-syn-link" },
  { tag: t.emphasis, class: "obs-syn-emphasis" },
  { tag: t.strikethrough, class: "obs-syn-strike" },
  { tag: [t.operator, t.punctuation, t.bracket], class: "obs-syn-operator" },
]);

const loadedLangs = new Map<string, Language | null>();
const inflightLangs = new Map<string, Promise<Language | null>>();

function resolveDescription(pathOrLang?: string) {
  if (!pathOrLang) return null;
  const raw = pathOrLang.trim();
  if (!raw) return null;
  const name = raw.split(/[\\/]/).pop() || raw;
  const lower = name.toLowerCase();
  if (lower.endsWith(".md") || lower.endsWith(".markdown") || lower.endsWith(".mdx") || lower === "md" || lower === "markdown") {
    return { key: "__markdown__", direct: markdownLanguage as Language, loader: undefined };
  }
  const byFile = languageForFilename(name);
  if (byFile) {
    return {
      key: byFile.name,
      direct: byFile.support?.language ?? null,
      loader: byFile.support ? undefined : () => byFile.load().then((sup) => sup.language),
    };
  }
  const fence = languageForFence(lower);
  if (fence) {
    return {
      key: fence.name,
      direct: fence.support?.language ?? null,
      loader: fence.support ? undefined : () => fence.load().then((sup) => sup.language),
    };
  }
  return null;
}

export function useCodeLanguage(pathOrLang?: string): Language | null {
  const info = resolveDescription(pathOrLang);
  const key = info?.key ?? "";
  const [asyncLang, setAsyncLang] = useState<Language | null>(() => {
    if (!info) return null;
    if (info.direct) return info.direct;
    return loadedLangs.get(key) ?? null;
  });

  useEffect(() => {
    if (!info) {
      setAsyncLang(null);
      return;
    }
    if (info.direct) {
      setAsyncLang(info.direct);
      return;
    }
    if (loadedLangs.has(key)) {
      setAsyncLang(loadedLangs.get(key) ?? null);
      return;
    }
    if (!info.loader) {
      setAsyncLang(null);
      return;
    }
    let live = true;
    let pending = inflightLangs.get(key);
    if (!pending) {
      pending = info.loader().then(
        (lang) => {
          loadedLangs.set(key, lang);
          return lang;
        },
        () => {
          loadedLangs.set(key, null);
          return null;
        },
      );
      inflightLangs.set(key, pending);
    }
    void pending.then((lang) => {
      if (live) setAsyncLang(lang);
    });
    return () => {
      live = false;
    };
  }, [key]);

  if (info?.direct) return info.direct;
  if (key && loadedLangs.has(key)) return loadedLangs.get(key) ?? null;
  return asyncLang;
}

export type HighlightSpan = { text: string; cls?: string };

export function highlightCodeLines(lines: readonly string[], lang: Language | null): HighlightSpan[][] {
  if (!lines.length) return [];
  if (!lang || lines.length > 800) {
    return lines.map((line) => (line ? [{ text: line }] : []));
  }
  const doc = lines.join("\n");
  if (doc.length > 120_000) {
    return lines.map((line) => (line ? [{ text: line }] : []));
  }
  const tree = lang.parser.parse(doc);
  const out: HighlightSpan[][] = [];
  let offset = 0;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const end = offset + line.length;
    const spans: HighlightSpan[] = [];
    let pos = offset;
    if (line.length > 0) {
      highlightTree(
        tree,
        chatHighlighter,
        (from, to, classes) => {
          const a = Math.max(offset, from);
          const b = Math.min(end, to);
          if (a >= b) return;
          if (a > pos) spans.push({ text: doc.slice(pos, a) });
          spans.push({ text: doc.slice(a, b), cls: classes });
          pos = b;
        },
        offset,
        end,
      );
      if (pos < end) spans.push({ text: doc.slice(pos, end) });
    }
    out.push(spans);
    offset = end + 1;
  }
  return out;
}

export function HighlightedLine({ spans }: { spans: readonly HighlightSpan[] }) {
  if (!spans.length) return null;
  return (
    <>
      {spans.map((seg, i) =>
        seg.cls ? (
          <span key={i} className={seg.cls}>
            {seg.text}
          </span>
        ) : (
          <Fragment key={i}>{seg.text}</Fragment>
        ),
      )}
    </>
  );
}

export const MarkdownCode = memo(function MarkdownCode({
  className,
  children,
}: {
  className?: string;
  children?: ReactNode;
}) {
  const match = /language-([\w#+.-]+)/i.exec(className || "");
  const raw = String(children ?? "").replace(/\n$/, "");
  const isBlock = Boolean(match) || raw.includes("\n");
  const lang = useCodeLanguage(isBlock ? (match?.[1] || "") : undefined);
  if (!isBlock) {
    return <code className={className}>{children}</code>;
  }
  const lines = raw.split(/\r?\n/);
  const highlighted = highlightCodeLines(lines, lang);
  return (
    <code className={className ? `${className} obs-highlighted-code` : "obs-highlighted-code"}>
      {highlighted.map((spans, idx) => (
        <Fragment key={idx}>
          <HighlightedLine spans={spans} />
          {idx < highlighted.length - 1 ? "\n" : null}
        </Fragment>
      ))}
    </code>
  );
});

export function useSmartAutoScroll(
  boxRef: RefObject<HTMLElement | null>,
  trigger: unknown,
  resetKey?: unknown,
) {
  const followRef = useRef(true);
  const lastTopRef = useRef(0);
  const expectedTopRef = useRef(-1);
  const prevResetRef = useRef(resetKey);

  const scrollToBottom = useCallback(() => {
    const box = boxRef.current;
    if (!box || !followRef.current) return;
    const target = Math.max(0, box.scrollHeight - box.clientHeight);
    expectedTopRef.current = target;
    box.scrollTop = box.scrollHeight;
    lastTopRef.current = box.scrollTop;
  }, [boxRef]);

  useLayoutEffect(() => {
    if (resetKey !== prevResetRef.current) {
      prevResetRef.current = resetKey;
      followRef.current = true;
    }
    if (followRef.current) scrollToBottom();
  }, [trigger, resetKey, scrollToBottom]);

  useEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    const onWheel = (e: WheelEvent) => {
      if (e.deltaY < 0) followRef.current = false;
    };
    const onScroll = () => {
      const top = box.scrollTop;
      const nearBottom = box.scrollHeight - top - box.clientHeight <= 24;
      if (Math.abs(top - expectedTopRef.current) > 2) {
        if (top < lastTopRef.current - 2) {
          followRef.current = false;
        } else if (nearBottom) {
          followRef.current = true;
        }
      }
      lastTopRef.current = top;
    };
    box.addEventListener("wheel", onWheel, { passive: true });
    box.addEventListener("scroll", onScroll, { passive: true });

    const ro =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => {
            if (followRef.current) scrollToBottom();
          })
        : null;
    if (ro) ro.observe(box);

    const mo =
      typeof MutationObserver !== "undefined"
        ? new MutationObserver(() => {
            if (followRef.current) scrollToBottom();
          })
        : null;
    if (mo) mo.observe(box, { childList: true, subtree: true, characterData: true });

    return () => {
      box.removeEventListener("wheel", onWheel);
      box.removeEventListener("scroll", onScroll);
      ro?.disconnect();
      mo?.disconnect();
    };
  }, [boxRef, scrollToBottom]);

  return {
    followRef,
    scrollToBottomNow: () => {
      followRef.current = true;
      scrollToBottom();
    },
  };
}
