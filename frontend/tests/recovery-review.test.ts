import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { NextRequest } from "next/server";
import {
  bucketLabel,
  decisionBody,
  latestRecoveryEscalation,
  referralState,
  validateDecision,
} from "@/lib/collections/recovery";
import type { Escalation } from "@/lib/collections/types";

vi.mock("@/lib/auth/server", () => ({ getAccessToken: vi.fn() }));
import { getAccessToken } from "@/lib/auth/server";
import { POST } from "@/app/api/collections/[...path]/route";

const esc = (over: Partial<Escalation>): Escalation => ({
  escalation_id: "e1",
  destination_type: "RECOVERY_LEGAL",
  from_team_id: "TEAM-001",
  to_team_id: null,
  to_user_id: "legal",
  reason: "90+ DPD, refuses contact",
  previous_status: "OPEN",
  resulting_status: "ESCALATED",
  escalated_at: "2026-11-07T10:00:00+05:00",
  ...over,
});

describe("recovery referral helpers", () => {
  it("is awaiting review while ESCALATED and accepted once IN_PROGRESS", () => {
    expect(referralState("ESCALATED")).toBe("AWAITING");
    expect(referralState("IN_PROGRESS")).toBe("ACCEPTED");
    expect(referralState("OPEN")).toBeNull();
    expect(referralState("CLOSED")).toBeNull();
  });

  it("reads the reason from the latest RECOVERY escalation, not a supervisor or older one", () => {
    const latest = latestRecoveryEscalation([
      esc({
        escalation_id: "old",
        reason: "earlier",
        escalated_at: "2026-10-01T10:00:00+05:00",
      }),
      esc({
        destination_type: "COLLECTION_SUPERVISOR",
        reason: "supervisor",
        escalated_at: "2026-11-08T10:00:00+05:00",
      }),
      esc({}),
    ]);
    expect(latest?.reason).toBe("90+ DPD, refuses contact");
    expect(latestRecoveryEscalation([])).toBeUndefined();
    expect(latestRecoveryEscalation(undefined)).toBeUndefined();
  });

  it("labels delinquency buckets for people", () => {
    expect(bucketLabel("CURRENT")).toBe("Current");
    expect(bucketLabel("DPD_1_30")).toBe("1–30 days");
    expect(bucketLabel("DPD_61_90")).toBe("61–90 days");
    expect(bucketLabel("DPD_90_PLUS")).toBe("90+ days");
    expect(bucketLabel("SOMETHING_NEW")).toBe("SOMETHING_NEW");
  });

  it("needs a short note and sends only the fields the API accepts", () => {
    expect(validateDecision("")).toMatch(/note/);
    expect(validateDecision("ok")).toMatch(/note/);
    expect(validateDecision("x".repeat(401))).toMatch(/400/);
    expect(validateDecision("Reviewed the file")).toBeUndefined();
    expect(decisionBody("RETURN", "  not a recovery case  ")).toEqual({
      decision: "RETURN",
      note: "not a recovery case",
    });
  });
});

describe("Collections BFF carries the recovery decision", () => {
  beforeEach(() => {
    vi.stubEnv("COLLECTIONS_API_BASE_URL", "http://collections.test");
    vi.mocked(getAccessToken).mockResolvedValue("user-token");
  });
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });
  const ctx = (p: string) => ({
    params: Promise.resolve({ path: p.split("/") }),
  });

  it("forwards the same-origin decision with the user's token, and refuses cross-origin ones", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: "IN_PROGRESS" }), {
        status: 200,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const path = "cases/abc/recovery-review";
    const body = JSON.stringify({ decision: "ACCEPT", note: "taking it on" });
    const evil = await POST(
      new NextRequest(`http://localhost/api/collections/${path}`, {
        method: "POST",
        body,
        headers: { origin: "http://evil.test" },
      }),
      ctx(path),
    );
    expect(evil.status).toBe(403);
    expect(fetchMock).not.toHaveBeenCalled();
    const ok = await POST(
      new NextRequest(`http://localhost/api/collections/${path}`, {
        method: "POST",
        body,
        headers: { origin: "http://localhost" },
      }),
      ctx(path),
    );
    expect(ok.status).toBe(200);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(
      "http://collections.test/api/v1/cases/abc/recovery-review",
    );
    expect(init.headers.Authorization).toBe("Bearer user-token");
    expect(init.body).toBe(body);
  });
});
