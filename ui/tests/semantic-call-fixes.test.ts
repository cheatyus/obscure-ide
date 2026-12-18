import assert from "node:assert/strict";
import test from "node:test";
import {LocalSemantic} from "../src/semantic-core";
import type {SemanticCallNode,SemanticFix} from "../src/semantic-model";

test("real TS incoming/outgoing calls map to different open tabs",()=>{
  const engine=new LocalSemantic();
  const leaf={id:"leaf",name:"leaf.ts",path:"/fixtures/leaf.ts",text:"export function leaf() { return 1; }\n"};
  const middle={id:"middle",name:"middle.ts",path:"/fixtures/middle.ts",
    text:'import { leaf } from "./leaf";\nexport function center() {return leaf();}\n'};
  const driver={id:"driver",name:"driver.ts",path:"/fixtures/driver.ts",
    text:'import { center } from "./middle";\nexport function start() { return center(); }\n'};
  const result=engine.request({operation:"calls",docs:[leaf,middle,driver],current:middle.id,offset:middle.text.indexOf("center")+2}) as SemanticCallNode[];
  const [node]=result;
  assert.equal(node.symbol,"center");
  assert.ok(node.incoming.some(call=>call.symbol==="start"&&call.item.id===driver.id&&call.sites.some(site=>site.id===driver.id&&site.line===2)));
  assert.ok(node.outgoing.some(call=>call.symbol==="leaf"&&call.item.id===leaf.id&&call.sites.some(site=>site.id===middle.id&&site.line===2)));
  engine.dispose();
});

test("real TS spelling fix at diagnostic returns safe local edits only",()=>{
  const engine=new LocalSemantic();
  const document={id:"fixture",name:"known.cts",path:"/fixtures/known.cts",
    text:"const knownValue = 1;\nexport const result = knownValu;\n"};
  const cursor=document.text.lastIndexOf("knownValu")+2;
  const answer=engine.request({operation:"codeFixes",docs:[document],current:document.id,range:{start:cursor,end:cursor}}) as SemanticFix[];
  const defined=answer.find(fix=>fix.diagnostic.code===2552&&fix.edits.some(edit=>edit.changes.some(change=>change.text==="knownValue")));
  assert.ok(defined,JSON.stringify(answer));
  assert.ok(defined.edits.every(edit=>edit.id===document.id));
  assert.deepEqual(engine.request({operation:"codeFixes",docs:[document],current:document.id,range:{start:0,end:1}}),[]);
  engine.dispose();
});

test("unknown functions and irrelevant fixes are not invented",()=>{
  const engine=new LocalSemantic();
  const document={id:"fixture",name:"single.ts",path:"/fixtures/single.ts",text:"const x = 1;\n"};
  assert.deepEqual(engine.request({operation:"calls",docs:[document],current:document.id,offset:8}),[]);
  assert.deepEqual(engine.request({operation:"codeFixes",docs:[document],current:document.id,range:{start:0,end:10}}),[]);
  engine.dispose();
});
