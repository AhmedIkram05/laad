import { createContext, useState, useRef, useEffect, useCallback } from "react";
import { queryRAG } from "../api/api";
import { toast } from "sonner";

const RAGContext = createContext(null);

const INITIAL_MESSAGE = {
  id: 0,
  role: "assistant",
  content: "Hello! I'm your ATM diagnostic assistant. Ask me about any ATM issues, error messages, or anomalies. I'll analyse the log data and provide recommendations.",
};

const MAX_STORED_MESSAGES = 50;
const STORAGE_KEYS = {
  messages: "rag_messages",
  input: "rag_input",
  activeTab: "rag_active_tab",
};

function loadFromStorage(key, fallback, isValid) {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw);
    // Valid JSON of the wrong shape (e.g. {} for messages) must not reach
    // .slice()/.map() callers (FE-33).
    return isValid(parsed) ? parsed : fallback;
  } catch {
    return fallback;
  }
}

function saveToStorage(key, value) {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch (err) {
    console.warn("localStorage write failed:", err);
  }
}

export function RAGProvider({ children }) {
  const [messages, setMessagesState] = useState(() =>
    loadFromStorage(STORAGE_KEYS.messages, [INITIAL_MESSAGE], Array.isArray)
  );
  const [input, setInputState] = useState(() =>
    loadFromStorage(STORAGE_KEYS.input, "", (v) => typeof v === "string")
  );
  const [activeTab, setActiveTabState] = useState(() =>
    loadFromStorage(
      STORAGE_KEYS.activeTab,
      "chat",
      (v) => v === "chat" || v === "history"
    )
  );
  const [loading, setLoading] = useState(false);
  const loadingRef = useRef(false);
  const abortRef = useRef(null);
  const mountedRef = useRef(true);

  const persistMessages = useCallback((updater) => {
    setMessagesState((prev) => {
      const next = updater instanceof Function ? updater(prev) : updater;
      const trimmed = next.slice(-MAX_STORED_MESSAGES);
      saveToStorage(STORAGE_KEYS.messages, trimmed);
      return trimmed;
    });
  }, []);

  const setInput = useCallback((value) => {
    setInputState((prev) => {
      const resolved = value instanceof Function ? value(prev) : value;
      saveToStorage(STORAGE_KEYS.input, resolved);
      return resolved;
    });
  }, []);

  const setActiveTab = useCallback((value) => {
    setActiveTabState((prev) => {
      const resolved = value instanceof Function ? value(prev) : value;
      saveToStorage(STORAGE_KEYS.activeTab, resolved);
      return resolved;
    });
  }, []);

  const submitQuery = useCallback(async (queryText) => {
    if (!queryText?.trim() || loadingRef.current) return;

    const userMsg = { id: Date.now(), role: "user", content: queryText };

    persistMessages((prev) => [...prev, userMsg]);
    setInput("");
    loadingRef.current = true;
    setLoading(true);

    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const response = await queryRAG(queryText, null, 10, true, true, true, true, controller.signal);
      const assistantMsg = {
        id: Date.now() + 1,
        role: "assistant",
        content: response.answer,
        uncertainty: {
          level: response.confidence_level,
          score: response.uncertainty_score,
          selfConsistencyScore: response.self_consistency_score,
          verbalizedConfidence: response.verbalized_confidence,
          groundingScore: response.grounding_score,
          crossEncoderUsed: response.cross_encoder_used,
          wasRevised: response.was_revised,
          modelUsed: response.model_used,
        },
        sources: response.sources || [],
        critiqueText: response.critique_text,
      };
      persistMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      if (controller.signal.aborted) return;
      persistMessages((prev) => [
        ...prev,
        { id: Date.now() + 1, role: "assistant", content: `Error: ${err.message}` },
      ]);
      toast.error("Failed to get response");
    } finally {
      loadingRef.current = false;
      // Guard the last write-after-unmount path not covered by the abort
      // check above (FE-45): aborted queries return early, but a query
      // resolving in the same tick as unmount must not set state.
      if (mountedRef.current) setLoading(false);
    }
  }, [persistMessages, setInput]);

  const handleNewChat = useCallback(() => {
    abortRef.current?.abort();
    loadingRef.current = false;
    setLoading(false);
    persistMessages([INITIAL_MESSAGE]);
    setInput("");
    setActiveTab("chat");
  }, [persistMessages, setInput, setActiveTab]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      // Cancel any in-flight query so its completion cannot set state
      // (or persist messages) after unmount (FE-25/FE-45).
      mountedRef.current = false;
      abortRef.current?.abort();
      loadingRef.current = false;
    };
  }, []);

  return (
    <RAGContext.Provider
      value={{
        messages,
        setMessages: persistMessages,
        input,
        setInput,
        loading,
        setLoading,
        activeTab,
        setActiveTab,
        submitQuery,
        handleNewChat,
      }}
    >
      {children}
    </RAGContext.Provider>
  );
}

export { RAGContext };
