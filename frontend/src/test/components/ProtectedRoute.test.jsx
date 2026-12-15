import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";

function LoginStub() {
  const location = useLocation();
  return <div>Login Page from={location.state?.from?.pathname || ""}</div>;
}

describe("ProtectedRoute", () => {
  beforeEach(() => {
    vi.resetModules();
  });

  async function renderProtected(authValue) {
    const { AuthContext } = await import("../../auth/useAuth");
    const { default: ProtectedRoute } = await import("../../components/ProtectedRoute");
    return render(
      <AuthContext.Provider value={authValue}>
        <MemoryRouter initialEntries={["/protected"]}>
          <Routes>
            <Route element={<ProtectedRoute />}>
              <Route path="/protected" element={<div>Protected Content</div>} />
            </Route>
            <Route path="/login" element={<LoginStub />} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    );
  }

  it("renders a loading spinner while loading (FE-42)", async () => {
    await renderProtected({ user: null, loading: true });
    expect(screen.getByRole("status")).toBeDefined();
  });

  it("redirects to /login when no user, preserving the destination", async () => {
    const { container } = await renderProtected({ user: null, loading: false });
    expect(container.innerHTML).toContain("Login Page");
    expect(container.innerHTML).toContain("from=/protected");
  });

  it("renders Outlet when authenticated", async () => {
    const { container } = await renderProtected({
      user: { username: "test" },
      loading: false,
    });
    expect(container.innerHTML).toContain("Protected Content");
  });
});
