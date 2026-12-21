import {useCallback,useEffect,useRef,useState} from "react";
import {
  bridge,
  result,
  type AgentVoiceLiveTurn,
  type AgentVoiceSettings,
  type AgentVoiceSpeech,
  type AgentVoiceStatus,
} from "./bridge";

export type VoiceEngine = "antigravity" | "codex";
export type VoiceMode = "conversation" | "dictation";

function plainSpeechText(raw:string):string {
  return raw
    .replace(/```[\s\S]*?```/g," Veja o código na tela. ")
    .replace(/`([^`]+)`/g,"$1")
    .replace(/\[([^\]]+)\]\([^)]+\)/g,"$1")
    .replace(/^\s{0,3}#{1,6}\s+/gm,"")
    .replace(/^\s*[-*+]\s+/gm,"")
    .replace(/[*_~]+/g,"")
    .replace(/\s+/g," ")
    .trim()
    .slice(0,850);
}

export function useChatVoice({
  open,
  exposed,
  locale,
  onError,
  onUtteranceReady,
}: {
  open:boolean;
  exposed:boolean;
  locale:string;
  onError:(message:string)=>void;
  onUtteranceReady?:()=>void;
}) {
  const [status,setStatus]=useState<AgentVoiceStatus>();
  const [transcribing,setTranscribing]=useState(false);
  const [speaking,setSpeaking]=useState(false);
  const [lastHeard,setLastHeard]=useState("");
  const [lastReply,setLastReply]=useState("");
  const pollTimer=useRef<number|null>(null);
  const unpauseTimer=useRef<number|null>(null);
  const audioRef=useRef<HTMLAudioElement|null>(null);
  const speakingRef=useRef(false);
  const liveTurnBusyRef=useRef(false);
  const onErrorRef=useRef(onError);
  onErrorRef.current=onError;
  const onUtteranceReadyRef=useRef(onUtteranceReady);
  onUtteranceReadyRef.current=onUtteranceReady;

  const setOutputPaused=useCallback(async(paused:boolean)=>{
    const fn=bridge().agent_chat_voice_output_paused;
    if (!fn) return;
    try {
      const next=await result(fn(paused));
      setStatus(next);
    } catch {
      // Ignore transient bridge errors.
    }
  },[]);

  const stopSpeaking=useCallback(()=>{
    if (unpauseTimer.current!==null) {
      window.clearTimeout(unpauseTimer.current);
      unpauseTimer.current=null;
    }
    try { window.speechSynthesis?.cancel(); } catch {}
    const cur=audioRef.current;
    if (cur) {
      try { cur.pause(); cur.currentTime=0; } catch {}
      audioRef.current=null;
    }
    speakingRef.current=false;
    setSpeaking(false);
    void setOutputPaused(false);
  },[setOutputPaused]);

  const refresh=useCallback(async()=>{
    const fn=bridge().agent_chat_voice_status;
    if (!fn) return;
    try {
      const data=await result(fn());
      setStatus(data);
      if (data.live && data.bargeInDetected && speakingRef.current) {
        stopSpeaking();
      }
      if (data.live && data.utteranceReady && !liveTurnBusyRef.current) {
        onUtteranceReadyRef.current?.();
      }
    } catch {
      // Ignore transient poll errors.
    }
  },[stopSpeaking]);

  useEffect(()=>{
    if (open && exposed) void refresh();
  },[open,exposed,refresh]);

  useEffect(()=>{
    const activePoll=Boolean(status?.recording || status?.live || status?.ptVoiceInstalling);
    if (!activePoll) {
      if (pollTimer.current!==null) {
        window.clearInterval(pollTimer.current);
        pollTimer.current=null;
      }
      return;
    }
    const intervalMs=status?.live ? 110 : status?.recording ? 160 : 750;
    pollTimer.current=window.setInterval(()=>{ void refresh(); },intervalMs);
    return ()=>{
      if (pollTimer.current!==null) {
        window.clearInterval(pollTimer.current);
        pollTimer.current=null;
      }
    };
  },[status?.recording,status?.live,status?.ptVoiceInstalling,refresh]);

  useEffect(()=>()=>{
    stopSpeaking();
    if (pollTimer.current!==null) window.clearInterval(pollTimer.current);
    if (unpauseTimer.current!==null) window.clearTimeout(unpauseTimer.current);
  },[stopSpeaking]);

  const setSettings=useCallback(async(patch:Partial<AgentVoiceSettings>)=>{
    const fn=bridge().agent_chat_voice_settings;
    if (!fn) return;
    try {
      const next=await result(fn(
        patch.engine ?? null,
        patch.mode ?? null,
        patch.speak ?? null,
        patch.bargeIn ?? null,
      ));
      setStatus(next);
    } catch (err) {
      onErrorRef.current(err instanceof Error ? err.message : String(err));
    }
  },[]);

  const start=useCallback(async(options?:{live?:boolean;autoPreparePtBr?:boolean})=>{
    const fn=bridge().agent_chat_voice_start;
    if (!fn) return false;
    stopSpeaking();
    setLastHeard("");
    setLastReply("");
    try {
      const next=await result(fn(Boolean(options?.live), Boolean(options?.autoPreparePtBr)));
      setStatus(next);
      return true;
    } catch (err) {
      onErrorRef.current(err instanceof Error ? err.message : String(err));
      return false;
    }
  },[stopSpeaking]);

  const cancel=useCallback(async()=>{
    stopSpeaking();
    liveTurnBusyRef.current=false;
    setTranscribing(false);
    const fn=bridge().agent_chat_voice_cancel;
    if (fn) await result(fn()).catch(()=>undefined);
    await refresh();
  },[refresh,stopSpeaking]);

  const stopAndTranscribe=useCallback(async(engine?:VoiceEngine)=>{
    const fn=bridge().agent_chat_voice_stop;
    if (!fn) return null;
    setTranscribing(true);
    try {
      const out=await result(fn(engine ?? null));
      await refresh();
      return out;
    } catch (err) {
      await refresh();
      onErrorRef.current(err instanceof Error ? err.message : String(err));
      return null;
    } finally {
      setTranscribing(false);
    }
  },[refresh]);

  const playSpeech=useCallback(async(speech?:AgentVoiceSpeech|null, fallbackText?:string)=>{
    const cleaned=plainSpeechText(speech?.text || fallbackText || "");
    if (!cleaned && !speech?.audioBase64) return;
    stopSpeaking();
    if (status?.live) await setOutputPaused(true);

    const finishSpeaking=()=>{
      audioRef.current=null;
      speakingRef.current=false;
      setSpeaking(false);
      if (unpauseTimer.current!==null) window.clearTimeout(unpauseTimer.current);
      unpauseTimer.current=window.setTimeout(()=>{
        unpauseTimer.current=null;
        void setOutputPaused(false);
      },140);
    };

    if (speech?.audioBase64) {
      speakingRef.current=true;
      setSpeaking(true);
      try {
        const audio=new Audio(`data:${speech.mimeType};base64,${speech.audioBase64}`);
        audioRef.current=audio;
        audio.onended=finishSpeaking;
        audio.onerror=finishSpeaking;
        await audio.play();
        return;
      } catch {
        finishSpeaking();
        return;
      }
    }

    const langPrefix=locale.toLowerCase().startsWith("pt") ? "pt" : locale.split("-")[0].toLowerCase();
    try {
      const voices=window.speechSynthesis?.getVoices?.() ?? [];
      const matchingVoice=voices.find(v=>v.lang.toLowerCase().startsWith(langPrefix));
      if (matchingVoice && typeof SpeechSynthesisUtterance!=="undefined") {
        speakingRef.current=true;
        setSpeaking(true);
        const utt=new SpeechSynthesisUtterance(cleaned);
        utt.voice=matchingVoice;
        utt.lang=matchingVoice.lang;
        utt.rate=1.06;
        utt.onend=finishSpeaking;
        utt.onerror=finishSpeaking;
        window.speechSynthesis.speak(utt);
        return;
      }
    } catch {
      // Fallback to native backend TTS below.
    }

    const speakCall=bridge().agent_chat_voice_speak;
    if (!speakCall || !cleaned) {
      finishSpeaking();
      return;
    }
    speakingRef.current=true;
    setSpeaking(true);
    try {
      const data=await result(speakCall(fallbackText || cleaned, false));
      if (!data.audioBase64) {
        finishSpeaking();
        return;
      }
      const audio=new Audio(`data:${data.mimeType};base64,${data.audioBase64}`);
      audioRef.current=audio;
      audio.onended=finishSpeaking;
      audio.onerror=finishSpeaking;
      await audio.play();
    } catch {
      finishSpeaking();
    }
  },[locale,setOutputPaused,status?.live,stopSpeaking]);

  const speakText=useCallback(async(markdownText:string, options?:{summarize?:boolean})=>{
    const cleaned=plainSpeechText(markdownText);
    if (!cleaned) return;
    if (options?.summarize && cleaned.length>320 && bridge().agent_chat_voice_speak) {
      stopSpeaking();
      if (status?.live) await setOutputPaused(true);
      speakingRef.current=true;
      setSpeaking(true);
      try {
        const data=await result(bridge().agent_chat_voice_speak!(markdownText,true));
        if (data.text) setLastReply(data.text);
        if (data.audioBase64) {
          const audio=new Audio(`data:${data.mimeType};base64,${data.audioBase64}`);
          audioRef.current=audio;
          const done=()=>{
            audioRef.current=null;
            speakingRef.current=false;
            setSpeaking(false);
            window.setTimeout(()=>{ void setOutputPaused(false); },140);
          };
          audio.onended=done;
          audio.onerror=done;
          await audio.play();
          return;
        }
      } catch {
        // Fall through cleanly.
      }
      speakingRef.current=false;
      setSpeaking(false);
      void setOutputPaused(false);
      return;
    }
    setLastReply(cleaned);
    await playSpeech(null, markdownText);
  },[playSpeech,setOutputPaused,status?.live,stopSpeaking]);

  const runLiveTurn=useCallback(async(
    context:{activeProvider?:string;activeModel?:string;agentRunning?:boolean;accessMode?:string;recent?:{role:string;text:string}[]},
    flush=false,
    engine?:VoiceEngine,
  ):Promise<AgentVoiceLiveTurn|null>=>{
    const fn=bridge().agent_chat_voice_live_turn;
    if (!fn || liveTurnBusyRef.current) return null;
    liveTurnBusyRef.current=true;
    setTranscribing(true);
    try {
      const out=await result(fn(context, flush, engine ?? null));
      if (out.heard) setLastHeard(out.heard);
      if (out.speak) setLastReply(out.speak);
      return out;
    } catch (err) {
      onErrorRef.current(err instanceof Error ? err.message : String(err));
      return null;
    } finally {
      liveTurnBusyRef.current=false;
      setTranscribing(false);
      void refresh();
    }
  },[refresh]);

  const installPtVoice=useCallback(async()=>{
    const fn=bridge().agent_chat_voice_install_ptbr;
    if (!fn) return null;
    try {
      const next=await result(fn());
      setStatus(next);
      return next;
    } catch (err) {
      onErrorRef.current(err instanceof Error ? err.message : String(err));
      return null;
    }
  },[]);

  return {
    supported: Boolean(status?.supported && typeof bridge().agent_chat_voice_start==="function"),
    hasMic: Boolean(status?.hasMic),
    recording: Boolean(status?.recording),
    live: Boolean(status?.live),
    speakingDetected: Boolean(status?.speakingDetected),
    transcribing,
    speaking,
    level: status?.level ?? 0,
    durationMs: status?.durationMs ?? 0,
    lastHeard,
    lastReply,
    engine: status?.settings.engine ?? "antigravity",
    mode: status?.settings.mode ?? "conversation",
    speakReplies: status?.settings.speak ?? true,
    bargeIn: status?.settings.bargeIn ?? false,
    engines: status?.engines ?? {antigravity:false,codex:false},
    realtimeCodexAvailable: Boolean(status?.realtimeCodexAvailable),
    ptVoiceAvailable: Boolean(status?.ptVoiceAvailable),
    ptVoiceInstalled: Boolean(status?.ptVoiceInstalled),
    ptVoiceInstalling: Boolean(status?.ptVoiceInstalling),
    ptVoiceError: status?.ptVoiceError,
    refresh,
    setSettings,
    start,
    cancel,
    stopAndTranscribe,
    runLiveTurn,
    playSpeech,
    speakText,
    stopSpeaking,
    installPtVoice,
  };
}

export type ChatVoiceController = ReturnType<typeof useChatVoice>;
