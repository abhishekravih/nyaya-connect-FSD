import lawyers from '../mocks/lawyers.json';
import responses from '../mocks/rag_responses.json';

const mocked = process.env.NEXT_PUBLIC_USE_MOCKS !== 'false';
const RAG_API_URL = (process.env.NEXT_PUBLIC_RAG_API_URL || '').replace(/\/+$/, '');

export const isRagConfigured = Boolean(RAG_API_URL);
export const isDemoMarketplace = mocked;

const LANG_CODE_MAP = {
  english: 'en',
  hindi: 'hi',
  kannada: 'kn',
  tamil: 'ta',
  telugu: 'te',
  marathi: 'mr',
  bengali: 'bn',
};

const SAMPLE_VOICE_TRANSCRIPTS = {
  Kannada: 'ನನ್ನನ್ನು ಬಂಧಿಸಿದರೆ ನನಗೆ ಯಾವ ಹಕ್ಕುಗಳಿವೆ?',
  Hindi: 'गिरफ्तार होने पर मेरे क्या अधिकार हैं?',
  Tamil: 'கைது செய்யப்பட்டால் எனக்கு என்ன உரிமைகள் உள்ளன?',
  English: 'What are my rights if arrested?',
};

const wait = () => new Promise((resolve) => setTimeout(resolve, 300 + Math.random() * 500));

export function sanitizeChatInput(text, maxLen = 2000) {
  return String(text || '')
    .replace(/[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]/g, '')
    .replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, '')
    .trim()
    .slice(0, maxLen);
}

export function sanitizeHistory(chatHistory) {
  if (!Array.isArray(chatHistory)) return [];
  return chatHistory
    .slice(-6)
    .filter((t) => t && (t.role === 'user' || t.role === 'assistant'))
    .map((t) => ({
      role: t.role,
      content: sanitizeChatInput(t.content, 1000),
    }))
    .filter((t) => t.content.length > 0);
}

function toLanguageCode(lang = 'English') {
  const normalized = String(lang).trim().toLowerCase();
  if (LANG_CODE_MAP[normalized]) return LANG_CODE_MAP[normalized];
  const prefix = normalized.split('-')[0];
  return prefix || 'en';
}

function toRagEndpoint(path) {
  if (RAG_API_URL.endsWith('/api/v1')) {
    return `${RAG_API_URL}${path}`;
  }
  return `${RAG_API_URL}/api/v1${path}`;
}

async function parseErrorDetail(res, fallback) {
  try {
    const data = await res.json();
    if (typeof data?.detail === 'string' && data.detail.trim()) {
      return data.detail;
    }
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      return data.detail.map((d) => d?.msg || JSON.stringify(d)).join('; ');
    }
  } catch {
    // ignore JSON parse failure
  }
  return fallback;
}

function normalizeCitation(item) {
  const articleNumber = String(item?.article_number || item?.article || '').trim();
  const part = String(item?.part || '').trim();
  const title = String(item?.title || part || articleNumber || 'Legal Provision').trim();
  const excerpt = String(
    item?.excerpt || item?.exact_quote || item?.relevance_summary || ''
  ).trim();
  return {
    article_number: articleNumber,
    part,
    title,
    excerpt,
  };
}

export function normalizeRagResponse(data) {
  const rawCited =
    Array.isArray(data?.cited_articles) && data.cited_articles.length > 0
      ? data.cited_articles
      : Array.isArray(data?.articles)
      ? data.articles
      : [];

  const seen = new Set();
  const cited_articles = [];
  for (const item of rawCited) {
    const normalized = normalizeCitation(item);
    if (!normalized.article_number && !normalized.excerpt) continue;
    const dedupeKey = `${normalized.article_number}|${normalized.part}|${normalized.excerpt}`;
    if (!seen.has(dedupeKey)) {
      seen.add(dedupeKey);
      cited_articles.push(normalized);
    }
  }

  return {
    answer_text: data?.answer_text || data?.answer || data?.explanation || '',
    cited_articles,
    recommended_category:
      data?.recommended_category || data?.recommended_case_category || 'Civil',
    urgency_level: data?.urgency_level || null,
    suggested_action: data?.suggested_action || '',
    consult_lawyer_immediately: Boolean(data?.consult_lawyer_immediately),
    prompt_injection_detected: Boolean(data?.prompt_injection_detected),
    is_out_of_scope: Boolean(data?.is_out_of_scope),
    disclaimer: data?.disclaimer || '',
    execution_time_seconds:
      typeof data?.execution_time_seconds === 'number'
        ? data.execution_time_seconds
        : null,
    confidence_score:
      typeof data?.confidence_score === 'number' ? data.confidence_score : null,
  };
}

async function request(path, options = {}) {
  const base = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!base) throw new Error('Set NEXT_PUBLIC_API_BASE_URL to use the live API.');
  const res = await fetch(`${base}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options.headers },
  });
  if (!res.ok) {
    throw new Error(await parseErrorDetail(res, `Request failed (${res.status})`));
  }
  return res.json();
}

/**
 * Checks whether the configured RAG microservice is reachable and reports indexed chunks.
 */
export async function checkRagHealth() {
  if (!RAG_API_URL) {
    return { configured: false, connected: false };
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4000);
  try {
    const res = await fetch(toRagEndpoint('/rag/health'), {
      signal: controller.signal,
    });
    if (!res.ok) {
      return { configured: true, connected: false, error: `HTTP ${res.status}` };
    }
    const data = await res.json();
    return {
      configured: true,
      connected: true,
      chunks: data?.vector_store?.total_chunks ?? null,
      mode: data?.llm_engine?.mode || 'rag',
    };
  } catch (err) {
    return {
      configured: true,
      connected: false,
      error: err?.message || 'RAG service unreachable',
    };
  } finally {
    clearTimeout(timer);
  }
}

export async function getLawyers(filters = {}) {
  if (!mocked) return request(`/lawyers?${new URLSearchParams(filters)}`);
  await wait();
  return lawyers.filter((l) => !filters.category || l.category === filters.category);
}

export async function getLawyerById(id) {
  if (!mocked) return request(`/lawyers/${id}`);
  await wait();
  return lawyers.find((l) => l.lawyer_id === id) || null;
}

/**
 * Queries the live RAG microservice when NEXT_PUBLIC_RAG_API_URL is set,
 * falling back to the backend bridge or local mock fixtures.
 */
export async function askLegalQuestion(
  query,
  lang = 'English',
  chatHistory = [],
  signal
) {
  const trimmed = sanitizeChatInput(query, 2000);

  if (RAG_API_URL) {
    if (trimmed.length < 2) {
      throw new Error('Please enter at least 2 characters for your legal question.');
    }
    const res = await fetch(toRagEndpoint('/rag/ask'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal,
      body: JSON.stringify({
        query: trimmed,
        language: toLanguageCode(lang),
        chat_history: sanitizeHistory(chatHistory),
        top_k: 4,
      }),
    });
    if (!res.ok) {
      throw new Error(
        await parseErrorDetail(res, `RAG service failed (${res.status})`)
      );
    }
    return normalizeRagResponse(await res.json());
  }

  if (!mocked) {
    const data = await request('/legal-question', {
      method: 'POST',
      signal,
      body: JSON.stringify({
        query: trimmed,
        lang,
        chat_history: sanitizeHistory(chatHistory),
      }),
    });
    return normalizeRagResponse(data);
  }

  await wait();
  const q = trimmed.toLowerCase();
  return (
    responses.find((r) => r.query_keywords.some((k) => q.includes(k))) || {
      answer_text: `I could not find a close constitutional match for “${trimmed}” in this demo. Consumer product disputes are generally handled under consumer protection law, which is outside this constitutional sources demo. A consumer lawyer can help you assess the available remedies.`,
      cited_articles: [],
      recommended_category: /defective|product|refund|consumer|warranty/.test(q)
        ? 'Consumer'
        : 'Civil',
      confidence_score: 0.32,
    }
  );
}

function parseSseBlock(block) {
  let eventName = 'message';
  const dataLines = [];
  for (const rawLine of block.split(/\r?\n/)) {
    if (!rawLine || rawLine.startsWith(':')) continue;
    if (rawLine.startsWith('event:')) {
      eventName = rawLine.slice(6).trim();
    } else if (rawLine.startsWith('data:')) {
      dataLines.push(rawLine.slice(5).trimStart());
    }
  }
  if (!dataLines.length) return null;
  const rawPayload = dataLines.join('\n');
  try {
    return { event: eventName, data: JSON.parse(rawPayload) };
  } catch {
    return { event: eventName, data: rawPayload };
  }
}

/**
 * Streams live RAG answer tokens via POST /api/v1/rag/ask/stream (SSE)
 * and invokes callbacks `{ onStatus, onToken }`, resolving with the final normalized payload.
 */
export async function askLegalQuestionStream(
  query,
  lang = 'English',
  chatHistory = [],
  signal,
  handlers = {}
) {
  const { onStatus, onToken } = handlers;
  const trimmed = sanitizeChatInput(query, 2000);

  if (trimmed.length < 2) {
    throw new Error('Please enter at least 2 characters for your legal question.');
  }

  if (!RAG_API_URL) {
    const res = await askLegalQuestion(trimmed, lang, chatHistory, signal);
    if (res?.answer_text) onToken?.(res.answer_text, res.answer_text);
    return res;
  }

  const res = await fetch(toRagEndpoint('/rag/ask/stream'), {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
    },
    signal,
    body: JSON.stringify({
      query: trimmed,
      language: toLanguageCode(lang),
      chat_history: sanitizeHistory(chatHistory),
      top_k: 4,
    }),
  });

  if (!res.ok) {
    throw new Error(
      await parseErrorDetail(res, `RAG service failed (${res.status})`)
    );
  }

  const contentType = res.headers?.get('content-type') || '';
  if (!res.body || contentType.includes('application/json')) {
    const normalized = normalizeRagResponse(await res.json());
    if (normalized.answer_text) onToken?.(normalized.answer_text, normalized.answer_text);
    return normalized;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  let accumulated = '';
  let finalNormalized = null;

  const processFrames = (chunkText) => {
    buffer += chunkText;
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() || '';
    for (const part of parts) {
      const evt = parseSseBlock(part);
      if (!evt) continue;
      if (evt.event === 'status') {
        onStatus?.(evt.data);
      } else if (evt.event === 'token') {
        const delta = evt.data?.delta || '';
        if (delta) {
          accumulated += delta;
          onToken?.(delta, accumulated);
        }
      } else if (evt.event === 'done') {
        finalNormalized = normalizeRagResponse(evt.data);
      } else if (evt.event === 'error') {
        throw new Error(evt.data?.detail || 'RAG stream error');
      }
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    processFrames(decoder.decode(value, { stream: true }));
  }
  const trailing = decoder.decode();
  if (trailing || buffer.trim()) {
    processFrames((trailing || '') + '\n\n');
  }

  if (finalNormalized) return finalNormalized;
  if (accumulated) {
    return normalizeRagResponse({ answer: accumulated });
  }
  throw new Error('RAG stream ended without a response payload.');
}

const VOICE_BCP47_MAP = {
  english: 'en-IN',
  hindi: 'hi-IN',
  kannada: 'kn-IN',
  tamil: 'ta-IN',
  telugu: 'te-IN',
  marathi: 'mr-IN',
  bengali: 'bn-IN',
};

/**
 * Transcribes recorded voice audio via the RAG Whisper endpoint or backend multipart voice route,
 * and returns `{ transcript, source, lang, rag_response? }` without JSON-stringifying Blobs.
 */
export async function submitVoiceQuery(
  blob,
  lang = 'English',
  browserTranscript = '',
  chatHistory = [],
  signal
) {
  if (RAG_API_URL) {
    const formData = new FormData();
    if (blob && blob.size > 0) {
      formData.append('audio_file', blob, 'voice_query.webm');
    }
    formData.append('language', lang);
    if (String(browserTranscript || '').trim()) {
      formData.append('browser_transcript', String(browserTranscript).trim());
    }

    const transcribeRes = await fetch(toRagEndpoint('/rag/transcribe'), {
      method: 'POST',
      signal,
      body: formData,
    });
    if (!transcribeRes.ok) {
      throw new Error(
        await parseErrorDetail(
          transcribeRes,
          'Could not transcribe voice recording. Please speak clearly or type your question.'
        )
      );
    }
    const { transcript, source } = await transcribeRes.json();
    const rag_response = await askLegalQuestion(
      transcript,
      lang,
      chatHistory,
      signal
    );
    return { transcript, source, lang, rag_response };
  }

  if (!mocked) {
    const base = process.env.NEXT_PUBLIC_API_BASE_URL;
    if (!base) throw new Error('Set NEXT_PUBLIC_API_BASE_URL to use the live API.');
    const formData = new FormData();
    if (blob && blob.size > 0) {
      formData.append('audio_file', blob, 'voice_query.webm');
    }
    const bcp47 = VOICE_BCP47_MAP[String(lang || 'English').trim().toLowerCase()] || 'en-IN';
    formData.append('source_language', bcp47);
    if (String(browserTranscript || '').trim()) {
      formData.append('browser_transcript', String(browserTranscript).trim());
    }
    const res = await fetch(`${base}/voice/ask`, {
      method: 'POST',
      signal,
      body: formData,
    });
    if (!res.ok) {
      throw new Error(await parseErrorDetail(res, `Voice query failed (${res.status})`));
    }
    const data = await res.json();
    return {
      transcript: data.transcribed_vernacular_text || browserTranscript || '',
      source: data.speech_source || 'backend_voice',
      lang,
      rag_response: normalizeRagResponse({
        answer_text: data.translated_explanation || data.original_english_explanation,
        cited_articles: data.constitutional_articles,
        recommended_category: data.recommended_case_category,
        urgency_level: data.urgency_level,
        consult_lawyer_immediately: data.consult_lawyer_immediately,
        suggested_action: data.suggested_action,
        disclaimer: data.disclaimer,
      }),
    };
  }

  await wait();
  const transcript =
    String(browserTranscript || '').trim() ||
    SAMPLE_VOICE_TRANSCRIPTS[lang] ||
    SAMPLE_VOICE_TRANSCRIPTS.English;
  return {
    transcript,
    lang,
    rag_response: responses.find((r) =>
      r.query_keywords.some((k) => ['arrest', 'detention', 'article 22'].includes(k))
    ),
  };
}

export async function createBooking(payload) {
  if (!mocked) {
    return request('/bookings', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }
  await wait();
  return { ...payload, booking_id: `B${Date.now()}`, status: 'pending' };
}

export async function getBookings() {
  if (!mocked) return request('/bookings');
  await wait();
  if (typeof window === 'undefined') return [];
  try {
    return JSON.parse(localStorage.getItem('nyayaconnect-bookings-v1') || '[]');
  } catch {
    return [];
  }
}

export async function updateMilestone(bookingId, milestoneIndex, status) {
  if (!mocked) {
    return request(`/bookings/${bookingId}/milestones/${milestoneIndex}`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    });
  }
  await wait();
  return { bookingId, milestoneIndex, status };
}
