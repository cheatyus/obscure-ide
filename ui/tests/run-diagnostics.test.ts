import assert from "node:assert/strict";
import {test} from "node:test";
import {belongsToRunSource, RunProblemMatcher} from "../src/run-diagnostics.ts";

test("MSVC and MSBuild report an actual warning, no footer duplicate, and global errors",()=>{
  const cpp = new RunProblemMatcher("cpp");
  cpp.push("C:\\Fixture dir\\fixture.cpp(4): warning C41","stdout");
  cpp.push("01: 'unused': unreferenced local variable\r\n","stdout");
  cpp.push("C:\\Fixture dir\\fixture.cpp(4): warning C4101: 'unused': unreferenced local variable\n","stdout");
  assert.equal(cpp.problems.length,1);
  assert.equal(cpp.problems[0].severity,"warning");
  assert.equal(cpp.problems[0].code,"C4101");
  assert.equal(cpp.problems[0].line,4);
  const ms = new RunProblemMatcher("msbuild");
  ms.push("1>C:\\fixture (x64)\\test.cs(8,7,8,8): error CS1002: ; expected [C:\\app.csproj]\nMSBUILD : error MSB1009: Project file does not exist.","stdout");
  ms.finish();
  assert.equal(ms.problems.length,2);
  assert.equal(ms.problems[0].column,7);
  assert.equal(ms.problems[0].message,"; expected");
  assert.equal(ms.problems[1].path,undefined);
  assert.equal(ms.problems[1].code,"MSB1009");
});

test("Python collects incomplete traceback chunks, uses the last frame and syntax caret",()=>{
  const parser = new RunProblemMatcher("python");
  parser.push('Traceback (most recent call last):\n  File "C:\\Python\\lib\\launcher.py", line 44, in run\n', "stderr");
  parser.push("Local application output\n", "stdout");
  parser.push('  File "C:\\Fixture\\broken.py", line 4, in <module>\n    print(\n         ^\nSynta', "stderr");
  assert.equal(parser.problems.length,0);
  parser.push("xError: '(' was never closed", "stderr");
  parser.finish();
  assert.equal(parser.problems.length,1);
  assert.equal(parser.problems[0].path,"C:\\Fixture\\broken.py");
  assert.equal(parser.problems[0].line,4);
  assert.equal(parser.problems[0].column,6);
  assert.match(parser.problems[0].message,/SyntaxError/);
});

test("Rust location blocks, Java caret, Lua and Node text formats",()=>{
  const rust = new RunProblemMatcher("rust");
  rust.push("error[E0425]: cannot find value\n --> src/main.rs:3:4\nerror: could not compile app\n","stderr");
  rust.finish();
  assert.equal(rust.problems.length,1);
  assert.equal(rust.problems[0].path,"src/main.rs");
  assert.equal(rust.problems[0].code,"E0425");
  const java = new RunProblemMatcher("java");
  java.push("C:\\Fixture\\Main.java:4: error: ';' expected\n    return\n          ^\n1 error\n","stderr");
  assert.equal(java.problems[0].column,11);
  const lua = new RunProblemMatcher("lua");
  lua.push("C:\\Tools\\lua54.exe: C:\\Fixture\\sample.lua:4: unexpected symbol near '0'\n","stderr");
  assert.equal(lua.problems[0].path,"C:\\Fixture\\sample.lua");
  const node = new RunProblemMatcher("node");
  node.push("TypeError: not a value\n    at run (file:///C:/Fixture/project%20x/demo.mjs:7:3)\n","stderr");
  assert.equal(node.problems[0].path,"file:///C:/Fixture/project%20x/demo.mjs");
  assert.equal(node.problems[0].column,3);
});

test("no loading from process paths and no stitching after dropped output",()=>{
  const source={absolute:"C:\\Fixture\\project x\\demo.mjs",relative:"src/demo.mjs"};
  assert.ok(belongsToRunSource("file:///C:/Fixture/project%20x/demo.mjs",source));
  assert.ok(belongsToRunSource("C:/FIXTURE/project x/demo.mjs",source));
  assert.ok(belongsToRunSource("src\\demo.mjs",source));
  assert.ok(!belongsToRunSource("C:\\ThirdParty\\demo.mjs",source));
  assert.ok(!belongsToRunSource("demo.mjs",source));
  assert.ok(!belongsToRunSource("https://example.invalid/demo.mjs",source));
  assert.ok(!belongsToRunSource("src/../demo.mjs",source));
  const parser = new RunProblemMatcher("cpp");
  parser.push("bad.cpp:1:4: error: genuinely old partial","stderr");
  parser.breakGap();
  parser.push("string from a later poll\ngood.cpp:2:7: error: recover\n" + ("a".repeat(5000)) + "\n","stderr");
  parser.finish();
  assert.deepEqual(parser.problems.map(row=>row.message),["recover"]);
  const bounded = new RunProblemMatcher("cpp");
  bounded.push(Array.from({length:140},(_,i)=>`good.cpp:${i+1}:1: warning: message ${i}\n`).join(""),"stderr");
  assert.equal(bounded.problems.length,120);
});
