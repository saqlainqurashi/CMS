"use client";

import { useState } from "react";
import { LogOut, LoaderCircle } from "lucide-react";

export function LogoutButton() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function handleLogout() {
    if (busy) return;

    setBusy(true);
    setError("");

    try {
      const response = await fetch("/api/auth/logout", {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
      });

      if (!response.ok) {
        throw new Error("Logout request failed");
      }

      // Full navigation clears client-side session state
      // and any in-memory cached banking information.
      window.location.replace("/login");
    } catch {
      setError("Could not sign out. Please try again.");
      setBusy(false);
    }
  }

  return (
    <div className="w-full">
      <button
        type="button"
        onClick={handleLogout}
        disabled={busy}
        aria-label="Sign out"
        title="Sign out"
        className="
          flex w-full items-center gap-3
          rounded-lg px-3 py-3
          text-left text-[13px] font-semibold
          text-slate-600
          transition-colors duration-200
          hover:bg-red-50 hover:text-red-700
          focus-visible:outline-2
          focus-visible:outline-[#1b3b8f]
          disabled:cursor-wait disabled:opacity-60
        "
      >
        {busy ? (
          <LoaderCircle size={18} className="shrink-0 animate-spin" />
        ) : (
          <LogOut size={18} className="shrink-0" />
        )}

        <span>{busy ? "Signing out..." : "Sign out"}</span>
      </button>

      {error && (
        <p role="alert" className="px-3 text-xs text-red-600">
          {error}
        </p>
      )}
    </div>
  );
}
