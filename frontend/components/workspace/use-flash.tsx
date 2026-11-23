"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { Notice } from "@/components/ui/shared";

/**
 * Local, transient confirmation message. The workspaces are frontend-only, so "saving" something just flashes
 * a confirmation; nothing is persisted. Render `node` where the message should appear.
 */
export function useFlash(ms = 4000) {
  const [message, setMessage] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const flash = useCallback(
    (text: string) => {
      setMessage(text);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setMessage(""), ms);
    },
    [ms],
  );
  useEffect(() => () => clearTimeout(timer.current), []);
  return { flash, node: <Notice message={message} /> };
}
