"""Obscure chat adapter for explicit native Sign in with ChatGPT."""
import os
from pathlib import Path
import threading

from chat_config import _dpapi
from siwc_oidc import SignInError
from siwc_session import PlanSessions
from siwc_store import ProtectedPlanStore
from siwc_transport import PlanTransport

ID = "chatgpt-plan"
ERRORS = {
    "unsupported_service_tier": "O modo rápido não está disponível para este modelo na conta selecionada.",
    "model_catalog_stale": "Atualize a lista de modelos do ChatGPT em Configurações e tente novamente.",
    "model_not_in_catalog": "O modelo selecionado não consta na lista atual da conta do ChatGPT.",
    "access_denied": "O login foi recusado no navegador.",
    "callback_timeout": "O tempo para entrar no ChatGPT acabou. Tente novamente.",
    "cancelled": "Login interrompido.",
    "permission_denied": "O ChatGPT não liberou esta solicitação para a conta ou região atual.",
    "provider_temporarily_unavailable": "O acesso pelo plano está indisponível no momento. Sua conexão foi preservada.",
    "invalid_identity": "O Obscure não conseguiu verificar a conta devolvida pelo ChatGPT. Volte às Configurações e tente novamente.",
    "invalid_credentials": "O navegador retornou, mas o ChatGPT não confirmou credenciais válidas para o Obscure.",
    "refresh_not_available": "A renovação desta sessão do ChatGPT ainda não está disponível. Tente novamente mais tarde.",
    "subscription_sharing_user_not_eligible": "Seu plano, workspace ou política atual não permite usar o ChatGPT no Obscure.",
    "subscription_sharing_invalid_user": "O ChatGPT não conseguiu validar esta sessão. Confira a conexão nas Configurações.",
    "chatpass_v2_scope_not_authorized": "O ChatGPT não autorizou o uso desta função para o Obscure.",
    "chatpass_v2_invalid_authorization_context": "O ChatGPT recusou a autorização para esta conexão.",
    "workspace_tools_unavailable": "Este modelo ou conta nao anuncia ferramentas do workspace.",
    "workspace_tool_invalid": "O provedor retornou uma ferramenta ou argumentos invalidos.",
    "research_unavailable": "Este modelo ou conexão não disponibiliza pesquisa profunda nativa.",
    "research_no_evidence": "A pesquisa não retornou fontes verificáveis. Não foi publicado um dossiê sem evidências.",
    "research_question": "Escreva uma pergunta de pesquisa dentro do limite de tamanho.",
    "research_limit": "A pesquisa atingiu o limite desta consulta antes de montar o dossiê.",
    "research_no_search": "O provedor não confirmou nenhuma busca na web; nenhum dossiê foi apresentado.",
    "research_incomplete": "O provedor não concluiu o dossiê.",
    "research_refused": "O provedor recusou a pesquisa.",
    "research_timeout": "A pesquisa demorou mais do que o limite desta consulta.",
    "workspace_tool_limit": "O assistente chegou ao limite de operacoes desta mensagem.",
    "unsupported_reasoning_effort": "O esforço selecionado não está disponível para esta combinação de modelo e provedor.",
    "sharing_required": "A conta não concedeu permissão para usar o plano no Obscure.",
    "provider_unreachable": "Não foi possível conectar aos servidores do ChatGPT.",
    "plan_store_busy": "Outra janela está atualizando as contas do ChatGPT.",
    "sign_in_required": "Entre com o ChatGPT nas Configurações.",
    "reauth_required": "Entre novamente com o ChatGPT nas Configurações.",
    "account_changed": "A conta ativa do ChatGPT mudou. Tente novamente.",
    "invalid_grant": "Entre novamente com o ChatGPT nas Configurações.",
    "subscription_sharing_usage_limit_exceeded": "A franquia do plano ChatGPT atingiu o limite.",
    "subscription_sharing_usage_unavailable": "O plano não está disponível para este modelo no Obscure.",
    "output_limit": "A resposta excede o limite de tamanho suportado.",
    "bad_input": "A mensagem e o histórico excedem o tamanho aceito pelo plano.",
    "provider_reply_too_large": "A resposta do servidor ultrapassou o limite suportado.",
    "provider_reply_invalid": "O servidor do ChatGPT enviou uma resposta inesperada.",
    "response_incomplete": "A resposta foi interrompida antes de terminar.",
    "provider_error": "Não foi possível concluir a solicitação pelo plano ChatGPT.",
    "timeout": "O provedor demorou para responder.",
}


class SubscriptionError(ValueError):
    def __init__(self, code, message=None):
        self.code = code
        super().__init__(message or ERRORS.get(code, "Não foi possível concluir a conexão com o ChatGPT."))


class SubscriptionAdapter:
    def __init__(self, sessions=None):
        self._sessions = sessions
        self._pending = None
        self._state_lock = threading.Lock()

    @classmethod
    def native(cls, directory=None):
        if os.name != "nt":
            return cls()
        try:
            from jwt.algorithms import has_crypto
            if not has_crypto:
                return cls()
        except ImportError:
            return cls()
        settings = directory if directory is not None else Path.home() / ".obscurecode"
        return cls(PlanSessions(ProtectedPlanStore(settings, dpapi=_dpapi),
                                PlanTransport(), os.startfile))

    def _run(self, fn):
        if self._sessions is None:
            raise SubscriptionError("unavailable", "Este pacote não oferece login do ChatGPT.")
        try:
            return fn()
        except SignInError as error:
            raise SubscriptionError(str(error)) from None
        except TimeoutError:
            raise SubscriptionError("timeout") from None
        except (ValueError, OSError, RuntimeError):
            raise SubscriptionError("provider_error") from None

    def status(self):
        with self._state_lock:
            connecting = self._pending is not None
        if self._sessions is None:
            return {"supported":False, "active":None, "accounts":[], "connecting":False}
        return {"supported":True, **self._run(self._sessions.status), "connecting":connecting}

    def probe(self):
        # Local state only. No browser, OAuth or remote request from a probe.
        try:
            state = self.status()
        except SubscriptionError:
            return {"available":False}
        return {"available":any(a["id"] == state["active"] and a["connected"] for a in state["accounts"])}

    def connect(self, account_id=None):
        with self._state_lock:
            if self._pending is not None:
                raise SubscriptionError("busy", "Já existe um login do ChatGPT em andamento.")
            cancel = self._pending = threading.Event()
        try:
            self._run(lambda: self._sessions.connect(account_id, cancel))
        finally:
            with self._state_lock:
                self._pending = None
        return self.status()

    def cancel(self):
        with self._state_lock:
            if self._pending is None:
                return False
            self._pending.set()
            return True

    def disconnect(self, account_id=None):
        with self._state_lock:
            if self._pending is not None:
                raise SubscriptionError("busy", "Cancele o login antes de sair da conta.")
        result = self._run(lambda: self._sessions.disconnect(account_id))
        return {"supported":True, **result, "connecting":False}

    def bound(self, expected_scope=None):
        state = self.status()
        active = state["active"]
        if not any(a["id"] == active and a["connected"] for a in state["accounts"]):
            raise SubscriptionError("sign_in_required")
        if expected_scope is not None and expected_scope != active:
            raise SubscriptionError("account_changed")
        return _BoundSubscription(self, active)

    def models(self, cancel, account_id=None):
        if cancel.is_set():
            raise SubscriptionError("cancelled")
        return self._run(lambda: self._sessions.models(account_id))

    def validate_options(self, model, account_id=None, *, reasoning_effort=None, service_tier=None):
        return self._run(lambda: self._sessions.validate_options(
            model, account_id, reasoning_effort=reasoning_effort, service_tier=service_tier))

    def validate_catalog_model(self, model, account_id=None, *, reasoning_effort=None):
        return self._run(lambda: self._sessions.validate_catalog_model(
            model, account_id, reasoning_effort=reasoning_effort))

    def validate_workspace(self, model, account_id=None):
        return self._run(lambda: self._sessions.validate_workspace(model, account_id))

    def usage(self, account_id=None, *, force: bool = False):
        if self._sessions is None:
            return {"supported": False, "provider": ID, "planType": None,
                    "groups": [], "windows": [], "reason": "unsupported"}
        return self._run(lambda: self._sessions.usage(account_id))

    def stream(self, history, model, emit, cancel, account_id=None, *, reasoning_effort=None, service_tier=None,
               workspace_handler=None, deep_research=False, catalog_required=False):
        turns = [{"role": row["role"], "content": row["text"]} for row in history]
        options = {}
        if reasoning_effort is not None:
            options["reasoning_effort"] = reasoning_effort
        if service_tier is not None:
            options["service_tier"] = service_tier
        if workspace_handler is not None:
            options["workspace_handler"] = workspace_handler
        if deep_research:
            options["deep_research"] = True
        if catalog_required:
            options["catalog_required"] = True
        return self._run(lambda: self._sessions.stream(model, turns, emit, cancel, account_id, **options))



class _BoundSubscription:
    """Do not retarget prepared chat requests after an account switch."""
    def __init__(self, adapter, account_id):
        self._adapter = adapter
        self._account_id = account_id

    def models(self, cancel):
        return self._adapter.models(cancel, self._account_id)

    def validate_options(self, model, *, reasoning_effort=None, service_tier=None):
        return self._adapter.validate_options(model, self._account_id,
                                              reasoning_effort=reasoning_effort, service_tier=service_tier)

    def validate_catalog_model(self, model, *, reasoning_effort=None):
        return self._adapter.validate_catalog_model(
            model, self._account_id, reasoning_effort=reasoning_effort)

    def validate_workspace(self, model):
        return self._adapter.validate_workspace(model, self._account_id)

    def usage(self, *, force: bool = False):
        return self._adapter.usage(self._account_id, force=force)

    def stream(self, history, model, emit, cancel, *, reasoning_effort=None, service_tier=None, workspace_handler=None, deep_research=False,
               catalog_required=False):
        options = {"reasoning_effort": reasoning_effort, "service_tier": service_tier}
        if workspace_handler is not None:
            options["workspace_handler"] = workspace_handler
        if deep_research:
            options["deep_research"] = True
        if catalog_required:
            options["catalog_required"] = True
        return self._adapter.stream(history, model, emit, cancel, self._account_id, **options)
