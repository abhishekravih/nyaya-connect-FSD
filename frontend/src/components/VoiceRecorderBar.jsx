'use client';
import { useEffect, useRef, useState } from 'react';
import { Mic, Square, LoaderCircle } from 'lucide-react';
import { isRagConfigured } from '../services/apiClient';

const supportedPrompt = 'Speak in English, Hindi, or Kannada — auto-detected per recording';

export default function VoiceRecorderBar({ onAudioCaptured, disabled }) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const recorder = useRef(null);
  const chunks = useRef([]);
  const streamRef = useRef(null);
  const recognitionRef = useRef(null);
  const transcriptRef = useRef('');
  const recordStartRef = useRef(0);
  const stopTimerRef = useRef(null);

  useEffect(() => {
    if (!recording) return undefined;
    const id = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [recording]);

  useEffect(
    () => () => {
      if (stopTimerRef.current) clearTimeout(stopTimerRef.current);
      streamRef.current?.getTracks().forEach((t) => t.stop());
      try {
        recognitionRef.current?.abort();
      } catch {
        // ignore
      }
    },
    []
  );

  function startSpeechCapture() {
    transcriptRef.current = '';
    if (typeof window === 'undefined') return;
    const SpeechRecognition =
      window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) return;
    try {
      const recognition = new SpeechRecognition();
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.lang = 'en-IN';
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
      const elapsed = Date.now() - recordStartRef.current;
      const minRemaining = Math.max(0, 1000 - elapsed);
      const tailDelay = minRemaining + 400;
      setRecording(false);
      setBusy(true);
      stopTimerRef.current = setTimeout(() => {
        try {
          recognitionRef.current?.stop();
        } catch {
          // ignore
        }
        recorder.current?.stop();
      }, tailDelay);
      return;
    }

    try {
      if (typeof window === 'undefined' || typeof navigator === 'undefined') {
        throw new Error('Voice recording is only available in a browser.');
      }
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
        throw new Error('Voice recording is not supported in this browser.');
      }

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      streamRef.current = stream;
      const preferredMime =
        typeof MediaRecorder.isTypeSupported === 'function' &&
        MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
          ? 'audio/webm;codecs=opus'
          : typeof MediaRecorder.isTypeSupported === 'function' &&
            MediaRecorder.isTypeSupported('audio/webm')
          ? 'audio/webm'
          : '';
      const r = preferredMime
        ? new MediaRecorder(stream, { mimeType: preferredMime })
        : new MediaRecorder(stream);
      recorder.current = r;
      chunks.current = [];
      startSpeechCapture();

      r.ondataavailable = (e) => {
        if (e.data.size) chunks.current.push(e.data);
      };

      r.onstop = async () => {
        const blob = new Blob(chunks.current, { type: r.mimeType || 'audio/webm' });
        stream.getTracks().forEach((t) => t.stop());
        streamRef.current = null;
        const capturedTranscript = transcriptRef.current;
        recognitionRef.current = null;
        if (blob.size < 400) {
          setError('I could not hear you. Please speak closer to the microphone.');
          setBusy(false);
          return;
        }
        try {
          await onAudioCaptured?.(blob, 'auto', capturedTranscript);
        } catch (err) {
          setError(err.message || 'Could not process this recording.');
        } finally {
          setBusy(false);
        }
      };

      recordStartRef.current = Date.now();
      r.start(250);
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
    ? supportedPrompt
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
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-rose-300">
          {error}
        </p>
      )}
    </div>
  );
}
