import React, { useState, useRef, useEffect, useMemo, useCallback } from "react";
import { motion, AnimatePresence } from "framer-motion";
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
  ChevronRight,
  FileText,
  ShieldCheck,
  ShieldAlert,
  AlertTriangle,
  ListChecks,
  ArrowDown,
  Check,
  Copy,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useLanguage } from "@/contexts/LanguageContext";
import { askAIQuestion, fetchAIHealth } from "@/api/aiChat";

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
      ...(msg.traceData && typeof msg.traceData === "object" && !Array.isArray(msg.traceData)
        ? { traceData: msg.traceData }
        : {}),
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

function asArray(value) {
  return Array.isArray(value) ? value : [];
}

function asObject(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

function asText(value) {
  if (value === null || value === undefined) return "";
  return typeof value === "string" ? value.trim() : String(value);
}

function toNumberOrNull(value) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function formatScore(score) {
  const number = toNumberOrNull(score);
  return number === null ? "—" : number.toFixed(4);
}

function formatCounterValue(value) {
  if (value === null || value === undefined) return "0";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function sourceLabel(source) {
  if (typeof source === "string") {
    const parts = source.split(/[\\/]/).filter(Boolean);
    return parts[parts.length - 1] || source;
  }
  if (source && typeof source === "object") {
    return (
      source.brand ||
      source.dci ||
      source.source_doc ||
      source.source ||
      source.file_name ||
      source.chunk_id ||
      "doc"
    );
  }
  return "doc";
}

function compactHits(hits) {
  return asArray(hits).map((hit) => {
    const metadata = asObject(hit?.metadata);
    return {
      chunk_id: hit?.chunk_id,
      score: hit?.score,
      metadata: {
        source_doc: metadata.source_doc || metadata.source_path || null,
        collection_date: metadata.collection_date || null,
        version_id: metadata.version_id || null,
        source: metadata.source || null,
        brand: metadata.brand || null,
        dci: metadata.dci || null,
      },
    };
  });
}

function compactFacts(facts) {
  return asArray(facts).map((fact) => ({
    subject: fact?.subject,
    relation: fact?.relation,
    object: fact?.object,
    source_doc: fact?.source_doc,
    collection_date: fact?.collection_date,
    version_id: fact?.version_id,
    confidence: fact?.confidence,
    score: fact?.score,
    source_authority: fact?.source_authority,
    severity: fact?.severity,
  }));
}

function compactChains(chains) {
  return asArray(chains).map((chain) => ({
    start: chain?.start,
    end: chain?.end,
    num_hops: chain?.num_hops,
    summary: chain?.summary,
    sources: asArray(chain?.sources),
    severities: asArray(chain?.severities),
    hops: asArray(chain?.hops).map((hop) => ({
      subject: hop?.subject,
      relation: hop?.relation,
      object: hop?.object,
      source_doc: hop?.source_doc,
      collection_date: hop?.collection_date,
      version_id: hop?.version_id,
      severity: hop?.severity,
    })),
  }));
}

/** Keep only the trace fields the UI renders so sessions stay small in storage. */
function buildTraceData(data) {
  if (!data || typeof data !== "object") return null;
  return {
    sources: asArray(data.sources),
    hits: compactHits(data.hits),
    versions: asArray(data.versions),
    factsUsed: compactFacts(data.facts_used),
    graphPath: asArray(data.graph_path),
    chains: compactChains(data.chains),
    rulesApplied: asArray(data.rules_applied),
    ruleCounters: asObject(data.rule_counters),
    ruleStats: asObject(data.rule_stats),
    conflicts: asArray(data.conflicts),
    chainConflicts: asArray(data.chain_conflicts),
    numericVerification: asObject(data.numeric_verification),
    trace: asObject(data.trace),
    abstained: Boolean(data.abstained),
    reason: data.reason || data.abstention_reason || null,
    fallbackUsed: Boolean(data.fallback_used),
    fallbackSource: data.fallback_source || null,
    mode: data.mode || null,
    retrievalMode: data.retriever_name || data.retrieval_mode || null,
  };
}

function collectTraceSources(traceData) {
  const rows = [];
  const indexByKey = new Map();
  const versionByDoc = new Map();
  const hitByChunkId = new Map();

  asArray(traceData.versions).forEach((version) => {
    if (version?.source_doc) {
      versionByDoc.set(version.source_doc, version);
    }
  });

  asArray(traceData.hits).forEach((hit) => {
    if (hit?.chunk_id) {
      hitByChunkId.set(hit.chunk_id, hit);
    }
  });

  const add = (raw) => {
    if (!raw) return;
    const sourceDoc = asText(raw.source_doc) || null;
    const versionId = asText(raw.version_id) || null;
    const key = versionId || sourceDoc || asText(raw.chunk_id) || asText(raw.source);
    if (!key) return;

    const row = {
      source_doc: sourceDoc,
      collection_date: asText(raw.collection_date) || null,
      version_id: versionId,
      score: toNumberOrNull(raw.score),
      label: asText(raw.label) || null,
      chunk_id: asText(raw.chunk_id) || null,
    };

    const existingIndex = indexByKey.get(key);
    if (existingIndex === undefined) {
      indexByKey.set(key, rows.length);
      rows.push(row);
      return;
    }

    const current = rows[existingIndex];
    rows[existingIndex] = {
      source_doc: current.source_doc || row.source_doc,
      collection_date: current.collection_date || row.collection_date,
      version_id: current.version_id || row.version_id,
      score: current.score ?? row.score,
      label: current.label || row.label,
      chunk_id: current.chunk_id || row.chunk_id,
    };
  };

  asArray(traceData.versions).forEach((version) => {
    add({
      source_doc: version?.source_doc,
      collection_date: version?.collection_date,
      version_id: version?.version_id,
    });
  });

  asArray(traceData.sources).forEach((source) => {
    if (typeof source === "string") {
      const version = versionByDoc.get(source) || {};
      add({
        source_doc: source,
        collection_date: version.collection_date,
        version_id: version.version_id,
      });
      return;
    }
    if (!source || typeof source !== "object") return;
    const metadata = asObject(source.metadata);
    const hit = source.chunk_id ? hitByChunkId.get(source.chunk_id) : null;
    const hitMetadata = asObject(hit?.metadata);
    const sourceDoc =
      source.source_doc ||
      metadata.source_doc ||
      hitMetadata.source_doc ||
      source.source_path;
    const version = sourceDoc ? versionByDoc.get(sourceDoc) : null;
    add({
      source_doc: sourceDoc,
      collection_date:
        source.collection_date ||
        metadata.collection_date ||
        hitMetadata.collection_date ||
        version?.collection_date,
      version_id:
        source.version_id ||
        metadata.version_id ||
        hitMetadata.version_id ||
        version?.version_id,
      score: source.score ?? hit?.score,
      label: source.brand || source.dci || source.source,
      chunk_id: source.chunk_id,
    });
  });

  asArray(traceData.hits).forEach((hit) => {
    const metadata = asObject(hit?.metadata);
    const sourceDoc = metadata.source_doc;
    const version = sourceDoc ? versionByDoc.get(sourceDoc) : null;
    add({
      source_doc: sourceDoc,
      collection_date: metadata.collection_date || version?.collection_date,
      version_id: metadata.version_id || version?.version_id,
      score: hit?.score,
      label: metadata.brand || metadata.dci || metadata.source,
      chunk_id: hit?.chunk_id,
    });
  });

  asArray(traceData.factsUsed).forEach((fact) => {
    const sourceDoc = fact?.source_doc;
    const version = sourceDoc ? versionByDoc.get(sourceDoc) : null;
    add({
      source_doc: sourceDoc,
      collection_date: fact?.collection_date || version?.collection_date,
      version_id: fact?.version_id || version?.version_id,
      score: fact?.score ?? fact?.confidence,
      label: fact?.relation ? `${fact.subject} → ${fact.object}` : null,
    });
  });

  return rows;
}

function collectTraceRelations(traceData) {
  const rows = [];
  const seen = new Set();

  const add = (subject, relation, object) => {
    const cleanSubject = asText(subject);
    const cleanRelation = asText(relation);
    const cleanObject = asText(object);
    if (!cleanSubject || !cleanRelation || !cleanObject) return;
    const key = `${cleanSubject}|${cleanRelation}|${cleanObject}`;
    if (seen.has(key)) return;
    seen.add(key);
    rows.push({ subject: cleanSubject, relation: cleanRelation, object: cleanObject });
  };

  asArray(traceData.graphPath).forEach((path) => {
    if (Array.isArray(path) && path.length >= 3) {
      add(path[0], path[1], path[2]);
    } else if (path && typeof path === "object") {
      add(path.subject, path.relation, path.object);
    }
  });

  asArray(traceData.factsUsed).forEach((fact) => {
    add(fact?.subject, fact?.relation, fact?.object);
  });

  asArray(traceData.chains).forEach((chain) => {
    asArray(chain?.hops).forEach((hop) => {
      add(hop?.subject, hop?.relation, hop?.object);
    });
  });

  return rows;
}

const TRACE_TONES = {
  slate: "bg-slate-100 text-slate-600 dark:bg-zinc-800 dark:text-zinc-300",
  muted: "bg-slate-100/70 text-slate-400 dark:bg-zinc-900 dark:text-zinc-500",
  blue: "bg-blue-100 text-blue-700 dark:bg-blue-950/50 dark:text-blue-300",
  green: "bg-emerald-100 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300",
  amber: "bg-amber-100 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300",
  red: "bg-red-100 text-red-700 dark:bg-red-950/50 dark:text-red-300",
};

function TraceChip({ children, tone = "slate" }) {
  return (
    <span className={`inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-semibold ${TRACE_TONES[tone] || TRACE_TONES.slate}`}>
      {children}
    </span>
  );
}

function TraceSection({ title, icon: Icon, empty, emptyText, children }) {
  return (
    <section className="rounded-lg border border-slate-200/70 bg-white/70 px-2.5 py-2 dark:border-zinc-800 dark:bg-zinc-950/30">
      <h3 className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-600 dark:text-zinc-300">
        {Icon && <Icon className="w-3.5 h-3.5 text-primary" />}
        {title}
      </h3>
      <div className="mt-1.5">
        {empty ? (
          <p className="text-[11px] text-slate-400 dark:text-zinc-500">{emptyText}</p>
        ) : (
          children
        )}
      </div>
    </section>
  );
}

function TracePanel({ traceData }) {
  if (!traceData) return null;

  const sources = collectTraceSources(traceData);
  const relations = collectTraceRelations(traceData);
  const rules = asArray(traceData.rulesApplied);
  const counters = Object.entries(asObject(traceData.ruleCounters));
  const chains = asArray(traceData.chains);
  const conflicts = [...asArray(traceData.conflicts), ...asArray(traceData.chainConflicts)];
  const numeric = asObject(traceData.numericVerification);
  const hasNumericVerification = Object.keys(numeric).length > 0;
  const numericStatus = numeric.blocked
    ? "blocked"
    : numeric.verified
      ? "verified"
      : numeric.verified === false
        ? "unverified"
        : "not run";
  const numericTone =
    numericStatus === "blocked"
      ? "red"
      : numericStatus === "verified"
        ? "green"
        : numericStatus === "unverified"
          ? "amber"
          : "muted";
  const reason = traceData.reason || null;
  const traceStats = Object.entries(asObject(traceData.trace)).filter(
    ([, value]) => typeof value === "number" || typeof value === "string"
  );

  return (
    <details className="group mt-3 whitespace-normal border-t border-slate-200/60 pt-2 dark:border-zinc-800">
      <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-2 rounded-lg px-1 py-1 hover:bg-slate-100/60 dark:hover:bg-zinc-800/40 [&::-webkit-details-marker]:hidden">
        <span className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500 dark:text-zinc-400">
          <ChevronRight className="w-3.5 h-3.5 transition-transform group-open:rotate-90" />
          <ListChecks className="w-3.5 h-3.5" />
          Trace
        </span>
        <span className="flex flex-wrap items-center gap-1">
          <TraceChip tone={sources.length > 0 ? "slate" : "muted"}>
            {sources.length} source{sources.length === 1 ? "" : "s"}
          </TraceChip>
          <TraceChip tone={relations.length > 0 ? "slate" : "muted"}>
            {relations.length} relation{relations.length === 1 ? "" : "s"}
          </TraceChip>
          <TraceChip>{rules.length} step{rules.length === 1 ? "" : "s"}</TraceChip>
          <TraceChip tone={numericTone}>Numeric: {numericStatus}</TraceChip>
          {traceData.abstained && <TraceChip tone="amber">Abstained</TraceChip>}
          {traceData.fallbackUsed && <TraceChip tone="blue">KG fallback</TraceChip>}
        </span>
      </summary>

      <div className="mt-2 space-y-2.5 ps-1">
        <TraceSection
          title="Sources"
          icon={FileText}
          empty={sources.length === 0}
          emptyText="No sources were returned for this answer."
        >
          <div className="space-y-1.5">
            {sources.map((source, index) => (
              <div
                key={`${source.version_id || source.source_doc || index}`}
                className="rounded-lg border border-slate-200/70 bg-slate-50/70 px-2 py-1.5 dark:border-zinc-800 dark:bg-zinc-900/50"
              >
                <p className="break-all text-[11px] font-medium text-slate-700 dark:text-zinc-200">
                  {asText(source.source_doc) || "Unknown source"}
                  {asText(source.label) && (
                    <span className="ms-1.5 font-normal text-slate-400 dark:text-zinc-500">
                      {asText(source.label)}
                    </span>
                  )}
                </p>
                <div className="mt-1 grid grid-cols-1 gap-x-3 gap-y-0.5 text-[10px] text-slate-500 dark:text-zinc-400 sm:grid-cols-3">
                  <span>
                    collection_date:{" "}
                    <span className="text-slate-700 dark:text-zinc-300">
                      {asText(source.collection_date) || "—"}
                    </span>
                  </span>
                  <span>
                    score:{" "}
                    <span className="text-slate-700 dark:text-zinc-300">
                      {formatScore(source.score)}
                    </span>
                  </span>
                  <span className="break-all">
                    version_id:{" "}
                    <span className="text-slate-700 dark:text-zinc-300">
                      {asText(source.version_id) || "—"}
                    </span>
                  </span>
                </div>
              </div>
            ))}
          </div>
        </TraceSection>

        <TraceSection
          title="Relations"
          icon={GitBranch}
          empty={relations.length === 0}
          emptyText="No graph relations were returned."
        >
          <div className="space-y-1">
            {relations.map((relation, index) => (
              <div
                key={`${relation.subject}|${relation.relation}|${relation.object}|${index}`}
                className="flex flex-wrap items-center gap-1 text-[11px] leading-relaxed"
              >
                <span className="font-medium text-slate-700 dark:text-zinc-200">
                  {relation.subject}
                </span>
                <span className="font-mono text-primary">
                  -&gt; {relation.relation} -&gt;
                </span>
                <span className="text-slate-700 dark:text-zinc-200">
                  {relation.object}
                </span>
              </div>
            ))}
          </div>
        </TraceSection>

        <TraceSection
          title="Steps"
          icon={ListChecks}
          empty={rules.length === 0 && counters.length === 0 && chains.length === 0 && !reason}
          emptyText="No rule steps or counters were returned."
        >
          <div className="space-y-2">
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400 dark:text-zinc-500">
                Rules applied
              </p>
              {rules.length > 0 ? (
                <ul className="mt-1 space-y-0.5">
                  {rules.map((rule, index) => (
                    <li
                      key={`${rule}-${index}`}
                      className="break-words font-mono text-[10px] text-slate-600 dark:text-zinc-300"
                    >
                      • {asText(rule)}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-[10px] text-slate-400 dark:text-zinc-500">
                  No rules were reported.
                </p>
              )}
            </div>

            <div>
              <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400 dark:text-zinc-500">
                Rule counters
              </p>
              {counters.length > 0 ? (
                <div className="mt-1 flex flex-wrap gap-1">
                  {counters.map(([key, value]) => (
                    <TraceChip key={key} tone={toNumberOrNull(value) > 0 ? "blue" : "muted"}>
                      {key}: {formatCounterValue(value)}
                    </TraceChip>
                  ))}
                </div>
              ) : (
                <p className="mt-1 text-[10px] text-slate-400 dark:text-zinc-500">
                  No counters were reported.
                </p>
              )}
            </div>

            <div>
              <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400 dark:text-zinc-500">
                Chains
              </p>
              {chains.length > 0 ? (
                <div className="mt-1 space-y-1">
                  {chains.map((chain, index) => (
                    <div
                      key={`${chain.start}-${chain.end}-${index}`}
                      className="rounded border border-slate-200/70 px-2 py-1 text-[10px] dark:border-zinc-800"
                    >
                      <p className="font-medium text-slate-700 dark:text-zinc-200">
                        {asText(chain.summary) || `${asText(chain.start) || "?"} → ${asText(chain.end) || "?"}`}
                      </p>
                      <p className="text-slate-400 dark:text-zinc-500">
                        {chain.num_hops ? `${chain.num_hops} hop(s)` : "Multi-step chain"}
                        {asArray(chain.sources).length > 0
                          ? ` · ${asArray(chain.sources).map((source) => asText(source)).join(", ")}`
                          : ""}
                      </p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="mt-1 text-[10px] text-slate-400 dark:text-zinc-500">
                  No multi-step chains were returned.
                </p>
              )}
            </div>

            <div>
              <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400 dark:text-zinc-500">
                Abstention reason
              </p>
              <p className="mt-1 text-[10px] text-slate-600 dark:text-zinc-300">
                {asText(reason) || (traceData.abstained ? "Abstained without an explicit reason." : "Not abstained.")}
              </p>
            </div>

            {traceStats.length > 0 && (
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400 dark:text-zinc-500">
                  Pipeline trace
                </p>
                <div className="mt-1 flex flex-wrap gap-1">
                  {traceStats.map(([key, value]) => (
                    <TraceChip key={key} tone="muted">
                      {key}: {value}
                    </TraceChip>
                  ))}
                </div>
              </div>
            )}
          </div>
        </TraceSection>

        <TraceSection
          title="Conflicts"
          icon={AlertTriangle}
          empty={conflicts.length === 0}
          emptyText="No source conflicts were detected."
        >
          <div className="space-y-1.5">
            {conflicts.map((conflict, index) => {
              const title =
                [conflict.subject, conflict.relation].filter(Boolean).join(" · ") ||
                [conflict.product, conflict.section].filter(Boolean).join(" · ") ||
                `Conflict ${index + 1}`;
              const values =
                conflict.value_a || conflict.value_b
                  ? [conflict.value_a, conflict.value_b].filter(Boolean)
                  : asArray(conflict.values);
              const sources = asArray(conflict.sources);
              const dates = asArray(conflict.dates);
              return (
                <div
                  key={`${title}-${index}`}
                  className="rounded border border-amber-200/70 bg-amber-50/50 px-2 py-1.5 dark:border-amber-900/40 dark:bg-amber-950/20"
                >
                  <p className="text-[11px] font-medium text-slate-700 dark:text-zinc-200">{title}</p>
                  {values.length > 0 && (
                    <p className="mt-0.5 text-[11px] text-slate-600 dark:text-zinc-300">
                      {values.join("  vs  ")}
                    </p>
                  )}
                  <p className="mt-0.5 text-[10px] text-slate-500 dark:text-zinc-400">
                    {conflict.winner ? (
                      <>
                        Winner:{" "}
                        <span className="font-medium text-slate-700 dark:text-zinc-200">
                          {asText(conflict.winner)}
                        </span>
                      </>
                    ) : (
                      "Unresolved"
                    )}
                    {conflict.rule ? ` · ${asText(conflict.rule)}` : ""}
                    {conflict.policy ? ` (${asText(conflict.policy)})` : ""}
                  </p>
                  {sources.length > 0 && (
                    <p className="mt-0.5 break-words text-[10px] text-slate-400 dark:text-zinc-500">
                      {sources.map((source, sourceIndex) => (
                        <span key={`${source}-${sourceIndex}`}>
                          {sourceIndex > 0 ? " · " : ""}
                          {asText(source)}
                          {asText(dates[sourceIndex]) ? ` (${asText(dates[sourceIndex])})` : ""}
                        </span>
                      ))}
                    </p>
                  )}
                  {conflict.reason && (
                    <p className="mt-0.5 text-[10px] text-slate-400 dark:text-zinc-500">
                      {asText(conflict.reason)}
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </TraceSection>

        <TraceSection
          title="Numeric verification"
          icon={numericStatus === "blocked" ? ShieldAlert : ShieldCheck}
          empty={!hasNumericVerification}
          emptyText="No numeric verification was returned."
        >
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <TraceChip tone={numericTone}>{numericStatus}</TraceChip>
              {numeric.blocked && (
                <span className="text-[10px] text-red-600 dark:text-red-300">
                  Answer blocked: numeric claims were not found in the cited evidence.
                </span>
              )}
            </div>
            {asArray(numeric.unverified_claims).length > 0 && (
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400 dark:text-zinc-500">
                  Unverified claims
                </p>
                <ul className="mt-0.5 space-y-0.5">
                  {asArray(numeric.unverified_claims).map((claim, index) => (
                    <li
                      key={`${claim}-${index}`}
                      className="break-words text-[10px] text-red-600 dark:text-red-300"
                    >
                      • {asText(claim)}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {asArray(numeric.matched_claims).length > 0 && (
              <p className="text-[10px] text-slate-400 dark:text-zinc-500">
                {asArray(numeric.matched_claims).length} numeric claim(s) matched the cited evidence.
              </p>
            )}
          </div>
        </TraceSection>
      </div>
    </details>
  );
}

const smoothEase = [0.22, 1, 0.36, 1];

export default function AIChat({ embedded = false }) {
  const { t, language } = useLanguage();
  const [sessions, setSessions] = useState(loadInitialSessions);
  const [activeSessionId, setActiveSessionId] = useState(() =>
    loadInitialActiveSessionId(sessions)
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
    return "kg";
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
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState(null);
  const [streamingMsg, setStreamingMsg] = useState(null); // { sessionId, index, fullText, visibleText }
  const messagesContainerRef = useRef(null);
  const messagesEndRef = useRef(null);
  const inputRef = useRef(null);
  const searchInputRef = useRef(null);
  const prevSessionIdRef = useRef(activeSessionId);
  const rafRef = useRef(null);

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

  const scrollToBottom = useCallback((behavior = "smooth") => {
    messagesEndRef.current?.scrollIntoView({ behavior, block: "end" });
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(CHAT_MODE_STORAGE_KEY, chatMode);
      localStorage.setItem(RAG_MODE_STORAGE_KEY, ragMode);
    } catch {
      // Ignore storage errors
    }
  }, [chatMode, ragMode]);

  useEffect(() => {
    const isSessionSwitch = prevSessionIdRef.current !== activeSessionId;
    prevSessionIdRef.current = activeSessionId;
    scrollToBottom(isSessionSwitch ? "auto" : "smooth");
  }, [messages.length, loading, activeSessionId, scrollToBottom]);

  useEffect(() => {
    if (streamingMsg && !showScrollBottom) {
      scrollToBottom("auto");
    }
  }, [streamingMsg, showScrollBottom, scrollToBottom]);

  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 144)}px`;
  }, [input]);

  useEffect(() => {
    return () => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
    };
  }, []);

  const handleMessagesScroll = useCallback(() => {
    const el = messagesContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    setShowScrollBottom(distanceFromBottom > 120);
  }, []);

  const handleCopyMessage = useCallback(async (text, idx) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedIdx(idx);
      setTimeout(() => {
        setCopiedIdx((prev) => (prev === idx ? null : prev));
      }, 1800);
    } catch {
      // Ignore clipboard errors
    }
  }, []);

  const startProgressiveReveal = useCallback((sessionId, messageIndex, fullText) => {
    if (rafRef.current) cancelAnimationFrame(rafRef.current);
    if (!fullText || fullText.length < 24) {
      setStreamingMsg(null);
      return;
    }

    const totalLen = fullText.length;
    const durationMs = Math.min(1100, Math.max(320, totalLen * 2.2));
    const startTime = performance.now();

    const step = (now) => {
      const progress = Math.min(1, (now - startTime) / durationMs);
      // Ease-out cubic for natural deceleration
      const eased = 1 - Math.pow(1 - progress, 3);
      let cut = Math.floor(eased * totalLen);
      // Snap to word boundary when mid-text to avoid jagged partial words
      if (cut < totalLen) {
        const nextSpace = fullText.indexOf(" ", cut);
        if (nextSpace !== -1 && nextSpace - cut < 14) {
          cut = nextSpace;
        }
      }

      if (progress >= 1 || cut >= totalLen) {
        setStreamingMsg(null);
        rafRef.current = null;
        return;
      }

      setStreamingMsg({
        sessionId,
        index: messageIndex,
        visibleText: fullText.slice(0, cut),
      });
      rafRef.current = requestAnimationFrame(step);
    };

    setStreamingMsg({ sessionId, index: messageIndex, visibleText: "" });
    rafRef.current = requestAnimationFrame(step);
  }, []);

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

    const historyBeforeSend = activeSession?.messages || [];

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
      const data = await askAIQuestion({
        message: trimmed,
        mode: chatMode,
        ragMode,
      });

      const answerText = asText(data?.answer || data?.reply);
      if (!answerText) {
        throw new Error("The AI service returned an empty answer. Please try again.");
      }

      if (data?.model) {
        setModelName(data.model);
      }

      const traceData = buildTraceData(data);
      const retrievalMode =
        data?.retrieval_mode ||
        data?.retriever_name ||
        (chatMode === "rag" ? data?.mode || ragMode : chatMode);
      const newIndex = retryMode
        ? historyBeforeSend.length
        : historyBeforeSend.length + 1;

      upsertSessionMessages(
        targetSessionId,
        (prevMsgs) => [
          ...prevMsgs,
          {
            role: "assistant",
            content: answerText,
            model: data.model || modelName,
            mode: chatMode,
            retrievalMode,
            abstained: Boolean(data.abstained),
            sources: Array.isArray(data.sources) ? data.sources : [],
            traceData,
          },
        ],
        trimmed
      );
      startProgressiveReveal(targetSessionId, newIndex, answerText);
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

  const clearReveal = useCallback(() => {
    if (rafRef.current) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    setStreamingMsg(null);
  }, []);

  const handleNewChat = () => {
    if (loading) return;
    clearReveal();
    setActiveSessionId(null);
    setInput("");
    setError(null);
    setLastFailedMessage("");
    setShowScrollBottom(false);
    inputRef.current?.focus();
  };

  const handleSelectSession = (sessionId) => {
    if (loading) return;
    clearReveal();
    setActiveSessionId(sessionId);
    setError(null);
    setLastFailedMessage("");
    setShowScrollBottom(false);
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setSidebarOpen(false);
    }
    inputRef.current?.focus();
  };

  const handleDeleteSession = (e, sessionId) => {
    e.stopPropagation();
    if (loading) return;
    if (activeSessionId === sessionId) {
      clearReveal();
    }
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
          <div className="relative flex-1 min-h-0 flex flex-col">
            <div
              ref={messagesContainerRef}
              onScroll={handleMessagesScroll}
              className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-4 sm:px-6 py-5 space-y-4"
            >
              <AnimatePresence mode="wait" initial={false}>
                {messages.length === 0 ? (
                  <motion.div
                    key="empty-state"
                    initial={{ opacity: 0, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -8 }}
                    transition={{ duration: 0.25, ease: smoothEase }}
                    className="flex flex-col items-center justify-center min-h-full text-center py-4"
                  >
                    <motion.div
                      initial={{ scale: 0.9, opacity: 0 }}
                      animate={{ scale: 1, opacity: 1 }}
                      transition={{ duration: 0.35, ease: smoothEase }}
                      className="w-12 h-12 rounded-2xl bg-primary/10 flex items-center justify-center mb-4"
                    >
                      <Sparkles className="w-6 h-6 text-primary" />
                    </motion.div>
                    <h2 className="text-lg sm:text-xl font-semibold text-slate-900 dark:text-zinc-50 tracking-tight mb-1.5">
                      {t("ai_chat_empty_title")}
                    </h2>
                    <p className="text-sm text-slate-500 dark:text-zinc-400 max-w-md mb-6">
                      {t("ai_chat_empty_desc")}
                    </p>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 max-w-2xl w-full">
                      {prompts.map((prompt, idx) => (
                        <motion.button
                          key={idx}
                          type="button"
                          disabled={loading}
                          onClick={() => handleSend(prompt)}
                          initial={{ opacity: 0, y: 10 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{
                            duration: 0.28,
                            delay: 0.05 + idx * 0.04,
                            ease: smoothEase,
                          }}
                          whileHover={{ y: -2 }}
                          whileTap={{ scale: 0.985 }}
                          className="text-start text-[13px] font-medium text-slate-700 dark:text-zinc-300 bg-slate-50 dark:bg-zinc-900/60 border border-slate-200/70 dark:border-zinc-800 rounded-xl px-4 py-3 hover:bg-blue-50/60 dark:hover:bg-zinc-800 hover:border-primary/30 transition-colors disabled:opacity-50"
                        >
                          {prompt}
                        </motion.button>
                      ))}
                    </div>
                  </motion.div>
                ) : (
                  <motion.div
                    key={activeSessionId || "active-chat"}
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ duration: 0.2, ease: smoothEase }}
                    className="space-y-4"
                  >
                    {messages.map((msg, idx) => {
                      const isStreamingThis =
                        streamingMsg &&
                        streamingMsg.sessionId === activeSessionId &&
                        streamingMsg.index === idx;
                      const displayContent = isStreamingThis
                        ? streamingMsg.visibleText
                        : msg.content;

                      return (
                        <motion.div
                          key={`${activeSessionId}-${idx}`}
                          initial={{ opacity: 0, y: 10, scale: 0.985 }}
                          animate={{ opacity: 1, y: 0, scale: 1 }}
                          transition={{ duration: 0.24, ease: smoothEase }}
                          className={`group/msg flex gap-3 ${
                            msg.role === "user" ? "justify-end" : "justify-start"
                          }`}
                        >
                          {msg.role === "assistant" && (
                            <div className="w-8 h-8 rounded-xl bg-primary/10 flex items-center justify-center shrink-0 mt-0.5">
                              <Bot className="w-4 h-4 text-primary" />
                            </div>
                          )}

                          <div
                            className={`rounded-2xl px-4 py-3 text-[13.5px] leading-relaxed whitespace-pre-wrap break-words transition-shadow ${
                              msg.role === "user"
                                ? "max-w-[82%] sm:max-w-[75%] bg-primary text-primary-foreground rounded-br-md shadow-sm"
                                : "max-w-[90%] sm:max-w-[85%] bg-slate-50 dark:bg-zinc-900 text-slate-800 dark:text-zinc-200 border border-slate-200/70 dark:border-zinc-800 rounded-bl-md"
                            }`}
                          >
                            <div>{displayContent}</div>
                            {msg.role === "assistant" && !isStreamingThis && (
                              <>
                                {(msg.model || msg.mode || msg.content) && (
                                  <div className="mt-2 pt-1.5 border-t border-slate-200/60 dark:border-zinc-800 flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-400 dark:text-zinc-500">
                                    <div className="flex flex-wrap items-center gap-2 min-w-0">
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
                                      {msg.traceData?.fallbackUsed && (
                                        <span className="px-1.5 py-0.5 rounded bg-sky-100 dark:bg-sky-950/50 text-sky-700 dark:text-sky-300 font-medium">
                                          KG fallback
                                        </span>
                                      )}
                                      {Array.isArray(msg.sources) && msg.sources.length > 0 && (
                                        <span className="truncate max-w-full">
                                          Sources:{" "}
                                          {msg.sources
                                            .slice(0, 3)
                                            .map((source) => sourceLabel(source))
                                            .join(", ")}
                                          {msg.sources.length > 3 ? ` +${msg.sources.length - 3}` : ""}
                                        </span>
                                      )}
                                    </div>
                                    <button
                                      type="button"
                                      onClick={() => handleCopyMessage(msg.content, idx)}
                                      aria-label="Copy response"
                                      className="inline-flex items-center gap-1 opacity-70 sm:opacity-0 group-hover/msg:opacity-100 focus:opacity-100 hover:text-slate-700 dark:hover:text-zinc-200 transition-opacity shrink-0"
                                    >
                                      {copiedIdx === idx ? (
                                        <>
                                          <Check className="w-3 h-3 text-emerald-500" />
                                          <span className="text-emerald-600 dark:text-emerald-400">Copied</span>
                                        </>
                                      ) : (
                                        <>
                                          <Copy className="w-3 h-3" />
                                          <span>Copy</span>
                                        </>
                                      )}
                                    </button>
                                  </div>
                                )}
                                <TracePanel traceData={msg.traceData} />
                              </>
                            )}
                          </div>

                          {msg.role === "user" && (
                            <div className="w-8 h-8 rounded-xl bg-slate-900 dark:bg-zinc-700 flex items-center justify-center shrink-0 mt-0.5">
                              <User className="w-4 h-4 text-white" />
                            </div>
                          )}
                        </motion.div>
                      );
                    })}
                  </motion.div>
                )}
              </AnimatePresence>

              <AnimatePresence>
                {loading && (
                  <motion.div
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -4 }}
                    transition={{ duration: 0.2, ease: smoothEase }}
                    className="flex gap-3 justify-start"
                  >
                    <div className="w-8 h-8 rounded-xl bg-primary/10 flex items-center justify-center shrink-0">
                      <Bot className="w-4 h-4 text-primary" />
                    </div>
                    <div className="bg-slate-50 dark:bg-zinc-900 border border-slate-200/70 dark:border-zinc-800 rounded-2xl rounded-bl-md px-4 py-3 flex items-center gap-2.5">
                      <div className="flex items-center gap-1" aria-hidden="true">
                        <span className="w-1.5 h-1.5 rounded-full bg-primary/80 animate-bounce [animation-delay:-0.3s]" />
                        <span className="w-1.5 h-1.5 rounded-full bg-primary/80 animate-bounce [animation-delay:-0.15s]" />
                        <span className="w-1.5 h-1.5 rounded-full bg-primary/80 animate-bounce" />
                      </div>
                      <span className="text-[13px] text-slate-500 dark:text-zinc-400">
                        {t("ai_chat_thinking")}
                      </span>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>

              <div ref={messagesEndRef} />
            </div>

            <AnimatePresence>
              {showScrollBottom && (
                <motion.button
                  type="button"
                  onClick={() => scrollToBottom("smooth")}
                  aria-label="Scroll to bottom"
                  initial={{ opacity: 0, y: 8, scale: 0.9 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 8, scale: 0.9 }}
                  transition={{ duration: 0.18, ease: smoothEase }}
                  className="absolute bottom-3 end-5 z-10 w-9 h-9 rounded-full bg-white/95 dark:bg-zinc-900/95 backdrop-blur-md border border-slate-200 dark:border-zinc-700 shadow-md flex items-center justify-center text-slate-600 hover:text-slate-900 dark:text-zinc-300 dark:hover:text-white transition-colors"
                >
                  <ArrowDown className="w-4 h-4" />
                </motion.button>
              )}
            </AnimatePresence>
          </div>

          {/* Error Alert */}
          <AnimatePresence>
            {error && (
              <motion.div
                initial={{ opacity: 0, y: 6, height: 0 }}
                animate={{ opacity: 1, y: 0, height: "auto" }}
                exit={{ opacity: 0, y: 6, height: 0 }}
                transition={{ duration: 0.2, ease: smoothEase }}
                className="shrink-0 overflow-hidden"
              >
                <div className="mx-4 sm:mx-6 mb-3 px-4 py-2.5 rounded-xl border border-red-200 dark:border-red-900/50 bg-red-50/90 dark:bg-red-950/30 text-red-700 dark:text-red-300 flex items-center justify-between gap-3 text-xs sm:text-sm">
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
              </motion.div>
            )}
          </AnimatePresence>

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
                className="flex-1 min-h-[46px] max-h-36 overflow-y-auto resize-none bg-slate-50 dark:bg-zinc-900 border border-slate-200 dark:border-zinc-800 rounded-xl px-4 py-3 text-[13.5px] leading-snug text-slate-900 dark:text-white placeholder:text-slate-400 outline-none focus:border-primary/50 focus:ring-2 focus:ring-primary/10 transition-[border-color,box-shadow,height] duration-150 disabled:opacity-50"
              />
              <Button
                type="submit"
                disabled={!input.trim() || loading}
                aria-label={t("ai_chat_send")}
                className="h-[46px] w-[46px] rounded-xl shrink-0 p-0 transition-transform active:scale-95"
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
