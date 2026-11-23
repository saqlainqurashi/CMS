"use client";
import {
  useForm,
  useWatch,
  type FieldValues,
  type UseFormReturn,
} from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Dialog } from "@/components/ui/dialog";
import { Field, Notice } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";
import { useAssignable, useCaseMutation } from "@/lib/collections/hooks";
import type { CaseDetail } from "@/lib/collections/types";
import {
  CHANNELS,
  CLOSURE_REASONS,
  DESTINATIONS,
  OUTCOMES,
  TASK_TYPES,
  label,
  localToIso,
} from "./common";

const opt = (max: number) =>
  z.string().trim().max(max, `At most ${max} characters`).optional();
const amount = z
  .string()
  .trim()
  .regex(/^\d+(\.\d{1,2})?$/, "Enter an amount such as 2500 or 2500.50")
  .refine((v) => Number(v) > 0, "Must be greater than zero");

/** One modal form: validates with zod (the backend validates again), submits through the Collections BFF, reports errors inline. */
function ActionForm<T extends FieldValues>({
  open,
  onOpenChange,
  title,
  description,
  schema,
  defaults,
  submitLabel,
  destructive,
  build,
  children,
  onDone,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  schema: z.ZodType<T, FieldValues>;
  defaults: T;
  submitLabel: string;
  destructive?: boolean;
  build: (data: T) => {
    path: string;
    body: unknown;
    method?: "POST" | "PATCH";
  };
  children: (form: UseFormReturn<T>) => React.ReactNode;
  onDone: (message: string) => void;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      description={description}
    >
      {open && (
        <Inner
          schema={schema}
          defaults={defaults}
          submitLabel={submitLabel}
          destructive={destructive}
          build={build}
          close={() => onOpenChange(false)}
          onDone={onDone}
          title={title}
        >
          {children}
        </Inner>
      )}
    </Dialog>
  );
}

function Inner<T extends FieldValues>({
  schema,
  defaults,
  submitLabel,
  destructive,
  build,
  children,
  close,
  onDone,
  title,
}: {
  schema: z.ZodType<T, FieldValues>;
  defaults: T;
  submitLabel: string;
  destructive?: boolean;
  build: (data: T) => {
    path: string;
    body: unknown;
    method?: "POST" | "PATCH";
  };
  children: (form: UseFormReturn<T>) => React.ReactNode;
  close: () => void;
  onDone: (message: string) => void;
  title: string;
}) {
  const mutation = useCaseMutation();
  const form = useForm<T>({
    resolver: zodResolver(schema) as never,
    defaultValues: defaults as never,
  });
  return (
    <form
      noValidate
      onSubmit={form.handleSubmit(async (data) => {
        try {
          await mutation.mutateAsync(build(data));
          onDone(`${title}: done.`);
          close();
        } catch {}
      })}
    >
      <div className="dialog-body ws-form">
        {children(form)}
        <Notice error={mutation.error} />
      </div>
      <div className="dialog-footer">
        <Button type="button" variant="outline" onClick={close}>
          Cancel
        </Button>
        <Button
          disabled={mutation.isPending}
          variant={destructive ? "destructive" : "default"}
        >
          {mutation.isPending ? "Saving…" : submitLabel}
        </Button>
      </div>
    </form>
  );
}

type Props = {
  c: CaseDetail;
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onDone: (m: string) => void;
};
const err = (form: UseFormReturn<never>, name: string) =>
  (form.formState.errors as Record<string, { message?: string }>)[name]
    ?.message as string | undefined;

/* ------------------------------------------------------------------------------------------------ assign */
const assignSchema = z.object({ userId: z.string(), reason: opt(500) });
export function AssignDialog({ c, open, onOpenChange, onDone }: Props) {
  const users = useAssignable(c.case_id, open);
  return (
    <ActionForm
      open={open}
      onOpenChange={onOpenChange}
      title="Assign case"
      description={`${c.case_number} · team ${c.ownership.assigned_team_id ?? "—"}`}
      schema={assignSchema}
      defaults={{ userId: c.ownership.assigned_user_id ?? "", reason: "" }}
      submitLabel="Save assignment"
      build={(d) => ({
        path: `cases/${c.case_id}/assign`,
        body: {
          assigned_user_id: d.userId || null,
          reason: d.reason || undefined,
        },
      })}
      onDone={onDone}
    >
      {(form) => (
        <>
          <Field label="Assign to">
            <select {...form.register("userId")} disabled={users.isPending}>
              <option value="">Unassigned (team queue)</option>
              {users.data?.map((u) => (
                <option key={u.user_id} value={u.user_id}>
                  {u.display_name ?? u.username}{" "}
                  {u.member_role === "LEAD" ? "· lead" : ""}
                </option>
              ))}
            </select>
          </Field>
          <Notice error={users.error} />
          <Field label="Reason (optional)" error={err(form as never, "reason")}>
            <input
              {...form.register("reason")}
              placeholder="e.g. balancing workload"
            />
          </Field>
        </>
      )}
    </ActionForm>
  );
}

/* ------------------------------------------------------------------------------------------- interaction */
const interactionSchema = z.object({
  channel: z.enum(CHANNELS),
  outcome: z.enum(OUTCOMES),
  notes: opt(2000),
  followUpAction: opt(500),
  nextFollowUp: z.string().optional(),
});
export function InteractionDialog({ c, open, onOpenChange, onDone }: Props) {
  return (
    <ActionForm
      open={open}
      onOpenChange={onOpenChange}
      title="Record interaction"
      description={`Log contact with ${c.customer.display_name}. No message is sent from here.`}
      schema={interactionSchema}
      defaults={{
        channel: "CALL_OUTBOUND",
        outcome: "CUSTOMER_CONTACTED",
        notes: "",
        followUpAction: "",
        nextFollowUp: "",
      }}
      submitLabel="Save interaction"
      build={(d) => ({
        path: `cases/${c.case_id}/interactions`,
        body: {
          channel: d.channel,
          outcome: d.outcome,
          notes: d.notes || undefined,
          follow_up_action: d.followUpAction || undefined,
          next_follow_up_at: localToIso(d.nextFollowUp),
        },
      })}
      onDone={onDone}
    >
      {(form) => (
        <>
          <div className="ws-form-2">
            <Field label="Channel">
              <select {...form.register("channel")}>
                {CHANNELS.map((x) => (
                  <option key={x} value={x}>
                    {label(x)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Outcome">
              <select {...form.register("outcome")}>
                {OUTCOMES.map((x) => (
                  <option key={x} value={x}>
                    {label(x)}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <Field label="Notes" error={err(form as never, "notes")}>
            <textarea {...form.register("notes")} />
          </Field>
          <div className="ws-form-2">
            <Field label="Follow-up action">
              <input
                {...form.register("followUpAction")}
                placeholder="e.g. Confirm payment"
              />
            </Field>
            <Field label="Next follow-up">
              <input type="datetime-local" {...form.register("nextFollowUp")} />
            </Field>
          </div>
        </>
      )}
    </ActionForm>
  );
}

/* ----------------------------------------------------------------------------------------------- PTP */
const ptpSchema = z.object({
  amount,
  promiseDate: z.string().min(1, "Choose the promise date"),
  notes: opt(500),
});
export function PtpDialog({
  c,
  open,
  onOpenChange,
  onDone,
  today,
}: Props & { today: string }) {
  return (
    <ActionForm
      open={open}
      onOpenChange={onOpenChange}
      title="Promise to pay"
      description="The outcome is decided from posted payments, never by the user."
      schema={ptpSchema}
      defaults={{
        amount: Number(c.financial.overdue_amount).toFixed(2),
        promiseDate: today,
        notes: "",
      }}
      submitLabel="Register promise"
      build={(d) => ({
        path: `cases/${c.case_id}/ptps`,
        body: {
          promised_amount: Number(d.amount).toFixed(2),
          promise_date: d.promiseDate,
          notes: d.notes || undefined,
        },
      })}
      onDone={onDone}
    >
      {(form) => (
        <>
          <div className="ws-form-2">
            <Field
              label={`Promised amount (${c.account.currency})`}
              error={err(form as never, "amount")}
            >
              <input inputMode="decimal" {...form.register("amount")} />
            </Field>
            <Field
              label="Promise date"
              error={err(form as never, "promiseDate")}
            >
              <input
                type="date"
                min={today}
                {...form.register("promiseDate")}
              />
            </Field>
          </div>
          <Field label="Notes">
            <textarea {...form.register("notes")} />
          </Field>
        </>
      )}
    </ActionForm>
  );
}

/* ---------------------------------------------------------------------------------------------- task */
const taskSchema = z.object({
  title: z.string().trim().min(1, "Describe the follow-up").max(200),
  taskType: z.enum(TASK_TYPES),
  dueAt: z.string().min(1, "Choose when it is due"),
  notes: opt(500),
});
export function TaskDialog({ c, open, onOpenChange, onDone }: Props) {
  return (
    <ActionForm
      open={open}
      onOpenChange={onOpenChange}
      title="Schedule follow-up"
      description={`Task on ${c.case_number}`}
      schema={taskSchema}
      defaults={{ title: "", taskType: "FOLLOW_UP", dueAt: "", notes: "" }}
      submitLabel="Schedule"
      build={(d) => ({
        path: `cases/${c.case_id}/tasks`,
        body: {
          title: d.title,
          task_type: d.taskType,
          due_at: localToIso(d.dueAt),
          notes: d.notes || undefined,
        },
      })}
      onDone={onDone}
    >
      {(form) => (
        <>
          <Field label="Follow-up" error={err(form as never, "title")}>
            <input
              {...form.register("title")}
              placeholder="e.g. Call after salary credit"
            />
          </Field>
          <div className="ws-form-2">
            <Field label="Type">
              <select {...form.register("taskType")}>
                {TASK_TYPES.map((x) => (
                  <option key={x} value={x}>
                    {label(x)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Due" error={err(form as never, "dueAt")}>
              <input type="datetime-local" {...form.register("dueAt")} />
            </Field>
          </div>
        </>
      )}
    </ActionForm>
  );
}

/* ------------------------------------------------------------------------------------------- escalate */
const escalateSchema = z
  .object({
    destination: z.enum(DESTINATIONS),
    reason: z
      .string()
      .trim()
      .min(3, "Explain why (at least 3 characters)")
      .max(1000),
    toUserId: z.string().trim().optional(),
  })
  .refine(
    (d) =>
      d.destination !== "RECOVERY_LEGAL" ||
      /^[0-9a-f-]{36}$/i.test(d.toUserId ?? ""),
    {
      message:
        "Recovery / legal escalations must name the receiving officer (IAM user id)",
      path: ["toUserId"],
    },
  );
export function EscalateDialog({ c, open, onOpenChange, onDone }: Props) {
  return (
    <ActionForm
      open={open}
      onOpenChange={onOpenChange}
      title="Escalate case"
      description="Hands the case over and records why. It never starts a legal or recovery action by itself."
      schema={escalateSchema}
      defaults={{
        destination: "COLLECTION_SUPERVISOR",
        reason: "",
        toUserId: "",
      }}
      submitLabel="Escalate"
      build={(d) => ({
        path: `cases/${c.case_id}/escalate`,
        body: {
          destination: d.destination,
          reason: d.reason,
          to_user_id: d.toUserId || undefined,
        },
      })}
      onDone={onDone}
    >
      {(form) => <EscalateFields form={form as never} />}
    </ActionForm>
  );
}
function EscalateFields({
  form,
}: {
  form: UseFormReturn<z.infer<typeof escalateSchema>>;
}) {
  const destination = useWatch({ control: form.control, name: "destination" });
  return (
    <>
      <Field label="Escalate to">
        <select {...form.register("destination")}>
          {DESTINATIONS.map((x) => (
            <option key={x} value={x}>
              {label(x)}
            </option>
          ))}
        </select>
      </Field>
      {(destination === "RECOVERY_LEGAL" || destination === "OTHER") && (
        <Field
          label="Receiving officer (IAM user id)"
          error={form.formState.errors.toUserId?.message}
        >
          <input
            {...form.register("toUserId")}
            placeholder="00000000-0000-0000-0000-000000000000"
          />
        </Field>
      )}
      <Field label="Reason" error={form.formState.errors.reason?.message}>
        <textarea {...form.register("reason")} />
      </Field>
    </>
  );
}

/* ------------------------------------------------------------------------------------ close / reopen */
const closeSchema = z.object({
  reason: z.enum(CLOSURE_REASONS),
  note: opt(500),
});
export function CloseDialog({ c, open, onOpenChange, onDone }: Props) {
  return (
    <ActionForm
      open={open}
      onOpenChange={onOpenChange}
      title="Close case"
      description="The bank's current state is re-checked; a case cannot be closed as cured while arrears remain."
      schema={closeSchema}
      defaults={{ reason: "CURED", note: "" }}
      submitLabel="Close case"
      destructive
      build={(d) => ({
        path: `cases/${c.case_id}/close`,
        body: { reason: d.reason, note: d.note || undefined },
      })}
      onDone={onDone}
    >
      {(form) => (
        <>
          <Field label="Closure reason">
            <select {...form.register("reason")}>
              {CLOSURE_REASONS.map((x) => (
                <option key={x} value={x}>
                  {label(x)}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Note (optional)">
            <textarea {...form.register("note")} />
          </Field>
        </>
      )}
    </ActionForm>
  );
}

const reopenSchema = z.object({
  reason: z
    .string()
    .trim()
    .min(3, "Explain why (at least 3 characters)")
    .max(500),
});
export function ReopenDialog({ c, open, onOpenChange, onDone }: Props) {
  return (
    <ActionForm
      open={open}
      onOpenChange={onOpenChange}
      title="Reopen case"
      description="Allowed when the bank reports the account overdue again and the closure is inside the reopen window."
      schema={reopenSchema}
      defaults={{ reason: "" }}
      submitLabel="Reopen case"
      build={(d) => ({
        path: `cases/${c.case_id}/reopen`,
        body: { reason: d.reason },
      })}
      onDone={onDone}
    >
      {(form) => (
        <Field label="Reason" error={err(form as never, "reason")}>
          <textarea {...form.register("reason")} />
        </Field>
      )}
    </ActionForm>
  );
}

/* ----------------------------------------------------------------------------------------- task done */
const doneSchema = z.object({ outcome: opt(500) });
export function TaskDoneDialog({
  taskId,
  title,
  open,
  onOpenChange,
  onDone,
}: {
  taskId: string;
  title: string;
  open: boolean;
  onOpenChange: (o: boolean) => void;
  onDone: (m: string) => void;
}) {
  return (
    <ActionForm
      open={open}
      onOpenChange={onOpenChange}
      title="Complete task"
      description={title}
      schema={doneSchema}
      defaults={{ outcome: "" }}
      submitLabel="Mark completed"
      build={(d) => ({
        path: `tasks/${taskId}`,
        method: "PATCH",
        body: { status: "COMPLETED", outcome: d.outcome || undefined },
      })}
      onDone={onDone}
    >
      {(form) => (
        <Field label="Outcome (optional)">
          <input {...form.register("outcome")} />
        </Field>
      )}
    </ActionForm>
  );
}
