"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { Plus } from "lucide-react";
import { PageHeader, Panel, Field } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { ListTable, type Column } from "@/components/workspace/list-table";
import { Status } from "@/components/workspace/status";
import { FormDialog, str } from "@/components/workspace/form-dialog";
import { useFlash } from "@/components/workspace/use-flash";
import { DEMO_TODAY, shortDate } from "@/lib/demo/format";
import {
  policies as seed,
  type Policy,
  type PolicyScope,
} from "@/lib/demo/policies";

const columns: Column<Policy>[] = [
  {
    key: "name",
    header: "POLICY",
    sort: (a, b) => a.name.localeCompare(b.name),
    cell: (p) => (
      <div className="cell-stack">
        <strong>{p.name}</strong>
        <small className="mono">
          {p.id} · {p.version}
        </small>
      </div>
    ),
  },
  { key: "scope", header: "SCOPE", cell: (p) => p.scope },
  { key: "status", header: "STATUS", cell: (p) => <Status value={p.status} /> },
  { key: "risk", header: "RISK", cell: (p) => <Status value={p.risk} /> },
  {
    key: "updated",
    header: "UPDATED",
    sort: (a, b) => a.updatedOn.localeCompare(b.updatedOn),
    cell: (p) => shortDate(p.updatedOn),
  },
];

export function PoliciesPage() {
  const router = useRouter();
  const [rows, setRows] = useState<Policy[]>(seed);
  const [open, setOpen] = useState(false);
  const { flash, node } = useFlash();
  return (
    <>
      <PageHeader
        eyebrow="POLICY AUTHORING"
        title="Policies"
        description="All collection policies and their approval status. Open a draft to edit it."
        actions={
          <Button onClick={() => setOpen(true)}>
            <Plus size={16} /> New draft policy
          </Button>
        }
      />
      {node}
      <Panel title="Policy register" description={`${rows.length} policies`}>
        <ListTable
          label="Policies"
          rows={rows}
          columns={columns}
          rowKey={(p) => p.id}
          searchText={(p) => `${p.name} ${p.id} ${p.scope}`}
          searchPlaceholder="Search policies…"
          filters={[
            {
              id: "status",
              label: "Status",
              options: [
                "Draft",
                "Pending approval",
                "Active",
                "Rejected",
                "Retired",
              ],
              match: (p, v) => p.status === v,
            },
            {
              id: "scope",
              label: "Scope",
              options: [
                "All products",
                "Personal Loan",
                "Credit Card",
                "Asset Finance",
              ],
              match: (p, v) => p.scope === v,
            },
          ]}
          initialSort={{ key: "updated", dir: "desc" }}
          onRowClick={(p) => router.push(`/policy-admin/policies/${p.id}`)}
        />
      </Panel>
      <FormDialog
        open={open}
        onOpenChange={setOpen}
        title="New draft policy"
        description="Start from the active rule set; nothing takes effect until approved."
        submitLabel="Create draft"
        onSubmit={(d) => {
          const base = seed[0];
          setRows((l) => [
            {
              ...base,
              id: `POL-${110 + l.length}`,
              name: str(d, "name") || "Untitled policy",
              version: "v1",
              status: "Draft",
              scope: (str(d, "scope") || "All products") as PolicyScope,
              summary: str(d, "summary"),
              updatedOn: DEMO_TODAY,
              reviews: [],
              changes: [],
              risk: "Low",
            },
            ...l,
          ]);
          flash("Draft created (demo only — not saved).");
        }}
      >
        <Field label="Policy name">
          <input name="name" placeholder="e.g. Salary-day reminder policy" />
        </Field>
        <Field label="Applies to">
          <select name="scope">
            <option>All products</option>
            <option>Personal Loan</option>
            <option>Credit Card</option>
            <option>Asset Finance</option>
          </select>
        </Field>
        <Field label="Summary">
          <textarea name="summary" />
        </Field>
      </FormDialog>
    </>
  );
}
