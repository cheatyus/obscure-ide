import assert from "node:assert/strict";
import { buildAgentHistory, CHAT_HISTORY_BYTES, historyTextBytes } from "../src/chat-context.ts";

const current={providerId:"chatgpt-plan",sessionScope:"synthetic-account-a",workspaceId:"synthetic-workspace-a"};
const turn=(prompt,response,fields={})=>({
  ...current,prompt,response,status:"complete",excluded:false,agentId:"local-agent-a",...fields,
});
const old=turn("A cor do codinome Neblina para o painel do projeto é índigo #49308c.","Registrado: cor índigo #49308c.");
const transcript=[
  old,
  ...Array.from({length:39},(_,n)=>turn("Tarefa da lista "+n,"Resposta original da tarefa "+n)),
  turn("Conserte o botão de salvar","Ajustado no arquivo settings.ts",{agentId:"local-agent-b"}),
  turn("Neblina de outra conta","SEGREDO OUTRA CONTA",{sessionScope:"synthetic-account-b"}),
  turn("Neblina de outro provedor","SEGREDO OUTRO PROVEDOR",{providerId:"openai"}),
  turn("Neblina de outro workspace","SEGREDO OUTRO WORKSPACE",{workspaceId:"synthetic-workspace-b"}),
  turn("Neblina em sessão antiga sem escopo","SEGREDO LEGADO",{workspaceId:undefined}),
  turn("Neblina ignorada explicitamente","SEGREDO EXCLUÍDO",{excluded:true}),
  turn("Neblina que falhou","SEGREDO FALHA",{status:"failed"}),
];
const before=JSON.stringify(transcript);
Object.freeze(transcript);
for(const row of transcript) Object.freeze(row);

const next="Qual era a cor do codinome Neblina?";
const history=buildAgentHistory(transcript,current,next);
assert.deepEqual(history,buildAgentHistory(transcript,current,next),"determinístico");
assert.equal(history.at(-1).text,next);
assert.ok(history.some(row=>row.text.includes("#49308c")),"recupera fato anterior a 24 turnos");
assert.ok(history.some(row=>row.text.includes("settings.ts")),"mistura agentes locais somente no mesmo escopo");
assert.ok(!history.some(row=>row.text.includes("SEGREDO")),"não mistura outro escopo e respeita exclusão");
assert.equal(JSON.stringify(transcript),before,"não toca no transcript original");
assert.equal(old.prompt,"A cor do codinome Neblina para o painel do projeto é índigo #49308c.");
assert.deepEqual(buildAgentHistory([],current,next),[{role:"user",text:next}],"chat novo sem contexto de outro chat");
assert.deepEqual(buildAgentHistory(transcript,{...current,sessionScope:null},next),[{role:"user",text:next}]);
assert.deepEqual(buildAgentHistory([turn("fato","resposta",{providerId:"codex",sessionScope:null})],{...current,providerId:"codex",sessionScope:null},next),[{role:"user",text:next}]);

const huge=Array.from({length:60},(_,n)=>turn("Configuração de código "+n,"🐱".repeat(14_000)));
const large=buildAgentHistory(huge,current,"🧩".repeat(9_000));
assert.ok(large.length<=15 && large.length%2===1);
assert.ok(large.reduce((sum,row)=>sum+historyTextBytes(row.text),0)<=CHAT_HISTORY_BYTES);
assert.ok(large.every((row,i)=>row.role===(i%2?"assistant":"user")&&row.text.length<=32_000&&row.text.trim()));
assert.ok(large.every(row=>!/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/.test(row.text)),"não corta pares UTF-16");
assert.equal(huge[0].response.length,28_000);
console.log("PASS: early fact after 40+ turns, same-chat agent switch, strict scope, UTF-8 limits, unchanged originals");
