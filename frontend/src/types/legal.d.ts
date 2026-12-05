/**
 * Canonical NyayaConnect frontend API contracts shared across chat, voice, and marketplace views.
 */

export type LegalCategory = 'Civil' | 'Consumer' | 'Criminal';
export type UrgencyLevel = 'Low' | 'Medium' | 'High';

export interface LegalCitation {
  article_number: string;
  part: string;
  title: string;
  excerpt: string;
}

export interface LegalAssistantResponse {
  answer_text: string;
  cited_articles: LegalCitation[];
  recommended_category: LegalCategory;
  urgency_level: UrgencyLevel | null;
  suggested_action: string;
  consult_lawyer_immediately: boolean;
  prompt_injection_detected: boolean;
  is_out_of_scope: boolean;
  disclaimer: string;
  execution_time_seconds: number | null;
  confidence_score: number | null;
  recommended_lawyers?: Array<Record<string, unknown>>;
}

export interface RagHealthStatus {
  configured: boolean;
  connected: boolean;
  chunks?: number | null;
  mode?: string | null;
  error?: string;
}
