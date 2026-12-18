import assert from "node:assert/strict";
import test from "node:test";
import {Text} from "@codemirror/state";
import {javascript} from "@codemirror/lang-javascript";
import {python} from "@codemirror/lang-python";
import {json} from "@codemirror/lang-json";
import {xml} from "@codemirror/lang-xml";
import {markdown} from "@codemirror/lang-markdown";
import {activeBracket,visibleStem, indentColumns} from "../src/components/scope-brackets";

const js=javascript({typescript:true,jsx:true}).language.parser;
const select=(source:string,pos:number,parser=js,complete=true)=>
  activeBracket(Text.of(source.split("\n")),parser.parse(source),pos,complete);

test("same indentation does not merge adjacent or nested JS/TS scopes",()=>{
  const ts="function outer(): number {\nif (true) {\nconst one = 1;\n}\nif (true) {\nconst two = 2;\n}\nreturn 0;\n}";
  const a=select(ts,ts.indexOf("one")+1)?.pair,b=select(ts,ts.indexOf("two")+1)?.pair;
  assert.equal(a?.open.start,ts.indexOf("{\nconst one"));
  assert.equal(a?.close.start,ts.indexOf("}\nif"));
  assert.equal(b?.open.start,ts.indexOf("{\nconst two"));
  assert.equal(b?.close.start,ts.indexOf("}\nreturn"));
  assert.notEqual(a?.close.start,b?.close.start);
  assert.equal(select(ts,ts.lastIndexOf("}"))?.pair?.open.start,ts.indexOf("{"));
});

test("regex, comments and raw template text do not create delimiters; interpolation does",()=>{
  const x="const value = \`raw } [ ( \u0024{get(3)} more } ]\`; // }\n const rx = /[{(]/;";
  assert.equal(!!select(x,x.indexOf("raw }")+4),false);
  assert.equal(!!select(x,x.indexOf("// }")+3),false);
  assert.equal(!!select(x,x.indexOf("[{(]/")+1),false);
  const p=select(x,x.indexOf("\u0024{"))?.pair;
  assert.equal(p?.open.start,x.indexOf("\u0024{"));
  assert.equal(p?.open.end,x.indexOf("\u0024{")+2);
  assert.equal(p?.close.start,x.indexOf(")}")+1);
});

test("valid inner callable in an incomplete HTML-like scope is not guessed from text",()=>{
  const bad="const arr = [1, { value: 1 ] };\nfunction todo(){\nhello()\n";
  assert.ok(select(bad,bad.indexOf("["))?.unmatched);
  assert.ok(select(bad,bad.lastIndexOf("{"))?.unmatched);
  assert.equal(!!select(bad,bad.lastIndexOf("{"),js,false),false);
  assert.ok(select(bad,bad.lastIndexOf("("))?.pair);
});

test("JSON and Python give verified pairs; XML, Markdown and plain text never guess",()=>{
  const j='{"a":[1,{"b":2}],"literal":"[ ]"}';
  assert.equal(select(j,j.indexOf("[1"),json().language.parser)?.pair?.close.start,j.indexOf("]"));
  const p='def f():\n    print(f"{x+(3)}")\n    # []\n';
  assert.equal(select(p,p.indexOf("{"),python().language.parser)?.pair?.close.start,p.indexOf("}"));
  const x='<a b="{text}">[value]</a>';
  assert.equal(!!select(x,x.indexOf("["),xml().language.parser),false);
  const m="Normal ([text])";
  assert.equal(!!select(m,m.indexOf("("),markdown().language.parser),false);
  assert.equal(indentColumns("\t \tfoo",4),8);
});

test("viewport continuation has no fake caps, wrapped visual rows stay independent",()=>{
  assert.deepEqual(visibleStem(null,null,true,true,50,380),{top:50,bottom:380,openCap:false,closeCap:false});
  assert.deepEqual(visibleStem(77,null,false,true,50,380),{top:77,bottom:380,openCap:true,closeCap:false});
  assert.deepEqual(visibleStem(null,310,true,false,50,380),{top:50,bottom:310,openCap:false,closeCap:true});
  assert.deepEqual(visibleStem(212,284,false,false,50,380),{top:212,bottom:284,openCap:true,closeCap:true});
  assert.equal(visibleStem(null,310,false,false,50,380),undefined);
});
