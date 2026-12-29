"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  ConnectionState,
  LogLevel,
  Room,
  RoomEvent,
  setLogLevel,
  Track,
} from "livekit-client";
import {
  getLiveKitToken,
  synthesizeSpeechAudio,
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
  const lastSpeechAtRef = useRef<number>(0);
  const clipStartedAtRef = useRef<number>(0);
  const sawSpeechInWindowRef = useRef(false);
  const sttBusyRef = useRef(false);
  const stoppingRef = useRef(false);
  const connectingRef = useRef(false);
  const connectGenRef = useRef(0);
  const lkTrackRef = useRef<MediaStreamTrack | null>(null);
  const ttsAudioRef = useRef<HTMLAudioElement | null>(null);
  const ttsBlobUrlRef = useRef<string | null>(null);
  const mountedRef = useRef(true);

  const identityRef = useRef(identity);
  identityRef.current = identity;
  const onTranscriptRef = useRef(onTranscriptChunk);
  onTranscriptRef.current = onTranscriptChunk;

  const disconnectRoomSafely = useCallback(async (room: Room) => {
    setLogLevel(LogLevel.silent);
    try {
      if (room.state !== ConnectionState.Disconnected) {
        await room.disconnect(true);
      }
    } catch {
      // Ignore browser-initiated DataChannel abort during intentional teardown
    } finally {
      setLogLevel(LogLevel.warn);
      lkTrackRef.current?.stop();
      lkTrackRef.current = null;
    }
  }, []);

  const stopVoice = useCallback(async () => {
    connectGenRef.current += 1;
    connectingRef.current = false;
    if (stoppingRef.current) return;
    stoppingRef.current = true;
    try {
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

      const activeRoom = roomRef.current;
      roomRef.current = null;
      if (activeRoom) {
        await disconnectRoomSafely(activeRoom);
      }
    } finally {
      stoppingRef.current = false;
    }
  }, [disconnectRoomSafely, sessionId]);

  const toggleMic = useCallback(async () => {
    if (micActiveRef.current || connectingRef.current) {
      await stopVoice();
      return;
    }

    const gen = ++connectGenRef.current;
    connectingRef.current = true;
    setVoiceError(null);
    browserSttWorkingRef.current = false;
    geminiSttEnabledRef.current = false;
    speechActiveSinceRef.current = null;
    sawSpeechInWindowRef.current = false;
    sttBusyRef.current = false;
    setSttSource("browser");

    try {
      if (navigator.mediaDevices?.getUserMedia) {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
            channelCount: 1,
          },
        });
        if (!mountedRef.current || connectGenRef.current !== gen) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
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
          if (avg > 8) {
            const now = performance.now();
            lastSpeechAtRef.current = now;
            sawSpeechInWindowRef.current = true;
            if (speechActiveSinceRef.current === null) {
              speechActiveSinceRef.current = now;
            } else if (
              !browserSttWorkingRef.current &&
              !geminiSttEnabledRef.current &&
              now - speechActiveSinceRef.current > 1800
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

      // Start LiveKit non-fatally using a single cloned mic track so local STT
      // never blocks or breaks if WebRTC signaling/publish hits a timeout.
      try {
        const tokenInfo = await getLiveKitToken(identityRef.current, sessionId);
        if (!mountedRef.current || connectGenRef.current !== gen) return;
        setVoiceMode(tokenInfo.mode);

        if (
          tokenInfo.mode === "livekit" &&
          tokenInfo.livekit_url &&
          tokenInfo.token
        ) {
          const room = new Room({
            adaptiveStream: true,
            dynacast: true,
          });
          roomRef.current = room;
          room.on(RoomEvent.Disconnected, () => {
            if (roomRef.current === room) {
              roomRef.current = null;
            }
          });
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

          await room.connect(tokenInfo.livekit_url, tokenInfo.token, {
            autoSubscribe: true,
          });

          if (!mountedRef.current || connectGenRef.current !== gen) {
            if (roomRef.current === room) roomRef.current = null;
            await disconnectRoomSafely(room);
            return;
          }

          if (tokenInfo.can_publish) {
            const baseTrack = streamRef.current?.getAudioTracks()[0];
            if (baseTrack && room.state === ConnectionState.Connected) {
              const lkTrack = baseTrack.clone();
              lkTrackRef.current = lkTrack;
              await room.localParticipant.publishTrack(lkTrack, {
                source: Track.Source.Microphone,
              });
            }
          }
        }
      } catch (lkErr) {
        const staleRoom = roomRef.current;
        roomRef.current = null;
        if (staleRoom) {
          await disconnectRoomSafely(staleRoom);
        }
        if (mountedRef.current && connectGenRef.current === gen) {
          setVoiceMode("browser_fallback");
          setVoiceError(
            `LiveKit voice room unavailable (${lkErr instanceof Error ? lkErr.message : "timeout"}) — continuing with local mic & AI STT.`,
          );
        }
      }

      if (!mountedRef.current || connectGenRef.current !== gen) return;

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
        // Silence-aware VAD segmentation: records the full phrase and only sends
        // to Gemini STT after a natural ~1.1s pause (or 10s max), avoiding chopped words.
        sttLoopTimerRef.current = setInterval(() => {
          if (!micActiveRef.current || !geminiSttEnabledRef.current || !sttStreamRef.current) {
            return;
          }

          const now = performance.now();
          const activeRec = sttRecorderRef.current;

          if (activeRec && activeRec.state === "recording") {
            const silentMs = now - lastSpeechAtRef.current;
            const durationMs = now - clipStartedAtRef.current;
            if (silentMs >= 1100 || durationMs >= 10000) {
              try {
                activeRec.stop();
              } catch {
                sttRecorderRef.current = null;
                sttBusyRef.current = false;
                setInterimText("");
              }
            }
            return;
          }

          if (sttBusyRef.current || !sawSpeechInWindowRef.current) {
            return;
          }

          sawSpeechInWindowRef.current = false;
          sttBusyRef.current = true;
          clipStartedAtRef.current = now;
          setInterimText("Listening to your phrase...");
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
              if (clipBlob.size <= 1200) {
                setInterimText("");
                sttBusyRef.current = false;
                return;
              }
              setInterimText("Transcribing clearly...");
              void (async () => {
                try {
                  const res = await transcribeVoiceChunk(
                    identityRef.current,
                    sessionId,
                    clipBlob,
                  );
                  const cleaned = res.text.trim();
                  if (cleaned.length >= 2) {
                    onTranscriptRef.current(cleaned, 0.94);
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
          } catch {
            sttBusyRef.current = false;
            setInterimText("");
          }
        }, 250);
      }
    } catch (err) {
      await stopVoice();
      setVoiceError(
        err instanceof Error ? err.message : "Microphone access failed",
      );
    } finally {
      if (connectGenRef.current === gen) {
        connectingRef.current = false;
      }
    }
  }, [disconnectRoomSafely, sessionId, stopVoice]);

  const stopTtsAudio = useCallback(() => {
    if (ttsAudioRef.current) {
      ttsAudioRef.current.pause();
      ttsAudioRef.current.src = "";
      ttsAudioRef.current = null;
    }
    if (ttsBlobUrlRef.current) {
      URL.revokeObjectURL(ttsBlobUrlRef.current);
      ttsBlobUrlRef.current = null;
    }
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // Ignore synthesis cancel errors
      }
    }
  }, []);

  const primeTts = useCallback(() => {
    if (typeof window === "undefined") return;
    stopTtsAudio();
    setVoiceError(null);
  }, [stopTtsAudio]);

  useEffect(() => {
    if (!ttsEnabled || !ttsCue || typeof window === "undefined") return;

    let cancelled = false;
    stopTtsAudio();
    setVoiceError(null);

    const playBrowserFallback = () => {
      if (!("speechSynthesis" in window)) return;
      const synth = window.speechSynthesis;
      synth.resume();
      const utterance = new SpeechSynthesisUtterance(ttsCue.text);
      utterance.lang = ttsCue.voice_hint || "en-US";
      utterance.pitch = ttsCue.pitch;
      utterance.rate = ttsCue.rate;
      utterance.onerror = (ev) => {
        if (ev.error !== "interrupted" && ev.error !== "canceled") {
          setVoiceError(
            `AI voice playback failed (${ev.error}). Check OS sound/TTS voices.`,
          );
        }
      };
      synth.speak(utterance);
    };

    void (async () => {
      try {
        const blob = await synthesizeSpeechAudio(
          identityRef.current,
          sessionId,
          ttsCue.persona_id,
          ttsCue.text,
        );
        if (cancelled) return;
        const url = URL.createObjectURL(blob);
        ttsBlobUrlRef.current = url;
        const audio = new Audio(url);
        audio.volume = 1;
        ttsAudioRef.current = audio;
        audio.onended = () => {
          if (ttsAudioRef.current === audio) {
            stopTtsAudio();
          }
        };
        audio.onerror = () => {
          if (!cancelled) {
            stopTtsAudio();
            setVoiceError("Audio playback blocked or failed in browser.");
          }
        };
        await audio.play();
      } catch {
        if (!cancelled) {
          playBrowserFallback();
        }
      }
    })();

    return () => {
      cancelled = true;
      stopTtsAudio();
    };
  }, [sessionId, stopTtsAudio, ttsCue, ttsEnabled]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      connectGenRef.current += 1;
      if (
        micActiveRef.current ||
        connectingRef.current ||
        roomRef.current ||
        streamRef.current
      ) {
        void stopVoice();
      }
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
    primeTts,
  };
}
