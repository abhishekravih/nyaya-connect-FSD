'use client';
import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { motion, useReducedMotion } from 'framer-motion';
import {
  AlertTriangle,
  ArrowUpRight,
  Compass,
  RotateCcw,
  Scale,
  Send,
  Sparkles,
  Trash2,
} from 'lucide-react';
import {
  askLegalQuestion,
  askLegalQuestionStream,
  checkRagHealth,
  detectMessageLanguage,
  getMessageDisplayMeta,
  isDemoMarketplace,
  isRagConfigured,
  parseBoldSegments,
  stripSentenceIdMarkers,
  submitVoiceQuery,
} from '../services/apiClient';
import { useBooking } from '../context/BookingContext';
import { useAuth } from '../context/AuthContext';
import CitationAccordion from './CitationAccordion';
import VoiceRecorderBar from './VoiceRecorderBar';

const CHAT_STORAGE_KEY = 'nyayaconnect-chat-v1';

let messageSeq = 0;
function createMessageId(prefix = 'msg') {
  messageSeq += 1;
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${messageSeq}`;
}

const starters = [
  'What are my rights if arrested?',
  'I received a defective refrigerator and the seller refuses a refund',
  'Can a state university deny admission based on religion or caste?',
  'How do I file an RTI application?',
];

const catColor = {
  Civil: '#3B6CF0',
  Consumer: '#14B8A6',
  Criminal: '#E11D48',
};

const urgencyStyles = {
  High: 'border-rose-500/30 bg-rose-500/10 text-rose-200',
  Medium: 'border-amber-500/30 bg-amber-500/10 text-amber-200',
  Low: 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200',
};

export default function ChatWindow() {
  const [messages, setMessages] = useState([]);
  const [hydrated, setHydrated] = useState(false);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [showManualVoiceLang, setShowManualVoiceLang] = useState(false);
  const lastVoiceRef = useRef(null);
  const [statusMessage, setStatusMessage] = useState('');
  const [error, setError] = useState('');
  const [lastFailedQuery, setLastFailedQuery] = useState('');
  const [ragStatus, setRagStatus] = useState({
    checked: !isRagConfigured,
    connected: false,
    chunks: null,
    mode: null,
  });

  const abortRef = useRef(null);
  const { setChatSummary } = useBooking();
  const { logActivity } = useAuth();

  useEffect(() => {
    try {
      const saved = sessionStorage.getItem(CHAT_STORAGE_KEY);
      if (saved) {
        const parsed = JSON.parse(saved);
        if (Array.isArray(parsed)) {
          setMessages(
            parsed.map((m) => ({
              ...m,
              id: m.id || createMessageId(m.role === 'user' ? 'usr' : 'ai'),
              streaming: false,
            }))
          );
          const lastUser = [...parsed].reverse().find((m) => m.role === 'user');
          const lastAi = [...parsed].reverse().find((m) => m.role === 'assistant');
          if (lastUser && lastAi?.answer_text) {
            setChatSummary(`${lastUser.text}\n\n${lastAi.answer_text}`);
          }
        }
      }
    } catch {
      // ignore corrupted sessionStorage
    } finally {
      setHydrated(true);
    }
  }, [setChatSummary]);

  useEffect(() => {
    if (!hydrated) return;
    try {
      const persistable = messages
        .filter((m) => !m.streaming)
        .map(({ streaming, ...rest }) => rest);
      sessionStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify(persistable.slice(-24)));
    } catch {
      // ignore storage quota failures
    }
  }, [messages, hydrated]);

  useEffect(() => {
    if (!isRagConfigured) return undefined;
    let active = true;
    checkRagHealth().then((status) => {
      if (active) {
        setRagStatus({ checked: true, ...status });
      }
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(
    () => () => {
      abortRef.current?.abort();
    },
    []
  );

  function buildHistory(currentMessages) {
    return currentMessages.slice(-6).map((m) => ({
      role: m.role,
      content: m.role === 'assistant' ? m.answer_text : m.text,
    }));
  }

  function clearChat() {
    abortRef.current?.abort();
    setMessages([]);
    setError('');
    setStatusMessage('');
    setLastFailedQuery('');
    setBusy(false);
    setChatSummary('');
    try {
      sessionStorage.removeItem(CHAT_STORAGE_KEY);
    } catch {
      // ignore
    }
  }

  async function ask(text, isRetry = false) {
    const query = String(text || '').trim();
    if (busy) return;
    if (query.length < 2) {
      setError('Please enter at least 2 characters for your legal question.');
      setLastFailedQuery('');
      return;
    }
    if (query.length > 1500) {
      setError('Question must be 1,500 characters or fewer.');
      setLastFailedQuery('');
      return;
    }

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    const cleanHistory = buildHistory(isRetry ? messages : messages);
    const aiId = createMessageId('ai');
    const streamPlaceholder = {
      id: aiId,
      role: 'assistant',
      answer_text: '',
      cited_articles: [],
      streaming: true,
    };

    const baseMessages = isRetry
      ? messages
      : [...messages, { id: createMessageId('usr'), role: 'user', text: query }];

    if (!isRetry) {
      setInput('');
    }
    setMessages([...baseMessages, streamPlaceholder]);
    setError('');
    setShowManualVoiceLang(false);
    setStatusMessage('Searching legal corpus…');
    setLastFailedQuery('');
    setBusy(true);

    try {
      const msgLang = detectMessageLanguage(query);
      const answer = await askLegalQuestionStream(
        query,
        msgLang,
        cleanHistory,
        controller.signal,
        {
          onStatus: (evt) => {
            if (evt?.message) setStatusMessage(evt.message);
          },
          onToken: (_delta, accumulated) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === aiId ? { ...m, answer_text: accumulated } : m
              )
            );
          },
        }
      );
      setMessages((prev) =>
        prev.map((m) =>
          m.id === aiId ? { ...answer, id: aiId, role: 'assistant', streaming: false } : m
        )
      );
      if (!answer.prompt_injection_detected) {
        setChatSummary(`${query}\n\n${answer.answer_text}`);
        logActivity('ASK_AI_TEXT', `Asked AI (${msgLang}): "${query.slice(0, 120)}"`, {
          language: msgLang,
          category: answer.recommended_category || null,
        });
      }
    } catch (e) {
      if (e?.name === 'AbortError') return;
      setMessages((prev) => prev.filter((m) => m.id !== aiId || m.answer_text));
      setError(e.message || 'Unable to get an answer right now.');
      setLastFailedQuery(e?.isValidationError ? '' : query);
    } finally {
      setStatusMessage('');
      setBusy(false);
    }
  }

  async function voice(blob, lang = 'auto', browserTranscript = '') {
    if (busy) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    lastVoiceRef.current = { blob, browserTranscript };
    setBusy(true);
    setStatusMessage('Transcribing voice…');
    setError('');
    setShowManualVoiceLang(false);
    setLastFailedQuery('');
    const history = buildHistory(messages);

    try {
      const result = await submitVoiceQuery(
        blob,
        lang,
        browserTranscript,
        history,
        controller.signal
      );
      const transcript = (result.transcript || '').trim();
      if (!transcript) {
        throw new Error('I could not understand the audio. Please try again, or type your question.');
      }
      if (result.fallback_notice) {
        setError(result.fallback_notice);
      }
      const perMessageLang = result.lang || detectMessageLanguage(transcript);

      // Step 4: For Hindi and Kannada, put transcript in input box so user can inspect/edit before Send
      if (perMessageLang === 'Hindi' || perMessageLang === 'Kannada' || !result.rag_response) {
        setInput(transcript);
        return;
      }

      // English voice keeps auto-send flow
      setMessages((m) => [
        ...m,
        { id: createMessageId('usr'), role: 'user', text: transcript },
        {
          ...result.rag_response,
          id: createMessageId('ai'),
          role: 'assistant',
          streaming: false,
        },
      ]);
      if (!result.rag_response.prompt_injection_detected) {
        setChatSummary(`${transcript}\n\n${result.rag_response.answer_text}`);
        logActivity('ASK_AI_VOICE', `Voice query (${perMessageLang}): "${transcript.slice(0, 120)}"`, {
          language: perMessageLang,
          category: result.rag_response.recommended_category || null,
        });
      }
    } catch (e) {
      if (e?.name === 'AbortError') return;
      setError(e.message || 'I could not understand the audio. Please try again, or type your question.');
      setShowManualVoiceLang(Boolean(lastVoiceRef.current?.blob));
    } finally {
      setStatusMessage('');
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <header className="mb-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="grid h-12 w-12 place-items-center rounded-2xl bg-orange/10 text-orange">
              <Scale />
            </span>
            <div>
              <p className="text-xs uppercase tracking-[.18em] text-orange">
                Constitutional RAG assistant
              </p>
              <h1 className="font-serif text-3xl sm:text-4xl">
                Clear answers. Grounded sources.
              </h1>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {isDemoMarketplace && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/40 bg-amber-500/10 px-3 py-1 text-xs font-medium text-amber-200">
                Demo mode
              </span>
            )}
            {isRagConfigured && (
              <span
                className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${
                  !ragStatus.checked
                    ? 'border-border bg-surface text-text-muted'
                    : ragStatus.connected
                    ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200'
                    : 'border-rose-500/30 bg-rose-500/10 text-rose-200'
                }`}
              >
                <i
                  className={`h-2 w-2 rounded-full ${
                    !ragStatus.checked
                      ? 'bg-text-muted'
                      : ragStatus.connected
                      ? 'bg-emerald-400'
                      : 'bg-rose-400'
                  }`}
                />
                {!ragStatus.checked
                  ? 'Connecting to RAG…'
                  : ragStatus.connected
                  ? `Live RAG${
                      ragStatus.mode === 'groq-live'
                        ? ' · Groq AI'
                        : ragStatus.mode === 'gemini-live'
                        ? ' · Gemini'
                        : ''
                    }${ragStatus.chunks ? ` · ${ragStatus.chunks} provisions` : ''}`
                  : 'RAG offline'}
              </span>
            )}
            {messages.length > 0 && (
              <button
                type="button"
                onClick={clearChat}
                className="inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1 text-xs text-text-muted transition duration-150 hover:border-orange/50 hover:text-peach active:scale-[0.97]"
              >
                <Trash2 size={13} />
                Clear chat
              </button>
            )}
          </div>
        </div>
        <p className="mt-3 max-w-2xl text-sm leading-6 text-text-muted">
          Ask a question about your rights under Indian law. Responses are
          grounded via ChromaDB retrieval and are informational, not formal
          legal advice. Chats are kept in your current browser tab session only
          and clear automatically when you close the tab.
        </p>
      </header>

      <div className="min-h-[280px] space-y-5 rounded-3xl border border-border bg-white/[.025] p-4 sm:p-6">
        {messages.length === 0 ? (
          <div className="flex min-h-[250px] flex-col justify-center">
            <div className="mx-auto grid h-12 w-12 place-items-center rounded-2xl bg-peach/10 text-peach">
              <Sparkles />
            </div>
            <p className="mt-4 text-center text-sm text-text-muted">
              What would you like to understand?
            </p>
            <div className="mt-5 flex flex-wrap justify-center gap-2">
              {starters.map((s) => (
                <button
                  type="button"
                  key={s}
                  onClick={() => ask(s)}
                  className="rounded-full border border-border bg-surface px-3 py-2 text-left text-xs text-text-muted transition duration-150 hover:border-orange/60 hover:text-peach active:scale-[0.97]"
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((m) => <Message key={m.id} message={m} />)
        )}
        {busy && (
          <div className="flex items-center gap-2 text-sm text-peach">
            <span className="flex gap-1">
              <i className="h-1.5 w-1.5 animate-bounce rounded-full bg-orange" />
              <i className="h-1.5 w-1.5 animate-bounce rounded-full bg-orange [animation-delay:120ms]" />
              <i className="h-1.5 w-1.5 animate-bounce rounded-full bg-orange [animation-delay:240ms]" />
            </span>
            <span>{statusMessage || 'Searching legal corpus & preparing your answer…'}</span>
          </div>
        )}
        <div aria-live="polite" className="sr-only">
          {busy ? 'Assistant is answering' : ''}
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2.5 text-sm text-rose-200"
        >
          <span>{error}</span>
          {lastFailedQuery && (
            <button
              type="button"
              onClick={() => ask(lastFailedQuery, true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-rose-400/40 px-2.5 py-1 text-xs font-medium text-rose-100 transition hover:bg-rose-500/20 active:scale-[0.97]"
            >
              <RotateCcw size={12} />
              Retry
            </button>
          )}
          {showManualVoiceLang && lastVoiceRef.current?.blob && (
            <div className="flex w-full flex-wrap items-center gap-2 pt-1 text-xs text-rose-100/90">
              <span className="underline decoration-rose-400/60 underline-offset-2">
                Choose language manually:
              </span>
              {['Kannada', 'Hindi', 'English'].map((choice) => (
                <button
                  key={choice}
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    voice(
                      lastVoiceRef.current.blob,
                      choice,
                      lastVoiceRef.current.browserTranscript
                    )
                  }
                  className="rounded-lg border border-rose-400/40 px-2 py-0.5 text-xs font-medium text-rose-100 transition hover:bg-rose-500/20 active:scale-[0.97]"
                >
                  {choice}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(input);
        }}
        className="mt-4 flex gap-2 rounded-2xl border border-border bg-surface p-2 focus-within:border-orange/60"
      >
        <label htmlFor="question" className="sr-only">
          Your legal question
        </label>
        <input
          id="question"
          value={input}
          maxLength={1500}
          onPaste={(e) => {
            const pasted = e.clipboardData?.getData('text') || '';
            const nextLen = input.length + pasted.length;
            if (nextLen > 1500) {
              setError('Pasted text was shortened to 1,500 characters.');
              setLastFailedQuery('');
            }
          }}
          onChange={(e) => {
            setInput(e.target.value);
            if (error) setError('');
          }}
          placeholder="Ask about a constitutional right, BNSS, BNS, CPA, or RTI…"
          className="min-w-0 flex-1 bg-transparent px-3 text-sm outline-none placeholder:text-text-muted"
        />
        {input.length >= 1200 && (
          <span
            aria-live="polite"
            className={`self-center px-1.5 text-[11px] tabular-nums ${
              input.length >= 1500 ? 'text-amber-300' : 'text-text-muted'
            }`}
          >
            {input.length}/1500
          </span>
        )}
        <button
          type="submit"
          disabled={busy || !input.trim()}
          aria-label="Send question"
          className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-orange text-background transition-transform duration-150 active:scale-[0.97] disabled:opacity-40"
        >
          <Send size={17} />
        </button>
      </form>

      <VoiceRecorderBar disabled={busy} onAudioCaptured={voice} />
      <p className="mt-2 text-center text-xs text-text-muted">
        Available in English, Hindi and Kannada.
      </p>
    </div>
  );
}

function FormattedLegalText({ text }) {
  const cleaned = stripSentenceIdMarkers(text || '');
  const segments = parseBoldSegments(cleaned);
  return (
    <>
      {segments.map((seg, idx) =>
        seg.bold ? (
          <strong key={idx} className="font-semibold text-text-primary">
            {seg.text}
          </strong>
        ) : (
          <span key={idx}>{seg.text}</span>
        )
      )}
    </>
  );
}

function Message({ message: m }) {
  const prefersReducedMotion = useReducedMotion();
  const isAI = m.role === 'assistant';
  const bodyText = isAI ? m.answer_text || '' : m.text || '';

  const uniqueIds = Array.from(
    new Set((m.cited_articles || []).map((a) => a.article_number).filter(Boolean))
  );
  const hasCitations = uniqueIds.length > 0;
  const {
    isBlocked,
    isOos,
    hideMeta,
    showLawyerCta,
    statusPillText,
  } = getMessageDisplayMeta(m, uniqueIds);
  const isStreaming = Boolean(isAI && m.streaming);
  const category = m.recommended_category || 'Civil';

  const statusPillClass = isBlocked
    ? 'border-rose-500/40 bg-rose-500/15 text-rose-200'
    : isOos
    ? 'border-amber-500/30 bg-amber-500/10 text-amber-200'
    : 'border-peach/20 bg-peach/10 text-peach';

  return (
    <motion.article
      initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2, ease: [0.23, 1, 0.32, 1] }}
      className={`min-w-0 ${isAI ? 'mr-3 sm:mr-10' : 'ml-8 sm:ml-16'}`}
    >
      <div
        className={`whitespace-pre-wrap break-words rounded-2xl p-4 text-sm leading-7 ${
          isAI
            ? isBlocked
              ? 'border border-rose-500/40 bg-rose-950/20 text-text-primary'
              : 'border border-border bg-surface text-text-primary'
            : 'bg-orange text-background'
        }`}
      >
        {bodyText ? (
          <FormattedLegalText text={bodyText} />
        ) : isStreaming ? (
          'Connecting to legal knowledge base…'
        ) : (
          ''
        )}
        {isStreaming && bodyText && (
          <span
            aria-hidden="true"
            className="ml-1 inline-block h-4 w-1.5 align-middle bg-orange/80 animate-pulse"
          />
        )}
      </div>

      {isAI && !isStreaming && (
        <>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span
              className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold ${statusPillClass}`}
            >
              {statusPillText}
            </span>
            {!hideMeta && m.urgency_level && (
              <span
                className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold ${
                  urgencyStyles[m.urgency_level] || urgencyStyles.Low
                }`}
              >
                Urgency: {m.urgency_level}
              </span>
            )}
            {typeof m.confidence_score === 'number' && (
              <span className="text-xs text-text-muted">
                Confidence {Math.round(m.confidence_score * 100)}%
              </span>
            )}
            {typeof m.execution_time_seconds === 'number' && (
              <span className="text-xs text-text-muted">
                {m.execution_time_seconds.toFixed(2)}s
              </span>
            )}
          </div>

          {!hideMeta && m.urgency_level === 'High' && (
            <div
              role="alert"
              className="mt-3 flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-500/15 p-3.5 text-xs leading-5 text-rose-100"
            >
              <AlertTriangle size={16} className="mt-0.5 shrink-0 text-rose-400" />
              <div className="space-y-1">
                <p className="font-semibold text-rose-200">
                  Urgent Legal Safeguard — Immediate Counsel Recommended
                </p>
                <p>
                  For free 24×7 emergency legal aid in India, call{' '}
                  <a
                    href="tel:15100"
                    className="font-bold underline decoration-rose-400 underline-offset-2 hover:text-white"
                  >
                    NALSA Legal Aid Helpline 15100
                  </a>{' '}
                  or contact your nearest District Legal Services Authority (DLSA), or hire a verified advocate below.
                </p>
              </div>
            </div>
          )}

          {!hideMeta && m.suggested_action && (
            <div className="mt-3 flex items-start gap-2 rounded-xl border border-border bg-black/20 p-3 text-xs leading-5 text-text-muted">
              <Compass size={15} className="mt-0.5 shrink-0 text-orange" />
              <span>
                <strong className="text-text-primary">Suggested action: </strong>
                <FormattedLegalText text={m.suggested_action} />
              </span>
            </div>
          )}

          {hasCitations && <CitationAccordion articles={m.cited_articles} />}

          {showLawyerCta && (
            <Link
              href={`/marketplace?category=${encodeURIComponent(category)}`}
              style={{ '--cta': catColor[category] || catColor.Civil }}
              className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--cta)]/30 bg-[var(--cta)]/10 p-3 text-sm transition hover:brightness-125"
            >
              <span>
                Need a <b style={{ color: 'var(--cta)' }}>{category}</b> Lawyer
                for this issue? View Verified Lawyers with Upfront Fees
              </span>
              <ArrowUpRight size={17} style={{ color: 'var(--cta)' }} />
            </Link>
          )}

          {m.disclaimer && (
            <p className="mt-2 text-[11px] leading-4 text-text-muted">
              {m.disclaimer}
            </p>
          )}
        </>
      )}
    </motion.article>
  );
}
