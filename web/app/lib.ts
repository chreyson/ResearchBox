export type Work = {
  title: string;
  authors: string[];
  abstract: string;
  year: number | null;
  doi: string;
  arxiv: string;
  pmid: string;
  url: string;
  pdf: string;
  sources: string[];
  venue: string;
  citations: number | null;
  date?: string;
  reason?: string;
  feedback?: "" | "like" | "dislike" | "read";
  id?: string;
  skim?: Skim | null;
  links?: PaperLinks;
  search?: {
    score: number;
    fields: string[];
    snippet: string;
  };
};
export type Mark = {
  id: string;
  page: number;
  rects: number[][];
  text: string;
  comment: string;
};
export type ReadingStep = { label: string; pages: number[] };
export type ModelUsage = {
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  cache_hits?: number;
  requests?: number;
  cache_rate?: number | null;
};
export type Chat = {
  conversation_id?: string;
  steps?: ReadingStep[];
  seconds?: number;
  question: string;
  answer: string;
  selection: string;
  images?: string[];
  page: number;
  refs: number[];
  context_pages: number[];
  provider?: string;
  model: string;
  usage?: ModelUsage;
};
export type Paper = Work & {
  id: string;
  updated: number;
  status: string;
  error: string;
  queued: boolean;
  favorite: boolean;
  stage: "inbox" | "reading" | "done" | "snoozed" | "archived";
  count: number;
  page: number;
  notes: string;
  marks: Mark[];
  history: Chat[];
  has_notes: boolean;
  skim?: Skim | null;
  links?: PaperLinks;
};
export type Skim = {
  summary: string;
  question: string;
  methods: string;
  findings: string;
  limitations: string;
  pages: number[];
};
export type PaperLinks = {
  code: string[];
  datasets: string[];
  other: string[];
};
export type Watch = {
  id: number;
  kind: "author" | "venue" | "search";
  value: string;
  created: number;
};
export type Digest = {
  days: number;
  start: string;
  end: string;
  updated: number;
  queries: string[];
  summary: string;
  warnings: Record<string, string>;
  items: Work[];
};
export type Provider = {
  id: string;
  kind: "openai" | "anthropic" | "google";
  model: string;
  base: string;
  masked: string;
  active: boolean;
  name: string;
  models: ModelConfig[];
  thinking?: ThinkingLevel;
};
export type ModelConfig = {
  model: string;
};
export type ThinkingLevel = "off" | "low" | "medium" | "high";
export type Result = {
  items: Work[];
  warnings: Record<string, string>;
  terms: string[];
};
export type SavedSearch = {
  id: number;
  created: number;
  name: string;
  query: string;
  ai: boolean;
  sources: string[];
  sort: string;
  source: string;
  year: string;
  open: boolean;
};
export const sources = [
  "OpenAlex",
  "Crossref",
  "arXiv",
  "PubMed",
  "Semantic Scholar",
];
export async function api<T>(
  path: string,
  data?: unknown,
  method?: string,
): Promise<T> {
  const form = data instanceof FormData;
  const r = await fetch("/api" + path, {
    method: method || (data ? "POST" : "GET"),
    headers: form ? {} : { "Content-Type": "application/json" },
    body: form ? data : JSON.stringify(data),
  });
  if (!r.ok) {
    const error = await r.json().catch(() => ({}));
    throw Error(error.detail || "服务请求失败 " + r.status);
  }
  return r.json();
}

export type CompareEvent = {
  step?: string;
  delta?: string;
  usage?: ModelUsage;
  message?: { answer: string; papers: { id: string; title: string }[]; usage?: ModelUsage };
  error?: string;
};

export async function comparePapers(
  ids: string[],
  question: string,
  signal: AbortSignal,
  onStep: (step: string) => void,
  onDelta: (text: string) => void,
): Promise<CompareEvent["message"]> {
  const response = await fetch("/api/papers/compare/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ids, question }),
    signal,
  });
  if (!response.ok) {
    throw Error((await response.json().catch(() => ({}))).detail || "比较请求失败");
  }
  if (!response.body) throw Error("未收到比较响应");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let end;
    while ((end = buffer.indexOf("\n")) !== -1) {
      const line = buffer.slice(0, end);
      buffer = buffer.slice(end + 1);
      if (!line) continue;
      const event = JSON.parse(line) as CompareEvent;
      if (event.error) throw Error(event.error);
      if (event.step) onStep(event.step);
      if (event.delta) onDelta(event.delta);
      if (event.message) return event.message;
    }
  }
  throw Error("比较连接已中断，请重试");
}
export function same(a: Work, b: Work) {
  return Boolean(
    (a.id && a.id === b.id) ||
    (a.doi && a.doi.toLowerCase() === b.doi.toLowerCase()) ||
    (a.arxiv &&
      a.arxiv.replace(/v\d+$/, "") === b.arxiv.replace(/v\d+$/, "")) ||
    (a.pmid && a.pmid === b.pmid) ||
    (a.url && a.url === b.url) ||
    (a.authors[0] &&
      b.authors[0] &&
      a.title.toLowerCase() === b.title.toLowerCase() &&
      a.authors[0].toLowerCase() === b.authors[0].toLowerCase()),
  );
}
