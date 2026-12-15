import { useNavigate, useLocation } from "react-router-dom";
import { useAuth } from "../auth/useAuth";
import {
  Home,
  BarChart3,
  MessageSquare,
  Star,
  CheckCircle,
  Settings,
  LogOut,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { cn } from "../lib/utils";

const navItems = [
  { path: "/dashboard", icon: Home, label: "Dashboard" },
  { path: "/analytics", icon: BarChart3, label: "Analytics" },
  { path: "/diagnostic", icon: MessageSquare, label: "Diagnostic" },
  { path: "/starred", icon: Star, label: "Starred" },
  { path: "/completed", icon: CheckCircle, label: "Completed" },
];

export function Sidebar({ collapsed, onToggle, isMobile }) {
  const navigate = useNavigate();
  const location = useLocation();
  const { user, logout } = useAuth();

  const handleNav = (path) => {
    navigate(path);
  };

  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  return (
    <aside
      className={cn(
        "h-screen bg-card border-r border-border flex flex-col transition-all duration-300",
        isMobile
          ? `fixed inset-0 z-50 ${collapsed ? "-translate-x-full" : "translate-x-0"}`
          : `fixed left-0 top-0 z-50 ${collapsed ? "w-16" : "w-60"}`,
      )}
    >
      <div className="h-16 flex items-center justify-between px-4 border-b border-border">
        {!collapsed && (
          <span className="font-semibold text-lg truncate">
            LAAD
          </span>
        )}
        <button
          onClick={onToggle}
          className="p-1.5 rounded-md hover:bg-secondary transition-colors"
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        >
          {collapsed ? (
            <ChevronRight className="w-4 h-4" />
          ) : (
            <ChevronLeft className="w-4 h-4" />
          )}
        </button>
      </div>

      <nav className="flex-1 py-4 px-2 space-y-1 overflow-y-auto">
        {navItems.map((item) => {
          // /data/:type detail pages are reached from the dashboard, so
          // they highlight Dashboard; nested paths highlight their parent (FE-46).
          const isActive =
            location.pathname === item.path ||
            location.pathname.startsWith(item.path + "/") ||
            (item.path === "/dashboard" && location.pathname.startsWith("/data/"));
          return (
            <button
              key={item.path}
              onClick={() => handleNav(item.path)}
              className={cn(
                "w-full flex items-center gap-3 px-3 py-2 rounded-md text-sm font-medium transition-colors",
                isActive
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:bg-secondary hover:text-foreground"
              )}
              aria-current={isActive ? "page" : undefined}
              aria-label={item.label}
            >
              <item.icon className="w-5 h-5 shrink-0" />
              {!collapsed && (
                <span className="truncate">
                  {item.label}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      <div className="p-2 border-t border-border space-y-1">
        {user?.role === "admin" && (
          <button
            onClick={() => handleNav("/admin/settings")}
            aria-label="Admin Settings"
            aria-current={location.pathname.startsWith("/admin/") ? "page" : undefined}
            className={cn(
              "w-full flex items-center gap-3 px-3 py-2 rounded-md text-sm font-medium transition-colors",
              location.pathname === "/admin/settings" || location.pathname.startsWith("/admin/")
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:bg-secondary hover:text-foreground"
            )}
          >
            <Settings className="w-5 h-5 shrink-0" />
            {!collapsed && (
              <span>
                Admin Settings
              </span>
            )}
          </button>
        )}
        <button
          onClick={handleLogout}
          aria-label="Log Out"
          className="w-full flex items-center gap-3 px-3 py-2 rounded-md text-sm font-medium text-muted-foreground hover:bg-secondary hover:text-foreground transition-colors"
        >
          <LogOut className="w-5 h-5 shrink-0" />
          {!collapsed && (
            <span>
              Log Out
            </span>
          )}
        </button>
      </div>
    </aside>
  );
}
