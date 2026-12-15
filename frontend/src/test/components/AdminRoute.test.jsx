import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Routes, Route, useLocation } from "react-router-dom";

function LoginStub() {
  const location = useLocation();
  return <div>Login Page from={location.state?.from?.pathname || ""}</div>;
}

describe("AdminRoute", () => {
  beforeEach(() => {
    vi.resetModules();
  });

  async function renderAdmin(authValue) {
    const { AuthContext } = await import("../../auth/useAuth");
    const { default: AdminRoute } = await import("../../components/AdminRoute");
    return render(
      <AuthContext.Provider value={authValue}>
        <MemoryRouter initialEntries={["/admin"]}>
          <Routes>
            <Route element={<AdminRoute />}>
              <Route path="/admin" element={<div>Admin Content</div>} />
            </Route>
            <Route path="/login" element={<LoginStub />} />
            <Route path="/dashboard" element={<div>Dashboard Page</div>} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    );
  }

  it("renders a loading spinner while loading (FE-42)", async () => {
    await renderAdmin({ user: null, loading: true });
    expect(screen.getByRole("status")).toBeDefined();
  });

  it("redirects to /login when no user, preserving the destination", async () => {
    const { container } = await renderAdmin({ user: null, loading: false });
    expect(container.innerHTML).toContain("Login Page");
    expect(container.innerHTML).toContain("from=/admin");
  });

  it("redirects non-admin to /dashboard", async () => {
    const { container } = await renderAdmin({ user: { username: "user", role: "user" }, loading: false });
    expect(container.innerHTML).toContain("Dashboard Page");
  });

  it("renders Outlet for admin", async () => {
    const { container } = await renderAdmin({
      user: { username: "admin", role: "admin" },
      loading: false,
    });
    expect(container.innerHTML).toContain("Admin Content");
  });
});
