"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { CircleAlert, CircleCheck, X } from "lucide-react";

export type ToastTone = "success" | "error";
export type ToastItem = {
  id: number;
  tone: ToastTone;
  title: string;
  description?: string;
};

const LIFETIME_MS = { success: 6000, error: 10000 };

/** Minimal toast state. Render `<Toaster toasts onDismiss />` once and call `push` from anywhere in the page. */
export function useToasts() {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const next = useRef(1);
  const dismiss = useCallback(
    (id: number) => setToasts((all) => all.filter((t) => t.id !== id)),
    [],
  );
  const push = useCallback(
    (toast: Omit<ToastItem, "id">) =>
      setToasts((all) => [...all.slice(-3), { ...toast, id: next.current++ }]),
    [],
  );
  return { toasts, push, dismiss };
}

function Toast({
  toast,
  onDismiss,
}: {
  toast: ToastItem;
  onDismiss: (id: number) => void;
}) {
  useEffect(() => {
    const timer = setTimeout(
      () => onDismiss(toast.id),
      LIFETIME_MS[toast.tone],
    );
    return () => clearTimeout(timer);
  }, [toast.id, toast.tone, onDismiss]);
  const ok = toast.tone === "success";
  const Icon = ok ? CircleCheck : CircleAlert;
  return (
    <div
      role={ok ? "status" : "alert"}
      style={{
        display: "flex",
        gap: 12,
        alignItems: "flex-start",
        width: 360,
        maxWidth: "calc(100vw - 32px)",
        padding: "12px 14px",
        background: "#fff",
        color: "#1f2937",
        border: "1px solid rgba(0,0,0,.1)",
        borderLeft: `4px solid ${ok ? "#2e7d32" : "#c62828"}`,
        borderRadius: 8,
        boxShadow: "0 8px 24px rgba(0,0,0,.14)",
      }}
    >
      <Icon
        size={18}
        aria-hidden
        style={{
          color: ok ? "#2e7d32" : "#c62828",
          flex: "none",
          marginTop: 1,
        }}
      />
      <span style={{ flex: 1, minWidth: 0 }}>
        <strong style={{ display: "block", fontSize: 14 }}>
          {toast.title}
        </strong>
        {toast.description && (
          <span style={{ display: "block", fontSize: 13, color: "#4b5563" }}>
            {toast.description}
          </span>
        )}
      </span>
      <button
        type="button"
        aria-label="Dismiss notification"
        onClick={() => onDismiss(toast.id)}
        style={{
          all: "unset",
          cursor: "pointer",
          color: "#6b7280",
          display: "grid",
        }}
      >
        <X size={16} />
      </button>
    </div>
  );
}

export function Toaster({
  toasts,
  onDismiss,
}: {
  toasts: ToastItem[];
  onDismiss: (id: number) => void;
}) {
  return (
    <div
      style={{
        position: "fixed",
        top: 16,
        left: "50%",
        transform: "translateX(-50%)",
        zIndex: 1000,
        display: "grid",
        justifyItems: "center",
        gap: 10,
      }}
    >
      {toasts.map((t) => (
        <Toast key={t.id} toast={t} onDismiss={onDismiss} />
      ))}
    </div>
  );
}
