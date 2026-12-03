export type Label = "GO" | "PIVOT" | "NO-GO" | "INSUFFICIENT_EVIDENCE";

export interface DimensionScore {
  dimension: string;
  score: number;
  confidence: number;
  evidence_ids: string[];
  reason: string;
}
export interface Evidence { evidence_id: string; quote: string; url: string; source?: string; name?: string }
export interface Change { dimension: string | null; change: string; to_score: number | null; new_score: number | null; new_verdict: Label | null }
export interface Verdict {
  idea_id: string;
  version: number;
  verdict: Label;
  stability: "STABLE" | "BORDERLINE";
  score: number;
  confidence: number;
  gates: Record<string, "pass" | "fail" | "skipped">;
  gate_messages: Record<string, string>;
  weights: Record<string, number>;
  scores: DimensionScore[];
  weakest_dimension: string | null;
  reasons: string[];
  missing: string[];
  what_would_make_go: Change[];
  sensitivity: { runs: number; flipped: number; flips?: { change: string; new_verdict: Label; new_score: number }[] };
  adjustments: string[];
  evidence?: Record<string, Evidence | null>;
  cache_hit?: boolean;
}
export interface Pending { type: "question" | "approval"; id?: string; text?: string; message?: string; action?: string }
export interface RankedIdea { idea_id: string; title: string; text: string; verdict: Label; stability: string; score: number; reason: string }
export interface Run {
  id: string;
  kind: "validate" | "discover";
  state: string;
  pending: Pending | null;
  result: any;
  error: { code: string; message: string } | null;
  spent: Record<string, { spent: number; limit: number }>;
}
export interface TraceEvent {
  type: string;
  state?: string;
  agent?: string;
  tool?: string | null;
  kind?: string;
  cost_usd?: number;
  tokens_in?: number;
  tokens_out?: number;
  latency_ms?: number;
}
export interface Profile {
  skills: string[];
  hours_per_week: number;
  weeks_available: number;
  team_size: number;
  compute: string;
  goal: string;
  interests: string[];
  version?: number;
}
export interface IdeaRow { id: string; title: string; latest_version: number; latest_verdict: Label | null; latest_score: number | null }

export const LABELS: Record<string, string> = {
  demand_pain: "Demand and pain",
  competition: "Competition",
  differentiation: "Differentiation",
  feasibility: "Feasibility",
  risk: "Risk",
  learning: "Learning and portfolio",
};
