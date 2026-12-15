import { useEffect, useState } from "react";
import { useNavigate, useSearchParams, useLocation } from "react-router-dom";
import { useAuth } from "../auth/useAuth";
import { LogIn, CheckCircle } from "lucide-react";
import { toast } from "sonner";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "../components/ui/card";

export default function Login() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  // ProtectedRoute/AdminRoute stash the attempted path on /login (FE-42);
  // only honour internal paths so state can never become an open redirect.
  const fromState = location.state?.from;
  const fromPath =
    typeof fromState === "string"
      ? fromState
      : fromState && typeof fromState.pathname === "string"
        ? `${fromState.pathname}${fromState.search || ""}`
        : null;
  const destination =
    fromPath && fromPath.startsWith("/") && !fromPath.startsWith("//") && fromPath !== "/login"
      ? fromPath
      : "/dashboard";
  const { login, user } = useAuth();

  // Already signed in (e.g. navigated back to /login): go to the dashboard
  // instead of showing a redundant login form (FE-28).
  useEffect(() => {
    if (user) {
      navigate(destination, { replace: true });
    }
  }, [user, navigate, destination]);

  const registered = searchParams.get("registered");

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);

    try {
      const res = await fetch("/auth/login", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: new URLSearchParams({ username, password }),
      });

      if (!res.ok) {
        const err = new Error("Invalid credentials");
        err.status = res.status;
        throw err;
      }

      const data = await res.json();
      login(data.access_token);
      toast.success("Welcome back!");
      navigate(destination, { replace: true });
    } catch (err) {
      if (err?.status === 429) {
        toast.error("Too many attempts. Please wait a moment and try again.");
      } else if (err?.status >= 500) {
        toast.error("Server error. Please try again shortly.");
      } else if (err?.status) {
        toast.error("Invalid username or password.");
      } else {
        toast.error("Login failed. Please check your credentials.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-background p-4">
      <div className="w-full max-w-md">
        <Card>
          <CardHeader className="space-y-1">
            <CardTitle className="text-2xl font-bold text-center">
              Welcome back
            </CardTitle>
            <CardDescription className="text-center">
              Enter your credentials to access the dashboard
            </CardDescription>
          </CardHeader>
          <CardContent>
            {registered && (
              <div className="mb-4 p-3 rounded-md bg-emerald-50 border border-emerald-200 flex items-center gap-2 text-emerald-700 text-sm dark:bg-emerald-950 dark:border-emerald-800">
                <CheckCircle className="w-4 h-4 shrink-0" />
                Account created successfully. Please log in.
              </div>
            )}
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="username">Username</Label>
                <Input
                  id="username"
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="Enter your username"
                  required
                  disabled={loading}
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="password">Password</Label>
                <Input
                  id="password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  required
                  disabled={loading}
                />
              </div>
              <Button type="submit" className="w-full" disabled={loading}>
                {loading ? (
                  <span className="flex items-center gap-2">
                    <span className="w-4 h-4 border-2 border-current border-t-transparent rounded-full animate-spin" />
                    Signing in...
                  </span>
                ) : (
                  <span className="flex items-center gap-2">
                    <LogIn className="w-4 h-4" />
                    Sign In
                  </span>
                )}
              </Button>
            </form>
          </CardContent>
          <CardFooter className="flex justify-center">
            <Button
              variant="ghost"
              onClick={() => navigate("/signup")}
              disabled={loading}
            >
              Don't have an account? Sign up
            </Button>
          </CardFooter>
        </Card>
      </div>
    </div>
  );
}
