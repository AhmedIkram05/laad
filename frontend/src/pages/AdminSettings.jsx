import { useState, useEffect, useCallback } from "react";

import { Card, CardContent, CardHeader, CardTitle } from "../components/ui/card";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../components/ui/select";
import { Badge } from "../components/ui/badge";
import { Trash2, Save, UserPlus, RefreshCw, AlertCircle, ChevronDown, ChevronUp } from "lucide-react";
import { toast } from "sonner";
import { formatUKDateTime } from "../lib/utils";
import { request } from "../api/api";

const RETENTION_OPTIONS = [1, 7, 30, 60, 90, 365];

function AdminSettings() {
  const [retentionDays, setRetentionDays] = useState(7);
  const [retentionUpdatedAt, setRetentionUpdatedAt] = useState(null);
  const [savingRetention, setSavingRetention] = useState(false);

  const [cleanupRunning, setCleanupRunning] = useState(false);
  const [cleanupResult, setCleanupResult] = useState(null);
  const [retentionCleanupRunning, setRetentionCleanupRunning] = useState(false);
  const [retentionCleanupResult, setRetentionCleanupResult] = useState(null);

  const [cUsername, setCUsername] = useState("");
  const [cPassword, setCPassword] = useState("");
  const [cPasswordConfirm, setCPasswordConfirm] = useState("");
  const [cRole, setCRole] = useState("user");
  const [creating, setCreating] = useState(false);
  const [createMsg, setCreateMsg] = useState("");

  const [ingestionErrors, setIngestionErrors] = useState([]);
  const [ingestionTotal, setIngestionTotal] = useState(0);
  const [ingestionPage, setIngestionPage] = useState(1);
  const [ingestionLoading, setIngestionLoading] = useState(true);
  const [expandedError, setExpandedError] = useState(null);

  const INGESTION_PER_PAGE = 10;

  useEffect(() => {
    const controller = new AbortController();
    async function loadRetention() {
      try {
        const data = await request("/api/admin/retention", { signal: controller.signal });
        if (!controller.signal.aborted) {
          setRetentionDays(data.retention_days);
          setRetentionUpdatedAt(data.updated_at);
        }
      } catch {
        if (!controller.signal.aborted) toast.error("Failed to load retention settings");
      }
    }
    async function loadErrors() {
      try {
        const data = await request(
          `/api/admin/ingestion-errors?limit=${INGESTION_PER_PAGE}&offset=0`,
          { signal: controller.signal }
        );
        if (!controller.signal.aborted) {
          setIngestionErrors(data.data || []);
          setIngestionTotal(data.total || 0);
          setIngestionPage(1);
        }
      } catch {
        if (!controller.signal.aborted) toast.error("Failed to load ingestion errors");
      } finally {
        if (!controller.signal.aborted) setIngestionLoading(false);
      }
    }
    loadRetention();
    loadErrors();
    return () => controller.abort();
  }, []);

  const loadRetention = useCallback(async () => {
    try {
      const data = await request("/api/admin/retention");
      setRetentionDays(data.retention_days);
      setRetentionUpdatedAt(data.updated_at);
    } catch {
      toast.error("Failed to load retention settings");
    }
  }, []);

  const loadIngestionErrors = async (page) => {
    setIngestionLoading(true);
    const offset = (page - 1) * INGESTION_PER_PAGE;
    try {
      const data = await request(`/api/admin/ingestion-errors?limit=${INGESTION_PER_PAGE}&offset=${offset}`);
      setIngestionErrors(data.data || []);
      setIngestionTotal(data.total || 0);
      setIngestionPage(page);
    } catch {
      toast.error("Failed to load ingestion errors");
    } finally {
      setIngestionLoading(false);
    }
  };

  const clearIngestionErrors = async () => {
    if (!confirm("Delete all ingestion error records?")) return;
    try {
      const data = await request("/api/admin/ingestion-errors", { method: "DELETE" });
      toast.success(`Cleared ${data.deleted} ingestion errors`);
      loadIngestionErrors(1);
    } catch (err) {
      toast.error(err.status ? err.message : "Could not reach server");
    }
  };

  const saveRetention = async () => {
    setSavingRetention(true);
    try {
      await request("/api/admin/retention", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ days: retentionDays }),
      });
      toast.success("Retention settings saved");
      await loadRetention();
    } catch (err) {
      toast.error(err.status ? err.message : "Could not reach server");
    } finally {
      setSavingRetention(false);
    }
  };

  const runRetentionCleanup = async () => {
    if (!confirm(`Delete all data older than ${retentionDays} days?`)) return;
    setRetentionCleanupRunning(true);
    setRetentionCleanupResult(null);
    try {
      const data = await request("/api/admin/cleanup/run", { method: "POST" });
      setRetentionCleanupResult(data);
      toast.success(`Retention cleanup complete: ${Object.values(data.deleted || {}).reduce((a, b) => a + b, 0)} rows deleted`);
    } catch (err) {
      toast.error(err.status ? err.message : "Could not reach server");
    } finally {
      setRetentionCleanupRunning(false);
    }
  };

  const runWipe = async () => {
    if (!confirm("Are you sure you want to delete ALL data? This cannot be undone.")) return;
    setCleanupRunning(true);
    setCleanupResult(null);
    try {
      const data = await request("/api/admin/cleanup/wipe", { method: "POST" });
      setCleanupResult(data);
      toast.success("Data wipe complete");
      loadIngestionErrors(1);
    } catch (err) {
      toast.error(err.status ? err.message : "Could not reach server");
    } finally {
      setCleanupRunning(false);
    }
  };

  const handleCreate = async () => {
    if (!cUsername || !cPassword) {
      toast.error("Username and password required");
      return;
    }
    if (cPassword !== cPasswordConfirm) {
      toast.error("Passwords do not match");
      return;
    }
    setCreating(true);
    try {
      const data = await request("/api/admin/users", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: cUsername, password: cPassword, confirm_password: cPasswordConfirm, role: cRole }),
      });
      setCreateMsg(`Created user ${data.username} (${data.role})`);
      setCUsername("");
      setCPassword("");
      setCPasswordConfirm("");
      toast.success("User created successfully");
    } catch (err) {
      toast.error(err.status ? err.message : "Could not reach server");
    } finally {
      setCreating(false);
    }
  };

  const ingestionTotalPages = Math.ceil(ingestionTotal / INGESTION_PER_PAGE);

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-4">
        <h1 className="text-2xl font-bold">Admin Settings</h1>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Data Retention</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="retention-days">Retention period</Label>
              <Select value={retentionDays} onValueChange={(v) => setRetentionDays(parseInt(v))}>
                <SelectTrigger id="retention-days">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {RETENTION_OPTIONS.map(opt => (
                    <SelectItem key={opt} value={opt}>{opt === 1 ? '1 day' : `${opt} days`}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="flex gap-2">
              <Button onClick={saveRetention} disabled={savingRetention} className="gap-2">
                <Save className="w-4 h-4" /> Save
              </Button>
              <Button onClick={runRetentionCleanup} disabled={retentionCleanupRunning} variant="outline" className="gap-2">
                <RefreshCw className={`w-4 h-4 ${retentionCleanupRunning ? "animate-spin" : ""}`} /> Run Cleanup
              </Button>
              <Button variant="destructive" onClick={runWipe} disabled={cleanupRunning} className="gap-2">
                <Trash2 className="w-4 h-4" /> Wipe All
              </Button>
            </div>

            {retentionUpdatedAt && (
              <p className="text-sm text-muted-foreground">Last updated: {formatUKDateTime(retentionUpdatedAt)}</p>
            )}

            {retentionCleanupResult && (
              <div className="p-3 bg-secondary rounded-md">
                <p className="text-sm font-medium">Retention cleanup complete</p>
                <p className="text-xs text-muted-foreground">Cutoff: {formatUKDateTime(retentionCleanupResult.cutoff)}</p>
                {retentionCleanupResult.deleted && (
                  <pre className="text-xs mt-2">{JSON.stringify(retentionCleanupResult.deleted, null, 2)}</pre>
                )}
              </div>
            )}

            {cleanupResult && (
              <div className="p-3 bg-destructive/10 border border-destructive/20 rounded-md">
                <p className="text-sm font-medium text-destructive">Full wipe complete</p>
                {cleanupResult.deleted && (
                  <pre className="text-xs mt-2">{JSON.stringify(cleanupResult.deleted, null, 2)}</pre>
                )}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Create New User</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {createMsg && <p className="text-sm text-emerald-600">{createMsg}</p>}

            <div className="space-y-2">
              <Label htmlFor="new-username">Username</Label>
              <Input id="new-username" value={cUsername} onChange={(e) => setCUsername(e.target.value)} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="new-password">Password</Label>
              <Input id="new-password" type="password" value={cPassword} onChange={(e) => setCPassword(e.target.value)} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="new-confirm-password">Confirm Password</Label>
              <Input id="new-confirm-password" type="password" value={cPasswordConfirm} onChange={(e) => setCPasswordConfirm(e.target.value)} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="new-role">Role</Label>
              <Select value={cRole} onValueChange={setCRole}>
                <SelectTrigger id="new-role">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="user">User</SelectItem>
                  <SelectItem value="admin">Admin</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <Button onClick={handleCreate} disabled={creating} className="gap-2">
              <UserPlus className="w-4 h-4" /> Create User
            </Button>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle>Ingestion Errors</CardTitle>
            <p className="text-sm text-muted-foreground mt-1">{ingestionTotal} total errors</p>
          </div>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={() => loadIngestionErrors(ingestionPage)} className="gap-2">
              <RefreshCw className="w-4 h-4" /> Refresh
            </Button>
            {ingestionTotal > 0 && (
              <Button variant="destructive" size="sm" onClick={clearIngestionErrors} className="gap-2">
                <Trash2 className="w-4 h-4" /> Clear All
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent>
          {ingestionLoading ? (
            <p className="text-sm text-muted-foreground py-8 text-center">Loading...</p>
          ) : ingestionErrors.length === 0 ? (
            <div className="text-center py-8">
              <AlertCircle className="w-8 h-8 mx-auto text-muted-foreground mb-2" />
              <p className="text-muted-foreground">No ingestion errors found.</p>
            </div>
          ) : (
            <div className="space-y-2">
              {ingestionErrors.map((err) => (
                <div key={err.id} className="border border-border rounded-md overflow-hidden">
                  <button
                    onClick={() => setExpandedError(expandedError === err.id ? null : err.id)}
                    className="w-full flex items-center justify-between p-3 text-left hover:bg-secondary/50 transition-colors"
                  >
                    <div className="flex items-center gap-3 flex-1 min-w-0">
                      <Badge variant="secondary" className="shrink-0">{err.source || "unknown"}</Badge>
                      <span className="text-sm font-mono truncate flex-1">{err.error_detail}</span>
                    </div>
                    <div className="flex items-center gap-3 ml-3 shrink-0">
                      <span className="text-xs text-muted-foreground">{formatUKDateTime(err.timestamp)}</span>
                      {expandedError === err.id ? <ChevronUp className="w-4 h-4 text-muted-foreground" /> : <ChevronDown className="w-4 h-4 text-muted-foreground" />}
                    </div>
                  </button>
                  {expandedError === err.id && (
                    <div className="px-3 pb-3 border-t border-border">
                      <div className="mt-3 space-y-2">
                        <div>
                          <span className="text-xs text-muted-foreground">Error Detail:</span>
                          <pre className="text-xs mt-1 p-2 bg-secondary rounded-md overflow-x-auto whitespace-pre-wrap">{err.error_detail}</pre>
                        </div>
                        {err.raw_input && (
                          <div>
                            <span className="text-xs text-muted-foreground">Raw Input:</span>
                            <pre className="text-xs mt-1 p-2 bg-secondary rounded-md overflow-x-auto whitespace-pre-wrap">{typeof err.raw_input === "string" ? err.raw_input : JSON.stringify(err.raw_input, null, 2)}</pre>
                          </div>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {ingestionTotalPages > 1 && (
            <div className="flex justify-center gap-2 mt-4">
              <button onClick={() => loadIngestionErrors(1)} disabled={ingestionPage === 1} className="px-3 py-1.5 border rounded text-sm disabled:opacity-50">First</button>
              <button onClick={() => loadIngestionErrors(ingestionPage - 1)} disabled={ingestionPage === 1} className="px-3 py-1.5 border rounded text-sm disabled:opacity-50">Prev</button>
              <span className="px-3 py-1.5 text-sm">Page {ingestionPage} of {ingestionTotalPages}</span>
              <button onClick={() => loadIngestionErrors(ingestionPage + 1)} disabled={ingestionPage === ingestionTotalPages} className="px-3 py-1.5 border rounded text-sm disabled:opacity-50">Next</button>
              <button onClick={() => loadIngestionErrors(ingestionTotalPages)} disabled={ingestionPage === ingestionTotalPages} className="px-3 py-1.5 border rounded text-sm disabled:opacity-50">Last</button>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default AdminSettings;
