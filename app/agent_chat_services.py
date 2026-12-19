"""Allowlisted native-only credential and chat surface for the bundled UI."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import secrets
import threading

from agent_chat import ChatHub, valid_model
from chat_config import MAX_SKILL_BYTES, protect_key, safe_name
from chat_catalog import ChatCatalogError
from chat_attachments import ChatAttachments
from chat_workspace import ChatWorkspace
from chat_workspace_run import WorkspaceRun
from chat_subscription import ID as PLAN_ID
from host_locale import confirm, for_dialog
from preview import open_regular_readonly
from workspace import linklike


class AgentChatServices:
    def _init_agent_chat(self):
        self._agent_hub = None
        self._chat_attachments = ChatAttachments()
        self._agent_init_lock = threading.Lock()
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

    def agent_chat_attach_files(self):
        return self._chat(lambda hub,d:self._chat_attachments.stage(d.pick_files))

    def agent_chat_remove_attachment(self, id):
        return self._chat(lambda hub,d:self._chat_attachments.remove(id))

    def agent_chat_start(self,provider,model,history,skillIds=None,agentId=None,attachmentIds=None,
                         expectedScope=None,reasoningEffort=None,serviceTier=None,workspaceGrant=None):
        def start(hub,d):
            attachments=self._chat_attachments.select(attachmentIds if attachmentIds is not None else [])
            # A deliberate send in the trusted local composer is the consent;
            # the selected destination, model and attachments are visible there.
            plan=hub.plan(provider,model,history,skillIds,agentId,attachments,expectedScope,reasoningEffort,serviceTier)
            if workspaceGrant is not None:
                grant = self._active_workspace(workspaceGrant,provider,expectedScope)
                if not any(row.get("id")==plan.model and row.get("supportsWorkspaceTools") is True
                           for row in grant["models"]):
                    raise ValueError("Este modelo não anunciou suporte a ferramentas do workspace.")
                check = getattr(plan.adapter,"validate_workspace",None)
                if callable(check):
                    check(plan.model)
                plan = replace(plan, workspace=WorkspaceRun(grant["broker"],grant["mode"],
                    lambda: self._workspace_still_valid(grant)))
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
                root=self._native.entry(grant["handle"],"dir")
                return root.path==grant["path"] and root.path in self._native.roots and root.workspace==root.path
        except (ValueError,OSError):
            return False

    def _active_workspace(self, token, provider=None, scope=None):
        with self._workspace_grant_lock:
            grant=self._workspace_grant
            if (grant is None or not isinstance(token,str) or token!=grant["token"]
                or (provider is not None and (grant["provider"]!=provider or grant["scope"]!=scope))
                or not self._workspace_still_valid(grant)):
                raise ValueError("O acesso expirou. Autorize novamente uma pasta aberta.")
            return grant

    def agent_chat_workspace_enable(self, root_id, provider, expected_scope, mode):
        def enable(hub,d):
            if (provider!=PLAN_ID or not isinstance(expected_scope,str) or not expected_scope
                    or mode not in {"request","automatic","turbo"}):
                raise ValueError("Escolha uma conexão ChatGPT e um modo válido.")
            root=self._native.entry(root_id,"dir")
            if root.workspace!=root.path or root.path not in self._native.roots:
                raise ValueError("Escolha uma pasta aberta como raiz do workspace.")
            broker=ChatWorkspace(root.path)
            try:
                models=hub.models(provider,expected_scope)
                if not any(row.get("supportsWorkspaceTools") is True for row in models):
                    raise ValueError("A conexão não informou modelos com ferramentas do workspace.")
                label={"request":"Request View","automatic":"Automático","turbo":"Turbo restrito"}[mode]
                note={"request":"As operações pedem aprovação.","automatic":"Consultas elegíveis são automáticas; edições pedem aprovação.",
                      "turbo":"Consultas e criação de novos arquivos elegíveis são automáticas; edições existentes pedem aprovação."}[mode]
                if not confirm(d,"Autorizar acesso ao workspace",
                    "Permitir que o ChatGPT trabalhe só na pasta {folder}, em modo {mode}? Conteúdo de arquivos lidos poderá ser enviado para esta conta. {details} Não há acesso irrestrito nem execução de shell livre.",
                    folder=root.path.name,mode=label,details=note):
                    broker.close()
                    return None
                token=secrets.token_urlsafe(24)
                grant={"broker":broker,"token":token,"provider":provider,"scope":expected_scope,
                       "mode":mode,"models":models,"handle":root_id,"path":root.path}
                with self._workspace_grant_lock:
                    previous,self._workspace_grant=self._workspace_grant,grant
                if previous is not None:
                    previous["broker"].close()
                return {"token":token,"mode":mode,"root":root.path.name}
            except BaseException:
                broker.close()
                raise
        return self._chat(enable)

    def agent_chat_workspace_disable(self):
        return self._chat(lambda hub,d:self._revoke_workspace())

    def agent_chat_workspace_decide(self,id,approval,allow):
        return self._chat(lambda hub,d:hub.workspace_decide(id,approval,allow))

    def agent_chat_workspace_open_change(self,token,change):
        def open_change(hub,d):
            grant=self._active_workspace(token)
            path=grant["broker"].change_path(change)
            return self._native.grant(path,grant["path"],"file",grant["path"])
        return self._chat(open_change)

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
                    raise ValueError("O SKILL.md precisa ter até 8 KiB.")
                raw=f.read(MAX_SKILL_BYTES+1)
            if len(raw)>MAX_SKILL_BYTES:
                raise ValueError("O SKILL.md precisa ter até 8 KiB.")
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
