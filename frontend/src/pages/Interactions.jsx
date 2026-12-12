import React, { useState, useEffect, useCallback } from 'react';
import {
    Search,
    Plus,
    AlertTriangle,
    CheckCircle,
    AlertCircle,
    Info,
    Sparkles,
    ShieldCheck,
    Activity,
    Languages,
    X,
    ArrowUpDown,
    ArrowRight,
    Check,
    Loader2,
} from 'lucide-react';
import { useLanguage } from "../contexts/LanguageContext";
import api from '@/api/api';
import { Badge } from "@/components/ui/badge";

const SEVERITY_CONFIG = {
    DANGER: {
        label: 'CRITICAL RISK DETECTED',
        bar: 'bg-red-500',
        border: 'border-red-200/80 dark:border-red-900/50',
        badge: 'bg-red-600 text-white',
        iconBg: 'bg-red-100 dark:bg-red-950/60 text-red-600 dark:text-red-400',
        statusText: 'text-red-700 dark:text-red-400',
        Icon: AlertTriangle,
    },
    CAUTION: {
        label: 'MODERATE PRECAUTION',
        bar: 'bg-amber-500',
        border: 'border-amber-200/80 dark:border-amber-900/50',
        badge: 'bg-amber-100 dark:bg-amber-900/50 text-amber-900 dark:text-amber-200 border border-amber-300/70 dark:border-amber-700/60',
        iconBg: 'bg-amber-100 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400',
        statusText: 'text-amber-700 dark:text-amber-400',
        Icon: AlertCircle,
    },
    SAFE: {
        label: 'PROCEED WITH CARE',
        bar: 'bg-emerald-500',
        border: 'border-emerald-200/80 dark:border-emerald-900/50',
        badge: 'bg-emerald-600 text-white',
        iconBg: 'bg-emerald-100 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400',
        statusText: 'text-emerald-700 dark:text-emerald-400',
        Icon: CheckCircle,
    },
};

function getSeverityStyle(level) {
    const normalized = String(level || '').toUpperCase();
    if (normalized === 'DANGER' || normalized === 'MAJOR' || normalized === 'HIGH') {
        return SEVERITY_CONFIG.DANGER;
    }
    if (normalized === 'CAUTION' || normalized === 'MODERATE' || normalized === 'MEDIUM') {
        return SEVERITY_CONFIG.CAUTION;
    }
    return SEVERITY_CONFIG.SAFE;
}

function DrugSearchField({
    label,
    placeholder,
    term,
    selected,
    suggestions,
    searching,
    suggestionsLabel,
    clearLabel,
    onChange,
    onSelect,
    onClear,
    onSubmit,
}) {
    const selectedSubtitle = selected
        ? [selected.generic_name, selected.form, selected.dosage].filter(Boolean).join(' • ')
        : '';

    return (
        <div className="relative group">
            <div className="flex items-center justify-between mb-1.5">
                <label className="block text-xs font-semibold text-zinc-700 dark:text-zinc-300">
                    {label}
                </label>
                {selected && (
                    <span className="inline-flex items-center gap-1 text-[10px] font-medium text-emerald-600 dark:text-emerald-400">
                        <Check className="w-3 h-3" />
                        Selected
                    </span>
                )}
            </div>

            <div className="relative">
                <input
                    type="text"
                    placeholder={placeholder}
                    value={term}
                    onChange={(e) => onChange(e.target.value)}
                    onKeyDown={(e) => {
                        if (e.key === "Enter") onSubmit();
                    }}
                    className={`w-full pl-9 pr-8 h-10 bg-white dark:bg-zinc-900 border rounded-lg text-sm text-zinc-900 dark:text-zinc-50 placeholder:text-zinc-400 focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all shadow-sm ${
                        selected
                            ? 'border-emerald-300 dark:border-emerald-800/70'
                            : 'border-zinc-200 dark:border-zinc-800'
                    }`}
                />
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-zinc-400 group-focus-within:text-blue-500 transition-colors pointer-events-none" />

                {searching ? (
                    <Loader2 className="absolute right-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-blue-500 animate-spin" />
                ) : term ? (
                    <button
                        type="button"
                        onClick={onClear}
                        aria-label={clearLabel}
                        className="absolute right-2.5 top-1/2 -translate-y-1/2 p-0.5 rounded text-zinc-400 hover:text-zinc-600 dark:hover:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
                    >
                        <X className="w-3.5 h-3.5" />
                    </button>
                ) : null}
            </div>

            {selectedSubtitle && (
                <p className="mt-1 text-[11px] text-zinc-500 dark:text-zinc-400 truncate pl-0.5">
                    {selectedSubtitle}
                </p>
            )}

            {suggestions.length > 0 && (
                <div className="absolute z-50 w-full mt-1.5 bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 rounded-xl shadow-xl overflow-hidden ring-1 ring-black/5 dark:ring-white/5">
                    <div className="px-3 py-2 bg-zinc-50/90 dark:bg-zinc-900/90 border-b border-zinc-100 dark:border-zinc-800 flex justify-between items-center">
                        <p className="text-[10px] font-semibold text-zinc-500 uppercase tracking-widest">
                            {suggestionsLabel}
                        </p>
                        {searching && (
                            <div className="w-3 h-3 border border-blue-500/30 border-t-blue-500 rounded-full animate-spin" />
                        )}
                    </div>
                    <div className="max-h-52 overflow-y-auto py-1">
                        {suggestions.map((drug, index) => (
                            <button
                                key={drug.registration_number || index}
                                type="button"
                                onClick={() => onSelect(drug)}
                                className="w-full text-left px-3 py-2.5 hover:bg-zinc-50 dark:hover:bg-zinc-900 flex items-center justify-between group/item transition-colors"
                            >
                                <div className="min-w-0 pr-3">
                                    <p className="font-medium text-sm text-zinc-900 dark:text-zinc-50 group-hover/item:text-blue-600 dark:group-hover/item:text-blue-400 transition-colors truncate">
                                        {drug.brand_name || drug.generic_name}
                                    </p>
                                    <p className="text-[11px] text-zinc-500 truncate mt-0.5">
                                        {[drug.generic_name, drug.form, drug.dosage].filter(Boolean).join(' • ')}
                                    </p>
                                </div>
                                <div className="w-6 h-6 rounded-md bg-zinc-100 dark:bg-zinc-800 group-hover/item:bg-blue-600 group-hover/item:text-white flex items-center justify-center transition-all shrink-0">
                                    <Plus className="w-3.5 h-3.5" />
                                </div>
                            </button>
                        ))}
                    </div>
                </div>
            )}
        </div>
    );
}

const Interactions = () => {
    const { t } = useLanguage();
    const [drug1Term, setDrug1Term] = useState("");
    const [drug2Term, setDrug2Term] = useState("");
    const [drug1Selected, setDrug1Selected] = useState(null);
    const [drug2Selected, setDrug2Selected] = useState(null);
    const [suggestions1, setSuggestions1] = useState([]);
    const [suggestions2, setSuggestions2] = useState([]);
    const [searching1, setSearching1] = useState(false);
    const [searching2, setSearching2] = useState(false);
    const [results, setResults] = useState(null);
    const [analyzing, setAnalyzing] = useState(false);
    const [analysisError, setAnalysisError] = useState(null);
    const [selectedLanguage, setSelectedLanguage] = useState("darija");
    const [reportedPairs, setReportedPairs] = useState({});

    const fetchDrugSuggestions = useCallback(async (query, excludeRegNum, setList, setBusy) => {
        if (query.trim().length < 2) {
            setList([]);
            return;
        }
        setBusy(true);
        try {
            const response = await api.get(`/drugs/?search=${encodeURIComponent(query.trim())}`);
            const resultsList = Array.isArray(response.data?.results) ? response.data.results : [];
            const filtered = excludeRegNum
                ? resultsList.filter(drug => drug.registration_number !== excludeRegNum)
                : resultsList;
            setList(filtered);
        } catch (error) {
            console.error("Error searching drugs:", error);
            setList([]);
        } finally {
            setBusy(false);
        }
    }, []);

    useEffect(() => {
        if (drug1Selected && (drug1Selected.brand_name || drug1Selected.generic_name) === drug1Term) {
            setSuggestions1([]);
            return;
        }
        const timeoutId = setTimeout(
            () => fetchDrugSuggestions(drug1Term, drug2Selected?.registration_number, setSuggestions1, setSearching1),
            300
        );
        return () => clearTimeout(timeoutId);
    }, [drug1Term, drug1Selected, drug2Selected, fetchDrugSuggestions]);

    useEffect(() => {
        if (drug2Selected && (drug2Selected.brand_name || drug2Selected.generic_name) === drug2Term) {
            setSuggestions2([]);
            return;
        }
        const timeoutId = setTimeout(
            () => fetchDrugSuggestions(drug2Term, drug1Selected?.registration_number, setSuggestions2, setSearching2),
            300
        );
        return () => clearTimeout(timeoutId);
    }, [drug2Term, drug2Selected, drug1Selected, fetchDrugSuggestions]);

    const selectDrug1 = (drug) => {
        setDrug1Selected(drug);
        setDrug1Term(drug.brand_name || drug.generic_name || "");
        setSuggestions1([]);
        setResults(null);
    };

    const selectDrug2 = (drug) => {
        setDrug2Selected(drug);
        setDrug2Term(drug.brand_name || drug.generic_name || "");
        setSuggestions2([]);
        setResults(null);
    };

    const swapDrugs = () => {
        setDrug1Term(drug2Term);
        setDrug2Term(drug1Term);
        setDrug1Selected(drug2Selected);
        setDrug2Selected(drug1Selected);
        setSuggestions1([]);
        setSuggestions2([]);
        setResults(null);
    };

    const drugNamesReady = [
        (drug1Selected?.brand_name || drug1Selected?.generic_name || drug1Term).trim(),
        (drug2Selected?.brand_name || drug2Selected?.generic_name || drug2Term).trim(),
    ].filter(Boolean);

    const canAnalyze = drugNamesReady.length >= 2 &&
        drugNamesReady[0].toLowerCase() !== drugNamesReady[1].toLowerCase();

    const analyzeInteractions = async () => {
        if (!canAnalyze || analyzing) return;

        setAnalyzing(true);
        setAnalysisError(null);
        setReportedPairs({});
        try {
            const response = await api.post("/interactions/analyze/", {
                drugs: drugNamesReady,
                user_role: "patient"
            });
            setResults(response.data);
        } catch (error) {
            console.error("Error analyzing interactions:", error);
            const translatedFallback = t('analysis_failed');
            const fallbackMsg = translatedFallback && translatedFallback !== 'analysis_failed'
                ? translatedFallback
                : "Analysis failed. Please make sure both Django and ai_api are running.";
            setAnalysisError(error?.response?.data?.error || error?.response?.data?.detail || fallbackMsg);
        } finally {
            setAnalyzing(false);
        }
    };

    const handleReportIncident = (idx) => {
        setReportedPairs(prev => ({ ...prev, [idx]: true }));
    };

    const explainedPairs = Array.isArray(results?.explained_pairs) ? results.explained_pairs : [];

    return (
        <div className="max-w-7xl mx-auto py-8 sm:py-10 px-4 sm:px-6 animate-in fade-in duration-500">
            {/* Compact Clinical Header */}
            <div className="mb-8 pb-6 border-b border-zinc-200/80 dark:border-zinc-800 flex flex-col lg:flex-row lg:items-end justify-between gap-5">
                <div className="space-y-2 max-w-2xl">
                    <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-blue-50 dark:bg-blue-950/50 border border-blue-100 dark:border-blue-900/50 text-blue-700 dark:text-blue-300 text-xs font-semibold">
                        <ShieldCheck className="w-3.5 h-3.5" />
                        <span>{t('ddinter_verified')}</span>
                    </div>
                    <h1 className="text-2xl sm:text-3xl font-bold text-zinc-900 dark:text-zinc-50 tracking-tight">
                        {t('inter_title')}
                    </h1>
                    <p className="text-sm sm:text-base text-zinc-500 dark:text-zinc-400 leading-relaxed">
                        {t('inter_desc')}
                    </p>
                </div>

                <div className="flex flex-wrap items-center gap-2.5 text-xs font-medium text-zinc-600 dark:text-zinc-400">
                    <div className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-zinc-100/80 dark:bg-zinc-900 border border-zinc-200/70 dark:border-zinc-800">
                        <Activity className="w-3.5 h-3.5 text-blue-500" />
                        <span>{t('real_time_sync')}</span>
                    </div>
                    <div className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-zinc-100/80 dark:bg-zinc-900 border border-zinc-200/70 dark:border-zinc-800">
                        <Languages className="w-3.5 h-3.5 text-blue-500" />
                        <span>{t('multi_lingual')}</span>
                    </div>
                </div>
            </div>

            {analysisError && (
                <div className="mb-6 px-4 py-3 rounded-xl border border-red-200 dark:border-red-900/50 bg-red-50/90 dark:bg-red-950/30 text-red-700 dark:text-red-300 flex items-center justify-between gap-3 text-sm">
                    <div className="flex items-center gap-2.5 min-w-0">
                        <AlertCircle className="w-4 h-4 shrink-0" />
                        <span className="break-words">{analysisError}</span>
                    </div>
                    <button
                        type="button"
                        onClick={() => setAnalysisError(null)}
                        aria-label="Dismiss error"
                        className="p-1 rounded-md hover:bg-red-100 dark:hover:bg-red-900/40 shrink-0"
                    >
                        <X className="w-4 h-4" />
                    </button>
                </div>
            )}

            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-8 items-start">
                {/* Left Column: Input */}
                <div className="lg:col-span-4 space-y-4">
                    <div className="bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 rounded-2xl shadow-sm">
                        {/* Header */}
                        <div className="px-5 py-4 border-b border-zinc-100 dark:border-zinc-800 bg-zinc-50/70 dark:bg-zinc-900/50 rounded-t-2xl">
                            <div className="flex items-center gap-3">
                                <div className="p-2 bg-blue-50 dark:bg-blue-900/30 text-blue-600 dark:text-blue-400 rounded-lg border border-blue-100 dark:border-blue-800/40">
                                    <Search className="w-4 h-4" />
                                </div>
                                <div>
                                    <h2 className="text-sm font-semibold text-zinc-900 dark:text-zinc-50">{t('add_meds')}</h2>
                                    <p className="text-xs text-zinc-500 dark:text-zinc-400">{t('search_generic')}</p>
                                </div>
                            </div>
                        </div>

                        {/* Content */}
                        <div className="p-5 space-y-3.5">
                            <DrugSearchField
                                label="Medication 1"
                                placeholder={t('search_placeholder') || "Search e.g. Doliprane..."}
                                term={drug1Term}
                                selected={drug1Selected}
                                suggestions={suggestions1}
                                searching={searching1}
                                suggestionsLabel={t('suggestions')}
                                clearLabel="Clear medication 1"
                                onChange={(value) => {
                                    setDrug1Term(value);
                                    setDrug1Selected(null);
                                    setResults(null);
                                }}
                                onSelect={selectDrug1}
                                onClear={() => {
                                    setDrug1Term("");
                                    setDrug1Selected(null);
                                    setSuggestions1([]);
                                    setResults(null);
                                }}
                                onSubmit={() => {
                                    if (canAnalyze) analyzeInteractions();
                                }}
                            />

                            {/* Swap Divider */}
                            <div className="relative flex items-center justify-center py-0.5">
                                <div className="absolute inset-x-0 top-1/2 h-px bg-zinc-100 dark:bg-zinc-800" />
                                <button
                                    type="button"
                                    onClick={swapDrugs}
                                    disabled={!drug1Term && !drug2Term}
                                    aria-label="Swap medications"
                                    title="Swap medications"
                                    className="relative z-10 p-1.5 rounded-full bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 text-zinc-400 hover:text-blue-600 dark:hover:text-blue-400 hover:border-blue-200 dark:hover:border-blue-800 disabled:opacity-40 disabled:pointer-events-none transition-colors shadow-xs"
                                >
                                    <ArrowUpDown className="w-3.5 h-3.5" />
                                </button>
                            </div>

                            <DrugSearchField
                                label="Medication 2"
                                placeholder="Search e.g. Ibuprofène..."
                                term={drug2Term}
                                selected={drug2Selected}
                                suggestions={suggestions2}
                                searching={searching2}
                                suggestionsLabel={t('suggestions')}
                                clearLabel="Clear medication 2"
                                onChange={(value) => {
                                    setDrug2Term(value);
                                    setDrug2Selected(null);
                                    setResults(null);
                                }}
                                onSelect={selectDrug2}
                                onClear={() => {
                                    setDrug2Term("");
                                    setDrug2Selected(null);
                                    setSuggestions2([]);
                                    setResults(null);
                                }}
                                onSubmit={() => {
                                    if (canAnalyze) analyzeInteractions();
                                }}
                            />

                            {drugNamesReady.length === 2 && drugNamesReady[0].toLowerCase() === drugNamesReady[1].toLowerCase() && (
                                <p className="text-xs text-amber-600 dark:text-amber-400 flex items-center gap-1.5 pt-1">
                                    <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                                    <span>Please choose two different medications.</span>
                                </p>
                            )}

                            {/* Action Button */}
                            <div className="pt-2">
                                <button
                                    type="button"
                                    disabled={!canAnalyze || analyzing}
                                    onClick={analyzeInteractions}
                                    className="w-full h-10 bg-blue-600 text-white font-semibold text-sm rounded-lg shadow-sm hover:bg-blue-700 active:scale-[0.99] transition-all disabled:bg-zinc-100 dark:disabled:bg-zinc-800 disabled:text-zinc-400 dark:disabled:text-zinc-500 disabled:shadow-none disabled:cursor-not-allowed flex items-center justify-center gap-2"
                                >
                                    {analyzing ? (
                                        <>
                                            <Loader2 className="w-4 h-4 animate-spin" />
                                            <span>{t('analyzing')}</span>
                                        </>
                                    ) : (
                                        <>
                                            <Activity className="w-4 h-4" />
                                            <span>{t('analyze_btn')}</span>
                                        </>
                                    )}
                                </button>
                            </div>
                        </div>
                    </div>

                    <div className="px-4 py-3.5 bg-blue-50/60 dark:bg-blue-950/20 rounded-xl border border-blue-100 dark:border-blue-900/40">
                        <div className="flex gap-2.5">
                            <Info className="w-4 h-4 text-blue-600 dark:text-blue-400 shrink-0 mt-0.5" />
                            <p className="text-xs text-blue-900/80 dark:text-blue-200/80 leading-relaxed">
                                <span className="font-semibold text-blue-950 dark:text-blue-100">{t('clinical_note')}</span> {t('disclaimer')}
                            </p>
                        </div>
                    </div>
                </div>

                {/* Right Column: Results */}
                <div className="lg:col-span-8">
                    {!results && !analyzing && (
                        <div className="bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 rounded-2xl p-6 sm:p-8 shadow-sm">
                            <div className="border-b border-zinc-100 dark:border-zinc-800 pb-6 mb-6 flex items-start gap-4">
                                <div className="p-3.5 bg-blue-50 dark:bg-blue-950/40 text-blue-600 dark:text-blue-400 rounded-xl shrink-0 border border-blue-100 dark:border-blue-900/40">
                                    <ShieldCheck className="w-6 h-6" />
                                </div>
                                <div>
                                    <h3 className="text-lg font-semibold text-zinc-900 dark:text-zinc-50">{t('analysis_engine')}</h3>
                                    <p className="text-sm text-zinc-500 dark:text-zinc-400 mt-1 leading-relaxed">
                                        {t('engine_desc')}
                                    </p>
                                </div>
                            </div>

                            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                                <div className="p-4 bg-red-50/60 dark:bg-red-950/20 border border-red-100 dark:border-red-900/40 rounded-xl flex flex-col">
                                    <h4 className="text-sm font-semibold text-red-700 dark:text-red-400 flex items-center gap-2 mb-2">
                                        <span className="w-2 h-2 rounded-full bg-red-500 shrink-0" />
                                        {t('major_inter')}
                                    </h4>
                                    <p className="text-xs text-red-700/80 dark:text-red-300/80 leading-relaxed">
                                        Highly clinically significant. Risk of dangerous adverse effects or therapeutic failure. Avoid combination if possible or monitor strictly.
                                    </p>
                                </div>

                                <div className="p-4 bg-amber-50/60 dark:bg-amber-950/20 border border-amber-100 dark:border-amber-900/40 rounded-xl flex flex-col">
                                    <h4 className="text-sm font-semibold text-amber-800 dark:text-amber-400 flex items-center gap-2 mb-2">
                                        <span className="w-2 h-2 rounded-full bg-amber-500 shrink-0" />
                                        {t('moderate_inter')}
                                    </h4>
                                    <p className="text-xs text-amber-800/80 dark:text-amber-300/80 leading-relaxed">
                                        Moderately clinically significant. Usually requires dosage adjustments, altered timing of administration, or close clinical monitoring.
                                    </p>
                                </div>

                                <div className="p-4 bg-emerald-50/60 dark:bg-emerald-950/20 border border-emerald-100 dark:border-emerald-900/40 rounded-xl flex flex-col">
                                    <h4 className="text-sm font-semibold text-emerald-700 dark:text-emerald-400 flex items-center gap-2 mb-2">
                                        <span className="w-2 h-2 rounded-full bg-emerald-500 shrink-0" />
                                        {t('minor_inter')}
                                    </h4>
                                    <p className="text-xs text-emerald-700/80 dark:text-emerald-300/80 leading-relaxed">
                                        Minimal clinical significance. May cause minor effects but typically does not require a change in therapy. Standard monitoring is advised.
                                    </p>
                                </div>
                            </div>
                        </div>
                    )}

                    {analyzing && (
                        <div className="bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 rounded-2xl min-h-[420px] flex flex-col items-center justify-center p-12 space-y-5 shadow-sm">
                            <div className="relative w-20 h-20">
                                <div className="absolute inset-0 border-4 border-blue-500/15 rounded-full" />
                                <div className="absolute inset-0 border-4 border-blue-600 border-t-transparent rounded-full animate-spin" />
                                <div className="absolute inset-0 flex items-center justify-center">
                                    <Activity className="w-7 h-7 text-blue-600 dark:text-blue-400 animate-pulse" />
                                </div>
                            </div>
                            <div className="text-center space-y-1">
                                <h3 className="text-lg font-semibold text-zinc-900 dark:text-zinc-50">{t('scanning_db')}</h3>
                                <p className="text-sm text-zinc-500 dark:text-zinc-400">
                                    {drugNamesReady.join(' + ')}
                                </p>
                            </div>
                        </div>
                    )}

                    {results && !analyzing && (
                        <div className="space-y-5 animate-in slide-in-from-bottom-4 duration-500">
                            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                                <div className="flex items-center gap-3 flex-wrap">
                                    <h3 className="text-xl font-bold text-zinc-900 dark:text-zinc-50">{t('analysis_results')}</h3>
                                    <Badge variant="secondary" className="bg-zinc-100 dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 text-zinc-700 dark:text-zinc-300 px-3 py-1 rounded-full font-semibold text-xs">
                                        {explainedPairs.length} {t('pairs_analyzed')}
                                    </Badge>
                                </div>

                                <div className="flex bg-zinc-100 dark:bg-zinc-900 p-1 rounded-xl border border-zinc-200/60 dark:border-zinc-800 w-fit self-start sm:self-auto">
                                    {[
                                        { id: "darija", label: "DARIJA" },
                                        { id: "french", label: "FRENCH" },
                                        { id: "english", label: "ENGLISH" },
                                    ].map((lang) => {
                                        const active = selectedLanguage === lang.id;
                                        return (
                                            <button
                                                key={lang.id}
                                                type="button"
                                                aria-pressed={active}
                                                onClick={() => setSelectedLanguage(lang.id)}
                                                className={`h-7 px-3.5 text-[11px] font-bold rounded-lg transition-all ${
                                                    active
                                                        ? "bg-white dark:bg-zinc-800 shadow-xs text-blue-600 dark:text-blue-400"
                                                        : "text-zinc-500 hover:text-zinc-800 dark:text-zinc-400 dark:hover:text-zinc-200"
                                                }`}
                                            >
                                                {lang.label}
                                            </button>
                                        );
                                    })}
                                </div>
                            </div>

                            {explainedPairs.length === 0 ? (
                                <div className="bg-white dark:bg-zinc-950 border border-emerald-200 dark:border-emerald-900/50 rounded-2xl p-8 text-center shadow-sm space-y-3">
                                    <div className="w-12 h-12 rounded-full bg-emerald-50 dark:bg-emerald-950/50 text-emerald-600 dark:text-emerald-400 flex items-center justify-center mx-auto border border-emerald-100 dark:border-emerald-900/40">
                                        <CheckCircle className="w-6 h-6" />
                                    </div>
                                    <h4 className="text-base font-semibold text-zinc-900 dark:text-zinc-50">
                                        No Known Interactions Found
                                    </h4>
                                    <p className="text-sm text-zinc-500 dark:text-zinc-400 max-w-md mx-auto">
                                        No documented clinical interactions were returned for {drugNamesReady.join(' and ')}. Always verify with a healthcare professional.
                                    </p>
                                </div>
                            ) : (
                                <div className="grid grid-cols-1 gap-5">
                                    {explainedPairs.map((res, idx) => {
                                        const severity = getSeverityStyle(res.level);
                                        const SeverityIcon = severity.Icon;
                                        const explanationText =
                                            selectedLanguage === "darija"
                                                ? (res.darija_explanation || res.medical_explanation)
                                                : selectedLanguage === "french"
                                                    ? (res.french_explanation || res.medical_explanation)
                                                    : res.medical_explanation;
                                        const isReported = Boolean(reportedPairs[idx]);

                                        return (
                                            <div
                                                key={idx}
                                                className={`bg-white dark:bg-zinc-950 overflow-hidden shadow-sm border rounded-2xl transition-all ${severity.border}`}
                                            >
                                                {/* Top Color Bar */}
                                                <div className={`h-1.5 w-full ${severity.bar}`} />

                                                <div className="p-5 sm:p-6 space-y-5">
                                                    {/* Pair Header */}
                                                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                                                        <div className="flex flex-wrap items-center gap-2 bg-zinc-50 dark:bg-zinc-900 p-1.5 rounded-xl border border-zinc-200/80 dark:border-zinc-800 max-w-full">
                                                            <span className="px-3 py-1 bg-white dark:bg-zinc-950 rounded-lg font-semibold text-sm text-zinc-900 dark:text-zinc-50 shadow-2xs truncate max-w-[200px] sm:max-w-[240px]">
                                                                {res.drug_a}
                                                            </span>
                                                            <ArrowRight className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
                                                            <span className="px-3 py-1 bg-white dark:bg-zinc-950 rounded-lg font-semibold text-sm text-zinc-900 dark:text-zinc-50 shadow-2xs truncate max-w-[200px] sm:max-w-[240px]">
                                                                {res.drug_b}
                                                            </span>
                                                        </div>

                                                        <span className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg font-bold text-xs tracking-wide uppercase w-fit shrink-0 ${severity.badge}`}>
                                                            <SeverityIcon className="w-3.5 h-3.5" />
                                                            {res.level || 'INFO'}
                                                        </span>
                                                    </div>

                                                    {/* Explanation Box */}
                                                    <div className="p-5 bg-zinc-50/80 dark:bg-zinc-900/50 rounded-xl border border-zinc-200/70 dark:border-zinc-800">
                                                        <div className="flex items-center justify-between mb-3">
                                                            <div className="flex items-center gap-2">
                                                                <div className="p-1.5 bg-white dark:bg-zinc-950 rounded-lg border border-zinc-200/60 dark:border-zinc-800">
                                                                    <Languages className="w-3.5 h-3.5 text-blue-500" />
                                                                </div>
                                                                <p className="text-[11px] font-bold text-zinc-500 dark:text-zinc-400 uppercase tracking-wider">
                                                                    {selectedLanguage === "darija" ? "Explication en Darija" :
                                                                        selectedLanguage === "french" ? "Explication en Français" :
                                                                            "English Explanation"}
                                                                </p>
                                                            </div>
                                                            <div className="p-1.5 bg-blue-50 dark:bg-blue-950/40 rounded-full">
                                                                <Sparkles className="w-3 h-3 text-blue-500" />
                                                            </div>
                                                        </div>

                                                        <p
                                                            className={`text-sm sm:text-[15px] font-medium text-zinc-800 dark:text-zinc-200 leading-relaxed ${selectedLanguage === "darija" ? "text-right font-arabic" : "text-left"}`}
                                                            dir={selectedLanguage === "darija" ? "rtl" : "ltr"}
                                                        >
                                                            {explanationText}
                                                        </p>

                                                        {selectedLanguage === "darija" && res.darija_risk_label && (
                                                            <div className="mt-3.5 flex justify-end">
                                                                <span className="text-[11px] border border-blue-200 dark:border-blue-800 text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/40 px-3 py-1 rounded-full font-semibold font-arabic" dir="rtl">
                                                                    {res.darija_risk_label}
                                                                </span>
                                                            </div>
                                                        )}

                                                        {Array.isArray(res.sources) && res.sources.length > 0 && (
                                                            <div className="mt-4 pt-3 border-t border-zinc-200/70 dark:border-zinc-800">
                                                                <p className="text-[10px] font-bold text-zinc-500 dark:text-zinc-400 uppercase tracking-widest mb-2">
                                                                    KG Sources ({res.sources.length})
                                                                </p>
                                                                <div className="flex flex-wrap gap-1.5">
                                                                    {res.sources.map((src, sIdx) => (
                                                                        <span
                                                                            key={sIdx}
                                                                            className="inline-flex items-center gap-1 text-[11px] px-2.5 py-0.5 rounded-md bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 text-zinc-700 dark:text-zinc-300"
                                                                        >
                                                                            <span className="font-medium">{src.source_doc}</span>
                                                                            {src.source_authority && (
                                                                                <span className="text-zinc-400">({src.source_authority})</span>
                                                                            )}
                                                                        </span>
                                                                    ))}
                                                                </div>
                                                            </div>
                                                        )}
                                                    </div>
                                                </div>

                                                {/* Footer */}
                                                <div className="px-5 sm:px-6 py-3.5 bg-zinc-50/70 dark:bg-zinc-900/40 border-t border-zinc-100 dark:border-zinc-800 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
                                                    <div className="flex items-center gap-2.5">
                                                        <div className={`p-1.5 rounded-lg ${severity.iconBg}`}>
                                                            <SeverityIcon className="w-4 h-4" />
                                                        </div>
                                                        <span className={`text-xs font-bold tracking-tight uppercase ${severity.statusText}`}>
                                                            {severity.label}
                                                        </span>
                                                    </div>
                                                    <button
                                                        type="button"
                                                        onClick={() => handleReportIncident(idx)}
                                                        disabled={isReported}
                                                        className={`flex items-center gap-1.5 h-8 px-3.5 text-xs font-semibold rounded-lg transition-all ${
                                                            isReported
                                                                ? 'bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 cursor-default'
                                                                : 'text-red-600 dark:text-red-400 bg-white dark:bg-zinc-950 border border-red-200 dark:border-red-900/60 hover:bg-red-50 dark:hover:bg-red-950/30 active:scale-[0.98]'
                                                        }`}
                                                    >
                                                        {isReported ? (
                                                            <>
                                                                <Check className="w-3.5 h-3.5" />
                                                                Reported
                                                            </>
                                                        ) : (
                                                            <>
                                                                <AlertTriangle className="w-3.5 h-3.5" />
                                                                {t('report_incident')}
                                                            </>
                                                        )}
                                                    </button>
                                                </div>
                                            </div>
                                        );
                                    })}
                                </div>
                            )}
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
};

export default Interactions;
