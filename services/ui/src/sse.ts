import type { TraceEvent } from "./types";

/** Split a server-sent-events buffer into complete messages; returns the unfinished tail. */
export function parseSse(buffer: string): { events: TraceEvent[]; rest: string } {
  const parts = buffer.split("\n\n");
  const rest = parts.pop() ?? "";
  const events: TraceEvent[] = [];
  for (const part of parts) {
    const name = /^event: (.*)$/m.exec(part)?.[1] ?? "message";
    const data = /^data: (.*)$/m.exec(part)?.[1];
    if (data === undefined) continue;
    try {
      events.push({ ...JSON.parse(data), type: name });
    } catch {
      // a malformed message is skipped, never crashes the live view
    }
  }
  return { events, rest };
}
