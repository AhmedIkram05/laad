import { useState, useEffect } from "react";
import { Outlet } from "react-router-dom";
import { Sidebar } from "../components/Sidebar";
import { SearchProvider } from "../components/GlobalSearch";
import { RAGProvider } from "../providers/RAGProvider";
import { Menu } from "lucide-react";

const MD = 768;

export default function MainLayout() {
  const [collapsed, setCollapsed] = useState(() => {
    try {
      const stored = JSON.parse(localStorage.getItem("sidebar-collapsed"));
      if (typeof stored === "boolean") return stored;
    } catch {
      // fall through to default below
    }
    // On mobile start with the drawer closed so page content is visible.
    return typeof window !== "undefined" && window.innerWidth < MD;
  });

  const [isMobile, setIsMobile] = useState(() => {
    if (typeof window === "undefined") return false;
    return window.innerWidth < MD;
  });

  useEffect(() => {
    localStorage.setItem("sidebar-collapsed", JSON.stringify(collapsed));
  }, [collapsed]);

  useEffect(() => {
    const onResize = () => setIsMobile(window.innerWidth < MD);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  return (
    <SearchProvider>
      <RAGProvider>
        <div className="flex min-h-screen bg-background">
          <Sidebar
            collapsed={collapsed}
            onToggle={() => setCollapsed(!collapsed)}
            isMobile={isMobile}
          />
          <main
            className={`flex-1 transition-all duration-200 ${isMobile ? "ml-0" : collapsed ? "ml-16" : "ml-60"}`}
          >
            {isMobile && collapsed && (
              <button
                onClick={() => setCollapsed(false)}
                className="absolute left-4 top-4 z-40 p-2 rounded-md bg-card border border-border hover:bg-secondary transition-colors"
                aria-label="Open menu"
              >
                <Menu className="w-5 h-5" />
              </button>
            )}
            <div className="p-6 lg:p-8">
              <Outlet />
            </div>
          </main>
        </div>
      </RAGProvider>
    </SearchProvider>
  );
}
