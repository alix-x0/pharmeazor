import React, { useState, useRef, useEffect, useMemo } from "react";
import {
  Bot,
  User,
  Send,
  Sparkles,
  Loader2,
  AlertCircle,
  X,
  RefreshCw,
  Cpu,
  PanelLeft,
  SquarePen,
  Search,
  Trash2,
  MessageSquare,
  Database,
  GitBranch,
  Zap,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useLanguage } from "@/contexts/LanguageContext";
import { sendAIChatMessage, fetchAIHealth } from "@/api/aiChat";

const STARTER_PROMPTS = {
  en: [
    "What is the difference between paracetamol and ibuprofen?",
    "Explain how blood pressure medications like ACE inhibitors work.",
    "What general precautions should patients know before taking antibiotics?",
    "Why should some medications be taken with food and others on an empty stomach?",
  ],
  fr: [
    "Quelle est la différence entre le paracétamol et l'ibuprofène ?",
    "Expliquez le fonctionnement des inhibiteurs de l'ECA pour la tension artérielle.",
    "Quelles précautions générales faut-il connaître avant de prendre un antibiotique ?",
    "Pourquoi certains médicaments doivent-ils être pris pendant les repas ?",
  ],
  ar: [
    "ما هو الفرق بين الباراسيتامول والإيبوبروفين؟",
    "اشرح كيف تعمل أدوية ضغط الدم مثل مثبطات الإنزيم المحول للأنجيوتنسين.",
    "ما هي الاحتياطات العامة التي يجب معرفتها قبل تناول المضادات الحيوية؟",
    "لماذا يُنصح بتناول بعض الأدوية مع الطعام وأخرى على معدة فارغة؟",
  ],
};

const LEGACY_MESSAGES_KEY = "pharmeazor_ai_chat_messages";
const SESSIONS_STORAGE_KEY = "pharmeazor_ai_chat_sessions";
const ACTIVE_SESSION_KEY = "pharmeazor_ai_chat_active_id";
const CHAT_MODE_STORAGE_KEY = "pharmeazor_ai_chat_mode";
const RAG_MODE_STORAGE_KEY = "pharmeazor_ai_rag_mode";

const AI_MODES = [
  { id: "rag", label: "RAG", description: "Corpus + RRF", icon: Database },
  { id: "kg", label: "KG", description: "Neo4j Graph", icon: GitBranch },
  { id: "llm_only", label: "LLM Only", description: "Baseline", icon: Zap },
];

const RAG_SUB_MODES = [
  { id: "hybrid", label: "Hybrid" },
  { id: "semantic", label: "Semantic" },
  { id: "bm25", label: "BM25" },
];

function createSessionId() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return `session_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

function buildTitleFromText(text) {
  const cleaned = (text || "").replace(/\s+/g, " ").trim();
  if (!cleaned) return "New chat";
  return cleaned.length > 42 ? `${cleaned.slice(0, 42)}...` : cleaned;
}

function sanitizeMessages(list) {
  if (!Array.isArray(list)) return [];
  return list
    .filter(
      (msg) =>
        msg &&
        (msg.role === "user" || msg.role === "assistant") &&
        typeof msg.content === "string"
    )
    .map((msg) => ({
      role: msg.role,
      content: msg.content,
      ...(msg.model ? { model: msg.model } : {}),
      ...(msg.mode ? { mode: msg.mode } : {}),
      ...(msg.retrievalMode ? { retrievalMode: msg.retrievalMode } : {}),
      ...(typeof msg.abstained === "boolean" ? { abstained: msg.abstained } : {}),
      ...(Array.isArray(msg.sources) ? { sources: msg.sources } : {}),
    }));
}

function loadInitialSessions() {
  try {
    const raw = localStorage.getItem(SESSIONS_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        return parsed
          .filter((s) => s && typeof s.id === "string" && Array.isArray(s.messages))
          .map((s) => ({
            id: s.id,
            title: typeof s.title === "string" && s.title.trim() ? s.title : "New chat",
            messages: sanitizeMessages(s.messages),
            updatedAt: typeof s.updatedAt === "number" ? s.updatedAt : Date.now(),
          }))
          .filter((s) => s.messages.length > 0);
      }
    }

    // Migrate legacy single-session storage if present
    const legacyRaw = localStorage.getItem(LEGACY_MESSAGES_KEY);
    if (legacyRaw) {
      const legacyMsgs = sanitizeMessages(JSON.parse(legacyRaw));
      if (legacyMsgs.length > 0) {
        const firstUser = legacyMsgs.find((m) => m.role === "user");
        const migrated = {
          id: createSessionId(),
          title: buildTitleFromText(firstUser?.content),
          messages: legacyMsgs,
          updatedAt: Date.now(),
        };
        localStorage.removeItem(LEGACY_MESSAGES_KEY);
        return [migrated];
      }
    }
  } catch {
    // Ignore storage errors
  }
  return [];
}

function loadInitialActiveSessionId(sessions) {
  try {
    const savedId = localStorage.getItem(ACTIVE_SESSION_KEY);
    if (savedId && sessions.some((s) => s.id === savedId)) {
      return savedId;
    }
  } catch {
    // Ignore storage errors
  }
  return sessions.length > 0 ? sessions[0].id : null;
}

export default function AIChat({ embedded = false }) {
  const { t, language } = useLanguage();
  const [sessions, setSessions] = useState(loadInitialSessions);
  const [activeSessionId, setActiveSessionId] = useState(() =>
    loadInitialActiveSessionId(loadInitialSessions())
  );
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [lastFailedMessage, setLastFailedMessage] = useState("");
  const [modelName, setModelName] = useState("openai/gpt-oss-120b");
  const [chatMode, setChatMode] = useState(() => {
    try {
      const saved = localStorage.getItem(CHAT_MODE_STORAGE_KEY);
      if (saved && ["rag", "kg", "llm_only"].includes(saved)) return saved;
    } catch {
      // Ignore storage errors
    }
    return "rag";
  });
  const [ragMode, setRagMode] = useState(() => {
    try {
      const saved = localStorage.getItem(RAG_MODE_STORAGE_KEY);
      if (saved && ["hybrid", "semantic", "bm25"].includes(saved)) return saved;
    } catch {
      // Ignore storage errors
    }
    return "hybrid";
  });
  const messagesEndRef = useRef(null);
  const inputRef = useRef(null);
  const searchInputRef = useRef(null);

  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) || null,
    [sessions, activeSessionId]
  );
  const messages = useMemo(
    () => activeSession?.messages || [],
    [activeSession]
  );

  const filteredSessions = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const sorted = [...sessions].sort((a, b) => b.updatedAt - a.updatedAt);
    if (!q) return sorted;
    return sorted.filter(
      (s) =>
        s.title.toLowerCase().includes(q) ||
        s.messages.some((m) => m.content.toLowerCase().includes(q))
    );
  }, [sessions, searchQuery]);

  useEffect(() => {
    let mounted = true;
    fetchAIHealth()
      .then((data) => {
        if (mounted && data?.model) {
          setModelName(data.model);
        }
      })
      .catch(() => {
        // Keep default display label if health check fails
      });
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(SESSIONS_STORAGE_KEY, JSON.stringify(sessions));
      if (activeSessionId) {
        localStorage.setItem(ACTIVE_SESSION_KEY, activeSessionId);
      } else {
        localStorage.removeItem(ACTIVE_SESSION_KEY);
      }
    } catch {
      // Ignore storage quota or private-mode errors
    }
  }, [sessions, activeSessionId]);

  useEffect(() => {
    try {
      localStorage.setItem(CHAT_MODE_STORAGE_KEY, chatMode);
      localStorage.setItem(RAG_MODE_STORAGE_KEY, ragMode);
    } catch {
      // Ignore storage errors
    }
  }, [chatMode, ragMode]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading, activeSessionId]);

  useEffect(() => {
    if (searchOpen) {
      searchInputRef.current?.focus();
    }
  }, [searchOpen]);

  const prompts = STARTER_PROMPTS[language] || STARTER_PROMPTS.en;

  const upsertSessionMessages = (sessionId, updater, fallbackTitle) => {
    setSessions((prev) => {
      const exists = prev.some((s) => s.id === sessionId);
      if (!exists) {
        const nextMessages = updater([]);
        return [
          {
            id: sessionId,
            title: buildTitleFromText(fallbackTitle),
            messages: nextMessages,
            updatedAt: Date.now(),
          },
          ...prev,
        ];
      }
      return prev.map((s) =>
        s.id === sessionId
          ? {
              ...s,
              messages: updater(s.messages),
              updatedAt: Date.now(),
            }
          : s
      );
    });
  };

  const handleSend = async (rawText, retryMode = false) => {
    const trimmed = (rawText || "").trim();
    if (!trimmed || loading) return;

    setError(null);
    setLastFailedMessage("");

    const targetSessionId = activeSessionId || createSessionId();
    if (!activeSessionId) {
      setActiveSessionId(targetSessionId);
    }

    const historyBeforeSend = retryMode
      ? messages.slice(0, -1)
      : messages;

    if (!retryMode) {
      upsertSessionMessages(
        targetSessionId,
        (prevMsgs) => [...prevMsgs, { role: "user", content: trimmed }],
        trimmed
      );
      setInput("");
    }

    setLoading(true);
    try {
      const data = await sendAIChatMessage({
        message: trimmed,
        history: historyBeforeSend,
        mode: chatMode,
        ragMode,
      });

      if (data?.model) {
        setModelName(data.model);
      }

      upsertSessionMessages(
        targetSessionId,
        (prevMsgs) => [
          ...prevMsgs,
          {
            role: "assistant",
            content: data.reply,
            model: data.model || modelName,
            mode: data.mode || chatMode,
            retrievalMode: data.retrieval_mode || (chatMode === "rag" ? ragMode : chatMode),
            abstained: Boolean(data.abstained),
            sources: Array.isArray(data.sources) ? data.sources : [],
          },
        ],
        trimmed
      );
    } catch (err) {
      setError(err.message || t("ai_chat_error_generic"));
      setLastFailedMessage(trimmed);
    } finally {
      setLoading(false);
      inputRef.current?.focus();
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    handleSend(input);
  };

  const handleKeyDown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend(input);
    }
  };

  const handleNewChat = () => {
    if (loading) return;
    setActiveSessionId(null);
    setInput("");
    setError(null);
    setLastFailedMessage("");
    inputRef.current?.focus();
  };

  const handleSelectSession = (sessionId) => {
    if (loading) return;
    setActiveSessionId(sessionId);
    setError(null);
    setLastFailedMessage("");
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setSidebarOpen(false);
    }
    inputRef.current?.focus();
  };

  const handleDeleteSession = (e, sessionId) => {
    e.stopPropagation();
    if (loading) return;
    setSessions((prev) => {
      const remaining = prev.filter((s) => s.id !== sessionId);
      if (activeSessionId === sessionId) {
        const nextSorted = [...remaining].sort((a, b) => b.updatedAt - a.updatedAt);
        setActiveSessionId(nextSorted[0]?.id || null);
      }
      return remaining;
    });
    setError(null);
    setLastFailedMessage("");
  };

  const handleRetry = () => {
    if (!lastFailedMessage || loading) return;
    handleSend(lastFailedMessage, true);
  };

  return (
    <div
      className={
        embedded
          ? "flex flex-col h-[calc(100dvh-5.5rem)] w-full pt-2 overflow-hidden"
          : "max-w-7xl w-full h-full mx-auto py-4 px-3 sm:px-6 flex flex-col overflow-hidden"
      }
    >
      <div className="relative flex flex-row flex-1 min-h-0 bg-white dark:bg-zinc-950 border border-slate-200/80 dark:border-zinc-800 rounded-[1.5rem] shadow-sm overflow-hidden animate-in fade-in duration-300">
        {/* Mobile Backdrop */}
        <div
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
          className={`md:hidden absolute inset-0 z-20 bg-black/30 backdrop-blur-[1px] transition-opacity duration-300 ease-out ${
            sidebarOpen
              ? "opacity-100 pointer-events-auto"
              : "opacity-0 pointer-events-none"
          }`}
        />

        {/* Sessions Sidebar (ChatGPT-style Recents) */}
        <aside
          aria-hidden={!sidebarOpen}
          className={`absolute md:static inset-y-0 start-0 z-30 shrink-0 overflow-hidden bg-slate-50/95 dark:bg-zinc-900/95 md:bg-slate-50/70 md:dark:bg-zinc-900/60 backdrop-blur-md transition-[width,opacity,transform] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] ${
            sidebarOpen
              ? "w-72 md:w-72 opacity-100 border-e border-slate-200/80 dark:border-zinc-800 max-md:translate-x-0"
              : "w-72 md:w-0 md:opacity-0 border-e-0 pointer-events-none max-md:-translate-x-full rtl:max-md:translate-x-full"
          }`}
        >
          <div className="w-72 h-full flex flex-col min-h-0">
            {/* Sidebar Top Controls */}
            <div className="shrink-0 flex items-center justify-between px-3.5 pt-3.5 pb-2">
              <div className="flex items-center gap-2 px-1.5">
                <Bot className="w-4 h-4 text-primary" />
                <span className="text-sm font-semibold tracking-tight text-slate-900 dark:text-zinc-100">
                  Pharmeazor AI
                </span>
              </div>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => {
                    setSearchOpen((prev) => !prev);
                    if (searchOpen) setSearchQuery("");
                  }}
                  title={t("search")}
                  aria-label={t("search")}
                  className={`p-1.5 rounded-lg transition-colors ${
                    searchOpen
                      ? "bg-slate-200/80 dark:bg-zinc-800 text-slate-900 dark:text-white"
                      : "text-slate-500 hover:text-slate-900 hover:bg-slate-200/60 dark:text-zinc-400 dark:hover:text-white dark:hover:bg-zinc-800"
                  }`}
                >
                  <Search className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => setSidebarOpen(false)}
                  title={t("ai_chat_toggle_sidebar")}
                  aria-label={t("ai_chat_toggle_sidebar")}
                  className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-200/60 dark:text-zinc-400 dark:hover:text-white dark:hover:bg-zinc-800 transition-colors"
                >
                  <PanelLeft className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* Optional Search Filter */}
            <div
              className={`shrink-0 px-3 overflow-hidden transition-all duration-200 ease-out ${
                searchOpen
                  ? "max-h-12 opacity-100 pb-2"
                  : "max-h-0 opacity-0 pb-0 pointer-events-none"
              }`}
            >
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute start-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  ref={searchInputRef}
                  type="text"
                  tabIndex={searchOpen ? 0 : -1}
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder={t("ai_chat_search_placeholder")}
                  className="w-full h-8 ps-8 pe-7 rounded-lg text-xs bg-white dark:bg-zinc-950 border border-slate-200 dark:border-zinc-800 text-slate-800 dark:text-zinc-100 placeholder:text-slate-400 outline-none focus:border-primary/50"
                />
                {searchQuery && (
                  <button
                    type="button"
                    onClick={() => setSearchQuery("")}
                    className="absolute end-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 dark:hover:text-zinc-200"
                  >
                    <X className="w-3 h-3" />
                  </button>
                )}
              </div>
            </div>

            {/* New Chat Button */}
            <div className="shrink-0 px-3 pb-3">
              <button
                type="button"
                onClick={handleNewChat}
                disabled={loading}
                className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-[13px] font-medium text-slate-700 dark:text-zinc-200 hover:bg-slate-200/70 dark:hover:bg-zinc-800/80 transition-colors disabled:opacity-50"
              >
                <SquarePen className="w-4 h-4 text-slate-600 dark:text-zinc-300 shrink-0" />
                <span>{t("ai_chat_new")}</span>
              </button>
            </div>

            {/* Recents List */}
            <div className="flex-1 min-h-0 overflow-y-auto px-3 pb-4">
              <p className="px-2.5 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400 dark:text-zinc-500">
                {t("ai_chat_recents")}
              </p>

              {filteredSessions.length === 0 ? (
                <p className="px-2.5 py-3 text-xs text-slate-400 dark:text-zinc-500">
                  {t("ai_chat_no_recents")}
                </p>
              ) : (
                <div className="space-y-1">
                  {filteredSessions.map((session) => {
                    const isActive = session.id === activeSessionId;
                    return (
                      <div
                        key={session.id}
                        role="button"
                        tabIndex={0}
                        onClick={() => handleSelectSession(session.id)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            handleSelectSession(session.id);
                          }
                        }}
                        className={`group flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-[13px] cursor-pointer transition-all ${
                          isActive
                            ? "bg-white dark:bg-zinc-800 text-slate-900 dark:text-white font-medium shadow-xs border border-slate-200/70 dark:border-zinc-700"
                            : "text-slate-600 dark:text-zinc-300 hover:bg-slate-200/50 dark:hover:bg-zinc-800/50 border border-transparent"
                        }`}
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <MessageSquare className="w-3.5 h-3.5 shrink-0 opacity-60" />
                          <span className="truncate">{session.title}</span>
                        </div>
                        <button
                          type="button"
                          onClick={(e) => handleDeleteSession(e, session.id)}
                          title={t("ai_chat_delete_session")}
                          aria-label={t("ai_chat_delete_session")}
                          className="opacity-0 group-hover:opacity-100 focus:opacity-100 p-1 rounded-md text-slate-400 hover:text-red-600 hover:bg-red-50 dark:hover:text-red-400 dark:hover:bg-red-950/40 transition-all shrink-0"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </aside>

        {/* Main Chat Area */}
        <div className="flex-1 min-w-0 flex flex-col min-h-0">
          {/* Header */}
          <div className="shrink-0 flex flex-wrap justify-between items-center gap-3 px-4 sm:px-6 py-3.5 border-b border-slate-100 dark:border-zinc-800 bg-blue-50/40 dark:bg-blue-950/15">
            <div className="flex items-center gap-2.5 min-w-0">
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                title={t("ai_chat_toggle_sidebar")}
                aria-label={t("ai_chat_toggle_sidebar")}
                tabIndex={sidebarOpen ? -1 : 0}
                className={`rounded-xl bg-white dark:bg-zinc-900 text-slate-600 hover:text-slate-900 dark:text-zinc-300 dark:hover:text-white transition-all duration-200 ease-out shrink-0 flex items-center justify-center ${
                  sidebarOpen
                    ? "w-0 h-8 opacity-0 scale-90 overflow-hidden p-0 border-0 -me-2.5 pointer-events-none"
                    : "w-8 h-8 opacity-100 scale-100 p-2 border border-slate-200/80 dark:border-zinc-800"
                }`}
              >
                <PanelLeft className="w-4 h-4 shrink-0" />
              </button>
              <div className="w-8 h-8 rounded-xl bg-primary/10 text-primary flex items-center justify-center shrink-0">
                <Bot className="w-4 h-4" />
              </div>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h1 className="text-base sm:text-lg font-bold tracking-tight text-slate-900 dark:text-zinc-50 truncate">
                    {t("ai_chat_title")}
                  </h1>
                  <Badge
                    variant="secondary"
                    className="gap-1.5 text-[11px] font-medium bg-white/80 dark:bg-zinc-900 border border-slate-200/70 dark:border-zinc-700 text-slate-600 dark:text-zinc-300"
                  >
                    <Cpu className="w-3 h-3 text-primary" />
                    {modelName}
                  </Badge>
                </div>
                <p className="text-[11px] sm:text-xs text-slate-500 dark:text-zinc-400 truncate">
                  {t("ai_chat_subtitle")}
                </p>
              </div>
            </div>

            <Button
              type="button"
              variant="outline"
              onClick={handleNewChat}
              disabled={loading || (messages.length === 0 && !error)}
              className="gap-2 h-8 px-3 rounded-xl text-xs font-semibold shrink-0"
            >
              <SquarePen className="w-3.5 h-3.5" />
              {t("ai_chat_new")}
            </Button>
          </div>

          {/* Messages Area */}
          <div className="flex-1 min-h-0 overflow-y-auto px-4 sm:px-6 py-5 space-y-4">
            {messages.length === 0 ? (
              <div className="flex flex-col items-center justify-center min-h-full text-center py-4">
                <div className="w-12 h-12 rounded-2xl bg-primary/10 flex items-center justify-center mb-4">
                  <Sparkles className="w-6 h-6 text-primary" />
                </div>
                <h2 className="text-lg sm:text-xl font-semibold text-slate-900 dark:text-zinc-50 tracking-tight mb-1.5">
                  {t("ai_chat_empty_title")}
                </h2>
                <p className="text-sm text-slate-500 dark:text-zinc-400 max-w-md mb-6">
                  {t("ai_chat_empty_desc")}
                </p>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 max-w-2xl w-full">
                  {prompts.map((prompt, idx) => (
                    <button
                      key={idx}
                      type="button"
                      disabled={loading}
                      onClick={() => handleSend(prompt)}
                      className="text-start text-[13px] font-medium text-slate-700 dark:text-zinc-300 bg-slate-50 dark:bg-zinc-900/60 border border-slate-200/70 dark:border-zinc-800 rounded-xl px-4 py-3 hover:bg-blue-50/60 dark:hover:bg-zinc-800 hover:border-primary/30 transition-all active:scale-[0.99] disabled:opacity-50"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg, idx) => (
                <div
                  key={idx}
                  className={`flex gap-3 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  {msg.role === "assistant" && (
                    <div className="w-8 h-8 rounded-xl bg-primary/10 flex items-center justify-center shrink-0 mt-0.5">
                      <Bot className="w-4 h-4 text-primary" />
                    </div>
                  )}

                  <div
                    className={`max-w-[82%] sm:max-w-[75%] rounded-2xl px-4 py-3 text-[13.5px] leading-relaxed whitespace-pre-wrap break-words ${
                      msg.role === "user"
                        ? "bg-primary text-primary-foreground rounded-br-md shadow-sm"
                        : "bg-slate-50 dark:bg-zinc-900 text-slate-800 dark:text-zinc-200 border border-slate-200/70 dark:border-zinc-800 rounded-bl-md"
                    }`}
                  >
                    <div>{msg.content}</div>
                    {msg.role === "assistant" && (msg.model || msg.mode) && (
                      <div className="mt-2 pt-1.5 border-t border-slate-200/60 dark:border-zinc-800 flex flex-wrap items-center gap-2 text-[10px] text-slate-400 dark:text-zinc-500">
                        {msg.model && <span>{msg.model}</span>}
                        {msg.mode && (
                          <span className="px-1.5 py-0.5 rounded bg-slate-200/70 dark:bg-zinc-800 text-slate-600 dark:text-zinc-300 font-medium uppercase">
                            {msg.mode === "rag" && msg.retrievalMode
                              ? `RAG · ${msg.retrievalMode}`
                              : msg.mode === "kg"
                                ? "KG · Neo4j"
                                : "LLM Only"}
                          </span>
                        )}
                        {msg.abstained && (
                          <span className="px-1.5 py-0.5 rounded bg-amber-100 dark:bg-amber-950/50 text-amber-700 dark:text-amber-300 font-medium">
                            Abstained
                          </span>
                        )}
                        {Array.isArray(msg.sources) && msg.sources.length > 0 && (
                          <span className="truncate max-w-full">
                            Sources:{" "}
                            {msg.sources
                              .slice(0, 3)
                              .map((s) => s.brand || s.dci || s.source || s.file_name || "doc")
                              .join(", ")}
                            {msg.sources.length > 3 ? ` +${msg.sources.length - 3}` : ""}
                          </span>
                        )}
                      </div>
                    )}
                  </div>

                  {msg.role === "user" && (
                    <div className="w-8 h-8 rounded-xl bg-slate-900 dark:bg-zinc-700 flex items-center justify-center shrink-0 mt-0.5">
                      <User className="w-4 h-4 text-white" />
                    </div>
                  )}
                </div>
              ))
            )}

            {loading && (
              <div className="flex gap-3 justify-start">
                <div className="w-8 h-8 rounded-xl bg-primary/10 flex items-center justify-center shrink-0">
                  <Bot className="w-4 h-4 text-primary" />
                </div>
                <div className="bg-slate-50 dark:bg-zinc-900 border border-slate-200/70 dark:border-zinc-800 rounded-2xl rounded-bl-md px-4 py-3 flex items-center gap-2.5">
                  <Loader2 className="w-4 h-4 text-primary animate-spin" />
                  <span className="text-[13px] text-slate-500 dark:text-zinc-400">
                    {t("ai_chat_thinking")}
                  </span>
                </div>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>

          {/* Error Alert */}
          {error && (
            <div className="shrink-0 mx-4 sm:mx-6 mb-3 px-4 py-2.5 rounded-xl border border-red-200 dark:border-red-900/50 bg-red-50/90 dark:bg-red-950/30 text-red-700 dark:text-red-300 flex items-center justify-between gap-3 text-xs sm:text-sm">
              <div className="flex items-center gap-2.5 min-w-0">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span className="break-words">{error}</span>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                {lastFailedMessage && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={handleRetry}
                    disabled={loading}
                    className="h-7 px-2.5 text-xs border-red-200 dark:border-red-800 hover:bg-red-100 dark:hover:bg-red-900/40"
                  >
                    <RefreshCw className="w-3 h-3 mr-1" />
                    {t("ai_chat_retry")}
                  </Button>
                )}
                <button
                  type="button"
                  onClick={() => setError(null)}
                  aria-label="Dismiss error"
                  className="p-1 rounded-md hover:bg-red-100 dark:hover:bg-red-900/40"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          )}

          {/* Input Bar */}
          <div className="shrink-0 border-t border-slate-100 dark:border-zinc-800 px-4 sm:px-6 pt-3 pb-3 bg-white dark:bg-zinc-950">
            {/* 3-Way Mode Switcher (RAG / KG / LLM Only) + RAG Sub-Mode */}
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
              <div
                role="group"
                aria-label="AI answer mode"
                className="inline-flex items-center gap-1 p-1 rounded-xl bg-slate-100 dark:bg-zinc-900 border border-slate-200/80 dark:border-zinc-800"
              >
                {AI_MODES.map((m) => {
                  const Icon = m.icon;
                  const active = chatMode === m.id;
                  return (
                    <button
                      key={m.id}
                      type="button"
                      disabled={loading}
                      onClick={() => setChatMode(m.id)}
                      title={m.description}
                      aria-pressed={active}
                      className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all disabled:opacity-50 ${
                        active
                          ? "bg-primary text-primary-foreground shadow-xs"
                          : "text-slate-600 dark:text-zinc-300 hover:text-slate-900 dark:hover:text-white hover:bg-white/70 dark:hover:bg-zinc-800"
                      }`}
                    >
                      <Icon className="w-3.5 h-3.5" />
                      <span>{m.label}</span>
                    </button>
                  );
                })}
              </div>

              {chatMode === "rag" && (
                <div
                  role="group"
                  aria-label="RAG retrieval strategy"
                  className="inline-flex items-center gap-1 p-1 rounded-xl bg-slate-50 dark:bg-zinc-900/70 border border-slate-200/70 dark:border-zinc-800"
                >
                  {RAG_SUB_MODES.map((sub) => {
                    const active = ragMode === sub.id;
                    return (
                      <button
                        key={sub.id}
                        type="button"
                        disabled={loading}
                        onClick={() => setRagMode(sub.id)}
                        aria-pressed={active}
                        className={`px-2.5 py-1 rounded-lg text-[11px] font-medium transition-all disabled:opacity-50 ${
                          active
                            ? "bg-white dark:bg-zinc-800 text-primary shadow-xs border border-slate-200/80 dark:border-zinc-700"
                            : "text-slate-500 dark:text-zinc-400 hover:text-slate-800 dark:hover:text-zinc-200"
                        }`}
                      >
                        {sub.label}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <form onSubmit={handleSubmit} className="flex items-end gap-3">
              <textarea
                ref={inputRef}
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder={t("ai_chat_placeholder")}
                disabled={loading}
                maxLength={4000}
                className="flex-1 min-h-[46px] max-h-36 resize-none bg-slate-50 dark:bg-zinc-900 border border-slate-200 dark:border-zinc-800 rounded-xl px-4 py-3 text-[13.5px] text-slate-900 dark:text-white placeholder:text-slate-400 outline-none focus:border-primary/50 focus:ring-2 focus:ring-primary/10 transition-all disabled:opacity-50"
              />
              <Button
                type="submit"
                disabled={!input.trim() || loading}
                aria-label={t("ai_chat_send")}
                className="h-[46px] w-[46px] rounded-xl shrink-0 p-0"
              >
                {loading ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Send className="w-4 h-4" />
                )}
              </Button>
            </form>
            <p className="text-[11px] text-slate-400 dark:text-zinc-500 mt-2.5 text-center">
              {t("ai_chat_disclaimer")}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
