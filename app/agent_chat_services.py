"""Allowlisted native-only credential and chat surface for the bundled UI."""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import secrets
import threading
from time import monotonic
from urllib.parse import urlsplit
import webbrowser

from agent_chat import ChatHub, valid_model
from chat_config import MAX_SKILL_BYTES, protect_key, safe_name
from chat_catalog import ChatCatalogError
from chat_attachments import ChatAttachments
from chat_workspace import ChatWorkspace, ChatWorkspaceError
from chat_workspace_run import WorkspaceRun
from chat_antigravity import ID as ANTIGRAVITY_ID
from chat_codex import ID as CODEX_ID
from chat_subscription import ID as PLAN_ID
from host_locale import confirm, for_dialog
from preview import open_regular_readonly
from workspace import in_workspace, linklike

class _ResearchAdapter:
    def __init__(self, inner):
        self.inner=inner

    def stream(self, history, model, emit, cancel, **options):
        return self.inner.stream(history, model, emit, cancel, deep_research=True, **options)


class _AdvisorCancel:
    def __init__(self, outer, job, deadline):
        self.outer, self.approved_plan, self.deadline = outer, job, deadline

    def is_set(self):
        return self.outer.is_set() or monotonic() >= self.deadline

    def wait(self, timeout=None):
        left=max(0,self.deadline-monotonic())
        return self.outer.wait(left if timeout is None else min(left,timeout)) or self.is_set()


class _AdvisorAdapter:
    def __init__(self, hub, jobs):
        self.hub, self.jobs = hub, jobs

    def stream(self, history, model, emit, cancel, **options):
        deadline=monotonic()+180
        successes=0
        activity=getattr(emit,"activity",None)
        for index, job in enumerate(self.jobs,1):
            if cancel.is_set():
                raise InterruptedError("Consultas canceladas.")
            title=f"Advisor {index} · {job.provider_label} · {job.model}"
            detail=f"{job.provider_label} · {job.model} · {job.reasoning_effort or 'padrão'}"
            partial=[]
            published=0.0
            def publish(status,phase,response=None):
                if callable(activity):
                    activity(f"advisor-{index}",kind="subagent",title=title,target=job.task[:260],
                             detail=detail,status=status,subagent_task=job.task,
                             subagent_response="".join(partial)[:12000] if response is None else response,
                             subagent_progress=phase)
            def receive(delta):
                nonlocal published
                partial.append(delta)
                now=monotonic()
                if now-published>=0.15:
                    publish("running","responding")
                    published=now
            if monotonic() >= deadline:
                publish("blocked","blocked")
                if not callable(activity):
                    emit(f"### {title}\n\nNão executado: prazo da consulta atingido.\n\n")
                continue
            publish("running","starting")
            try:
                task_cancel=_AdvisorCancel(cancel,job,deadline)
                task_cancel.on_text=receive
                answer=self.hub.run_subagent(job,task_cancel)
            except InterruptedError:
                publish("error","interrupted")
                if cancel.is_set():
                    raise
                if not callable(activity):
                    emit(f"### {title}\n\nConsulta interrompida.\n\n")
            except (ValueError, RuntimeError):
                publish("error","failed")
                if not callable(activity):
                    emit(f"### {title}\n\nConfira a conexão e o catálogo.\n\n")
            else:
                successes+=1
                publish("done","completed",answer)
                if not callable(activity):
                    emit(f"### {title}\n\n{answer}\n\n")
        suffix=" Abra as respostas individuais em Subagentes." if callable(activity) else ""
        emit(f"Consultas concluídas: {successes}/{len(self.jobs)}."+suffix)


class AgentChatServices:
    def _init_agent_chat(self):
        self._agent_hub = None
        self._chat_attachments = ChatAttachments()
        self._agent_init_lock = threading.Lock()
        self._plan_lock=threading.Lock()
        self._plan_drafts={}
        self._workspace_grant_lock = threading.RLock()
        self._workspace_grant = None

    def _close_agent_chat(self):
        self._chat_attachments.clear()
        self._revoke_workspace()
        if self._agent_hub is not None:
            self._agent_hub.close()

    def _chat(self, action):
        d = self._native.dialogs
        if not self._gate():
            return {"ok":False,"error":for_dialog(d,"A interface local ainda não está autorizada.")}
        try:
            # Never hold the editor's global file lock during a network request.
            with self._agent_init_lock:
                if self._agent_hub is None:
                    self._agent_hub = ChatHub()
                hub = self._agent_hub
            return {"ok":True,"data":action(hub,d)}
        except ValueError as e:
            return {"ok":False,"error":for_dialog(d,str(e))}
        except (OSError,RuntimeError,TypeError,ImportError):
            return {"ok":False,"error":for_dialog(d,"Não foi possível concluir a ação do chat.")}

    def agent_chat_providers(self):
        return self._chat(lambda hub,d:hub.providers())

    def agent_chat_models(self,provider,expectedScope=None):
        return self._chat(lambda hub,d:hub.models(provider,expectedScope))

    def agent_chat_usage(self,provider,force=False,expectedScope=None):
        return self._chat(lambda hub,d:hub.usage(provider,expectedScope,bool(force)))

    def agent_chat_attach_files(self):
        return self._chat(lambda hub,d:self._chat_attachments.stage(d.pick_files))

    def agent_chat_attach_workspace_entries(self, entryIds):
        def attach(hub, d):
            if not isinstance(entryIds, list) or not entryIds or len(entryIds) > 10:
                raise ValueError("Escolha arquivos válidos do workspace para anexar.")
            paths = [self._native.entry(eid, "file").path for eid in entryIds]
            return self._chat_attachments.stage(lambda: paths)
        return self._chat(attach)

    def agent_chat_attach_dropped(self, files):
        return self._chat(lambda hub, d: self._chat_attachments.stage_memory(files))

    def agent_chat_remove_attachment(self, id):
        return self._chat(lambda hub,d:self._chat_attachments.remove(id))

    def _sanitize_ui_context(self, raw):
        if not isinstance(raw, dict):
            return [], [], False
        problems = []
        for item in (raw.get("problems") or [])[:60]:
            if not isinstance(item, dict):
                continue
            msg = str(item.get("message") or "").replace("\x00", "").strip()[:500]
            if not msg:
                continue
            row = {
                "severity": str(item.get("severity") or "error")[:16],
                "file": str(item.get("fileLabel") or item.get("file") or "")[:200],
                "message": msg,
            }
            if isinstance(item.get("line"), int):
                row["line"] = item["line"]
            if isinstance(item.get("column"), int):
                row["column"] = item["column"]
            if isinstance(item.get("source"), str) and item["source"]:
                row["source"] = item["source"][:80]
            problems.append(row)
        terminals = []
        for item in (raw.get("terminals") or [])[:8]:
            if not isinstance(item, dict):
                continue
            out = str(item.get("output") or "").replace("\x00", "")
            if len(out) > 8000:
                out = out[-8000:]
            terminals.append({
                "id": str(item.get("id") or "")[:80],
                "label": str(item.get("label") or item.get("profile") or "Terminal")[:120],
                "profile": str(item.get("profile") or "")[:40],
                "running": bool(item.get("running")),
                "exit_code": item.get("exitCode") if isinstance(item.get("exitCode"), int) else None,
                "folder": str(item.get("folder") or "")[:200],
                "output": out,
            })
        return problems, terminals, bool(raw.get("includeInPrompt"))

    @staticmethod
    def _format_workbench_prompt_context(terminals, problems) -> str:
        sections = []
        if problems:
            lines = []
            for p in problems[:35]:
                loc = f":{p['line']}" if "line" in p else ""
                file_ref = f"{p['file']}{loc}" if p.get("file") else "editor"
                lines.append(f"- [{p['severity']}] {file_ref}: {p['message']}")
            sections.append("Problemas atuais na aba Problemas:\n" + "\n".join(lines))
        non_empty = [t for t in terminals if t.get("output", "").strip() or t.get("running")]
        if non_empty:
            tblocks = []
            for t in non_empty[:4]:
                status = "em execução" if t.get("running") else f"código {t.get('exit_code')}"
                tail = (t.get("output") or "").strip()[-3000:]
                tblocks.append(f"Terminal [{t.get('label')}] ({status}):\n{tail}" if tail else f"Terminal [{t.get('label')}] ({status})")
            sections.append("\n\n".join(tblocks))
        if not sections:
            return ""
        return "[Contexto atual do editor — Terminal e Problemas]\n" + "\n\n".join(sections)

    def agent_chat_start(self,provider,model,history,skillIds=None,agentId=None,attachmentIds=None,
                         expectedScope=None,reasoningEffort=None,serviceTier=None,workspaceGrant=None,uiContext=None):
        def start(hub,d):
            attachments=self._chat_attachments.select(attachmentIds if attachmentIds is not None else [])
            extra=uiContext if isinstance(uiContext,dict) else {}
            flow=extra.get("flow")
            if flow not in (None,"plan","apply-plan","research","advisor"):
                raise ValueError("Modo de conversa inválido.")
            if flow=="advisor":
                rows=extra.get("advisorJobs")
                if attachments or workspaceGrant or skillIds or agentId:
                    raise ValueError("Use o Advisor sem anexos, skills ou acesso ao workspace.")
                if not isinstance(rows,list) or not 1<=len(rows)<=4:
                    raise ValueError("Informe de uma a quatro consultas do Advisor.")
                for row in rows:
                    if (not isinstance(row,dict) or set(row)!={"provider","model","effort","task"}
                        or any(not isinstance(row[key],str) or not row[key].strip() or len(row[key])>limit
                               for key,limit in (("provider",96),("model",160),("task",1000)))
                        or (row["effort"] is not None and not isinstance(row["effort"],str))):
                        raise ValueError("Confira provedor, modelo, esforço e texto de cada consulta.")
                parent=hub.plan(provider,model,[{"role":"user","text":"Consulta do Advisor."}],[],None,[],expectedScope,None,None)
                destinations={p["id"]:p.get("sessionScope") for p in hub.providers()
                    if p.get("available") is True and isinstance(p.get("id"),str)}
                jobs=tuple(hub.prepare_subagent(parent,f"Advisor {i}",row["task"],
                    provider=row["provider"],model=row["model"],effort=row["effort"] or "",
                    expected_scope=expectedScope,authorized_providers=destinations)
                    for i,row in enumerate(rows,1))
                manifest="\n\n".join(
                    f"{i}. {job.provider_label} ({job.provider_id}) · {job.model} · {job.reasoning_effort or 'padrão'}\n"
                    f"Destino: {job.destination}\n{job.task}"
                    for i,job in enumerate(jobs,1))
                if not confirm(d,"Autorizar consultas do Advisor",
                    "Enviar somente as tarefas abaixo aos provedores indicados? Histórico, arquivos e permissões do editor não serão compartilhados.",
                    suffix="\n\n"+manifest):
                    return None
                return hub.start(replace(parent,adapter=_AdvisorAdapter(hub,jobs)))
            if flow=="research":
                from chat_research import supports_research
                if provider!=PLAN_ID or not supports_research(provider,model):
                    raise ValueError("Pesquisa profunda nativa não está disponível nesse conector/modelo. Selecione um modelo compatível no ChatGPT · plano.")
                if attachments:
                    raise ValueError("Remova os anexos antes de pesquisar na web. Só a pergunta explícita é enviada para pesquisa.")
                if not isinstance(history,list) or not history or not isinstance(history[-1],dict):
                    raise ValueError("Digite o tema da pesquisa.")
                research_plan=hub.plan(provider,model,[history[-1]],[],None,[],expectedScope,None,None)
                return hub.start(replace(research_plan,adapter=_ResearchAdapter(research_plan.adapter)))
            approved=None
            signature=(provider,expectedScope,model,workspaceGrant)
            if flow=="apply-plan":
                if not workspaceGrant:
                    raise ValueError("Selecione o modo de acesso antes de executar um plano.")
                approval=extra.get("approvedPlanId")
                if not isinstance(approval,str):
                    raise ValueError("Selecione a proposta aprovada.")
                valid_grant=self._active_workspace(workspaceGrant,provider,expectedScope)
                with self._plan_lock:
                    entry=self._plan_drafts.get(approval)
                    if entry is None or monotonic()>entry[2]:
                        raise ValueError("O plano expirou. Gere uma nova proposta.")
                    original_signature, original_prompt, _expires, origin_root = entry
                    # A draft minted with access remains bound to that exact grant.
                    # A draft without access can be upgraded only for a verifiable
                    # account in the same registered workspace and on the same model.
                    same_grant = original_signature == signature
                    approved_later = (
                        original_signature[:3] == signature[:3] and not original_signature[3]
                        and valid_grant.get("mode") != "full_access"
                        and provider == PLAN_ID and isinstance(expectedScope, str) and bool(expectedScope)
                        and origin_root is not None
                        and origin_root == (valid_grant.get("handle"), valid_grant.get("path"))
                    )
                    if not (same_grant or approved_later):
                        raise ValueError("A conta, modelo ou workspace do plano mudou. Gere uma nova proposta com o acesso autorizado.")

                    with hub._lock:
                        previous=hub._turn(approval)
                        if previous.status!="complete" or not previous.chunks:
                            raise ValueError("Espere o plano terminar antes de aprovar.")
                        approved=(original_prompt,"".join(previous.chunks)[:20000])
                    self._plan_drafts.pop(approval,None)
            problems, ui_terminals, include_in_prompt = self._sanitize_ui_context(uiContext)
            def live_terminals():
                mgr = getattr(self, "_sessions", None)
                rows = []
                if mgr is not None and hasattr(mgr, "list_terminal_snapshots"):
                    try:
                        rows = mgr.list_terminal_snapshots()
                    except Exception:
                        rows = []
                if not rows:
                    return ui_terminals
                by_id = {t["id"]: t for t in ui_terminals if t.get("id")}
                merged = []
                for row in rows:
                    ui_match = by_id.get(row.get("id"))
                    if ui_match and not row.get("output") and ui_match.get("output"):
                        row["output"] = ui_match["output"]
                    merged.append(row)
                return merged
            # A deliberate send in the trusted local composer is the consent;
            # the selected destination, model and attachments are visible there.
            plan=hub.plan(provider,model,history,skillIds,agentId,attachments,expectedScope,reasoningEffort,serviceTier)
            if flow=="plan":
                if provider==ANTIGRAVITY_ID:
                    raise ValueError("A execução de rascunho isolado ainda não foi verificada neste conector. Use ChatGPT ou Codex em modo restrito para aprovar um plano no Obscure.")
                original=plan.history[-1]["text"]
                origin_root = None
                if workspaceGrant:
                    self._active_workspace(workspaceGrant,provider,expectedScope)
                elif provider == PLAN_ID and isinstance(expectedScope, str) and expectedScope:
                    # The input is an opaque native handle, never a renderer path.
                    origin_id = extra.get("planWorkspaceId")
                    if origin_id is not None:
                        if not isinstance(origin_id, str) or not origin_id:
                            raise ValueError("Abra uma pasta como raiz do workspace para vincular o plano.")
                        root = self._native.entry(origin_id, "dir")
                        if root.workspace != root.path or root.path not in self._native.roots:
                            raise ValueError("Abra uma pasta como raiz do workspace para vincular o plano.")
                        origin_root = (origin_id, root.path)

                plan.history[-1]["text"]=(original+"\n\nProduza SOMENTE uma proposta em Markdown. Não escreva, remova, execute comandos, faça login ou aplique mudanças. "
                     "Inclua objetivo, arquivos a adicionar, alterar e remover (ou diga nenhum), etapas, riscos, e como testar. "
                     "Distinga fatos verificados de premissas. Aguarde aprovação no app.")
                started=hub.start(plan)
                with self._plan_lock:
                    while len(self._plan_drafts)>=16:
                        del self._plan_drafts[next(iter(self._plan_drafts))]
                    self._plan_drafts[started["id"]]=(signature,original,monotonic()+1200,origin_root)
                for item in attachments:
                    self._chat_attachments.remove(item.id)
                return started
            if approved:
                original,draft=approved
                plan.history[-1]["text"]=(
                    "O usuário aprovou esta proposta. Trabalhe diretamente nos arquivos e no resultado que ele pediu, "
                    "respeitando as permissões existentes. Se o trabalho inclui implementação, documentação, notas, "
                    "checklists ou dados de teste sozinhos não a substituem. Localize primeiro a menor parte relevante do "
                    "código, leia só o necessário, aplique uma alteração funcional cedo e depois faça a validação "
                    "proporcional. Não adie todas as alterações para depois de uma exploração extensa. "
                    "Só indique uma etapa concluída com base em ações verificáveis. Não diga que testes passaram se "
                    "não rodaram. Se só a exploração ou documentação foi concluída ou se um bloqueio impedir a edição, "
                    "diga explicitamente que a implementação ficou pendente, mostre o que realmente mudou e qual é o "
                    "próximo passo, sem declarar a missão concluída. Se for necessário ampliar o escopo, peça nova autorização."
                    "\n\nPedido original:\n"+original+"\n\nPlano aprovado:\n"+draft)
            inject_workbench = include_in_prompt or (provider in (ANTIGRAVITY_ID, CODEX_ID) and workspaceGrant is not None)
            if (inject_workbench and isinstance(plan.history, list) and plan.history
                    and isinstance(plan.history[-1], dict) and plan.history[-1].get("role") == "user"):
                # Append live Terminal/Problems context after hub.plan() so it does not consume MAX_TEXT (4000 chars).
                ctx_block = self._format_workbench_prompt_context(live_terminals(), problems)
                if ctx_block:
                    plan.history[-1]["text"] = f"{plan.history[-1].get('text', '')}\n\n{ctx_block}"
            if workspaceGrant is not None:
                grant = self._active_workspace(workspaceGrant,provider,expectedScope)
                plan.history[-1]["text"] += ("\n\n[Andamento] Se o pedido precisar de várias etapas, use a ferramenta nativa "
                    "de checklist, quando disponível, para publicar suas próprias etapas específicas para esse pedido. "
                    "Você decide quais etapas fazem sentido, quantas são e em que ordem; não use uma sequência padrão "
                    "nem copie um roteiro genérico. Atualize a mesma lista conforme o trabalho real avança, com "
                    "evidência do resultado observado antes de marcar uma etapa concluída. Para pedidos simples, "
                    "responda direto sem checklist. Não invente testes, builds ou edições.")
                check = getattr(plan.adapter,"validate_workspace",None)
                if callable(check):
                    check(plan.model)

                def prepare_subagent(role, task, *, provider="", model="", effort=""):
                    # Only catalogued direct-text connectors may be selected. A second
                    # destination is shown and approved by the workspace runner.
                    approved_destinations={plan.id:expectedScope}
                    if provider and provider!=plan.id:
                        for entry in hub.providers():
                            if entry.get("id")==provider and entry.get("available") is True:
                                approved_destinations[provider]=entry.get("sessionScope")
                                break
                    return hub.prepare_subagent(plan,role,task,provider=provider,model=model,effort=effort,
                        expected_scope=expectedScope,authorized_providers=approved_destinations)

                plan = replace(plan, workspace=WorkspaceRun(
                    grant["broker"], grant["mode"],
                    lambda: self._workspace_still_valid(grant),
                    terminal_reader=live_terminals,
                    problems_reader=lambda: problems,
                    subagent_prepare=prepare_subagent,
                    subagent_runner=hub.run_subagent,
                ))
            started = hub.start(plan)
            for item in attachments:
                self._chat_attachments.remove(item.id)
            return started
        return self._chat(start)

    def _revoke_workspace(self):
        with self._workspace_grant_lock:
            old,self._workspace_grant = self._workspace_grant,None
        if old is not None:
            old["broker"].close()

    def _workspace_still_valid(self, grant):
        try:
            with self._workspace_grant_lock:
                if self._workspace_grant is not grant:
                    return False
                if grant["handle"] is None:
                    return grant["mode"] == "full_access"
                root=self._native.entry(grant["handle"],"dir")
                return root.path==grant["path"] and root.path in self._native.roots and root.workspace==root.path
        except (ValueError,OSError):
            return False

    def _active_workspace(self, token, provider=None, scope=None):
        with self._workspace_grant_lock:
            grant=self._workspace_grant
            if (grant is None or not isinstance(token,str) or token!=grant["token"]
                or (provider is not None and (grant["provider"]!=provider or grant["scope"]!=(scope if provider==PLAN_ID else None)))
                or not self._workspace_still_valid(grant)):
                raise ValueError("O acesso expirou. Autorize novamente o modo de acesso.")
            return grant

    def agent_chat_workspace_enable(self, root_id, provider, expected_scope, mode, confirmed=False):
        def enable(hub,d):
            if mode not in {"request","automatic","turbo","full_access"}:
                raise ValueError("Escolha um modo de acesso válido.")
            hub._provider(provider, expected_scope if provider == PLAN_ID else None)
            if root_id:
                root=self._native.entry(root_id,"dir")
                if root.workspace!=root.path or root.path not in self._native.roots:
                    raise ValueError("Escolha uma pasta aberta como raiz do workspace.")
                target_path=root.path
                target_name=root.path.name or str(root.path)
                handle=root_id
            elif mode == "full_access":
                target_path=Path.home()
                target_name=target_path.name or str(target_path)
                handle=None
            else:
                raise ValueError("Abra uma pasta para usar este modo de acesso ao workspace.")
            broker=ChatWorkspace(target_path, allow_pc=(mode == "full_access"))
            try:
                if provider == PLAN_ID:
                    hub.models(provider, expected_scope, reuse_fresh=True)
                label={"request":"Request View","automatic":"Automático","turbo":"Turbo","full_access":"Full Access"}[mode]
                note={
                    "request":"Todas as ações (leitura, escrita e comandos) pedem aprovação antes de executar.",
                    "automatic":"Leitura e listagem são automáticas; alterações e comandos pedem aprovação.",
                    "turbo":"Leitura, criação e edição nesta pasta são automáticas; exclusões e comandos pedem aprovação.",
                    "full_access":"Acesso total no workspace e no computador: cria, edita, apaga arquivos e executa comandos automaticamente sem pedir aprovação.",
                }[mode]
                if confirmed is not True and not confirm(d,"Autorizar acesso do agente",
                    "Permitir o modo {mode} na pasta {folder}? {details}",
                    folder=target_name,mode=label,details=note):
                    broker.close()
                    return None
                token=secrets.token_urlsafe(24)
                grant={"broker":broker,"token":token,"provider":provider,
                       "scope":expected_scope if provider == PLAN_ID else None,
                       "mode":mode,"handle":handle,"path":target_path}
                with self._workspace_grant_lock:
                    previous,self._workspace_grant=self._workspace_grant,grant
                if previous is not None:
                    previous["broker"].close()
                return {"token":token,"mode":mode,"root":target_name}
            except BaseException:
                broker.close()
                raise
        return self._chat(enable)

    def agent_chat_workspace_disable(self):
        return self._chat(lambda hub,d:self._revoke_workspace())

    def agent_chat_workspace_decide(self,id,approval,allow):
        return self._chat(lambda hub,d:hub.workspace_decide(id,approval,allow))

    def agent_chat_workspace_open_change(self,token,change,root_id=None,rel_path=None):
        def open_change(hub,d):
            base_path=None
            root_handle=None
            try:
                grant=self._active_workspace(token)
                base_path=grant["path"]
                root_handle=grant["handle"]
                if isinstance(change,str) and not change.startswith("ext-"):
                    try:
                        path=grant["broker"].change_path(change)
                        if root_handle is not None and path.is_relative_to(base_path):
                            return self._native.grant(path,base_path,"file",base_path)
                        return self._native.grant(path,path.parent,"file",None)
                    except Exception:
                        pass
            except Exception:
                pass
            if base_path is None and isinstance(root_id,str) and root_id:
                folder=self._native.entry(root_id,"dir")
                base_path=folder.path
                root_handle=folder.path
            if base_path is None:
                raise ValueError("Acesso ao arquivo expirado.")
            candidate_rel=rel_path if isinstance(rel_path,str) and rel_path else None
            if candidate_rel is None and isinstance(token,str):
                with self._workspace_grant_lock:
                    grant=self._workspace_grant
                if grant is not None:
                    for row in grant["broker"].changes() if hasattr(grant["broker"],"changes") else []:
                        if row.get("id")==change:
                            candidate_rel=row.get("path")
                            break
            if not candidate_rel:
                with hub._lock:
                    turns=list(hub._turns.values())
                for turn in reversed(turns):
                    ws=turn.workspace
                    if ws is None:
                        continue
                    for row in ws.snapshot().get("changes") or []:
                        if row.get("id")==change and isinstance(row.get("path"),str):
                            candidate_rel=row["path"]
                            break
                    if candidate_rel:
                        break
            if not candidate_rel:
                raise ValueError("Não foi possível localizar o arquivo alterado.")
            target=(base_path/candidate_rel).resolve(strict=False)
            resolved_base=base_path.resolve(strict=False)
            if not target.is_relative_to(resolved_base) or not target.is_file():
                raise ValueError("O arquivo não está mais disponível nesta pasta.")
            if root_handle is not None:
                return self._native.grant(target,resolved_base,"file",resolved_base)
            return self._native.grant(target,target.parent,"file",None)
        return self._chat(open_change)

    def agent_chat_undo_turn(self, root_id=None, changes=None):
        def _safe_target(resolved_base: Path, raw_path: str) -> Path | None:
            if not isinstance(raw_path, str) or not raw_path or "\x00" in raw_path or len(raw_path) > 400:
                return None
            norm = raw_path.replace("\\", "/")
            if norm.startswith("/") or ":" in norm:
                return None
            parts = norm.split("/")
            if any(not p or p in (".", "..") for p in parts):
                return None
            target = resolved_base.joinpath(*parts)
            anc = target
            while anc != resolved_base and not os.path.lexists(anc):
                anc = anc.parent
            if not in_workspace(anc, resolved_base):
                return None
            try:
                if not target.resolve(strict=False).is_relative_to(resolved_base):
                    return None
            except (OSError, ValueError, RuntimeError):
                return None
            return target

        def _bytes_match(disk_raw: bytes, expected: bytes | None, *, from_text: bool) -> bool:
            if expected is None:
                return False
            if disk_raw == expected:
                return True
            if from_text:
                return disk_raw.replace(b"\r\n", b"\n") == expected.replace(b"\r\n", b"\n")
            return False

        def undo_turn(hub, d):
            if changes is None:
                items = []
            elif isinstance(changes, list):
                items = [row for row in changes[:128] if isinstance(row, dict)]
            else:
                raise ValueError("Dados de conversa inválidos.")
            if not items:
                return {"reverted": [], "conflicts": [], "skipped": []}

            base_path = None
            live_broker = None
            if isinstance(root_id, str) and root_id:
                folder = self._native.entry(root_id, "dir")
                if folder.workspace != folder.path or folder.path not in self._native.roots:
                    raise ValueError("Escolha uma pasta aberta como raiz do workspace.")
                base_path = folder.path
            with self._workspace_grant_lock:
                grant = self._workspace_grant
            if grant is not None and self._workspace_still_valid(grant):
                if base_path is None or grant["path"].resolve(strict=False) == base_path.resolve(strict=False):
                    live_broker = grant["broker"]
                if base_path is None:
                    base_path = grant["path"]

            with hub._lock:
                hub_turns = dict(hub._turns)

            resolved_base = base_path.resolve(strict=False) if base_path is not None else None
            reverted = []
            conflicts = []
            skipped = []

            for row in items:
                cid = row.get("id") if isinstance(row.get("id"), str) else ""
                rel_path = row.get("path") if isinstance(row.get("path"), str) else ""
                turn_id = row.get("turnId") if isinstance(row.get("turnId"), str) else ""
                req_action = row.get("action") if row.get("action") in ("create", "update", "delete") else None

                if live_broker is not None and cid and not cid.startswith("ext-"):
                    try:
                        live_broker.undo(cid)
                        act_name = "deleted" if req_action == "create" else ("recreated" if req_action == "delete" else "restored")
                        reverted.append({"path": rel_path or cid, "action": act_name})
                        continue
                    except ChatWorkspaceError as exc:
                        if exc.code == "changed":
                            conflicts.append({"path": rel_path or cid, "reason": "changed"})
                            continue
                        if exc.code == "rollback":
                            raise
                        # "expired"/"unavailable" falls through to snapshot rollback if available.

                if resolved_base is None:
                    skipped.append({"path": rel_path or cid, "reason": "no_workspace"})
                    continue

                snap = None
                if turn_id and turn_id in hub_turns and hub_turns[turn_id].workspace is not None:
                    ws = hub_turns[turn_id].workspace
                    if hasattr(ws, "undo_snapshot"):
                        snap = ws.undo_snapshot(cid)

                if snap is not None:
                    before_bytes, after_bytes, action, from_text = snap
                else:
                    if row.get("binary") or row.get("truncated"):
                        skipped.append({"path": rel_path, "reason": "truncated" if row.get("truncated") else "binary"})
                        continue
                    raw_before = row.get("before")
                    raw_after = row.get("after")
                    action = req_action or ("create" if raw_before is None else ("delete" if raw_after == "" else "update"))
                    if action == "create":
                        before_bytes = None
                        after_bytes = raw_after.encode("utf-8") if isinstance(raw_after, str) else None
                    elif action == "delete":
                        before_bytes = raw_before.encode("utf-8") if isinstance(raw_before, str) else None
                        after_bytes = None
                    else:
                        before_bytes = raw_before.encode("utf-8") if isinstance(raw_before, str) else None
                        after_bytes = raw_after.encode("utf-8") if isinstance(raw_after, str) else None
                    from_text = True

                target = _safe_target(resolved_base, rel_path)
                if target is None:
                    skipped.append({"path": rel_path, "reason": "unsafe_path"})
                    continue

                if action == "create":
                    if not os.path.lexists(target):
                        reverted.append({"path": rel_path, "action": "already_reverted"})
                        continue
                    if not in_workspace(target, resolved_base) or not target.is_file():
                        skipped.append({"path": rel_path, "reason": "unsafe_path"})
                        continue
                    try:
                        disk_raw = target.read_bytes()
                    except OSError:
                        conflicts.append({"path": rel_path, "reason": "changed"})
                        continue
                    if after_bytes is None or not _bytes_match(disk_raw, after_bytes, from_text=from_text):
                        conflicts.append({"path": rel_path, "reason": "changed"})
                        continue
                    try:
                        target.unlink()
                        parent = target.parent
                        while parent != resolved_base:
                            try:
                                next(parent.iterdir())
                                break
                            except StopIteration:
                                parent.rmdir()
                                parent = parent.parent
                            except OSError:
                                break
                        reverted.append({"path": rel_path, "action": "deleted"})
                    except OSError:
                        conflicts.append({"path": rel_path, "reason": "changed"})
                    continue

                if action == "delete":
                    if before_bytes is None:
                        skipped.append({"path": rel_path, "reason": "missing_snapshot"})
                        continue
                    if os.path.lexists(target):
                        if not in_workspace(target, resolved_base) or not target.is_file():
                            skipped.append({"path": rel_path, "reason": "unsafe_path"})
                            continue
                        try:
                            disk_raw = target.read_bytes()
                        except OSError:
                            conflicts.append({"path": rel_path, "reason": "changed"})
                            continue
                        if _bytes_match(disk_raw, before_bytes, from_text=from_text):
                            reverted.append({"path": rel_path, "action": "already_reverted"})
                        else:
                            conflicts.append({"path": rel_path, "reason": "changed"})
                        continue
                    try:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        if not in_workspace(target.parent, resolved_base):
                            skipped.append({"path": rel_path, "reason": "unsafe_path"})
                            continue
                        target.write_bytes(before_bytes)
                        reverted.append({"path": rel_path, "action": "recreated"})
                    except OSError:
                        conflicts.append({"path": rel_path, "reason": "changed"})
                    continue

                # action == "update"
                if before_bytes is None or after_bytes is None:
                    skipped.append({"path": rel_path, "reason": "missing_snapshot"})
                    continue
                if not os.path.lexists(target) or not target.is_file() or not in_workspace(target, resolved_base):
                    conflicts.append({"path": rel_path, "reason": "changed"})
                    continue
                try:
                    disk_raw = target.read_bytes()
                except OSError:
                    conflicts.append({"path": rel_path, "reason": "changed"})
                    continue
                if _bytes_match(disk_raw, before_bytes, from_text=from_text):
                    reverted.append({"path": rel_path, "action": "already_reverted"})
                    continue
                if not _bytes_match(disk_raw, after_bytes, from_text=from_text):
                    conflicts.append({"path": rel_path, "reason": "changed"})
                    continue
                payload = before_bytes
                if from_text and b"\r\n" in disk_raw and b"\r\n" not in before_bytes:
                    payload = before_bytes.replace(b"\n", b"\r\n")
                try:
                    target.write_bytes(payload)
                    reverted.append({"path": rel_path, "action": "restored"})
                except OSError:
                    conflicts.append({"path": rel_path, "reason": "changed"})

            return {"reverted": reverted, "conflicts": conflicts, "skipped": skipped}

        return self._chat(undo_turn)

    def agent_chat_poll(self,id,after=0):
        return self._chat(lambda hub,d:hub.poll(id,after))

    def agent_chat_cancel(self,id):
        return self._chat(lambda hub,d:hub.cancel(id))

    def agent_chat_plan_status(self):
        return self._chat(lambda hub,d:hub.subscription.status())

    def agent_chat_plan_connect(self,accountId=None):
        def connect(hub,d):
            state = hub.subscription.status()
            if not state["supported"]:
                raise ValueError("Este pacote não oferece login do ChatGPT.")
            if accountId is not None and not any(a["id"] == accountId for a in state["accounts"]):
                raise ValueError("Esta conta do ChatGPT não está cadastrada.")
            if not confirm(d,"Continuar com o ChatGPT",
                           "Abrir o navegador para você entrar no ChatGPT e autorizar o uso do seu plano pelo Obscure?"):
                return None
            return hub._background_request(lambda:hub.subscription.connect(accountId))
        return self._chat(connect)

    def agent_chat_plan_cancel(self):
        return self._chat(lambda hub,d:hub.subscription.cancel())

    def agent_chat_plan_disconnect(self,accountId=None):
        def disconnect(hub,d):
            state = hub.subscription.status()
            if not state["supported"]:
                raise ValueError("Este pacote não oferece login do ChatGPT.")
            if accountId is not None and not any(a["id"] == accountId for a in state["accounts"]):
                raise ValueError("Esta conta do ChatGPT não está cadastrada.")
            if not confirm(d,"Sair do ChatGPT","Desconectar esta conta do ChatGPT no Obscure?"):
                return None
            return hub._background_request(lambda:hub.subscription.disconnect(accountId))
        return self._chat(disconnect)

    def agent_chat_antigravity_status(self):
        return self._chat(lambda hub,d:hub.antigravity.status())

    def agent_chat_antigravity_connect(self):
        def connect(hub,d):
            state = hub.antigravity.status()
            if not state["installed"]:
                raise ValueError("Antigravity CLI (agy) não encontrado. Instale-o primeiro nesta tela.")
            if not confirm(d,"Conectar Antigravity",
                           "Iniciar o conector oficial Antigravity ACP (agy acp) e abrir o login da sua conta se necessário?"):
                return None
            return hub._background_request(hub.antigravity.connect)
        return self._chat(connect)

    def agent_chat_antigravity_cancel(self):
        return self._chat(lambda hub,d:hub.antigravity.cancel_connect())

    def agent_chat_antigravity_disconnect(self):
        def disconnect(hub,d):
            if not confirm(d,"Desconectar Antigravity","Desconectar sua conta Antigravity neste chat?"):
                return None
            return hub._background_request(hub.antigravity.disconnect)
        return self._chat(disconnect)

    def agent_chat_antigravity_install(self):
        def install(hub,d):
            if not confirm(d,"Instalar Antigravity CLI",
                           "Baixar e instalar o Antigravity CLI oficial (agy) a partir de antigravity.google/cli/install.ps1?"):
                return None
            return hub._background_request(hub.antigravity.install_cli)
        return self._chat(install)

    def agent_chat_codex_status(self):
        return self._chat(lambda hub,d:hub.codex.status())

    def agent_chat_codex_connect(self):
        def connect(hub,d):
            state = hub.codex.status()
            if not state["installed"]:
                raise ValueError("Codex CLI (@openai/codex) não encontrado. Instale-o primeiro nesta tela.")
            if not confirm(d,"Conectar Codex",
                           "Iniciar o conector oficial Codex CLI (codex app-server) e abrir o login ChatGPT se necessário?"):
                return None
            return hub._background_request(hub.codex.connect)
        return self._chat(connect)

    def agent_chat_codex_cancel(self):
        return self._chat(lambda hub,d:hub.codex.cancel_connect())

    def agent_chat_codex_disconnect(self):
        def disconnect(hub,d):
            if not confirm(d,"Desconectar Codex","Desconectar sua conta Codex neste chat?"):
                return None
            return hub._background_request(hub.codex.disconnect)
        return self._chat(disconnect)

    def agent_chat_codex_install(self):
        def install(hub,d):
            if not confirm(d,"Instalar Codex CLI",
                           "Instalar o Codex CLI oficial (@openai/codex) globalmente via npm?"):
                return None
            return hub._background_request(hub.codex.install_cli)
        return self._chat(install)

    def agent_chat_add_provider(self,label,base_url,model=None,needs_key=False):
        def add(hub,d):
            from chat_compatible import validate_base_url, validate_model
            if type(needs_key) is not bool:
                raise ValueError("Opção de chave inválida.")
            name=safe_name(label)
            url=validate_base_url(base_url)
            selected=validate_model(model) if model not in (None,"") else None
            if not confirm(d,"Salvar API personalizada",
                           "Salvar {name} com o endereço {url}? Somente mensagens que você enviar serão compartilhadas com esse serviço. A cobrança depende do provedor.",
                           name=name,url=url):
                return None
            protected=None
            if needs_key:
                key=d.pick_ai_api_key()
                if key is None:
                    return None
                protected=protect_key(key)
            return hub.custom_row(hub.config.add_provider(name,url,selected,protected))
        return self._chat(add)

    def agent_chat_remove_provider(self,id):
        def remove(hub,d):
            row=next((x for x in hub.config.read()["providers"] if x["id"]==id),None)
            if row is None:
                return False
            if not confirm(d,"Remover API personalizada","Remover a configuração e a chave de {name} deste perfil?",name=row["label"]):
                return False
            return hub.config.remove("providers",id)
        return self._chat(remove)

    def agent_chat_skills(self):
        return self._chat(lambda hub,d:[{"id":row["id"],"label":row["label"]} for row in hub.config.read()["skills"]])

    def agent_chat_builtin_skills(self):
        from chat_builtin_skills import list_builtin_skills
        return self._chat(lambda hub, d: list_builtin_skills())

    def agent_chat_local_catalog(self):
        def catalog(hub, d):
            try:
                hub.config.ensure_catalog_folders()
                return {"skills":hub.catalog.items("skills"),"agents":hub.catalog.items("agents")}
            except ChatCatalogError:
                raise ValueError("Não foi possível ler o catálogo local do Obscure.") from None
        return self._chat(catalog)

    def agent_chat_add_skill(self):
        def add(hub,d):
            selected=d.pick_files()
            if not selected:
                return None
            if len(selected)!=1 or Path(selected[0]).name.casefold()!="skill.md":
                raise ValueError("Escolha um único arquivo SKILL.md.")
            path=Path(selected[0])
            if not path.is_absolute() or str(path).startswith("\\\\"):
                raise ValueError("Escolha um arquivo local.")
            if linklike(path):
                raise ValueError("Escolha o SKILL.md original, não um link.")
            with open_regular_readonly(path) as (f,size):
                if size>MAX_SKILL_BYTES:
                    raise ValueError("O SKILL.md precisa ter até 64 KiB.")
                raw=f.read(MAX_SKILL_BYTES+1)
            if len(raw)>MAX_SKILL_BYTES:
                raise ValueError("O SKILL.md precisa ter até 64 KiB.")
            try:
                text=raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise ValueError("O SKILL.md precisa estar em UTF-8.") from None
            name=safe_name(path.parent.name or path.name)
            if not confirm(d,"Importar texto de skill",
                           "Salvar o texto de {name} como instruções opcionais do chat? Nenhum script ou arquivo relacionado será executado ou importado.",name=name):
                return None
            return hub.config.add_skill(name,text)
        return self._chat(add)

    def agent_chat_remove_skill(self,id):
        def remove(hub,d):
            row=next((x for x in hub.config.read()["skills"] if x["id"]==id),None)
            if row is None:
                return False
            if not confirm(d,"Remover skill","Remover o texto importado de {name}?",name=row["label"]):
                return False
            return hub.config.remove("skills",id)
        return self._chat(remove)

    def agent_chat_docs(self,query):
        def search(hub,d):
            from chat_mcp import validate_docs_query
            query_text=validate_docs_query(query)
            if not confirm(d,"Buscar na documentação OpenAI",
                           "Enviar esta busca somente ao MCP oficial de documentação da OpenAI (sem histórico nem arquivos)?\n\n{query}",query=query_text):
                return None
            hub.config.set_docs(True)
            return hub.docs(query_text)
        return self._chat(search)

    def agent_chat_docs_status(self):
        return self._chat(lambda hub,d:{"id":"openai-docs","enabled":hub.config.read()["mcp"]["openai-docs"]})

    def agent_chat_forget_docs(self):
        return self._chat(lambda hub,d:hub.config.set_docs(False))

    def agent_chat_sessions_list(self):
        return self._chat(lambda hub,d:{"sessions":hub.sessions.list()})

    def agent_chat_sessions_get(self,id):
        return self._chat(lambda hub,d:{"session":hub.sessions.get(id)})

    def agent_chat_sessions_save(self,session):
        return self._chat(lambda hub,d:{"session":hub.sessions.save(session)})

    def agent_chat_sessions_delete(self,id):
        return self._chat(lambda hub,d:{"deleted":hub.sessions.delete(id)})

    def agent_chat_voice_status(self):
        return self._chat(lambda hub,d:hub.voice.status())

    def agent_chat_voice_settings(self,engine=None,mode=None,speak=None,bargeIn=None):
        return self._chat(lambda hub,d:hub.voice.set_settings(engine=engine,mode=mode,speak=speak,barge_in=bargeIn))

    def agent_chat_voice_start(self,live=False,autoPreparePtBr=False):
        return self._chat(lambda hub,d:hub.voice.start(live=bool(live),auto_prepare_ptbr=bool(autoPreparePtBr)))

    def agent_chat_voice_stop(self,engine=None):
        return self._chat(lambda hub,d:hub.voice.stop_and_transcribe(locale=getattr(d,"locale","pt-BR"),engine=engine))

    def agent_chat_voice_live_turn(self,context=None,flush=False,engine=None):
        return self._chat(lambda hub,d:hub.voice.live_turn(
            locale=getattr(d,"locale","pt-BR"),
            engine=engine,
            context=context if isinstance(context,dict) else None,
            flush=bool(flush),
        ))

    def agent_chat_voice_output_paused(self,paused=False):
        return self._chat(lambda hub,d:hub.voice.set_output_paused(bool(paused)))

    def agent_chat_voice_install_ptbr(self):
        return self._chat(lambda hub,d:hub.voice.install_natural_voice())

    def agent_chat_voice_cancel(self):
        return self._chat(lambda hub,d:hub.voice.cancel())

    def agent_chat_voice_speak(self,text,summarize=False):
        return self._chat(lambda hub,d:hub.voice.speak(text,locale=getattr(d,"locale","pt-BR"),summarize=bool(summarize)))

    def agent_chat_open_external_url(self,url):
        d = self._native.dialogs
        if not self._gate():
            return {"ok":False,"error":for_dialog(d,"A interface local ainda não está autorizada.")}
        try:
            if not isinstance(url,str):
                raise ValueError("Apenas links HTTP ou HTTPS válidos podem ser abertos no navegador.")
            cleaned=url.strip()
            if (not 1<=len(cleaned)<=2048
                    or any(ord(c)<=32 or c in '<>"\'`\\' for c in cleaned)):
                raise ValueError("Apenas links HTTP ou HTTPS válidos podem ser abertos no navegador.")
            parts=urlsplit(cleaned)
            if parts.scheme.lower() not in ("http","https") or not parts.hostname:
                raise ValueError("Apenas links HTTP ou HTTPS válidos podem ser abertos no navegador.")
            webbrowser.open(cleaned, new=2)
            return {"ok":True,"data":True}
        except ValueError as e:
            return {"ok":False,"error":for_dialog(d,str(e))}
        except OSError:
            return {"ok":False,"error":for_dialog(d,"Não foi possível abrir o link no navegador.")}

    def agent_chat_copy_text(self,text):
        d = self._native.dialogs
        if not self._gate():
            return {"ok":False,"error":for_dialog(d,"A interface local ainda não está autorizada.")}
        try:
            from local_clipboard import write_clipboard_text
            return {"ok":True,"data":write_clipboard_text(text)}
        except (ValueError, RuntimeError) as e:
            return {"ok":False,"error":for_dialog(d,str(e))}
