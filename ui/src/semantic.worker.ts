import {LocalSemantic} from "./semantic-core";
import type {SemanticRequest} from "./semantic-model";

const engine = new LocalSemantic();
const worker = globalThis as unknown as {
  onmessage: ((event: MessageEvent<{id:number;request:SemanticRequest}>)=>void) | null;
  postMessage(answer: unknown): void;
};
worker.onmessage = ({data}) => {
  try {
    worker.postMessage({id:data.id,ok:true,data:engine.request(data.request)});
  } catch(error) {
    worker.postMessage({id:data.id,ok:false,error:error instanceof Error ? error.message : String(error)});
  }
};
