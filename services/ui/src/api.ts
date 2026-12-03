import { parseSse } from "./sse";
import type { TraceEvent } from "./types";

declare global {
  interface Window { __ENV__?: { API_BASE_URL?: string } }
}

// Read at run time so one image works everywhere (no URL is baked into the build).
export const base = () => window.__ENV__?.API_BASE_URL ?? "/api";

let token = sessionStorage.getItem("token") ?? "";
export const hasToken = () => token !== "";
export function setToken(t: string) {
  token = t;
  t ? sessionStorage.setItem("token", t) : sessionStorage.removeItem("token");
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

function describe(detail: any): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => `${d.loc?.slice(-1)[0]}: ${d.msg}`).join("; ");
  if (detail?.reasons) return `Blocked: ${detail.reasons.join("; ")}`;
  return detail?.message ?? "Something went wrong";
}

export async function api<T = any>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(base() + path, {
    method,
    headers: { "content-type": "application/json", ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && token) setToken("");
    throw new ApiError(res.status, describe(data?.detail));
  }
  return data as T;
}

/** Live progress. fetch (not EventSource) so the token goes in a header instead of the URL. */
export async function follow(runId: string, onEvent: (e: TraceEvent) => void, signal: AbortSignal) {
  const res = await fetch(`${base()}/runs/${runId}/events`, { headers: { authorization: `Bearer ${token}` }, signal });
  if (!res.ok || !res.body) return;
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    const parsed = parseSse(buffer + decoder.decode(value, { stream: true }));
    buffer = parsed.rest;
    parsed.events.forEach(onEvent);
  }
}
