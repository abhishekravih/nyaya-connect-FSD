'use client';
import { useEffect, useRef, useState } from 'react';
import { Mic, Square, LoaderCircle } from 'lucide-react';
import { isRagConfigured } from '../services/apiClient';

const languages = ['Kannada', 'Hindi', 'English', 'Tamil'];
const SPEECH_LANG_MAP = {
  Kannada: 'kn-IN',
  Hindi: 'hi-IN',
  English: 'en-IN',
  Tamil: 'ta-IN',
};

export default function VoiceRecorderBar({ onAudioCaptured, disabled }) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [language, setLanguage] = useState('English');

  const recorder = useRef(null);
  const chunks = useRef([]);
  const streamRef = useRef(null);
  const recognitionRef = useRef(null);
  const transcriptRef = useRef('');

  useEffect(() => {
    if (!recording) return undefined;
    const id = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [recording]);

  useEffect(
    () => () => {
      streamRef.current?.getTracks().forEach((t) => t.stop());
      try {
        recognitionRef.current?.abort();
      } catch {
        // ignore
      }
    },
    []
  );

  function startSpeechCapture(selectedLang) {
    transcriptRef.current = '';
    if (typeof window === 'undefined') return;
    const SpeechRecognition =
      window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) return;
    try {
      const recognition = new SpeechRecognition();
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.lang = SPEECH_LANG_MAP[selectedLang] || 'en-IN';
      recognition.onresult = (event) => {
        let combined = '';
        for (let i = 0; i < event.results.length; i += 1) {
          combined += event.results[i][0]?.transcript || '';
        }
        transcriptRef.current = combined.trim();
      };
      recognition.onerror = () => {
        // Fall back silently if browser speech recognition is unavailable
      };
      recognition.start();
      recognitionRef.current = recognition;
    } catch {
      recognitionRef.current = null;
    }
  }

  async function toggle() {
    setError('');
    if (recording) {
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }
      recorder.current?.stop();
      setRecording(false);
      setBusy(true);
      return;
    }

    try {
      if (typeof window === 'undefined' || typeof navigator === 'undefined') {
        throw new Error('Voice recording is only available in a browser.');
      }
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
        throw new Error('Voice recording is not supported in this browser.');
      }

      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const r = new MediaRecorder(stream);
      recorder.current = r;
      chunks.current = [];
      startSpeechCapture(language);

      r.ondataavailable = (e) => {
        if (e.data.size) chunks.current.push(e.data);
      };

      r.onstop = async () => {
        const blob = new Blob(chunks.current, { type: r.mimeType || 'audio/webm' });
        stream.getTracks().forEach((t) => t.stop());
        streamRef.current = null;
        const capturedTranscript = transcriptRef.current;
        recognitionRef.current = null;
        try {
          await onAudioCaptured?.(blob, language, capturedTranscript);
        } catch (err) {
          setError(err.message || 'Could not process this recording.');
        } finally {
          setBusy(false);
        }
      };

      r.start();
      setSeconds(0);
      setRecording(true);
    } catch (err) {
      setError(
        err.name === 'NotAllowedError'
          ? 'Microphone permission was denied. Allow microphone access and try again.'
          : err.message || 'Could not start recording.'
      );
    }
  }

  const idleSubtext = isRagConfigured
    ? 'Speak clearly — transcribed via Whisper & routed to RAG'
    : 'Audio stays in this demo session';

  return (
    <div className="mt-5 rounded-2xl border border-border bg-surface p-3">
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={disabled || busy}
          onClick={toggle}
          aria-label={recording ? 'Stop recording' : 'Start voice question'}
          className={`grid h-11 w-11 place-items-center rounded-full transition-transform duration-150 active:scale-[0.97] ${
            recording ? 'bg-rose-600 text-white' : 'bg-orange text-background'
          } disabled:opacity-50`}
        >
          {busy ? (
            <LoaderCircle className="animate-spin" size={18} />
          ) : recording ? (
            <Square size={17} />
          ) : (
            <Mic size={19} />
          )}
        </button>
        <div className="min-w-[90px] flex-1">
          <p className="text-sm font-medium">
            {recording ? 'Listening…' : busy ? 'Transcribing…' : 'Ask by voice'}
          </p>
          <p className="text-xs text-text-muted">
            {recording
              ? `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(
                  seconds % 60
                ).padStart(2, '0')} · Speak clearly`
              : idleSubtext}
          </p>
        </div>
        <div
          aria-hidden="true"
          className={`flex h-8 items-center gap-1 ${recording ? '' : 'opacity-25'}`}
        >
          {Array.from({ length: 12 }, (_, i) => (
            <span
              key={i}
              className="w-1 animate-pulse rounded-full bg-orange"
              style={{
                height: `${8 + ((i * 7) % 20)}px`,
                animationDelay: `${i * 55}ms`,
              }}
            />
          ))}
        </div>
        <label className="sr-only" htmlFor="voice-lang">
          Recording language
        </label>
        <select
          id="voice-lang"
          data-voice-lang
          value={language}
          onChange={(e) => setLanguage(e.target.value)}
          className="rounded-lg border border-border bg-surface-2 px-2 py-2 text-sm focus:border-orange focus:outline-none"
        >
          {languages.map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-rose-300">
          {error}
        </p>
      )}
    </div>
  );
}
