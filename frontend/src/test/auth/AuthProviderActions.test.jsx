import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, act, waitFor } from "@testing-library/react";
import { AuthProvider } from "../../auth/AuthProvider";
import { useAuth } from "../../auth/useAuth";

vi.mock("sonner", () => ({
    toast: { error: vi.fn(), success: vi.fn() },
}));

function Consumer({ onAuth }) {
  const auth = useAuth();
  if (onAuth) onAuth(auth);
  return (
    <div>
      <span data-testid="user">{auth.user ? auth.user.username : "null"}</span>
      <span data-testid="loading">{String(auth.loading)}</span>
      <button onClick={() => auth.login()}>do-login</button>
      <button onClick={() => auth.logout()}>do-logout</button>
    </div>
  );
}

describe("AuthProvider actions", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({ username: "admin", role: "admin" }),
    });
  });

  it("login re-runs /auth/me and sets the user", async () => {
    let captured;
    render(
      <AuthProvider>
        <Consumer onAuth={(a) => { captured = a; }} />
      </AuthProvider>
    );
    await waitFor(() => expect(screen.getByTestId("loading").textContent).toBe("false"));
    const callsBefore = global.fetch.mock.calls.length;

    await act(async () => { captured.login(); });

    await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("admin"));
    expect(global.fetch.mock.calls.length).toBeGreaterThan(callsBefore);
    expect(window.localStorage.getItem("jwt")).toBeNull();
  });

  it("logout posts with the cookie and clears the user", async () => {
    let captured;
    render(
      <AuthProvider>
        <Consumer onAuth={(a) => { captured = a; }} />
      </AuthProvider>
    );
    await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("admin"));

    await act(async () => { await captured.logout(); });

    expect(screen.getByTestId("user").textContent).toBe("null");
    expect(global.fetch).toHaveBeenCalledWith(
      expect.stringContaining("/auth/logout"),
      expect.objectContaining({ method: "POST", credentials: "include" })
    );
  });

  it("logout clears persisted RAG chat state (FE-15)", async () => {
    window.localStorage.setItem("rag_messages", JSON.stringify([{ role: "user", content: "secret" }]));
    window.localStorage.setItem("rag_input", JSON.stringify("draft"));
    window.localStorage.setItem("rag_active_tab", JSON.stringify("history"));
    let captured;
    render(
      <AuthProvider>
        <Consumer onAuth={(a) => { captured = a; }} />
      </AuthProvider>
    );
    await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("admin"));

    await act(async () => { await captured.logout(); });

    expect(window.localStorage.getItem("rag_messages")).toBeNull();
    expect(window.localStorage.getItem("rag_input")).toBeNull();
    expect(window.localStorage.getItem("rag_active_tab")).toBeNull();
  });

  it("logout does not clear session when the server call fails", async () => {
    global.fetch = vi.fn().mockImplementation((url) => {
      if (String(url).includes("/auth/me")) {
        return Promise.resolve({ ok: true, json: () => Promise.resolve({ username: "u" }) });
      }
      return Promise.reject(new Error("down"));
    });
    let captured;
    render(
      <AuthProvider>
        <Consumer onAuth={(a) => { captured = a; }} />
      </AuthProvider>
    );
    await waitFor(() => expect(screen.getByTestId("user").textContent).toBe("u"));

    await act(async () => { await captured.logout(); });

    // Logout failed: the HttpOnly cookie is still valid, so the session must
    // NOT be silently cleared (the next /auth/me would log the user back in).
    expect(screen.getByTestId("user").textContent).toBe("u");
  });

  it("unmounts cleanly during /auth/me flight", async () => {
    let resolveMe;
    global.fetch = vi.fn().mockImplementation(
      () => new Promise((res) => { resolveMe = res; })
    );
    const { unmount } = render(
      <AuthProvider>
        <Consumer />
      </AuthProvider>
    );
    unmount();
    await act(async () => {
      resolveMe({ ok: true, json: () => Promise.resolve({ username: "u" }) });
    });
  });

  it("useAuth throws inside render without provider", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    function Bad() {
      useAuth();
      return null;
    }
    expect(() => render(<Bad />)).toThrow("useAuth must be used within an AuthProvider");
    spy.mockRestore();
  });
});
