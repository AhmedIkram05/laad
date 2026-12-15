/*
 * AdminRoute Component
 * --------------------
 * Handles routing and access during authentication process and restricts access to admin-only pages.
 */

// External Libraries
import { Navigate, Outlet, useLocation } from "react-router-dom";

// Internal Imports
import { useAuth } from "../auth/useAuth";

function AdminRoute() {
    const { user, loading } = useAuth();
    const location = useLocation();

  if (loading) return (
    <div role="status" aria-label="Loading" className="flex min-h-screen items-center justify-center">
      <span className="h-8 w-8 animate-spin rounded-full border-2 border-muted border-t-primary" />
    </div>
  );
    if (!user) return <Navigate to="/login" replace state={{ from: location }} />;
    if (user.role !== "admin") return <Navigate to="/dashboard" />;

    return <Outlet />;
}

export default AdminRoute;
