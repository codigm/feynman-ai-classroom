export type AiProviderId =
  | "default"
  | "gemini"
  | "openai"
  | "groq"
  | "openrouter"
  | "anthropic"
  | "custom";

export interface AiSettings {
  provider: AiProviderId;
  apiKey: string;
  model: string;
  baseUrl: string;
}

export interface AiProviderOption {
  id: AiProviderId;
  label: string;
  defaultModel: string;
  placeholderKey: string;
  needsBaseUrl?: boolean;
  note: string;
}

export const AI_PROVIDER_OPTIONS: AiProviderOption[] = [
  {
    id: "default",
    label: "Server Default (Gemini)",
    defaultModel: "",
    placeholderKey: "",
    note: "Uses the host server's configured AI key with standard rate limits.",
  },
  {
    id: "gemini",
    label: "Google Gemini (Full Parity)",
    defaultModel: "gemini-3.5-flash-lite",
    placeholderKey: "AIza...",
    note: "Full support: whiteboard Vision, PDF embeddings, audio STT, and fast JSON.",
  },
  {
    id: "openai",
    label: "OpenAI",
    defaultModel: "gpt-4o-mini",
    placeholderKey: "sk-...",
    note: "Supports JSON, Vision, and Whisper STT. Uses keyword RAG fallback.",
  },
  {
    id: "groq",
    label: "Groq (Ultra-Fast)",
    defaultModel: "llama-3.3-70b-versatile",
    placeholderKey: "gsk_...",
    note: "Fast Llama models + Whisper STT. Uses keyword RAG fallback.",
  },
  {
    id: "openrouter",
    label: "OpenRouter (Any Model)",
    defaultModel: "google/gemini-2.0-flash-001",
    placeholderKey: "sk-or-...",
    note: "One key for Claude, Gemini, DeepSeek, Llama, and more. Keyword RAG fallback.",
  },
  {
    id: "anthropic",
    label: "Anthropic Claude",
    defaultModel: "claude-3-5-haiku-latest",
    placeholderKey: "sk-ant-...",
    note: "Supports JSON and Vision. Uses Browser STT and keyword RAG fallback.",
  },
  {
    id: "custom",
    label: "Custom (OpenAI-Compatible / Ollama)",
    defaultModel: "llama3.2",
    placeholderKey: "Optional API key",
    needsBaseUrl: true,
    note: "Point to any OpenAI-compatible HTTPS endpoint (or local Ollama in dev).",
  },
];

export const DEFAULT_AI_SETTINGS: AiSettings = {
  provider: "default",
  apiKey: "",
  model: "",
  baseUrl: "",
};

const STORAGE_KEY = "feynman_ai_settings_v1";

export function loadAiSettings(): AiSettings {
  if (typeof window === "undefined") {
    return DEFAULT_AI_SETTINGS;
  }
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_AI_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<AiSettings>;
    const valid = AI_PROVIDER_OPTIONS.some((opt) => opt.id === parsed.provider);
    return {
      provider: valid && parsed.provider ? parsed.provider : "default",
      apiKey: typeof parsed.apiKey === "string" ? parsed.apiKey : "",
      model: typeof parsed.model === "string" ? parsed.model : "",
      baseUrl: typeof parsed.baseUrl === "string" ? parsed.baseUrl : "",
    };
  } catch {
    return DEFAULT_AI_SETTINGS;
  }
}

export function saveAiSettings(settings: AiSettings): void {
  if (typeof window === "undefined") return;
  if (settings.provider === "default") {
    window.localStorage.removeItem(STORAGE_KEY);
    return;
  }
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
}

export function clearAiSettings(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(STORAGE_KEY);
}

export function isCustomAiActive(settings: AiSettings): boolean {
  if (settings.provider === "default") return false;
  if (settings.provider === "custom") return Boolean(settings.baseUrl.trim());
  return Boolean(settings.apiKey.trim());
}

export function getAiHeaders(override?: AiSettings): Record<string, string> {
  const settings = override ?? loadAiSettings();
  if (!isCustomAiActive(settings)) return {};
  const headers: Record<string, string> = {
    "X-AI-Provider": settings.provider,
  };
  if (settings.apiKey.trim()) {
    headers["X-AI-Api-Key"] = settings.apiKey.trim();
  }
  if (settings.model.trim()) {
    headers["X-AI-Model"] = settings.model.trim();
  }
  if (settings.baseUrl.trim()) {
    headers["X-AI-Base-Url"] = settings.baseUrl.trim();
  }
  return headers;
}
