import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import { AuthProvider } from "../../auth/AuthProvider";
import { useAuth } from "../../auth/useAuth";

function TestConsumer() {
  const auth = useAuth();
  return (
    <div>
      <div data-testid="user">{auth.user ? JSON.stringify(auth.user) : "null"}</div>
      <div data-testid="loading">{String(auth.loading)}</div>
    </div>
  );
}

function renderWithAuth() {
  return render(
    <AuthProvider>
      <TestConsumer />
    </AuthProvider>
  );
}

describe("AuthProvider", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("loads the session from the HttpOnly cookie on mount", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({ username: "admin", role: "admin" }),
    });

    renderWithAuth();

    await waitFor(() =>
      expect(screen.getByTestId("user").textContent).toContain("admin")
    );
    expect(global.fetch).toHaveBeenCalledWith(
      expect.stringContaining("/auth/me"),
      expect.objectContaining({ credentials: "include" })
    );
  });

  it("shows no user when /auth/me rejects the session", async () => {
    global.fetch = vi.fn().mockResolvedValue({ ok: false, status: 401 });

    renderWithAuth();

    await waitFor(() => expect(screen.getByTestId("loading").textContent).toBe("false"));
    expect(screen.getByTestId("user").textContent).toBe("null");
  });

  it("clears loading on a network error", async () => {
    global.fetch = vi.fn().mockRejectedValue(new Error("down"));

    renderWithAuth();

    await waitFor(() => expect(screen.getByTestId("loading").textContent).toBe("false"));
    expect(screen.getByTestId("user").textContent).toBe("null");
  });

  it("clears the user when another request reports an expired session", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({ username: "admin" }),
    });

    renderWithAuth();
    await waitFor(() =>
      expect(screen.getByTestId("user").textContent).toContain("admin")
    );

    const { AUTH_EXPIRED_EVENT } = await import("../../api/api");
    window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));

    await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("null"));
    expect(screen.getByTestId("loading").textContent).toBe("false");
  });

  it("stops waiting when /auth/me exceeds its timeout", async () => {
    vi.useFakeTimers();
    global.fetch = vi.fn(
      (_url, { signal }) =>
        new Promise((_resolve, reject) => {
          signal.addEventListener("abort", () => {
            const err = new Error("aborted");
            err.name = "AbortError";
            reject(err);
          });
        })
    );

    renderWithAuth();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15000);
    });

    expect(screen.getByTestId("loading").textContent).toBe("false");
    expect(screen.getByTestId("user").textContent).toBe("null");
    vi.useRealTimers();
  });

  it("ignores an expiry event from a previous session epoch", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({ username: "admin" }),
    });

    renderWithAuth();
    await waitFor(() =>
      expect(screen.getByTestId("user").textContent).toContain("admin")
    );

    const { AUTH_EXPIRED_EVENT, beginAuthSession } = await import("../../api/api");
    beginAuthSession();
    window.dispatchEvent(
      new CustomEvent(AUTH_EXPIRED_EVENT, { detail: { epoch: 0 } })
    );

    expect(screen.getByTestId("user").textContent).toContain("admin");
  });

  it("never persists a JWT in localStorage", async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({ username: "admin" }),
    });

    renderWithAuth();

    await waitFor(() => expect(screen.getByTestId("loading").textContent).toBe("false"));
    expect(window.localStorage.getItem("jwt")).toBeNull();
  });
});
