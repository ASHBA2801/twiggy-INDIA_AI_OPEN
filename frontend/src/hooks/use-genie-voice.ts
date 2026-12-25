"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";

type Recognition = {
  start(): void; stop(): void; abort(): void;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
};
type RecognitionWindow = Window & { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };

export function useGenieVoice(onTranscript: (text: string) => void, active = true) {
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const [cloud, setCloud] = useState(false);
  const recognition = useRef<Recognition | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const recordingTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const alive = useRef(true);
  const discard = useRef(false);
  useEffect(() => {
    if (active) return;
    discard.current = true;
    recognition.current?.abort();
    if (recorder.current?.state === "recording") recorder.current.stop();
    stream.current?.getTracks().forEach((track) => track.stop());
    window.speechSynthesis?.cancel();
    audio.current?.pause();
    setListening(false);
  }, [active]);
  useEffect(() => {
    alive.current = true;
    return () => {
    alive.current = false;
    if (recordingTimer.current) clearTimeout(recordingTimer.current);
    recognition.current?.abort();
    if (recorder.current?.state === "recording") recorder.current.stop();
    stream.current?.getTracks().forEach((track) => track.stop());
    window.speechSynthesis?.cancel();
    audio.current?.pause();
    };
  }, []);

  async function startCloud() {
    try {
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!alive.current || discard.current) { media.getTracks().forEach((t) => t.stop()); return; }
      stream.current = media;
      const rec = new MediaRecorder(media);
      recorder.current = rec;
      const chunks: Blob[] = [];
      rec.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
      rec.onstop = async () => {
        if (recordingTimer.current) clearTimeout(recordingTimer.current);
        media.getTracks().forEach((t) => t.stop());
        if (!alive.current || discard.current) return;
        setListening(false);
        try {
          const blob = new Blob(chunks, { type: rec.mimeType });
          if (blob.size > 3_000_000) throw new Error("Recording is too long. Please try a shorter message.");
          const data = await new Promise<string>((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(String(reader.result).split(",")[1]);
            reader.onerror = () => reject(new Error("Could not read recording"));
            reader.readAsDataURL(blob);
          });
          const result = await apiFetch<{ text: string }>("/api/customer/genie/voice/transcribe", {
            method: "POST", body: JSON.stringify({ audio: data, mime_type: rec.mimeType }),
          });
          if (alive.current) onTranscript(result.text);
        } catch { if (alive.current) setError("Cloud transcription failed. Please try again or type your message."); }
      };
      rec.start();
      recordingTimer.current = setTimeout(() => { if (rec.state === "recording") rec.stop(); }, 60000);
      setListening(true);
    } catch { stream.current?.getTracks().forEach((track) => track.stop()); setError("Microphone unavailable. Check your browser permissions."); }
  }

  function toggleListening() {
    setError("");
    if (listening) { recognition.current?.stop(); if (recorder.current?.state === "recording") recorder.current.stop(); return; }
    discard.current = false;
    const w = window as RecognitionWindow;
    const Constructor = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (cloud) { void startCloud(); return; }
    if (!Constructor) { setError("Browser recognition is unavailable. Select cloud voice to send a recording to Gemini."); return; }
    try {
      const instance = new Constructor();
      recognition.current = instance;
      instance.onresult = (event) => onTranscript(Array.from(event.results).map((r) => r[0].transcript).join(" "));
      instance.onerror = () => { setError("Browser recognition failed. Select cloud voice and try again."); };
      instance.onend = () => { recognition.current = null; setListening(false); };
      instance.start(); setListening(true);
    } catch { setError("Browser recognition unavailable. Select cloud voice and try again."); }
  }

  async function cloudSpeak(text: string) {
    try {
      const result = await apiFetch<{ audio: string; mime_type: string }>("/api/customer/genie/voice/speak", { method: "POST", body: JSON.stringify({ text: text.slice(0, 2000) }) });
      if (!alive.current || discard.current) return;
      audio.current?.pause();
      audio.current = new Audio(`data:${result.mime_type};base64,${result.audio}`);
      await audio.current.play();
    } catch { if (alive.current) setError("Speech playback failed. Please try again."); }
  }
  function speak(text: string) {
    discard.current = false;
    setError("");
    if (cloud || !("speechSynthesis" in window)) { void cloudSpeak(text); return; }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.onerror = () => { if (alive.current) void cloudSpeak(text); };
    window.speechSynthesis.speak(utterance);
  }
  return { listening, error, cloud, setCloud, toggleListening, speak };
}
