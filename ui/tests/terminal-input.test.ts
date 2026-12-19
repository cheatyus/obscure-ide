import assert from "node:assert/strict";
import {test} from "node:test";
import {terminalInputQueue} from "../src/components/terminal-input.ts";

const tick = () => new Promise<void>(resolve => setImmediate(resolve));
test("UTF-8 terminal writes stay serialized, preserve VT keys and never split a code point",async()=>{
  const queued: string[] = [], errors: unknown[] = [];
  let release!: () => void;
  const first = new Promise<void>(resolve => { release = resolve; });
  const write = terminalInputQueue(async text=>{
    queued.push(text);
    if (queued.length === 1) await first;
  }, error=>errors.push(error));
  const body = "a".repeat(4095) + "🖱".repeat(1500);
  write("start");
  write(body);
  write("\x1b[A\r\x03");
  assert.deepEqual(queued, ["start"]);
  release();
  await tick();
  assert.equal(queued.join(""), "start"+body+"\x1b[A\r\x03");
  assert.ok(queued.every(part=>new TextEncoder().encode(part).length<=4096));
  assert.ok(queued.every(part=> !/^[\uDC00-\uDFFF]|[\uD800-\uDBFF]$/.test(part)));
  assert.deepEqual(errors,[]);
});

test("oversized or NUL input is never partially sent to the native shell",async()=>{
  const queued: string[] = [], errors: unknown[] = [];
  const write = terminalInputQueue(async text=>{queued.push(text);},error=>errors.push(error));
  write("a".repeat(16385));
  write("abc\0def");
  write("ok");
  await tick();
  assert.deepEqual(queued,["ok"]);
  assert.equal(errors.length,2);
});
