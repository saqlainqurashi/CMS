"use client";
import { useState } from "react";
import Link from "next/link";
import { Plus } from "lucide-react";
import { PageHeader, Panel, Field } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { TabSet } from "@/components/workspace/tabs";
import { Status } from "@/components/workspace/status";
import { FormDialog, str } from "@/components/workspace/form-dialog";
import { useFlash } from "@/components/workspace/use-flash";
import { DEMO_TODAY, shortDate } from "@/lib/demo/format";
import { myCases, initialTasks, type Task, type TaskType } from "./data";

function TaskRow({
  task,
  onToggle,
}: {
  task: Task;
  onToggle: (id: string) => void;
}) {
  return (
    <div className="ws-list-row">
      <label className="ws-check">
        <input
          type="checkbox"
          checked={task.done}
          onChange={() => onToggle(task.id)}
        />
        <span className={task.done ? "ws-done" : undefined}>
          <strong>{task.title}</strong> ·{" "}
          <Link className="ws-link-button" href={`/agent/cases/${task.caseId}`}>
            {task.customer}
          </Link>
        </span>
      </label>
      <span className="ws-actions">
        <Status value={task.type} tone="gray" />
        <span className="ws-muted">{shortDate(task.due)}</span>
      </span>
    </div>
  );
}

export function TasksPage() {
  const [tasks, setTasks] = useState<Task[]>(initialTasks);
  const [open, setOpen] = useState(false);
  const { flash, node } = useFlash();
  const toggle = (id: string) =>
    setTasks((l) => l.map((t) => (t.id === id ? { ...t, done: !t.done } : t)));

  const pending = tasks.filter((t) => !t.done);
  const groups = {
    overdue: pending.filter((t) => t.due < DEMO_TODAY),
    today: pending.filter((t) => t.due === DEMO_TODAY),
    upcoming: pending.filter((t) => t.due > DEMO_TODAY),
    done: tasks.filter((t) => t.done),
  };
  const body = (list: Task[], empty: string) => (
    <Panel
      title={empty === "" ? "" : "Tasks"}
      description={`${list.length} item${list.length === 1 ? "" : "s"}`}
    >
      {list.length === 0 ? (
        <div className="ws-pad ws-muted">
          Nothing here — you&apos;re all caught up.
        </div>
      ) : (
        list.map((t) => <TaskRow key={t.id} task={t} onToggle={toggle} />)
      )}
    </Panel>
  );

  return (
    <>
      <PageHeader
        eyebrow="MY COLLECTION DESK"
        title="Tasks & follow-ups"
        description="Calls, visits and reviews scheduled for your cases. Tick a task when it's done."
        actions={
          <Button onClick={() => setOpen(true)}>
            <Plus size={16} /> Schedule follow-up
          </Button>
        }
      />
      {node}
      <TabSet
        label="Task views"
        defaultTab={groups.overdue.length ? "overdue" : "today"}
        tabs={[
          {
            id: "overdue",
            label: "Overdue",
            count: groups.overdue.length,
            content: body(groups.overdue, "overdue"),
          },
          {
            id: "today",
            label: "Today",
            count: groups.today.length,
            content: body(groups.today, "today"),
          },
          {
            id: "upcoming",
            label: "Upcoming",
            count: groups.upcoming.length,
            content: body(groups.upcoming, "upcoming"),
          },
          {
            id: "done",
            label: "Completed",
            count: groups.done.length,
            content: body(groups.done, "done"),
          },
        ]}
      />
      <FormDialog
        open={open}
        onOpenChange={setOpen}
        title="Schedule follow-up"
        description="Add a task to your list"
        submitLabel="Add task"
        onSubmit={(d) => {
          const c =
            myCases().find((x) => x.id === str(d, "case")) ?? myCases()[0];
          setTasks((l) => [
            {
              id: `TASK-new-${l.length}`,
              caseId: c.id,
              customer: c.customer,
              title: str(d, "title") || "Follow up",
              due: str(d, "date") || DEMO_TODAY,
              type: (str(d, "type") || "Call") as TaskType,
              done: false,
            },
            ...l,
          ]);
          flash("Task added (demo only — not saved).");
        }}
      >
        <Field label="Case">
          <select name="case">
            {myCases().map((c) => (
              <option key={c.id} value={c.id}>
                {c.customer} · {c.accountNumber}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Task">
          <input name="title" placeholder="e.g. Call after salary credit" />
        </Field>
        <div className="ws-form-2">
          <Field label="Type">
            <select name="type">
              <option>Call</option>
              <option>SMS</option>
              <option>Visit</option>
              <option>Review</option>
            </select>
          </Field>
          <Field label="Due date">
            <input name="date" type="date" defaultValue={DEMO_TODAY} />
          </Field>
        </div>
      </FormDialog>
    </>
  );
}
