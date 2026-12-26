"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Room, RoomEvent } from "livekit-client";
import {
  getLiveKitToken,
  transcribeVoiceChunk,
  uploadReplayAudio,
} from "@/lib/api";
import type { DevIdentity, TtsCue } from "@/lib/contracts";

interface BrowserSpeechAlternative {
  transcript: string;
  confidence: number;
}

interface BrowserSpeechResult {
  isFinal: boolean;
  0: BrowserSpeechAlternative;
}

interface BrowserSpeechEvent {
  resultIndex: number;
  results: ArrayLike<BrowserSpeechResult>;
}

interface BrowserSpeechRecognition {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: BrowserSpeechEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechCtor = new () => BrowserSpeechRecognition;

interface UseVoiceClassroomOptions {
  sessionId: string;
  identity: DevIdentity;
  ttsCue: TtsCue | null;
  onTranscriptChunk: (
    text: string,
    confidence: number,
    words?: Array<{ text: string; confidence: number }>,
  ) => void;
}

export function useVoiceClassroom({
  sessionId,
  identity,
  ttsCue,
  onTranscriptChunk,
}: UseVoiceClassroomOptions) {
  const [micActive, setMicActive] = useState(false);
  const [ttsEnabled, setTtsEnabled] = useState(true);
  const [voiceMode, setVoiceMode] = useState<"livekit" | "browser_fallback">(
    "browser_fallback",
  );
  const [sttSource, setSttSource] = useState<"browser" | "gemini_fallback">(
    "browser",
  );
  const [audioLevel, setAudioLevel] = useState(0);
  const [interimText, setInterimText] = useState("");
  const [voiceError, setVoiceError] = useState<string | null>(null);

  const roomRef = useRef<Room | null>(null);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const sttStreamRef = useRef<MediaStream | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const sttRecorderRef = useRef<MediaRecorder | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);
  const rafRef = useRef<number | null>(null);
  const sttLoopTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const attachedAudioElsRef = useRef<HTMLAudioElement[]>([]);
  const micActiveRef = useRef(false);
  const browserSttWorkingRef = useRef(false);
  const geminiSttEnabledRef = useRef(false);
  const speechActiveSinceRef = useRef<number | null>(null);
  const sawSpeechInWindowRef = useRef(false);
  const sttBusyRef = useRef(false);

  const identityRef = useRef(identity);
  identityRef.current = identity;
  const onTranscriptRef = useRef(onTranscriptChunk);
  onTranscriptRef.current = onTranscriptChunk;

  const stopVoice = useCallback(async () => {
    micActiveRef.current = false;
    setMicActive(false);
    setAudioLevel(0);
    setInterimText("");

    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (sttLoopTimerRef.current !== null) {
      clearInterval(sttLoopTimerRef.current);
      sttLoopTimerRef.current = null;
    }
    try {
      recognitionRef.current?.stop();
    } catch {
      // Ignore already stopped recognizer
    }
    recognitionRef.current = null;

    const sttRec = sttRecorderRef.current;
    sttRecorderRef.current = null;
    if (sttRec && sttRec.state !== "inactive") {
      try {
        sttRec.stop();
      } catch {
        // Ignore stopped fallback recorder
      }
    }

    const recorder = mediaRecorderRef.current;
    mediaRecorderRef.current = null;
    if (recorder && recorder.state !== "inactive") {
      await new Promise<void>((resolve) => {
        recorder.addEventListener("stop", () => resolve(), { once: true });
        try {
          recorder.stop();
        } catch {
          resolve();
        }
      });
    }

    const chunks = audioChunksRef.current;
    audioChunksRef.current = [];
    if (chunks.length > 0) {
      const mimeType = chunks[0]?.type || "audio/webm";
      const blob = new Blob(chunks, { type: mimeType });
      if (blob.size > 0) {
        await uploadReplayAudio(identityRef.current, sessionId, blob).catch(
          () => undefined,
        );
      }
    }

    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    sttStreamRef.current?.getTracks().forEach((t) => t.stop());
    sttStreamRef.current = null;

    attachedAudioElsRef.current.forEach((el) => {
      el.pause();
      el.remove();
    });
    attachedAudioElsRef.current = [];

    if (audioCtxRef.current) {
      await audioCtxRef.current.close().catch(() => undefined);
      audioCtxRef.current = null;
    }

    if (roomRef.current) {
      await roomRef.current.disconnect().catch(() => undefined);
      roomRef.current = null;
    }
  }, [sessionId]);

  const toggleMic = useCallback(async () => {
    if (micActiveRef.current) {
      await stopVoice();
      return;
    }

    setVoiceError(null);
    browserSttWorkingRef.current = false;
    geminiSttEnabledRef.current = false;
    speechActiveSinceRef.current = null;
    sawSpeechInWindowRef.current = false;
    sttBusyRef.current = false;
    setSttSource("browser");

    try {
      const tokenInfo = await getLiveKitToken(identityRef.current, sessionId);
      setVoiceMode(tokenInfo.mode);

      if (
        tokenInfo.mode === "livekit" &&
        tokenInfo.livekit_url &&
        tokenInfo.token
      ) {
        const room = new Room();
        room.on(RoomEvent.TrackSubscribed, (track) => {
          if (track.kind === "audio") {
            const el = track.attach();
            el.autoplay = true;
            el.style.display = "none";
            document.body.appendChild(el);
            attachedAudioElsRef.current.push(el);
          }
        });
        room.on(RoomEvent.TrackUnsubscribed, (track) => {
          if (track.kind === "audio") {
            track.detach().forEach((el) => {
              el.remove();
              attachedAudioElsRef.current = attachedAudioElsRef.current.filter(
                (item) => item !== el,
              );
            });
          }
        });
        await room.connect(tokenInfo.livekit_url, tokenInfo.token);
        if (tokenInfo.can_publish) {
          await room.localParticipant.setMicrophoneEnabled(true);
        }
        roomRef.current = room;
      }

      if (navigator.mediaDevices?.getUserMedia) {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: true,
        });
        streamRef.current = stream;
        if (typeof stream.clone === "function") {
          sttStreamRef.current = stream.clone();
        }

        if (typeof MediaRecorder !== "undefined") {
          try {
            const recorder = new MediaRecorder(stream);
            audioChunksRef.current = [];
            recorder.ondataavailable = (ev) => {
              if (ev.data.size > 0) audioChunksRef.current.push(ev.data);
            };
            recorder.start(1000);
            mediaRecorderRef.current = recorder;
          } catch {
            // Optional audio capture fallback
          }
        }

        const ctx = new AudioContext();
        audioCtxRef.current = ctx;
        const source = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 256;
        source.connect(analyser);
        const data = new Uint8Array(analyser.frequencyBinCount);

        const tick = () => {
          if (!micActiveRef.current) return;
          analyser.getByteFrequencyData(data);
          let sum = 0;
          for (let i = 0; i < data.length; i += 1) sum += data[i];
          const avg = sum / data.length;
          const level = Math.min(100, Math.round((avg / 128) * 100));
          setAudioLevel(level);
          if (avg > 6) {
            sawSpeechInWindowRef.current = true;
            if (speechActiveSinceRef.current === null) {
              speechActiveSinceRef.current = performance.now();
            } else if (
              !browserSttWorkingRef.current &&
              !geminiSttEnabledRef.current &&
              performance.now() - speechActiveSinceRef.current > 2200
            ) {
              geminiSttEnabledRef.current = true;
              setSttSource("gemini_fallback");
            }
          }
          rafRef.current = requestAnimationFrame(tick);
        };
        micActiveRef.current = true;
        setMicActive(true);
        tick();
      } else {
        micActiveRef.current = true;
        setMicActive(true);
      }

      const win = window as unknown as {
        SpeechRecognition?: SpeechCtor;
        webkitSpeechRecognition?: SpeechCtor;
      };
      const SpeechRecognitionCtor =
        win.SpeechRecognition ?? win.webkitSpeechRecognition;

      if (SpeechRecognitionCtor) {
        const rec = new SpeechRecognitionCtor();
        rec.continuous = true;
        rec.interimResults = true;
        rec.lang = "en-US";
        rec.onresult = (event) => {
          browserSttWorkingRef.current = true;
          geminiSttEnabledRef.current = false;
          setSttSource("browser");
          let interim = "";
          for (let i = event.resultIndex; i < event.results.length; i += 1) {
            const result = event.results[i];
            const alt = result[0];
            if (!alt) continue;
            if (result.isFinal) {
              const conf = Number.isFinite(alt.confidence)
                ? alt.confidence
                : 0.9;
              const finalTxt = alt.transcript.trim();
              if (finalTxt) {
                onTranscriptRef.current(finalTxt, conf);
              }
              setInterimText("");
            } else {
              interim += alt.transcript;
            }
          }
          if (interim) setInterimText(interim.trim());
        };
        rec.onerror = (ev) => {
          if (ev.error !== "no-speech" && ev.error !== "aborted") {
            geminiSttEnabledRef.current = true;
            setSttSource("gemini_fallback");
          }
        };
        rec.onend = () => {
          if (micActiveRef.current && !geminiSttEnabledRef.current) {
            try {
              rec.start();
            } catch {
              // Ignore restart race
            }
          }
        };
        rec.start();
        recognitionRef.current = rec;
      } else {
        geminiSttEnabledRef.current = true;
        setSttSource("gemini_fallback");
      }

      if (typeof MediaRecorder !== "undefined" && sttStreamRef.current) {
        sttLoopTimerRef.current = setInterval(() => {
          if (
            !micActiveRef.current ||
            !geminiSttEnabledRef.current ||
            sttBusyRef.current ||
            !sawSpeechInWindowRef.current ||
            !sttStreamRef.current
          ) {
            return;
          }
          sawSpeechInWindowRef.current = false;
          sttBusyRef.current = true;
          setInterimText("Listening & transcribing voice...");
          const sttStream = sttStreamRef.current;
          const clipChunks: Blob[] = [];
          try {
            const clipRecorder = new MediaRecorder(sttStream);
            sttRecorderRef.current = clipRecorder;
            clipRecorder.ondataavailable = (ev) => {
              if (ev.data.size > 0) clipChunks.push(ev.data);
            };
            clipRecorder.onstop = () => {
              sttRecorderRef.current = null;
              const mime = clipChunks[0]?.type || "audio/webm";
              const clipBlob = new Blob(clipChunks, { type: mime });
              void (async () => {
                try {
                  if (clipBlob.size > 500) {
                    const res = await transcribeVoiceChunk(
                      identityRef.current,
                      sessionId,
                      clipBlob,
                    );
                    const cleaned = res.text.trim();
                    if (cleaned) {
                      onTranscriptRef.current(cleaned, 0.92);
                    }
                  }
                } catch {
                  // Keep live mic active if transient network error occurs
                } finally {
                  setInterimText("");
                  sttBusyRef.current = false;
                }
              })();
            };
            clipRecorder.start();
            setTimeout(() => {
              if (clipRecorder.state !== "inactive") {
                try {
                  clipRecorder.stop();
                } catch {
                  sttBusyRef.current = false;
                }
              }
            }, 3000);
          } catch {
            sttBusyRef.current = false;
            setInterimText("");
          }
        }, 3600);
      }
    } catch (err) {
      await stopVoice();
      setVoiceError(
        err instanceof Error ? err.message : "Microphone access failed",
      );
    }
  }, [sessionId, stopVoice]);

  useEffect(() => {
    if (!ttsEnabled || !ttsCue || typeof window === "undefined") return;
    if (!("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    window.speechSynthesis.resume();
    const utterance = new SpeechSynthesisUtterance(ttsCue.text);
    utterance.pitch = ttsCue.pitch;
    utterance.rate = ttsCue.rate;
    utterance.lang = ttsCue.voice_hint;
    window.speechSynthesis.speak(utterance);
  }, [ttsCue, ttsEnabled]);

  useEffect(() => {
    return () => {
      void stopVoice();
    };
  }, [stopVoice]);

  return {
    micActive,
    ttsEnabled,
    setTtsEnabled,
    voiceMode,
    sttSource,
    audioLevel,
    interimText,
    voiceError,
    toggleMic,
    stopVoice,
  };
}
