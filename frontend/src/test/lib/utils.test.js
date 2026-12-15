import { describe, it, expect } from "vitest";

describe("Utility functions", () => {
  describe("formatUKDateTime", () => {
    it("returns N/A for null input", async () => {
      const { formatUKDateTime } = await import("../../lib/utils");
      expect(formatUKDateTime(null)).toBe("N/A");
      expect(formatUKDateTime(undefined)).toBe("N/A");
    });

    it("formats a valid date string", async () => {
      const { formatUKDateTime } = await import("../../lib/utils");
      const result = formatUKDateTime("2026-03-05 09:15:00");
      expect(result).not.toBe("N/A");
      expect(result).toContain("2026");
      expect(result).toContain("05/03");
    });

    it("handles range strings with - separator", async () => {
      const { formatUKDateTime } = await import("../../lib/utils");
      const result = formatUKDateTime("2026-03-05 09:00:00 - 2026-03-05 10:00:00");
      expect(result).toContain("-");
      expect(result).toContain("05/03");
    });

    it("returns original string for invalid date", async () => {
      const { formatUKDateTime } = await import("../../lib/utils");
      expect(formatUKDateTime("not-a-date")).toBe("not-a-date");
    });
  });

  describe("formatUKTime", () => {
    it("returns N/A for null input", async () => {
      const { formatUKTime } = await import("../../lib/utils");
      expect(formatUKTime(null)).toBe("N/A");
      expect(formatUKTime(undefined)).toBe("N/A");
    });

    it("formats a valid time", async () => {
      const { formatUKTime } = await import("../../lib/utils");
      const result = formatUKTime("2026-03-05 09:15:00");
      expect(result).not.toBe("N/A");
      expect(result).toContain("09");
    });

    it("returns N/A for invalid time", async () => {
      const { formatUKTime } = await import("../../lib/utils");
      expect(formatUKTime("invalid")).toBe("N/A");
    });
  });

  describe("cn", () => {
    it("merges class names", async () => {
      const { cn } = await import("../../lib/utils");
      const result = cn("foo", "bar");
      expect(result).toBe("foo bar");
    });

    it("handles conditional classes", async () => {
      const { cn } = await import("../../lib/utils");
      const includeHidden = false;
      const result = cn("base", includeHidden && "hidden", "visible");
      expect(result).toBe("base visible");
    });
  });
});
