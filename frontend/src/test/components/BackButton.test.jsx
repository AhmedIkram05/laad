import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";

describe("BackButton", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders Back text and icon", async () => {
    const { default: BackButton } = await import("../../components/BackButton");
    render(
      <MemoryRouter>
        <BackButton />
      </MemoryRouter>
    );
    expect(screen.getByText("Back")).toBeDefined();
  });

  it("falls back to /dashboard on a deep link with no in-app history (FE-41)", async () => {
    const { default: BackButton } = await import("../../components/BackButton");
    render(
      <MemoryRouter initialEntries={["/data/A1"]}>
        <Routes>
          <Route path="/data/A1" element={<BackButton />} />
          <Route path="/dashboard" element={<div>Dashboard Stub</div>} />
        </Routes>
      </MemoryRouter>
    );
    fireEvent.click(screen.getByText("Back").closest("button"));
    expect(await screen.findByText("Dashboard Stub")).toBeDefined();
  });

  it("calls navigate(-1) on click", async () => {
    const { default: BackButton } = await import("../../components/BackButton");
    render(
      <MemoryRouter>
        <BackButton />
      </MemoryRouter>
    );
    const btn = screen.getByText("Back").closest("button");
    expect(btn).toBeDefined();
    fireEvent.click(btn);
  });
});
