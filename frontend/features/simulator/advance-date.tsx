"use client";
import { useState } from "react";
import { CalendarPlus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/shared";
import { day, useSimMutation, useSimState } from "@/lib/simulator/api";

type Advance = { days?: number; to_date?: string };

export function AdvanceDate() {
  const state = useSimState();
  const advance = useSimMutation<
    Advance,
    { business_date: string; installment_due_events: number }
  >(() => "business-date/advance");
  const [date, setDate] = useState("");
  const run = (body: Advance) => advance.mutate(body);
  return (
    <div className="form-stack" style={{ display: "grid", gap: 12 }}>
      <p className="ws-muted">
        Current simulated date:{" "}
        <strong>{state.data ? day(state.data.business_date) : "…"}</strong>
      </p>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {[1, 7, 30].map((n) => (
          <Button
            key={n}
            variant="outline"
            disabled={advance.isPending}
            onClick={() => run({ days: n })}
          >
            <CalendarPlus size={15} /> +{n} day{n > 1 ? "s" : ""}
          </Button>
        ))}
      </div>
      <div style={{ display: "flex", gap: 8, alignItems: "end" }}>
        <label className="field">
          <span>Advance to date</span>
          <input
            type="date"
            value={date}
            min={state.data?.business_date}
            onChange={(e) => setDate(e.target.value)}
          />
        </label>
        <Button
          disabled={!date || advance.isPending}
          onClick={() => run({ to_date: date })}
        >
          Advance
        </Button>
      </div>
      <Notice
        error={advance.error}
        message={
          advance.data
            ? `Date moved to ${day(advance.data.business_date)} · ${advance.data.installment_due_events} installment-due event(s) committed`
            : undefined
        }
      />
    </div>
  );
}
