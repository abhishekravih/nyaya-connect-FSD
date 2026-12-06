import lawyers from '../mocks/lawyers.json';
import responses from '../mocks/rag_responses.json';

const mocked = process.env.NEXT_PUBLIC_USE_MOCKS === 'true';
const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8000/api/v1'
).replace(/\/+$/, '');

export const isRagConfigured = !mocked && Boolean(API_BASE_URL);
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

function toBackendEndpoint(path) {
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${cleanPath}`;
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
    answer_text: stripMarkers(data?.answer_text || data?.answer || data?.explanation || ''),
    cited_articles,
    recommended_category:
      data?.recommended_category || data?.recommended_case_category || 'Civil',
    urgency_level: data?.urgency_level || null,
    suggested_action: stripMarkers(data?.suggested_action || ''),
    consult_lawyer_immediately: Boolean(data?.consult_lawyer_immediately),
    prompt_injection_detected: Boolean(data?.prompt_injection_detected),
    is_out_of_scope: Boolean(data?.is_out_of_scope),
    is_greeting: Boolean(data?.is_greeting),
    disclaimer: stripMarkers(data?.disclaimer || ''),
    execution_time_seconds:
      typeof data?.execution_time_seconds === 'number'
        ? data.execution_time_seconds
        : null,
    confidence_score:
      typeof data?.confidence_score === 'number' ? data.confidence_score : null,
  };
}

async function request(path, options = {}) {
  if (!API_BASE_URL) throw new Error('Set NEXT_PUBLIC_API_BASE_URL to use the live API.');
  const res = await fetch(toBackendEndpoint(path), {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options.headers },
  });
  if (!res.ok) {
    throw new Error(await parseErrorDetail(res, `Request failed (${res.status})`));
  }
  return res.json();
}
async function localRequest(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options.headers },
  });
  if (!res.ok) {
    throw new Error(await parseErrorDetail(res, `Request failed (${res.status})`));
  }
  return res.json();
}
/**
 * Checks RAG health via the canonical backend gateway (`GET /api/v1/health/rag`).
 * @returns {Promise<import('../types/legal').RagHealthStatus>}
 */
export async function checkRagHealth() {
  if (mocked || !API_BASE_URL) {
    return { configured: false, connected: false };
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4000);
  try {
    const res = await fetch(toBackendEndpoint('/health/rag'), {
      signal: controller.signal,
    });
    if (!res.ok) {
      return { configured: true, connected: false, error: `HTTP ${res.status}` };
    }
    return await res.json();
  } catch (err) {
    return {
      configured: true,
      connected: false,
      error: err?.message || 'Backend gateway unreachable',
    };
  } finally {
    clearTimeout(timer);
  }
}

export async function getLawyers(filters = {}) {
  if (!mocked) return localRequest(`/api/lawyers?${new URLSearchParams(filters)}`);
  await wait();
  return lawyers.filter((l) => !filters.category || l.category === filters.category);
}

export async function getLawyerById(id) {
  if (!mocked) return localRequest(`/api/lawyers/${encodeURIComponent(id)}`);
  await wait();
  return lawyers.find((l) => l.lawyer_id === id) || null;
}

/**
 * Queries the canonical backend legal-question bridge (`browser -> backend -> RAG`).
 * @returns {Promise<import('../types/legal').LegalAssistantResponse>}
 */
export function detectMessageLanguage(text) {
  const s = String(text || '');
  if (/[\u0900-\u097F]/.test(s)) return 'Hindi';
  if (/[\u0C80-\u0CFF]/.test(s)) return 'Kannada';
  return 'English';
}

function makeValidationError(message) {
  const err = new Error(message);
  err.isValidationError = true;
  return err;
}

export async function askLegalQuestion(
  query,
  lang = 'English',
  chatHistory = [],
  signal
) {
  const trimmed = sanitizeChatInput(query, 5000);
  if (trimmed.length < 2) {
    throw makeValidationError('Please enter at least 2 characters for your legal question.');
  }
  if (trimmed.length > 1500) {
    throw makeValidationError('Question must be 1,500 characters or fewer.');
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
 * Streams live RAG answer tokens through the canonical backend SSE proxy (`/api/v1/legal-question/stream`)
 * and invokes `{ onStatus, onToken }`, resolving with the final normalized payload.
 * @returns {Promise<import('../types/legal').LegalAssistantResponse>}
 */
export async function askLegalQuestionStream(
  query,
  lang = 'English',
  chatHistory = [],
  signal,
  handlers = {}
) {
  const { onStatus, onToken } = handlers;
  const trimmed = sanitizeChatInput(query, 5000);

  if (trimmed.length < 2) {
    throw makeValidationError('Please enter at least 2 characters for your legal question.');
  }
  if (trimmed.length > 1500) {
    throw makeValidationError('Question must be 1,500 characters or fewer.');
  }

  if (mocked) {
    const res = await askLegalQuestion(trimmed, lang, chatHistory, signal);
    if (res?.answer_text) onToken?.(res.answer_text, res.answer_text);
    return res;
  }

  const res = await fetch(toBackendEndpoint('/legal-question/stream'), {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
    },
    signal,
    body: JSON.stringify({
      query: trimmed,
      lang,
      chat_history: sanitizeHistory(chatHistory),
    }),
  });

  if (!res.ok) {
    throw new Error(
      await parseErrorDetail(res, `Backend legal stream failed (${res.status})`)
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
          onToken?.(stripMarkers(delta, false), stripMarkers(accumulated, false));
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

/**
 * Transcribes recorded voice audio via the canonical backend `/api/v1/voice/transcribe`
 * proxy and routes the transcript through `/api/v1/legal-question`.
 */
export async function submitVoiceQuery(
  blob,
  lang = 'English',
  browserTranscript = '',
  chatHistory = [],
  signal
) {
  if (!mocked) {
    const formData = new FormData();
    if (blob && blob.size > 0) {
      formData.append('audio_file', blob, 'voice_query.webm');
    }
    formData.append('language', lang);
    if (String(browserTranscript || '').trim()) {
      formData.append('browser_transcript', String(browserTranscript).trim());
    }

    const transcribeRes = await fetch(toBackendEndpoint('/voice/transcribe'), {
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
    const {
      transcript,
      source,
      language,
      language_name: langName,
      fallback_notice: fallbackNotice,
    } = await transcribeRes.json();
    const detectedLang =
      langName ||
      (language === 'hi'
        ? 'Hindi'
        : language === 'kn'
        ? 'Kannada'
        : detectMessageLanguage(transcript));
    // Step 4: Auto-send only for English; for Hindi and Kannada, let user inspect/edit transcript first
    const rag_response =
      detectedLang === 'English'
        ? await askLegalQuestion(transcript, detectedLang, chatHistory, signal)
        : null;
    return {
      transcript,
      source,
      lang: detectedLang,
      language_name: detectedLang,
      fallback_notice: fallbackNotice || null,
      rag_response,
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
    return localRequest('/api/bookings', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }
  await wait();
  return { ...payload, booking_id: `B${Date.now()}`, status: 'pending' };
}

export async function getBookings() {
  if (!mocked) return localRequest('/api/bookings');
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
    return localRequest(`/api/bookings/${bookingId}/milestones/${milestoneIndex}`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    });
  }
  await wait();
  return { bookingId, milestoneIndex, status };
}

/**
 * Strips internal sentence IDs like (P1-S2), (see P1-S2 to P1-S4), (P1-S2-P1-S4), (P2-S1, P2-S2)
 * without touching valid surrounding prose spacing.
 * @param {string} text
 * @returns {string}
 */
export function stripMarkers(text, stripEdges = true) {
  if (!text || typeof text !== 'string') return text || '';
  let cleaned = text
    .replace(
      /([(\[]\s*(?:see\s+|ref\.?:?\s+)?P\d+-S\d+[^)\]]*[)\]])\s*[;–—-]+\s*(?=[(\[](?!\s*(?:see\s+|ref\.?:?\s+)?P\d+-S\d+))/gi,
      '$1 '
    )
    .replace(
      /\s*[(\[]\s*(?:see\s+|ref\.?:?\s+)?P\d+-S\d+(?:\s*(?:,|;|[-–—]|\.{2,3}|to|and|or|&|से|और|ಮತ್ತು|ರಿಂದ)\s*(?:see\s+|ref\.?:?\s+)?P\d+-S\d+)*\s*[)\]]/gi,
      ''
    )
    .replace(
      /(?:\s*[–—-]\s*|\s*[,;]\s*)?(?:see\s+|ref\.?:?\s+)?\bP\d+-S\d+(?:\s*(?:,|;|[-–—]|\S{1,16})\s*\bP\d+-S\d+)*\b/gi,
      ''
    )
    .replace(/\bP\d+-S\d+\b/gi, '')
    .replace(/(?:^|\s)[;,–—-]+\s*(?=[(\[])/g, ' ')
    .replace(/^\s*[;,–—-]+\s*/g, '')
    .replace(/(?<=[(\[])\s*[,;–—-]+\s*/g, '')
    .replace(/\s*[,;–—-]+\s*(?=[)\]])/g, '')
    .replace(/\(\s*[,;–—-]*\s*\)|\[\s*[,;–—-]*\s*\]/g, '')
    .replace(/,\s*,+/g, ',')
    .replace(/,\s*([.?!;।])/g, '$1')
    .replace(/[ \t]+([.,;:!?।])/g, '$1')
    .replace(/[ \t]{2,}/g, ' ');
  if (stripEdges) {
    cleaned = cleaned.replace(/\s*,\s*$/g, '');
    return cleaned.trim();
  }
  return cleaned;
}

export const stripSentenceIdMarkers = stripMarkers;

/**
 * Splits markdown **bold** spans into safe structured segments for React rendering (no dangerouslySetInnerHTML).
 * @param {string} text
 * @returns {Array<{ text: string, bold: boolean }>}
 */
export function parseBoldSegments(text) {
  if (!text || typeof text !== 'string') return [{ text: '', bold: false }];
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts
    .filter((p) => p.length > 0)
    .map((part) => {
      if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
        return { text: part.slice(2, -2), bold: true };
      }
      return { text: part.replace(/\*\*/g, ''), bold: false };
    });
}

/**
 * Computes consistent status badge label and whether to show the lawyer marketplace CTA (B4, B22, B23).
 */
export function getMessageDisplayMeta(m, uniqueIds = []) {
  const bodyText = m?.role === 'assistant' ? m?.answer_text || '' : m?.text || '';
  const isBlocked = Boolean(m?.prompt_injection_detected);
  const isOos = Boolean(m?.is_out_of_scope);
  const isNotFound = isOos && /no such provision was found/i.test(bodyText);
  const isGreeting = Boolean(m?.is_greeting);
  const hasCitations = uniqueIds.length > 0;

  const statusPillText = isBlocked
    ? 'Safety Guardrail · Prompt Injection Blocked'
    : isNotFound
    ? 'Provision not found'
    : isOos
    ? 'Out of Scope · Outside Indian Legal Corpus'
    : hasCitations
    ? `${uniqueIds.join(', ')} · Sources retrieved`
    : 'NyayaConnect Assistant · General Guidance';

  return {
    isBlocked,
    isOos,
    isNotFound,
    isGreeting,
    hideMeta: isBlocked || isOos || isGreeting,
    showLawyerCta: !isBlocked && !isOos && !isNotFound && hasCitations,
    statusPillText,
  };
}
