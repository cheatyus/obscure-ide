"""Local, user-owned settings for chat providers and explicitly imported skills."""
from __future__ import annotations

import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

from workspace import linklike

CAP = 2 * 1024 * 1024
MAX_PROVIDERS = 24
MAX_SKILLS = 24
MAX_SKILL_BYTES = 64 * 1024
RECORD_ID = re.compile(r"(?:api|skill)-[0-9a-f]{24}\Z")


def config_directory():
    return Path.home() / ".obscurecode"


def safe_name(value, cap=64):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= cap or not value.isprintable():
        raise ValueError("Use um nome válido e curto.")
    return value.strip()


def _not_link(path):
    try:
        if linklike(path):
            raise ValueError("A configuração do chat não pode estar em link ou junção.")
    except FileNotFoundError:
        pass


def _default():
    return {
        "version": 1,
        "providers": [],
        "skills": [],
        "mcp": {"openai-docs": False},
        "antigravity": {"connected": False},
        "codex": {"connected": False},
        "voice": {"engine": "antigravity", "mode": "conversation", "speak": True, "bargeIn": False},
    }


def _provider(row):
    if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not RECORD_ID.fullmatch(row["id"]) or not row["id"].startswith("api-"):
        raise ValueError("Registro de API inválido.")
    from chat_compatible import validate_base_url, validate_model
    label = safe_name(row.get("label"))
    url = validate_base_url(row.get("base_url"))
    model = row.get("preferred_model")
    if model is not None:
        model = validate_model(model)
    protected = row.get("protected_key")
    if protected is not None and (not isinstance(protected, str) or not protected.startswith("dpapi:") or len(protected)>8000):
        raise ValueError("A chave salva deve estar protegida pelo Windows.")
    return {"id":row["id"], "label":label, "base_url":url, "preferred_model":model, "protected_key":protected}


def _skill(row):
    if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not RECORD_ID.fullmatch(row["id"]) or not row["id"].startswith("skill-"):
        raise ValueError("Registro de skill inválido.")
    label = safe_name(row.get("label"))
    text = row.get("text")
    if not isinstance(text,str) or not text.strip() or "\0" in text or len(text.encode("utf-8"))>MAX_SKILL_BYTES:
        raise ValueError("O SKILL.md precisa ser texto UTF-8 de até 64 KiB.")
    return {"id":row["id"],"label":label,"text":text}


def _valid(value):
    if not isinstance(value, dict) or value.get("version") != 1:
        raise ValueError("Formato de configuração do chat não reconhecido.")
    entries, skills, mcp = (value.get(k) for k in ("providers", "skills", "mcp"))
    ag = value.get("antigravity", {})
    codex = value.get("codex", {})
    voice = value.get("voice", {})
    if not isinstance(entries, list) or len(entries) > MAX_PROVIDERS or not isinstance(skills, list) or len(skills) > MAX_SKILLS or not isinstance(mcp, dict) or not isinstance(ag, dict) or not isinstance(codex, dict) or not isinstance(voice, dict):
        raise ValueError("A configuração do chat excede os limites.")
    p, s = [_provider(row) for row in entries], [_skill(row) for row in skills]
    if len({i["id"] for i in p+s})!=len(p+s):
        raise ValueError("Há IDs repetidos na configuração do chat.")
    v_engine = voice.get("engine", "antigravity")
    if v_engine not in ("antigravity", "codex"):
        v_engine = "antigravity"
    v_mode = voice.get("mode", "conversation")
    if v_mode not in ("conversation", "dictation"):
        v_mode = "conversation"
    v_speak = voice.get("speak", True) is True
    v_barge = voice.get("bargeIn", False) is True
    return {
        "version": 1,
        "providers": p,
        "skills": s,
        "mcp": {"openai-docs": mcp.get("openai-docs") is True},
        "antigravity": {"connected": ag.get("connected") is True},
        "codex": {"connected": codex.get("connected") is True},
        "voice": {"engine": v_engine, "mode": v_mode, "speak": v_speak, "bargeIn": v_barge},
    }


class ChatConfig:
    def __init__(self, directory=None):
        self.directory = Path(directory) if directory else config_directory()
        self.path = self.directory / "chat.json"
        self._legacy = Path.home() / ".config" / "obscure" if directory is None else None

    def _check(self):
        _not_link(self.directory.parent)
        _not_link(self.directory)
        _not_link(self.path)

    def read(self):
        self._check()
        try:
            with self.path.open("rb") as stream:
                raw = stream.read(CAP+1)
        except FileNotFoundError:
            # Preserve existing user-owned data without moving or deleting it.
            # The first explicit settings save writes the validated data to the new profile.
            return ChatConfig(self._legacy).read() if self._legacy is not None else _default()
        if len(raw)>CAP:
            raise ValueError("A configuração do chat excede os limites.")
        try:
            return _valid(json.loads(raw))
        except (ValueError, UnicodeError, RecursionError):
            raise ValueError("A configuração do chat está inválida. Nenhuma alteração foi gravada.") from None

    def ensure_catalog_folders(self):
        self._check()
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        self._check()
        for name in ("skills", "agents"):
            path = self.directory / name
            _not_link(path)
            path.mkdir(mode=0o700, exist_ok=True)
            _not_link(path)

    @contextmanager
    def _locked(self):
        self._check()
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        self._check()
        path = self.directory / "chat.lock"
        _not_link(path)
        with os.fdopen(os.open(path,os.O_RDWR|os.O_CREAT | getattr(os,"O_NOFOLLOW",0),0o600),"r+b") as handle:
            if handle.seek(0,os.SEEK_END)==0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_LOCK,1)
                try:
                    yield
                finally:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(handle,fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(handle,fcntl.LOCK_UN)

    def _update(self, edit):
        with self._locked():
            value = self.read()
            result = edit(value)
            value = _valid(value)
            data = json.dumps(value,ensure_ascii=False,indent=2).encode("utf-8")
            if len(data)>CAP:
                raise ValueError("A configuração do chat excede os limites.")
            fd, name = tempfile.mkstemp(prefix=".chat-", dir=self.directory)
            try:
                with os.fdopen(fd,"wb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                _not_link(self.path)
                os.replace(name,self.path)
            finally:
                Path(name).unlink(missing_ok=True)
            return result

    def add_provider(self,label,base_url,model,protected_key):
        row = _provider(dict(id="api-"+secrets.token_hex(12),label=label,base_url=base_url,
                             preferred_model=model,protected_key=protected_key))
        def edit(value):
            value["providers"].append(row)
            return row
        return self._update(edit)

    def add_skill(self,label,text):
        row = _skill(dict(id="skill-"+secrets.token_hex(12),label=label,text=text))
        def edit(value):
            value["skills"].append(row)
            return {"id":row["id"],"label":row["label"]}
        return self._update(edit)

    def remove(self,section,id):
        if section not in {"providers","skills"} or not isinstance(id,str) or not RECORD_ID.fullmatch(id):
            raise ValueError("Registro de configuração inválido.")
        def edit(value):
            entries=value[section]
            value[section]=[row for row in entries if row["id"]!=id]
            return len(value[section])!=len(entries)
        return self._update(edit)

    def set_docs(self,enabled):
        if type(enabled) is not bool:
            raise ValueError("Valor de configuração inválido.")
        def edit(value):
            value["mcp"]["openai-docs"]=enabled
            return {"enabled":enabled}
        return self._update(edit)

    def set_antigravity_connected(self, connected: bool):
        if type(connected) is not bool:
            raise ValueError("Valor de configuração inválido.")
        def edit(value):
            value.setdefault("antigravity", {})["connected"] = connected
            return {"connected": connected}
        return self._update(edit)

    def set_codex_connected(self, connected: bool):
        if type(connected) is not bool:
            raise ValueError("Valor de configuração inválido.")
        def edit(value):
            value.setdefault("codex", {})["connected"] = connected
            return {"connected": connected}
        return self._update(edit)

    def set_voice_settings(
        self,
        *,
        engine: str | None = None,
        mode: str | None = None,
        speak: bool | None = None,
        barge_in: bool | None = None,
    ):
        if engine is not None and engine not in ("antigravity", "codex"):
            raise ValueError("Valor de configuração inválido.")
        if mode is not None and mode not in ("conversation", "dictation"):
            raise ValueError("Valor de configuração inválido.")
        if speak is not None and type(speak) is not bool:
            raise ValueError("Valor de configuração inválido.")
        if barge_in is not None and type(barge_in) is not bool:
            raise ValueError("Valor de configuração inválido.")
        def edit(value):
            cur = value.setdefault("voice", {"engine": "antigravity", "mode": "conversation", "speak": True, "bargeIn": False})
            if engine is not None:
                cur["engine"] = engine
            if mode is not None:
                cur["mode"] = mode
            if speak is not None:
                cur["speak"] = speak
            if barge_in is not None:
                cur["bargeIn"] = barge_in
            return dict(cur)
        return self._update(edit)


def _dpapi(data, decrypt):
    if os.name != "nt":
        raise ValueError("O armazenamento de chaves exige a proteção de usuário do Windows.")
    import ctypes as c
    from ctypes import wintypes as w

    class Blob(c.Structure):
        _fields_=[("cbData",w.DWORD),("pbData",c.POINTER(c.c_ubyte))]

    keep=(c.c_ubyte * len(data)).from_buffer_copy(data)
    source=Blob(len(data),c.cast(keep,c.POINTER(c.c_ubyte)))
    target=Blob()
    crypt=c.WinDLL("crypt32",use_last_error=True)
    kernel=c.WinDLL("kernel32",use_last_error=True)
    fun=crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fun.argtypes=(c.POINTER(Blob),c.c_void_p,c.c_void_p,c.c_void_p,c.c_void_p,w.DWORD,c.POINTER(Blob))
    fun.restype=w.BOOL
    kernel.LocalFree.argtypes=(c.c_void_p,)
    kernel.LocalFree.restype=c.c_void_p
    try:
        if not fun(c.byref(source),None,None,None,None,1,c.byref(target)):
            raise ValueError("Não foi possível acessar a chave protegida deste usuário do Windows.")
        return c.string_at(target.pbData,target.cbData)
    finally:
        c.memset(c.addressof(keep),0,len(data))
        if target.pbData:
            c.memset(target.pbData,0,target.cbData)
            kernel.LocalFree(c.cast(target.pbData,c.c_void_p))


def protect_key(key):
    if not isinstance(key,str) or not 1<=len(key)<=2048 or not key.isascii() or not key.isprintable() or key!=key.strip() or " " in key:
        raise ValueError("Chave de API inválida.")
    return "dpapi:"+base64.b64encode(_dpapi(key.encode("ascii"),False)).decode("ascii")


def unprotect_key(value):
    if value is None:
        return None
    if not isinstance(value,str) or not value.startswith("dpapi:"):
        raise ValueError("A chave salva não está protegida.")
    try:
        return _dpapi(base64.b64decode(value[6:],validate=True),True).decode("ascii")
    except (ValueError,UnicodeError):
        raise ValueError("A chave protegida não pôde ser lida neste usuário do Windows.") from None
