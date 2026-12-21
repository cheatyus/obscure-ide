"""Tests for Voice Mode (Antigravity + Codex) and cross-provider subagent tracking."""
from pathlib import Path
import json
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

from chat_antigravity import AntigravityAdapter
from chat_codex import CodexAdapter
from chat_config import ChatConfig, protect_key
from chat_voice import ChatVoiceController, _WinMicRecorder, _safe_extract_zip, pcm_to_wav, speech_plain_text
from chat_workspace_run import WorkspaceRun
from chat_workspace_tools import validate_tool_args, workspace_tools


class _FakeRecorder:
    def __init__(self, wav=b""):
        self.wav = wav or pcm_to_wav(b"\x01\x00" * 1600)
        self.recording = False
        self.cancelled = False

    def snapshot(self):
        return {"recording": self.recording, "level": 0.42 if self.recording else 0.0, "durationMs": 500 if self.recording else 0}

    def start(self):
        self.recording = True

    def stop(self):
        self.recording = False
        return self.wav

    def cancel(self):
        was = self.recording
        self.recording = False
        self.cancelled = True
        return was


class _FakeCodexProc:
    def __init__(self, script):
        self.script = script
        self.notifications = []
        self.closed = False

    def request(self, method, params=None, *, cancel=None, timeout=45.0, on_notify=None, on_server_request=None):
        return self.script(method, params, on_notify=on_notify, on_server_request=on_server_request)

    def pump(self, until, *, cancel=None, timeout=600.0, on_notify=None, on_server_request=None):
        return self.script("__pump__", None, on_notify=on_notify, on_server_request=on_server_request)

    def notify(self, method, params=None):
        self.notifications.append((method, params))

    def close(self):
        self.closed = True


class VoiceAndSubagentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = ChatConfig(Path(tmp.name) / ".obscurecode")

    def test_speech_plain_text_strips_code_and_markdown(self):
        md = "## Pronto\nVeja `app.py`:\n```python\nprint(1)\n```\n- Feito!"
        spoken = speech_plain_text(md)
        self.assertIn("Pronto", spoken)
        self.assertIn("app.py", spoken)
        self.assertIn("Veja o código gerado na tela", spoken)
        self.assertNotIn("```", spoken)

    def test_voice_controller_switches_antigravity_and_codex_and_speaks(self):
        self.config.set_antigravity_connected(True)
        self.config.set_codex_connected(True)

        class _FakeAG:
            def status(self): return {"installed": True, "connected": True, "connecting": False}
            def transcribe_audio(self, wav, *, locale="pt-BR"):
                self.last = (len(wav), locale)
                return "Crie um teste em python"

        class _FakeCodex:
            def status(self): return {"installed": True, "connected": True, "connecting": False}
            def realtime_transcribe_wav(self, wav, *, locale="pt-BR"):
                return {"text": "Hello from Codex Realtime"}

        ag = _FakeAG()
        cx = _FakeCodex()
        rec = _FakeRecorder()
        vc = ChatVoiceController(
            self.config, ag, cx, recorder=rec,
            tts_fn=lambda text, *, locale="pt-BR": {"audioBase64": "QQ==", "mimeType": "audio/wav", "text": text},
            stt_fn=lambda wav, *, locale="pt-BR": "",
        )
        vc.set_settings(engine="antigravity", mode="conversation", speak=True)
        vc.start()
        self.assertTrue(rec.recording)
        ag_res = vc.stop_and_transcribe(locale="pt-BR")
        self.assertEqual(ag_res["text"], "Crie um teste em python")
        self.assertEqual(ag_res["engine"], "antigravity")

        # Codex without API key in Portuguese cleanly uses connected STT fallback while keeping engine='codex'.
        with patch.dict("os.environ", {"OPENAI_API_KEY": ""}, clear=False):
            vc.set_settings(engine="codex", mode="dictation", speak=False)
            vc.start()
            cx_res = vc.stop_and_transcribe(locale="pt-BR")
            self.assertEqual(cx_res["engine"], "codex")
            self.assertEqual(cx_res["text"], "Crie um teste em python")

        # Codex with OPENAI_API_KEY uses native Codex realtime directly.
        with patch.dict("os.environ", {"OPENAI_API_KEY": "sk-test-123"}, clear=False):
            vc.start()
            rt_res = vc.stop_and_transcribe(locale="pt-BR")
            self.assertEqual(rt_res["sttProvider"], "codex-realtime")
            self.assertEqual(rt_res["text"], "Hello from Codex Realtime")

        spoken = vc.speak("**Olá** mundo", locale="pt-BR")
        self.assertEqual(spoken["audioBase64"], "QQ==")

    def test_antigravity_transcribe_audio_sends_multimodal_audio_block(self):
        self.config.set_antigravity_connected(True)
        seen_prompts = []

        class _FakeAcp:
            def request(self, method, params=None, *, cancel=None, timeout=45.0, on_update=None, on_permission=None):
                if method == "initialize":
                    return {"protocolVersion": 1}
                if method == "session/new":
                    return {"sessionId": "s-audio"}
                if method == "session/prompt":
                    seen_prompts.append(params["prompt"])
                    if on_update:
                        on_update({"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Fala transcrita"}}})
                    return {"stopReason": "end_turn"}
                return {}
            def notify(self, method, params=None): pass
            def close(self): pass

        ag = AntigravityAdapter(self.config, which=lambda: "agy.exe", process_factory=lambda *a, **k: _FakeAcp())
        out = ag.transcribe_audio(pcm_to_wav(b"\x01\x00" * 1600), locale="pt-BR")
        self.assertEqual(out, "Fala transcrita")
        self.assertEqual(seen_prompts[0][1]["type"], "audio")
        self.assertEqual(seen_prompts[0][1]["mimeType"], "audio/wav")

    def test_codex_isolates_child_subagent_stream_and_records_subagent_activity(self):
        self.config.set_codex_connected(True)

        def script(method, params, *, on_notify=None, on_server_request=None):
            if method == "initialize":
                return {"userAgent": "codex_cli_rs/0.179.0"}
            if method == "thread/start":
                return {"thread": {"id": "thr-parent"}}
            if method == "turn/start":
                return {"turn": {"id": "turn-parent"}}
            if method == "__pump__" and on_notify:
                on_notify("item/started", {
                    "threadId": "thr-parent",
                    "item": {
                        "type": "subAgentActivity",
                        "id": "sa-1",
                        "kind": "started",
                        "agentThreadId": "thr-child",
                        "agentPath": "/root/pesquisador",
                        "model": "gpt-6.3-astra",
                        "reasoningEffort": "low",
                    },
                })
                # Child turn messages & completion must NOT leak into main text or finish parent turn early!
                on_notify("item/agentMessage/delta", {"threadId": "thr-child", "delta": "CHILD_PING"})
                on_notify("turn/completed", {"threadId": "thr-child", "turn": {"id": "turn-child", "status": "completed"}})
                on_notify("item/completed", {
                    "threadId": "thr-parent",
                    "item": {
                        "type": "collabAgentToolCall",
                        "id": "col-1",
                        "tool": "wait",
                        "status": "completed",
                        "senderThreadId": "thr-parent",
                        "receiverThreadIds": ["thr-child"],
                        "prompt": "Verifique status",
                        "agentsStates": {"thr-child": {"status": "completed", "message": "CHILD_PING"}},
                    },
                })
                on_notify("item/agentMessage/delta", {"threadId": "thr-parent", "delta": "Resposta final do pai."})
                on_notify("turn/completed", {"threadId": "thr-parent", "turn": {"id": "turn-parent", "status": "completed"}})
            return {}

        adapter = CodexAdapter(self.config, which=lambda: "codex.exe", process_factory=lambda *_: _FakeCodexProc(script))
        chunks = []
        acts = {}

        class _Emit:
            def __call__(self, t): chunks.append(t)
            def activity(self, aid, **kw): acts.setdefault(aid, {}).update(kw)

        adapter.stream([{"role": "user", "text": "teste subagent"}], "gpt-6.3-astra", _Emit(), threading.Event())
        self.assertEqual("".join(chunks), "Resposta final do pai.")
        sub = acts.get("subagent-thr-child")
        self.assertIsNotNone(sub)
        self.assertEqual(sub["kind"], "subagent")
        self.assertIn("pesquisador", sub["title"])
        self.assertEqual(sub["status"], "done")
        self.assertIn("CHILD_PING", sub["text"])

    def test_workspace_spawn_subagent_tool_blocks_recursion_and_records_activity(self):
        names = {t["name"] for t in workspace_tools()[0]["tools"]}
        self.assertIn("spawn_subagent", names)
        self.assertEqual(validate_tool_args("spawn_subagent", {"role": "Auditor", "task": "Checar X"}), {"role": "Auditor", "task": "Checar X"})

        class _FakeBroker:
            def changes(self): return []
            def commands(self): return []

        run = WorkspaceRun(
            _FakeBroker(), "automatic", lambda: True,
            subagent_prepare=lambda role, task, **options: __import__("types").SimpleNamespace(
                role=role,task=task,provider_id="fixture",provider_label="Simulado",
                model="fixture",reasoning_effort=None,requires_approval=False),
            subagent_runner=lambda prepared, cancel: f"{prepared.role} concluiu: {prepared.task}",
        )
        run.attach(threading.Event())
        res = run.call("spawn_subagent", {"role": "Auditor", "task": "Verificar arquivo"})
        self.assertEqual(res["status"], "complete")
        self.assertEqual(res["result"]["output"], "Auditor concluiu: Verificar arquivo")
        snap = run.snapshot()
        self.assertEqual(snap["activities"][0]["kind"], "subagent")
        self.assertEqual(snap["activities"][0]["status"], "done")

        nested = WorkspaceRun(_FakeBroker(), "automatic", lambda: True, subagent_runner=lambda *_: "no", subagent_depth=1)
        nested.attach(threading.Event())
        blocked = nested.call("spawn_subagent", {"role": "Auditor", "task": "Loop"})
        self.assertEqual(blocked["status"], "blocked")

    def test_mic_recorder_live_vad_silence_and_barge_in(self):
        rec = _WinMicRecorder()
        rec._active = True
        rec._live = True
        chunk_loud = b"\x00\x05" * 1600
        chunk_quiet = b"\x00\x00" * 1600

        # Brief single spike must not trigger speech.
        rec._feed_live_chunk(chunk_loud, 0.25)
        rec._feed_live_chunk(chunk_quiet, 0.01)
        self.assertFalse(rec.snapshot()["speakingDetected"])
        self.assertFalse(rec.snapshot()["utteranceReady"])

        # Pre-roll + 2 sustained loud chunks + 3 speech frames + 10 quiet frames -> ready WAV while staying active!
        rec._feed_live_chunk(chunk_quiet, 0.01)
        rec._feed_live_chunk(chunk_loud, 0.25)
        rec._feed_live_chunk(chunk_loud, 0.30)
        self.assertTrue(rec.snapshot()["speakingDetected"])
        for _ in range(3):
            rec._feed_live_chunk(chunk_loud, 0.22)
        for _ in range(10):
            rec._feed_live_chunk(chunk_quiet, 0.01)
        snap = rec.snapshot()
        self.assertTrue(snap["live"])
        self.assertFalse(snap["speakingDetected"])
        self.assertTrue(snap["utteranceReady"])
        wav = rec.take_utterance()
        self.assertTrue(wav.startswith(b"RIFF"))
        self.assertFalse(rec.snapshot()["utteranceReady"])

        # Pause during speaker output ignores low speaker echo, unless barge-in enabled and loud speech occurs.
        rec.set_output_paused(True)
        rec._feed_live_chunk(chunk_loud, 0.35)
        rec._feed_live_chunk(chunk_loud, 0.35)
        self.assertFalse(rec.snapshot()["bargeInDetected"])
        rec.set_barge_in(True)
        rec._feed_live_chunk(chunk_loud, 0.35)
        rec._feed_live_chunk(chunk_loud, 0.35)
        self.assertTrue(rec.snapshot()["bargeInDetected"])
        self.assertTrue(rec.snapshot()["speakingDetected"])

    def test_antigravity_warm_talker_voice_turn_and_rotation(self):
        self.config.set_antigravity_connected(True)
        created_procs = []
        set_calls = []

        class _WarmAcp:
            def __init__(self):
                self.sessions = 0
                self.closed = False
                self._responses = iter([
                    '```json\n{"heard":"Oi, tudo bem?","speak":"Tudo certo por aqui!","intent":"reply","taskPrompt":""}\n```',
                    '{"heard":"Cria o teste","speak":"Beleza, vou criar agora.","intent":"task","taskPrompt":"Crie um teste Python"}',
                    '{"heard":"Para tudo","speak":"Parei.","intent":"cancel","taskPrompt":""}',
                    '{"heard":"Valeu","speak":"De nada!","intent":"reply","taskPrompt":""}',
                    '{"heard":"Mais um","speak":"Pode mandar!","intent":"reply","taskPrompt":""}',
                ])

            def request(self, method, params=None, *, cancel=None, timeout=45.0, on_update=None, on_permission=None):
                if method == "initialize":
                    return {"protocolVersion": 1}
                if method == "session/new":
                    self.sessions += 1
                    return {
                        "sessionId": f"vs-{self.sessions}",
                        "configOptions": [
                            {"id": "model", "category": "model", "options": [{"value": "gemini-4-neon"}, {"value": "gemini-4-hydrogen"}]},
                            {"id": "thought_level", "category": "thought_level", "options": [{"value": "low"}, {"value": "high"}]},
                        ],
                    }
                if method == "session/set_config_option":
                    set_calls.append((params["configId"], params["value"]))
                    return {}
                if method == "session/prompt":
                    if on_update:
                        on_update({"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": next(self._responses)}}})
                    return {"stopReason": "end_turn"}
                return {}

            def notify(self, method, params=None): pass
            def close(self): self.closed = True

        def factory(*_a, **_k):
            p = _WarmAcp()
            created_procs.append(p)
            return p

        ag = AntigravityAdapter(self.config, which=lambda: "agy.exe", process_factory=factory)
        wav = pcm_to_wav(b"\x01\x00" * 1600)
        r1 = ag.voice_turn(wav, context={"activeProvider": "Codex", "agentRunning": False})
        r2 = ag.voice_turn(wav, context={"activeProvider": "Codex", "agentRunning": False})
        r3 = ag.voice_turn(wav)
        r4 = ag.voice_turn(wav)
        r5 = ag.voice_turn(wav)

        self.assertEqual(len(created_procs), 1)
        self.assertEqual(created_procs[0].sessions, 2)  # Rotated cleanly after 4 turns on the same warm process!
        self.assertIn(("model", "gemini-4-hydrogen"), set_calls)
        self.assertIn(("thought_level", "low"), set_calls)
        self.assertEqual(r1["intent"], "reply")
        self.assertEqual(r1["heard"], "Oi, tudo bem?")
        self.assertEqual(r2["intent"], "task")
        self.assertEqual(r2["taskPrompt"], "Crie um teste Python")
        self.assertEqual(r3["intent"], "cancel")
        self.assertEqual(r5["speak"], "Pode mandar!")

        ag.close()
        self.assertTrue(created_procs[0].closed)

    def test_live_turn_uses_piper_and_saved_openai_key_safely(self):
        self.config.set_antigravity_connected(True)

        class _FakeAG:
            def status(self): return {"installed": True, "connected": True, "connecting": False}
            def warm_voice(self): return True
            def voice_turn(self, wav, *, locale="pt-BR", context=None):
                return {"heard": "Oi", "speak": "Estou ouvindo em português!", "intent": "reply", "taskPrompt": ""}

        class _FakePiper:
            def is_installed(self): return True
            def status(self): return {"installed": True, "installing": False}
            def synthesize_wav(self, text): return {"audioBase64": "UklGRg==", "mimeType": "audio/wav", "text": text, "voice": "Piper PT-BR", "lang": "pt-BR"}

        rec = _FakeRecorder()
        rec.take_utterance = lambda: pcm_to_wav(b"\x01\x00" * 1600)
        vc = ChatVoiceController(
            self.config, _FakeAG(), None, recorder=rec,
            piper=_FakePiper(),
            tts_fn=lambda text, *, locale="pt-BR": {"audioBase64": "FALLBACK", "mimeType": "audio/wav", "text": text},
        )
        res = vc.live_turn(locale="pt-BR")
        self.assertEqual(res["intent"], "reply")
        self.assertEqual(res["speech"]["voice"], "Piper PT-BR")

        # Saved DPAPI OpenAI provider key enables OpenAI TTS cleanly when present.
        with patch.dict("os.environ", {"OPENAI_API_KEY": ""}, clear=False):
            self.config.add_provider("OpenAI", "https://api.openai.com/v1", "gpt-5", protect_key("sk-test-dpapi-9999"))
            called = []
            vc2 = ChatVoiceController(
                self.config, _FakeAG(), None, recorder=rec,
                piper=_FakePiper(),
                openai_tts_fn=lambda txt, key: (called.append(key), {"audioBase64": "T0FB", "mimeType": "audio/wav", "text": txt, "voice": "OpenAI Coral"})[1],
            )
            spoken = vc2.speak("Olá mundo", locale="pt-BR")
            self.assertEqual(called, ["sk-test-dpapi-9999"])
            self.assertEqual(spoken["voice"], "OpenAI Coral")

        # Verify Zip-Slip guard rejects directory traversal entries.
        with tempfile.TemporaryDirectory() as td:
            bad_zip = Path(td) / "bad.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("../escape.txt", "nope")
            with self.assertRaises(ValueError):
                _safe_extract_zip(bad_zip, Path(td) / "out")

    def test_open_external_url_allows_only_safe_http_https(self):
        from types import SimpleNamespace
        from bridge import NativeFiles
        from main import ChromeApi, Dialogs

        with tempfile.TemporaryDirectory() as td:
            dialogs = Dialogs(SimpleNamespace(FileDialog=SimpleNamespace(OPEN=1)))
            api = ChromeApi(NativeFiles(dialogs, Path(td) / "prefs"), lambda: True)
            self.addCleanup(api._close_services)
            for bad in ("javascript:alert(1)", "file:///C:/Windows/win.ini", "data:text/html,hi", "https://exa mple.com", "https://"):
                self.assertFalse(api.agent_chat_open_external_url(bad)["ok"], bad)
            with patch("agent_chat_services.webbrowser.open", return_value=True) as opened:
                ok = api.agent_chat_open_external_url("https://chatgpt.com/settings/usage")
                self.assertTrue(ok["ok"])
                opened.assert_called_once_with("https://chatgpt.com/settings/usage", new=2)

            bad_copy = api.agent_chat_copy_text(123)
            self.assertFalse(bad_copy["ok"])
            with patch("local_clipboard.write_clipboard_text", return_value=True) as copied:
                ok_copy = api.agent_chat_copy_text("Resposta copiada!")
                self.assertTrue(ok_copy["ok"])
                copied.assert_called_once_with("Resposta copiada!")

            with patch.object(dialogs, "notify_os", return_value=True) as notified:
                res = api.desktop_notify("  Obscure \n ", " Tarefa   concluída! ", "invalid")
                self.assertEqual(res, {"ok": True, "data": True})
                notified.assert_called_once_with("Obscure", "Tarefa concluída!", "info")
                err_res = api.desktop_notify("Obscure", "Falhou", "error")
                self.assertEqual(err_res, {"ok": True, "data": True})
                self.assertEqual(notified.call_args.args, ("Obscure", "Falhou", "error"))
                attn_res = api.desktop_notify("Obscure", "Aprovação", "attention")
                self.assertEqual(attn_res, {"ok": True, "data": True})
                self.assertEqual(notified.call_args.args, ("Obscure", "Aprovação", "attention"))


if __name__ == "__main__":
    unittest.main()
