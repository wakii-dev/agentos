/**
 * Speaking a mission. Off until the user asks: nothing listens on load. Uses the browser's
 * SpeechRecognition with vi-VN, which may send audio to the browser's provider, so the composer says
 * so next to the button. Unsupported browsers get no button at all.
 */
import { useCallback, useEffect, useRef, useState } from "react";

interface RecognitionResultEvent { results: ArrayLike<ArrayLike<{ transcript: string }>> }
interface Recognition {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((e: RecognitionResultEvent) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
type RecognitionCtor = new () => Recognition;

function recognitionCtor(): RecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function useSpeechInput(onText: (text: string) => void) {
  const [supported] = useState(() => recognitionCtor() !== null);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const active = useRef<Recognition | null>(null);
  const onTextRef = useRef(onText);
  onTextRef.current = onText;

  useEffect(() => () => { active.current?.abort(); }, []);

  const toggle = useCallback(() => {
    if (active.current) { active.current.stop(); return; }
    const Ctor = recognitionCtor();
    if (!Ctor) return;
    const rec = new Ctor();
    rec.lang = "vi-VN";
    rec.continuous = false;
    rec.interimResults = true;
    rec.onresult = (e) => { onTextRef.current(Array.from(e.results).map((r) => r[0]?.transcript ?? "").join(" ").trim()); };
    rec.onerror = (e) => { setError(e.error); };
    rec.onend = () => { active.current = null; setListening(false); };
    setError(null);
    active.current = rec;
    setListening(true);
    try {
      rec.start();
    } catch (err) {
      // start() throws if the browser refuses; leave the mic off and say why, never fail silently.
      active.current = null;
      setListening(false);
      setError(err instanceof Error ? err.message : "start-failed");
    }
  }, []);

  return { supported, listening, error, toggle };
}
