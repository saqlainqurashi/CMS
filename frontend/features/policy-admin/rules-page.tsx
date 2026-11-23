"use client";
import { PageHeader, Panel } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { TabSet } from "@/components/workspace/tabs";
import { useFlash } from "@/components/workspace/use-flash";

type Item = { name: string; detail: string; meta: string };

const library: Record<
  string,
  { title: string; description: string; items: Item[] }
> = {
  dpd: {
    title: "DPD condition presets",
    description: "Reusable day-past-due ranges",
    items: [
      {
        name: "Early stage (1–30)",
        detail: "Reminder and first-contact actions",
        meta: "Used in 4 policies",
      },
      {
        name: "Mid stage (31–60)",
        detail: "Agent follow-up with supervisor oversight",
        meta: "Used in 3 policies",
      },
      {
        name: "Late stage (61–90)",
        detail: "Arrangement-focused with escalation",
        meta: "Used in 3 policies",
      },
      {
        name: "Severe (90+)",
        detail: "Recovery and legal review",
        meta: "Used in 2 policies",
      },
    ],
  },
  templates: {
    title: "Message templates",
    description: "Approved wording for outreach",
    items: [
      {
        name: "Gentle due-date reminder",
        detail: "SMS · 160 characters · English / Urdu",
        meta: "Approved",
      },
      {
        name: "Statement of arrears",
        detail: "Email · includes itemised arrears",
        meta: "Approved",
      },
      {
        name: "Formal notice of default",
        detail: "Letter · legal wording reviewed",
        meta: "Approved",
      },
      {
        name: "Agent call script — first contact",
        detail: "Call · opening, verification, options",
        meta: "Approved",
      },
    ],
  },
  thresholds: {
    title: "Escalation thresholds",
    description: "Standard limits that trigger escalation",
    items: [
      {
        name: "Escalate at 60 DPD",
        detail: "Creates an escalation for the team supervisor",
        meta: "Default",
      },
      {
        name: "Priority above PKR 250,000",
        detail: "Marks the case Critical",
        meta: "Default",
      },
      {
        name: "Two broken promises",
        detail: "Creates an escalation and pauses outreach",
        meta: "Default",
      },
      {
        name: "Five contacts per week",
        detail: "Caps outreach volume across channels",
        meta: "Default",
      },
    ],
  },
};

export function RulesPage() {
  const { flash, node } = useFlash();
  return (
    <>
      <PageHeader
        eyebrow="POLICY AUTHORING"
        title="Rule library"
        description="Reusable conditions, templates and thresholds you can add to a draft policy."
      />
      {node}
      <TabSet
        label="Rule library"
        tabs={Object.entries(library).map(([id, g]) => ({
          id,
          label: g.title,
          count: g.items.length,
          content: (
            <Panel title={g.title} description={g.description}>
              {g.items.map((i) => (
                <div className="ws-list-row" key={i.name}>
                  <div>
                    <strong>{i.name}</strong>
                    <p>
                      {i.detail} · {i.meta}
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      flash(
                        `“${i.name}” added to your working draft (demo only).`,
                      )
                    }
                  >
                    Add to draft
                  </Button>
                </div>
              ))}
            </Panel>
          ),
        }))}
      />
    </>
  );
}
