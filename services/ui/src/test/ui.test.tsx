import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, base } from "../api";
import { ApprovalDialog, QuestionBox } from "../components/Dialogs";
import { VerdictCard } from "../components/VerdictCard";
import { parseSse } from "../sse";
import type { Verdict } from "../types";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); delete window.__ENV__; });

const verdict: Verdict = {
  idea_id: "idea_1", version: 1, verdict: "GO", stability: "BORDERLINE", score: 70.5, confidence: 0.74,
  gates: { evidence: "pass", feasibility: "pass", risk: "pass", duplicate: "pass" }, gate_messages: {},
  weights: { demand_pain: 15, competition: 15, differentiation: 15, feasibility: 25, risk: 10, learning: 20 },
  scores: ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"].map((d) => (
    { dimension: d, score: 3.5, confidence: 0.7, evidence_ids: [`card_${d}#c0`], reason: "because" })),
  weakest_dimension: "competition", reasons: ["Score is at least T_go."], missing: [],
  what_would_make_go: [{ dimension: "competition", change: "Raise Competition from 2 to 3", to_score: 3, new_score: 73.5, new_verdict: "GO" }],
  sensitivity: { runs: 14, flipped: 1, flips: [{ change: "Feasibility weight -20%", new_verdict: "PIVOT", new_score: 69.87 }] },
  adjustments: [],
  evidence: { "card_risk#c0": { evidence_id: "card_risk#c0", quote: "export is slow", url: "javascript:alert(1)" },
              "card_competition#c0": { evidence_id: "card_competition#c0", quote: "too many tools", url: "https://example.com/a" } },
};

describe("verdict card", () => {
  it("shows verdict, stability, all gates, six scores, weights and what flips it", () => {
    render(<VerdictCard verdict={verdict} />);
    expect(screen.getByRole("heading", { name: "GO" })).toBeTruthy();
    expect(screen.getByText("BORDERLINE")).toBeTruthy();
    expect(screen.getByText(/duplicate: pass/)).toBeTruthy();
    expect(screen.getAllByRole("row")).toHaveLength(7);
    expect(screen.getByText(/Feasibility weight -20%/)).toBeTruthy();
    expect(screen.getByText(/73.5/)).toBeTruthy();
  });

  it("opens an evidence quote and only links web addresses", () => {
    render(<VerdictCard verdict={verdict} />);
    fireEvent.click(screen.getByText("card_competition#c0"));
    expect(screen.getByRole("link", { name: "source" }).getAttribute("href")).toBe("https://example.com/a");
    fireEvent.click(screen.getByText("card_risk#c0"));
    expect(screen.getByText(/export is slow/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "source" })).toBeNull();
  });

  it("calls challenge and apply", () => {
    const onChallenge = vi.fn();
    const onApply = vi.fn();
    render(<VerdictCard verdict={verdict} onChallenge={onChallenge} onApply={onApply} />);
    fireEvent.click(screen.getAllByText("Challenge")[0]);
    fireEvent.click(screen.getByText("Apply"));
    expect(onChallenge).toHaveBeenCalledWith("demand_pain");
    expect(onApply).toHaveBeenCalledWith(verdict.what_would_make_go[0]);
  });

  it("INSUFFICIENT EVIDENCE says what is missing", () => {
    render(<VerdictCard verdict={{ ...verdict, verdict: "INSUFFICIENT_EVIDENCE", missing: ["Only 1 platform (hackernews)"], what_would_make_go: [] }} />);
    expect(screen.getByText("What is missing")).toBeTruthy();
    expect(screen.getByText("Only 1 platform (hackernews)")).toBeTruthy();
  });
});

describe("dialogs", () => {
  it("approval dialog is modal and decides only when clicked", () => {
    const onDecide = vi.fn();
    render(<ApprovalDialog pending={{ type: "approval", message: "deep search costs $0.02" }} onDecide={onDecide} />);
    expect(screen.getByRole("dialog").getAttribute("aria-modal")).toBe("true");
    expect(screen.getByText("deep search costs $0.02")).toBeTruthy();
    expect(onDecide).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Decline"));
    expect(onDecide).toHaveBeenCalledWith("declined");
  });

  it("question box does not send an empty answer", () => {
    const onAnswer = vi.fn();
    render(<QuestionBox pending={{ type: "question", id: "hours", text: "How many hours?" }} onAnswer={onAnswer} />);
    fireEvent.click(screen.getByText("Answer"));
    expect(onAnswer).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("How many hours?"), { target: { value: "10" } });
    fireEvent.click(screen.getByText("Answer"));
    expect(onAnswer).toHaveBeenCalledWith("10");
  });
});

describe("api", () => {
  it("reads the API address at run time", () => {
    expect(base()).toBe("/api");
    window.__ENV__ = { API_BASE_URL: "https://api.example.org" };
    expect(base()).toBe("https://api.example.org");
  });

  it("turns a blocked input into a readable error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: { reasons: ["injection"] } }), { status: 422 })));
    await expect(api("POST", "/validate", {})).rejects.toThrow("Blocked: injection");
  });

  it("parses server-sent events and keeps the unfinished tail", () => {
    const r = parseSse('event: state\ndata: {"state":"SCORING"}\n\nevent: trace\ndata: not json\n\nevent: resu');
    expect(r.events).toEqual([{ type: "state", state: "SCORING" }]);
    expect(r.rest).toBe("event: resu");
  });
});
