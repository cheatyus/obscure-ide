// Match the bounded UTF-8 write in the native bridge. Never break a Unicode
// character across requests; keep a single native request in flight per UI.
const messageLimit = 4096;
const queueLimit = 16 * 1024;

export function terminalInputQueue(write: (text: string) => Promise<unknown>, onFailure: (reason?: unknown) => void) {
  const pending: {text: string; bytes: number}[] = [];
  let bytes = 0, active = false;
  const drain = async () => {
    active = true;
    try {
      while (pending.length) {
        const next = pending.shift()!;
        await write(next.text);
        bytes -= next.bytes;
      }
    } catch (error) {
      pending.length = 0;
      bytes = 0;
      onFailure(error);
    } finally {
      active = false;
    }
  };
  return (text: string) => {
    if (!text || text === "\0") return;
    if (text.length > queueLimit || text.includes("\0")) { onFailure(); return; }
    const byteLength = new TextEncoder().encode(text).length;
    if (bytes + byteLength > queueLimit) { onFailure(); return; }
    bytes += byteLength;
    for (const char of text) {
      const cp = char.codePointAt(0)!;
      const width = cp < 0x80 ? 1 : cp < 0x800 ? 2 : cp < 0x10000 ? 3 : 4;
      let tail = pending.at(-1);
      if (!tail || tail.bytes + width > messageLimit) {
        tail = {text:"",bytes:0};
        pending.push(tail);
      }
      tail.text += char;
      tail.bytes += width;
    }
    if (!active) void drain();
  };
}
