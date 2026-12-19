import { translate, type Locale } from "../i18n";

export const PAGE_SIZE = 4096;
export const COLS = 16;
export const ROW_HEIGHT = 25;
export const pageFor = (n: number) => Math.floor(n / PAGE_SIZE) * PAGE_SIZE;
export const offsetLabel = (n: number) =>
  "0x" + n.toString(16).toUpperCase().padStart(8, "0");
export const displayASCII = (n: number) =>
  n >= 32 && n <= 126 ? String.fromCharCode(n) : "·";

export function parseOffset(value: string, base: 10 | 16, size: number, locale: Locale = "pt-BR") {
  const raw = value.trim();
  const explicit = /^0x/i.test(raw),
    digits = explicit ? raw.slice(2) : raw,
    radix = explicit ? 16 : base;
  if (!(radix === 16 ? /^[0-9A-Fa-f]+$/ : /^[0-9]+$/).test(digits))
    throw Error(
      radix === 16
        ? translate(locale, "Digite um offset hexadecimal, como 0x1000.")
        : translate(locale, "Digite um offset decimal, como 4096."),
    );
  const n = parseInt(digits, radix);
  if (!Number.isSafeInteger(n) || n < 0 || n >= size)
    throw Error(
      size
        ? translate(locale, "Offset fora do arquivo. Último byte: {offset}.", { offset: offsetLabel(size - 1) })
        : translate(locale, "O arquivo está vazio."),
    );
  return n;
}
export function cleanQuery(input: string, mode: "text" | "hex", locale: Locale = "pt-BR") {
  if (!input.length) throw Error(translate(locale, "Digite o que você quer localizar."));
  if (mode === "text") return input;
  const raw = input
    .trim()
    .replace(/[\s,-]+/g, "")
    .replace(/^0x/i, "");
  if (!raw.length || raw.length % 2 || !/^[a-f0-9]+$/i.test(raw))
    throw Error(translate(locale, "Digite pares hexadecimais completos, como 41 42 00."));
  return raw;
}

export async function writeClipboard(text: string, locale: Locale = "pt-BR") {
  try {
    if (!navigator.clipboard?.writeText) throw Error();
    await navigator.clipboard.writeText(text);
  } catch {
    const previous = document.activeElement as HTMLElement | null;
    const temporary = document.createElement("textarea");
    temporary.value = text;
    temporary.setAttribute("readonly", "");
    temporary.style.cssText = "position:fixed;left:-10000px;top:0;opacity:0";
    document.body.append(temporary);
    temporary.select();
    try {
      if (!document.execCommand("copy"))
        throw Error(translate(locale, "A área de transferência não está disponível."));
    } finally {
      temporary.remove();
      previous?.focus({ preventScroll: true });
    }
  }
}
