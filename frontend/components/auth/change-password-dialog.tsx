"use client";
import { useState, type FormEvent } from "react";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/shared";
import { Button } from "@/components/ui/button";

const MIN = 10;

/** Self-service password change for the signed-in user. The server (IAM) verifies the current password and the policy. */
export function ChangePasswordDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);

  const reset = () => {
    setCurrent("");
    setNext("");
    setConfirm("");
    setError("");
    setDone(false);
  };
  const close = (value: boolean) => {
    if (!value) reset();
    onOpenChange(value);
  };

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (next.length < MIN)
      return setError(`The new password must be at least ${MIN} characters.`);
    if (next !== confirm) return setError("The new passwords do not match.");
    if (next === current)
      return setError("The new password must differ from the current one.");
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/auth/password", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ currentPassword: current, newPassword: next }),
      });
      if (response.ok) {
        setCurrent("");
        setNext("");
        setConfirm("");
        setDone(true);
        return;
      }
      const data = await response.json().catch(() => null);
      setError(data?.message ?? "The password could not be changed.");
    } catch {
      setError("Unable to reach the server. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={close}
      title="Change password"
      description="Choose a new password for your account."
    >
      {done ? (
        <div className="dialog-body" role="status">
          <p>Your password was changed. Use it the next time you sign in.</p>
          <Button onClick={() => close(false)}>Done</Button>
        </div>
      ) : (
        <form
          onSubmit={submit}
          style={{ display: "grid", gap: 12 }}
          autoComplete="off"
        >
          <Field label="Current password">
            <input
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
              required
            />
          </Field>
          <Field label={`New password (at least ${MIN} characters)`}>
            <input
              type="password"
              autoComplete="new-password"
              value={next}
              onChange={(e) => setNext(e.target.value)}
              required
            />
          </Field>
          <Field label="Confirm new password">
            <input
              type="password"
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              required
            />
          </Field>
          {error && (
            <p role="alert" className="field-error">
              {error}
            </p>
          )}
          <div>
            <Button type="submit" disabled={busy}>
              {busy ? "Saving…" : "Change password"}
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
