/** Ends the session (clears the HttpOnly cookie server-side) and does a full navigation so no client-side state survives. */
export async function signOut(): Promise<string | null> {
  try {
    const response = await fetch("/api/auth/logout", {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
    });
    if (!response.ok) throw new Error("logout failed");
    window.location.replace("/login");
    return null;
  } catch {
    return "Could not sign out. Please try again.";
  }
}
