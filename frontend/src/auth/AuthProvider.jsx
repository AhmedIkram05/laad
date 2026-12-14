/*
 * AuthProvider
 * --------------------
 * Creates a global authentication system.
 */

/* External Libraries */
import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { AuthContext } from "./useAuth";
import {
    AUTH_EXPIRED_EVENT,
    beginAuthSession,
    getAuthEpoch,
} from "../api/api";

// All API calls use relative paths — CloudFront proxies /auth/* to the ALB
const API_BASE_URL = "";

export function AuthProvider({ children }) {
    // The backend sets an HttpOnly cookie; the client never stores the JWT.
    // sessionVersion re-runs /auth/me after a successful login.
    const [user, setUser] = useState(null);
    const [loading, setLoading] = useState(true);
    const [sessionVersion, setSessionVersion] = useState(0);

    useEffect(() => {
        let mounted = true;
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 15000);

        const handleExpired = (event) => {
            const eventEpoch = event?.detail?.epoch;
            if (eventEpoch !== undefined && eventEpoch !== getAuthEpoch()) {
                return;
            }
            // Do not touch loading: an in-flight /auth/me owns that flag and
            // must be allowed to confirm a newly established session.
            if (mounted) setUser(null);
        };
        window.addEventListener(AUTH_EXPIRED_EVENT, handleExpired);

        const load = async () => {
            setLoading(true);
            try {
                const res = await fetch(`${API_BASE_URL}/auth/me`, {
                    credentials: "include",
                    signal: controller.signal,
                });
                if (!res.ok) {
                    if (mounted) setUser(null);
                } else {
                    const data = await res.json();
                    if (mounted) setUser(data);
                }
            } catch {
                if (mounted) setUser(null);
            } finally {
                clearTimeout(timeout);
                if (mounted) setLoading(false);
            }
        };

        load();
        return () => {
            mounted = false;
            controller.abort();
            clearTimeout(timeout);
            window.removeEventListener(AUTH_EXPIRED_EVENT, handleExpired);
        };
    }, [sessionVersion]);

    const login = () => {
        // The login response already set the HttpOnly cookie. Bumping the
        // version re-runs /auth/me so ProtectedRoute waits for the real user.
        beginAuthSession();
        setLoading(true);
        setSessionVersion((v) => v + 1);
    };

    const logout = async () => {
        beginAuthSession();
        let loggedOut = false;
        try {
            const res = await fetch(`${API_BASE_URL}/auth/logout`, {
                method: "POST",
                credentials: "include",
            });
            if (!res.ok) {
                toast.error("Logout failed — please try again");
            } else {
                loggedOut = true;
            }
        } catch {
            toast.error("Could not reach server — logout did not complete");
        }
        // Never silently clear the session on a failed logout: the HttpOnly
        // cookie is still valid and the next /auth/me would log the user back
        // in (audit FE-05).
        if (loggedOut) {
            setUser(null);
            // RAG chat state is persisted globally; clear it so the next
            // user on this browser does not inherit the previous user's
            // diagnostic conversation (FE-15).
            for (const key of ["rag_messages", "rag_input", "rag_active_tab"]) {
                window.localStorage.removeItem(key);
            }
        }
        setLoading(false);
    };

    return (
        <AuthContext.Provider value={{ user, loading, login, logout }}>
            {children}
        </AuthContext.Provider>
    );
}
