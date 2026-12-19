import {LocalSemantic} from "./semantic-core";
import type {SemanticRequest} from "./semantic-model";

type Message = {kind:"initialize"; messages?: Record<string,string>} | {kind?:undefined; id:number; request:SemanticRequest};
let engine: LocalSemantic | undefined;
const worker = globalThis as unknown as {
  onmessage: ((event: MessageEvent<Message>)=>void) | null;
  postMessage(answer: unknown): void;
};
worker.onmessage = ({data}) => {
  if (data.kind === "initialize") {
    engine ??= new LocalSemantic(data.messages);
    return;
  }
  try {
    engine ??= new LocalSemantic();
    worker.postMessage({id:data.id,ok:true,data:engine.request(data.request)});
  } catch(error) {
    worker.postMessage({id:data.id,ok:false,error:error instanceof Error ? error.message : String(error)});
  }
};
