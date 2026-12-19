import {useEffect, useRef, useState} from "react";
import {bridge, result} from "./bridge";
import {useI18n} from "./i18n";

export type AgentProvider = {
  id:string;
  label:string;
  available:boolean;
  detail:string;
  supportsDefault:boolean;
  sessionScope?:string|null;
  custom?:boolean;
  baseUrl?:string;
  preferredModel?:string | null;
  manualModel?:boolean;
};
export type AgentEffort="none"|"minimal"|"low"|"medium"|"high"|"xhigh"|"max";
export type AgentModel = {id:string;label:string;reasoningEfforts?:AgentEffort[];supportsFast?:boolean;supportsWorkspaceTools?:boolean};
export type WorkspaceMode="request"|"automatic"|"turbo";
export type WorkspaceGrant={token:string;mode:WorkspaceMode;root:string};
export type WorkspaceChange={id:string;path:string;added:number;removed:number};
export type WorkspaceApproval={id:string;action:string;path:string;preview:{before?:string;after?:string;added?:number;removed?:number}};
export type WorkspaceStatus={pending:WorkspaceApproval|null;changes:WorkspaceChange[]};
export type AgentSkill = {id:string;label:string;description?:string;fromFolder?:boolean};
export type AgentAttachment = {id:string;name:string;size:number;kind:"text";mime:"text/plain"};
export type AgentHistory = {role:"user"|"assistant";text:string};
export type AgentProviderInput = {label:string;baseUrl:string;model:string|null;needsKey:boolean};
export type AgentChatStatus = "running" | "complete" | "cancelled" | "failed";
export type AgentChatSnapshot = {
  chunks:{seq:number;text:string}[];
  next_cursor:number;
  status:AgentChatStatus;
  message?:string;
  has_more?:boolean;
  workspace?:WorkspaceStatus;
};
export type AgentTurn = {
  id:string;
  providerId:string;
  providerLabel:string;
  agentId?:string;
  sessionScope?:string|null;
  modelLabel:string;
  prompt:string;
  response:string;
  status:AgentChatStatus;
  message?:string;
  excluded:boolean;
  clipped?:boolean;
  workspace?:WorkspaceStatus;
  workspaceGrantToken?:string;
};
type ModelChoice = {type:"default"} | {type:"listed"|"manual";id:string};
type LoadState = "idle"|"loading"|"ready"|"failed";
export const AGENT_TEXT_LIMIT=4000;
export const AGENT_SKILL_LIMIT=3;
const TOTAL_LIMIT=32_000, HISTORY_LIMIT=15, TURN_LIMIT=24, OUTPUT_LIMIT=128_000;
const emptyModels:ReadonlyArray<AgentModel>=[];
const explain=(error:unknown)=>(error instanceof Error ? error.message : String(error)).slice(0,3000);

export function canIncludeAgentTurn(turn:AgentTurn) {
  return turn.status==="complete" && !turn.clipped && !!turn.response.trim() && turn.response.length<=AGENT_TEXT_LIMIT;
}
export function buildAgentHistory(turns:readonly AgentTurn[], providerId:string, prompt:string):AgentHistory[] {
  const history:AgentHistory[]=[{role:"user",text:prompt}];
  let length=prompt.length;
  for (let i=turns.length-1;i>=0;i--) {
    const turn=turns[i];
    if (turn.providerId!==providerId || turn.excluded || !canIncludeAgentTurn(turn)) continue;
    const pairLength=turn.prompt.length + turn.response.length;
    if (history.length+2>HISTORY_LIMIT || length+pairLength>TOTAL_LIMIT) break;
    length+=pairLength;
    history.unshift({role:"user",text:turn.prompt},{role:"assistant",text:turn.response});
  }
  return history;
}

export function normalizedAgentEndpoint(raw:string) {
  try {
    const normalized=raw.trim();
    if (!normalized || /[\x00-\x20\x7f?#]/.test(normalized)) return undefined;
    const url=new URL(normalized);
    if (url.username || url.password || url.search || url.hash) return undefined;
    const loopback=["127.0.0.1","[::1]","localhost"].includes(url.hostname);
    return url.protocol==="https:" || (url.protocol==="http:" && loopback)
      ? url.href.replace(/\/$/,"") : undefined;
  } catch { return undefined; }
}

export function useAgentChat(open:boolean, ready:boolean, workspaceRootId?:string) {
  const {t}=useI18n();
  const exposed=ready && typeof window.pywebview?.api?.agent_chat_providers==="function";
  const [providers,setProviders]=useState<AgentProvider[]>([]);
  const [providerId,setProvider]=useState("");
  const [providerStatus,setProviderStatus]=useState<LoadState>("idle");
  const [models,setModels]=useState<Record<string,{state:LoadState;items:AgentModel[];error?:string}>>({});
  const [choices,setChoices]=useState<Record<string,ModelChoice>>({});
  const [effortByModel,setEffortByModel]=useState<Record<string,AgentEffort|undefined>>({});
  const [skills,setSkills]=useState<AgentSkill[]>([]);
  const [agents,setAgents]=useState<AgentSkill[]>([]);
  const [agentId,setAgentId]=useState("");
  const [skillSelection,setSkillSelection]=useState<{providerId:string;ids:string[]}>({providerId:"",ids:[]});
  const selectedSkills=skillSelection.providerId===providerId ? skillSelection.ids : [];
  const [draft,setDraft]=useState("");
  const [fastOptInKey,setFastOptInKey]=useState<string|null>(null);
  const [attachments,setAttachments]=useState<AgentAttachment[]>([]);
  const [turns,setTurns]=useState<AgentTurn[]>([]);
  const [active,setActive]=useState<string | null>(null);
  const [starting,setStarting]=useState(false);
  const [grant,setGrant]=useState<(WorkspaceGrant&{rootId:string;scope:string})|null>(null);
  const [workspaceBusy,setWorkspaceBusy]=useState(false);
  const [workspaceDeciding,setWorkspaceDeciding]=useState(false);
  const [cancelling,setCancelling]=useState(false);
  const [configuring,setConfiguring]=useState(false);
  const [notice,setNotice]=useState("");
  const [streamError,setStreamError]=useState("");
  const cursor=useRef(0);
  const startLock=useRef(false);
  const configLock=useRef(false);
  const cancelLock=useRef(false);
  const providerLoadLock=useRef(false);
  const loadingModels=useRef(new Set<string>());
  const catalogStarted=useRef(false);
  const provider=providers.find(row=>row.id===providerId);
  const modelKey=provider?.id==="chatgpt-plan" ? provider.id+":"+provider.sessionScope : provider?.id;
  const availableModels=modelKey ? models[modelKey]?.items ?? emptyModels : emptyModels;
  const choice=provider ? choices[modelKey!] ?? (provider.preferredModel && provider.manualModel
    ? {type:"manual",id:provider.preferredModel} as const : provider.supportsDefault ? {type:"default"} as const : undefined) : undefined;
  const manual=choice?.type==="manual";
  const model=choice?.type==="default" ? null : choice?.id.trim();
  const exactListed=choice?.type==="listed" && availableModels.some(item=>item.id===model);
  const chosenModel=exactListed?availableModels.find(item=>item.id===model):undefined;
  const reasoningEfforts=chosenModel?.reasoningEfforts??[];
  const effortKey=JSON.stringify([modelKey,model]);
  const supportsFast=!!provider?.available && provider.id==="chatgpt-plan" && provider.sessionScope!=null && chosenModel?.supportsFast===true;
  const fastEnabled=supportsFast && fastOptInKey===effortKey;
  const workspaceAvailable=!!workspaceRootId && provider?.id==="chatgpt-plan" && !!provider.sessionScope &&
    chosenModel?.supportsWorkspaceTools===true && typeof bridge().agent_chat_workspace_enable==="function";
  const grantValid=!!grant && grant.rootId===workspaceRootId && grant.scope===provider?.sessionScope;
  useEffect(()=>{
    if (!grant || grantValid) return;
    setGrant(null);
    const stop=bridge().agent_chat_workspace_disable;
    if (stop) void result(stop()).catch(()=>undefined);
  },[grant,grantValid]);

  const rememberedEffort=effortByModel[effortKey];
  const reasoning=rememberedEffort&&reasoningEfforts.includes(rememberedEffort)?rememberedEffort:undefined;
  function chooseReasoning(value:AgentEffort|undefined) {
    if (!value || reasoningEfforts.includes(value)) setEffortByModel(old=>({...old,[effortKey]:value}));
  }

  const validModel=!!provider && (model===null ? provider.supportsDefault
    : !!model && model.length<=200 && !/[\x00-\x1f\x7f]/.test(model)
      && (exactListed || manual && provider.manualModel===true));
  const running=active!==null || starting;
  function toggleFast() {
    if (!supportsFast || running || configuring || startLock.current) return;
    setFastOptInKey(current=>current===effortKey?null:effortKey);
  }
  function chooseProvider(next:string) {
    if(next!==providerId) setFastOptInKey(null);
    setProvider(next);
  }

  const slash=draft.trimStart().startsWith("/");
  const canRunCommand=exposed && !running && slash;
  const canSend=exposed && !slash && !running && !configuring && !!provider?.available && validModel &&
    !!draft.trim() && draft.length<=AGENT_TEXT_LIMIT && typeof window.pywebview?.api?.agent_chat_start==="function";

  async function refreshProviders(preferred?:string) {
    if (!exposed || providerLoadLock.current) return;
    providerLoadLock.current=true;
    setFastOptInKey(null);
    setProviderStatus("loading");
    try {
      const get=bridge().agent_chat_providers;
      if (!get) return;
      const rows=await result(get());
      setProviders(rows);
      setProvider(previous=>[preferred,previous,rows.find(row=>row.id==="chatgpt-plan"&&row.available)?.id,rows.find(row=>row.available)?.id,rows[0]?.id]
        .find(id=>!!id && rows.some(row=>row.id===id)) ?? "");
      setProviderStatus("ready");
    } catch(error) {
      setProviderStatus("failed");
      setNotice(explain(error));
    } finally {
      providerLoadLock.current=false;
    }
  }
  async function refreshSkills() {
    try {
      const get=bridge().agent_chat_skills;
      const catalog=bridge().agent_chat_local_catalog;
      const [imported,discovered]=await Promise.all([get ? result(get()) : [],catalog ? result(catalog()) : null]);
      const rows=[...discovered?.skills.map(row=>({...row,fromFolder:true})) ?? [],...imported];
      setSkills(rows);
      setAgents(discovered?.agents??[]);
      setAgentId(old=>discovered?.agents.some(row=>row.id===old) ? old : "");
      setSkillSelection(old=>({...old,ids:old.ids.filter(id=>rows.some(row=>row.id===id))}));
    } catch(error) { setNotice(explain(error)); }
  }
  useEffect(()=>{
    if (open && exposed && providerStatus==="idle") void refreshProviders();
    if (open && exposed && !catalogStarted.current) {
      catalogStarted.current=true;
      void refreshSkills();
    }
  },[open,exposed,providerStatus]);

  async function refreshModels() {
    const id=provider?.id,key=modelKey;
    if (!id || !key || !provider?.available || running || loadingModels.current.has(key)) return;
    const get=bridge().agent_chat_models;
    if (!get) return;
    loadingModels.current.add(key);
    setFastOptInKey(null);
    setModels(old=>({...old,[key]:{state:"loading",items:old[key]?.items??[]}}));
    try {
      const rows=await result(id==="chatgpt-plan" ? get(id,provider.sessionScope??null) : get(id));
      const seen=new Set<string>();
      const items=rows.filter(row=>{
        if (!row.id || seen.has(row.id)) return false;
        seen.add(row.id);return true;
      });
      setModels(old=>({...old,[key]:{state:"ready",items}}));
      setChoices(old=>{
        const prior=old[key];
        if (prior && (prior.type!=="listed" || items.some(item=>item.id===prior.id))) return old;
        const next={...old}; delete next[key];
        if (id==="chatgpt-plan" && items.length===1) next[key]={type:"listed",id:items[0].id};
        return next;
      });
    } catch(error) {
      setModels(old=>({...old,[key]:{state:"failed",items:[],error:explain(error)}}));
    } finally { loadingModels.current.delete(key); }
  }
  useEffect(()=>{
    if (open && exposed && modelKey && provider?.id==="chatgpt-plan" && provider.available && !running
          && !models[modelKey]) void refreshModels();
  },[open,exposed,modelKey,provider?.id,provider?.available,models,running]);

  async function configure<T,>(task:()=>Promise<T>) {
    if (running || configLock.current) return;
    configLock.current=true;
    setConfiguring(true);
    setNotice("");
    try { return await task(); }
    catch(error) { setNotice(explain(error)); }
    finally { setConfiguring(false);configLock.current=false; }
  }
  function addAttachments() {
    return configure(async()=>{
      const attach=bridge().agent_chat_attach_files;
      if (!attach) return;
      const rows=await result(attach());
      setAttachments(old=>[...old,...rows.filter(row=>!old.some(item=>item.id===row.id))]);
    });
  }
  function removeAttachment(id:string) {
    return configure(async()=>{
      const remove=bridge().agent_chat_remove_attachment;
      if (remove && await result(remove(id))) setAttachments(old=>old.filter(row=>row.id!==id));
    });
  }
  function addProvider(input:AgentProviderInput) {
    return configure(async()=>{
      const add=bridge().agent_chat_add_provider;
      if (!add) return false;
      const row=await result(add(input.label,input.baseUrl,input.model,input.needsKey));
      if (!row) return false;
      setProviders(old=>[...old.filter(item=>item.id!==row.id),row]);
      setProvider(row.id);
      return true;
    });
  }
  function removeProvider(id=provider?.id) {
    if (!id || !providers.some(row=>row.id===id && row.custom)) return;
    return configure(async()=>{
      const remove=bridge().agent_chat_remove_provider;
      if (!remove || !await result(remove(id))) return false;
      const left=providers.filter(row=>row.id!==id);
      setProviders(left);
      setProvider(current=>current===id ? left.find(row=>row.available)?.id ?? left[0]?.id ?? "" : current);
      return true;
    });
  }
  function importSkill() {
    return configure(async()=>{
      const add=bridge().agent_chat_add_skill;
      if (!add) return;
      const skill=await result(add());
      if (skill) setSkills(old=>[...old.filter(row=>row.id!==skill.id),skill]);
    });
  }
  function removeSkill(id:string) {
    return configure(async()=>{
      const remove=bridge().agent_chat_remove_skill;
      if (!remove || !await result(remove(id))) return;
      setSkills(old=>old.filter(skill=>skill.id!==id));
      setSkillSelection(old=>({...old,ids:old.ids.filter(key=>key!==id)}));
    });
  }
  function toggleSkill(id:string) {
    if (running || !provider || !skills.some(row=>row.id===id)) return;
    const key=provider.id;
    setSkillSelection(previous=>{
      const ids=previous.providerId===key ? previous.ids : [];
      return {providerId:key,ids:ids.includes(id) ? ids.filter(value=>value!==id)
        : ids.length<AGENT_SKILL_LIMIT ? [...ids,id] : ids};
    });
  }
  function chooseModel(next:ModelChoice) {
    if (!modelKey || running) return;
    const picked=next.type==="default"?null:next.id.trim();
    if(next.type!==choice?.type || picked!==model) setFastOptInKey(null);
    setChoices(old=>({...old,[modelKey]:next}));
  }

  function runLocalCommand() {
    const command=draft.trim();
    const input=command.match(/^\/skill\s+(.+)$/iu)?.[1]?.trim().normalize("NFC").toLocaleLowerCase();
    if (!input) {
      setNotice(t(command==="/skill" ? "Use /skill seguido do nome da skill." : "Comando indisponível neste modo."));
      return;
    }
    const matches=skills.filter(row=>row.label.normalize("NFC").toLocaleLowerCase()===input || row.id===input);
    if (matches.length!==1) {
      setNotice(t(matches.length ? "Há mais de uma skill com este nome. Escolha na lista." : "Skill local não encontrada."));
      return;
    }
    chooseSkillCommand(matches[0].id);
  }
  function chooseSkillCommand(id:string) {
    if (running || !skills.some(row=>row.id===id)) return;
    if (!provider || (selectedSkills.length>=AGENT_SKILL_LIMIT && !selectedSkills.includes(id))) {
      setNotice(t("Escolha um provedor e deixe espaço na seleção de skills."));
      return;
    }
    if (!selectedSkills.includes(id)) toggleSkill(id);
    setDraft("");
    setNotice(t("Skill selecionada para o próximo envio."));
  }

  async function setWorkspaceMode(mode:WorkspaceMode|null) {
    if (running || workspaceBusy) return;
    setWorkspaceBusy(true);
    setNotice("");
    try {
      if (!mode) {
        const stop=bridge().agent_chat_workspace_disable;
        if (stop) await result(stop());
        setGrant(null);
        return;
      }
      const enable=bridge().agent_chat_workspace_enable;
      const scope=provider?.sessionScope;
      if (!enable || !workspaceAvailable || !workspaceRootId || !scope || !provider) {
        setNotice(t("Abra uma pasta e escolha um modelo compatível com ferramentas do ChatGPT."));
        return;
      }
      const value=await result(enable(workspaceRootId,provider.id,scope,mode));
      if (value) setGrant({...value,rootId:workspaceRootId,scope});
    } catch(error) {setNotice(explain(error));}
    finally {setWorkspaceBusy(false);}
  }
  async function decideWorkspace(turnId:string,approval:WorkspaceApproval,allow:boolean,hasDirty:boolean) {
    if (workspaceDeciding || !grantValid) return;
    if (allow && approval.action==="update" && hasDirty) {
      setNotice(t("Salve ou descarte as alterações abertas antes de aprovar esta edição."));
      return;
    }
    const decide=bridge().agent_chat_workspace_decide;
    if (!decide) return;
    setWorkspaceDeciding(true);
    try {
      await result(decide(turnId,approval.id,allow));
      setTurns(old=>old.map(turn=>turn.id===turnId && turn.workspace?.pending?.id===approval.id ?
        {...turn,workspace:{...turn.workspace,pending:null}} : turn));
    } catch(error){setNotice(explain(error));}
    finally {setWorkspaceDeciding(false);}
  }
  async function workspaceFile(change:string) {
    const open=bridge().agent_chat_workspace_open_change;
    if (!open || !grant || !grantValid) return;
    try { return await result(open(grant.token,change)); }
    catch(error) {setNotice(explain(error));}
  }

  async function send() {
    if (canRunCommand) {runLocalCommand();return;}
    if (!canSend || !provider || startLock.current || model===undefined) return;
    if (grantValid && !workspaceAvailable) {
      setNotice(t("Desative o acesso ao workspace ou selecione um modelo compatível."));
      return;
    }
    startLock.current=true;
    const prompt=draft, providerLabel=provider.label, providerKey=provider.id;
    const modelLabel=model===null ? t("Padrão do provedor") : (availableModels.find(item=>item.id===model)?.label ?? model);
    const history=buildAgentHistory(turns.filter(turn=>(turn.agentId??"")===agentId && (turn.sessionScope??null)===(provider.sessionScope??null)),providerKey,prompt);
    setNotice("");setStreamError("");setStarting(true);
    try {
      const launch=bridge().agent_chat_start;
      if (!launch) return;
      const started=await result(grantValid && grant && workspaceAvailable
        ? launch(providerKey,model,history,selectedSkills,agentId||null,attachments.map(row=>row.id),provider.sessionScope??null,reasoning??null,fastEnabled?"fast":null,grant.token)
        : providerKey==="chatgpt-plan"
        ? fastEnabled
          ? launch(providerKey,model,history,selectedSkills,agentId||null,attachments.map(row=>row.id),provider.sessionScope??null,reasoning??null,"fast")
          : reasoning
            ? launch(providerKey,model,history,selectedSkills,agentId||null,attachments.map(row=>row.id),provider.sessionScope??null,reasoning)
            : launch(providerKey,model,history,selectedSkills,agentId||null,attachments.map(row=>row.id),provider.sessionScope??null)

        : attachments.length ? launch(providerKey,model,history,selectedSkills,agentId||null,attachments.map(row=>row.id))
        : agentId ? launch(providerKey,model,history,selectedSkills,agentId) : launch(providerKey,model,history,selectedSkills));
      if (started && attachments.length) setAttachments([]);
      if (!started) return;
      const {id}=started;
      cursor.current=0;
      setTurns(old=>[...old.slice(-(TURN_LIMIT-1)),{id,providerId:providerKey,providerLabel,modelLabel,agentId,sessionScope:provider.sessionScope,
        prompt,response:"",status:"running",excluded:attachments.length>0,
        workspaceGrantToken:grantValid?grant?.token:undefined}]);
      setDraft(value=>value===prompt ? "" : value);
      setActive(id);
    } catch(error) { setNotice(explain(error)); }
    finally { setStarting(false);startLock.current=false; }
  }
  async function cancel() {
    if (!active || cancelLock.current) return;
    cancelLock.current=true;
    setCancelling(true);
    try {
      const stop=bridge().agent_chat_cancel;
      if (stop) await result(stop(active));
      setStreamError("");
    } catch(error) { setNotice(explain(error)); }
    finally { cancelLock.current=false;setCancelling(false); }
  }
  useEffect(()=>{
    if (!active || !exposed || streamError) return;
    let live=true,timer=0;
    async function tick() {
      try {
        const poll=bridge().agent_chat_poll;
        if (!poll) throw Error(t("Leitura de respostas indisponível."));
        const data=await result(poll(active!,cursor.current));
        if (!live) return;
        let seen=cursor.current, text="";
        for (const chunk of data.chunks) {
          if (chunk.seq<=seen) continue;
          seen=chunk.seq;text+=chunk.text;
        }
        cursor.current=Math.max(seen,data.next_cursor);
        const done=data.status!=="running" && !data.has_more;
        if (text || done || data.workspace) setTurns(old=>old.map(turn=>{
          if (turn.id!==active) return turn;
          const response=turn.response+text;
          return {...turn,response:response.slice(0,OUTPUT_LIMIT),clipped:turn.clipped||response.length>OUTPUT_LIMIT,
            status:done ? data.status : "running",message:done ? data.message?.slice(0,3000) : undefined,
            workspace:data.workspace ?? turn.workspace};
        }));
        if (done) setActive(null);
        else timer=window.setTimeout(tick,230);
      } catch(error) { if (live) setStreamError(explain(error)); }
    }
    void tick();
    return ()=>{live=false;window.clearTimeout(timer);};
  },[active,exposed,streamError]);

  return {
    exposed,providers,provider,providerStatus,chooseProvider,refreshProviders,
    availableModels,modelStatus:modelKey ? models[modelKey]?.state ?? "idle" : "idle",
    modelError:modelKey ? models[modelKey]?.error : undefined,model,choice,chooseModel,refreshModels,reasoning,reasoningEfforts,chooseReasoning,supportsFast,fastEnabled,toggleFast,
    skills,agents,agentId,chooseAgent:setAgentId,refreshSkills,selectedSkills,toggleSkill,importSkill,removeSkill,chooseSkillCommand,addProvider,removeProvider,configuring,
    attachments,addAttachments,removeAttachment,draft,setDraft,turns,starting,running,active,cancelling,cancel,canSend,canRunCommand,send,
    notice,streamError,retryStream:()=>setStreamError(""),
    workspaceAvailable,workspaceGrant:grantValid?grant:null,workspaceBusy,workspaceDeciding,setWorkspaceMode,decideWorkspace,workspaceFile,
    toggleContext:(id:string)=>setTurns(old=>old.map(turn=>turn.id===id && canIncludeAgentTurn(turn)
      ? {...turn,excluded:!turn.excluded} : turn)),
  };
}
export type AgentChatController = ReturnType<typeof useAgentChat>;
