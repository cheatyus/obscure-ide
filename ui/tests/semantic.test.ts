/** Bundle this fixture with esbuild for Node; it does not start or evaluate user code. */
import assert from "node:assert/strict";
import test from "node:test";
import {LocalSemantic} from "../src/semantic-core";
import type {SemanticDoc, SemanticEdits, SemanticLocation, SemanticRefactor} from "../src/semantic-model";

const doc=(id:string,name:string,text:string,path="/fixture/"+name):SemanticDoc=>({id,name,path,text});
const apply=(value:string, changes:SemanticEdits["changes"]) =>
  changes.slice().reverse().reduce((s,x)=>s.slice(0,x.start)+x.text+s.slice(x.end),value);

test("definition and references follow relative imports across open TS tabs",()=>{
  const service=new LocalSemantic();
  const authored=doc("a","lib.ts","export function greet(name: string) { return name }\n");
  const consuming=doc("b","main.ts",'import { greet } from "./lib";\nconsole.log(greet("world"));\n');
  const docs=[authored,consuming], offset=consuming.text.lastIndexOf("greet")+2;
  const definition=service.request({operation:"definition",docs,current:"b",offset}) as SemanticLocation[];
  assert.ok(definition.some(hit=>hit.id==="a" && hit.start===authored.text.indexOf("greet")));
  const references=service.request({operation:"references",docs,current:"b",offset}) as SemanticLocation[];
  assert.ok(references.some(hit=>hit.id==="b" && hit.line===2 && hit.column>1));
  assert.ok(references.some(hit=>hit.id==="a"));
  assert.equal(service.request({operation:"definition",docs:[consuming],current:"b",offset})
    .some(hit=>hit.id==="a"),false,"removed tabs cannot leave stale definitions");
  service.dispose();
});

test("rename returns symbol edits and preserves strings and comments",()=>{
  const service=new LocalSemantic();
  const a=doc("a","lib.ts",'export const item = 42;\n// item unchanged\n');
  const b=doc("b","main.ts",'import { item } from "./lib";\nconsole.log("item",item);\n');
  const docs=[a,b], offset=a.text.indexOf("item")+1;
  const edits=service.request({operation:"rename",docs,current:"a",offset,newName:"value"}) as SemanticEdits[];
  const one=edits.find(x=>x.id==="a"),two=edits.find(x=>x.id==="b");
  assert.ok(one && two);
  assert.equal(apply(a.text,one.changes),'export const value = 42;\n// item unchanged\n');
  assert.equal(apply(b.text,two.changes),'import { value } from "./lib";\nconsole.log("item",value);\n');
  assert.throws(()=>service.request({operation:"rename",docs,current:"a",offset,newName:"function"}),/reservada/);
  service.dispose();
});

test("format uses real formatter and configurable indentation",()=>{
  const service=new LocalSemantic();
  const input=doc("fmt","data.ts","function f(x:number){\nconst a={b:1,c:2};\nreturn a;\n}\n");
  const formatted=service.request({operation:"format",docs:[input],current:"fmt",options:{tabSize:4,insertSpaces:true}}) as SemanticEdits[];
  assert.match(apply(input.text,formatted[0].changes),/\n {4}const a = \{ b: 1, c: 2 \}/);
  service.dispose();
});

test("actual inline refactor returns reviewable edits, not file operations",()=>{
  const service=new LocalSemantic();
  const input=doc("ref","words.ts",'declare const name: string;\nconst message = "Hello " + name;\n');
  const range={start:input.text.indexOf('"Hello "'),end:input.text.lastIndexOf(";")};
  const docs=[input];
  const choices=service.request({operation:"refactors",docs,current:input.id,range}) as SemanticRefactor[];
  const option=choices.find(item=>/template string/i.test(item.label));
  assert.ok(option,JSON.stringify(choices));
  const changes=service.request({operation:"refactor",docs,current:input.id,range,...option}) as SemanticEdits[];
  assert.match(apply(input.text,changes[0].changes),/Hello \$\{name\}/);
  assert.throws(()=>service.request({operation:"refactor",docs,current:input.id,range,refactor:"invented",action:"invented"}),/não está disponível/);
  service.dispose();
});

test("scope rejects binary/non-JS and caps analysis",()=>{
  const service=new LocalSemantic();
  assert.throws(()=>service.request({operation:"format",docs:[doc("x","a.py","print(1)")],current:"x"}),/JavaScript e TypeScript/);
  assert.throws(()=>service.request({operation:"format",docs:[doc("x","big.ts","0".repeat(300001))],current:"x"}),/grande demais/);
  service.dispose();
});


test("type definition uses the resolved type, not a textual name match",()=>{
  const service=new LocalSemantic();
  const types=doc("types","types.ts","export interface Person { name:string }");
  const script=doc("script","script.ts",'import type { Person } from "./types";\nconst subject: Person = {name:"Eva"};\nsubject.name;\n');
  const result=service.request({operation:"typeDefinition",docs:[types,script],
    current:script.id,offset:script.text.lastIndexOf("subject")+2}) as SemanticLocation[];
  assert.ok(result.some(row=>row.id==="types"&&row.start===types.text.indexOf("Person")));
  service.dispose();
});
