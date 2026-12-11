import { useState, useEffect, useRef } from "react";
import { Link, useLocation } from "react-router-dom";
import { Menu, X, Sun, Moon, Globe } from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { useTheme } from "@/components/theme-provider";
import { useLanguage } from "../../contexts/LanguageContext";
import { Button } from "@/components/ui/button";

export default function Navbar() {
    const [menuOpen, setMenuOpen] = useState(false);
    const [scrolled, setScrolled] = useState(false);
    const [isLangMenuOpen, setIsLangMenuOpen] = useState(false);
    const langMenuRef = useRef(null);
    const location = useLocation();
    const { theme, setTheme } = useTheme();
    const { t, language, changeLanguage } = useLanguage();
    const isDark = theme === "dark" || (theme === "system" && typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches);

    useEffect(() => {
        const handleScroll = () => setScrolled(window.scrollY > 20);
        window.addEventListener("scroll", handleScroll, { passive: true });
        return () => window.removeEventListener("scroll", handleScroll);
    }, []);

    useEffect(() => {
        setMenuOpen(false);
        setIsLangMenuOpen(false);
    }, [location.pathname]);

    useEffect(() => {
        if (!isLangMenuOpen) return;
        const handleClickOutside = (e) => {
            if (langMenuRef.current && !langMenuRef.current.contains(e.target)) {
                setIsLangMenuOpen(false);
            }
        };
        const handleKeyDown = (e) => {
            if (e.key === "Escape") setIsLangMenuOpen(false);
        };
        document.addEventListener("mousedown", handleClickOutside);
        document.addEventListener("keydown", handleKeyDown);
        return () => {
            document.removeEventListener("mousedown", handleClickOutside);
            document.removeEventListener("keydown", handleKeyDown);
        };
    }, [isLangMenuOpen]);

    const navLinks = [
        { name: t("home"), path: "/" },
        { name: t("interactions"), path: "/interactions" },
        { name: t("ai_chat"), path: "/ai-chat" },
        { name: t("about"), path: "/about" },
    ];

    const isHome = location.pathname === "/";
    const transparentMode = isHome && !scrolled;

    return (
        <nav className={`fixed top-0 left-0 right-0 z-[100] transition-all duration-300 ${transparentMode
                ? "bg-transparent pt-4 pb-2"
                : "bg-white/95 dark:bg-slate-950/90 backdrop-blur-md border-b border-slate-100 dark:border-slate-800/80 shadow-sm"
            }`}>
            <div className={`max-w-7xl mx-auto px-6 flex items-center justify-between transition-all duration-300 ${transparentMode ? "h-14" : "h-16"}`}>
                <Link to="/" className="flex items-center gap-0.5 hover:opacity-80 transition-opacity">
                    <span className={`text-2xl font-bold tracking-tighter transition-colors ${transparentMode ? "text-white drop-shadow-md" : "text-slate-900 dark:text-white"}`}>pharmeazor</span>
                    <span className={`text-3xl leading-none -mt-1 transition-colors ${transparentMode ? "text-white drop-shadow-md" : "text-slate-900 dark:text-white"}`}>.</span>
                </Link>

                {/* Desktop Menu */}
                <div className="hidden md:flex items-center gap-3">
                    {navLinks.map((link) => (
                        <Link
                            key={link.path}
                            to={link.path}
                            className={
                                transparentMode
                                    ? `px-4 py-2 rounded-[10px] font-medium text-[13.5px] transition-all bg-black/20 backdrop-blur-md border border-white/10 text-white hover:bg-white/10 shadow-lg`
                                    : `px-4 py-2 rounded-[10px] font-medium text-[13.5px] transition-all ${location.pathname === link.path ? "text-slate-900 bg-slate-100 dark:text-white dark:bg-zinc-800" : "text-slate-600 hover:text-slate-900 hover:bg-slate-50 dark:text-slate-400 dark:hover:text-white dark:hover:bg-zinc-800/50"}`
                            }
                        >
                            {link.name}
                        </Link>
                    ))}

                    <div className={`h-4 w-px mx-1 transition-colors ${transparentMode ? "bg-white/20" : "bg-slate-200 dark:bg-slate-800"}`}></div>

                    <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => setTheme(isDark ? "light" : "dark")}
                        className={
                            transparentMode
                                ? "rounded-[10px] w-9 h-9 text-white bg-black/20 backdrop-blur-md border border-white/10 hover:bg-white/10 transition-all shadow-lg"
                                : "rounded-[10px] w-9 h-9 text-slate-500 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-white dark:hover:bg-zinc-800 transition-all shadow-none"
                        }
                    >
                        {isDark ? <Sun className="h-[18px] w-[18px]" /> : <Moon className="h-[18px] w-[18px]" />}
                        <span className="sr-only">Toggle theme</span>
                    </Button>

                    <div className={`h-4 w-px mx-1 transition-colors ${transparentMode ? "bg-white/20" : "bg-slate-200 dark:bg-slate-800"}`}></div>

                    {/* Language Switcher */}
                    <div className="relative" ref={langMenuRef}>
                        <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setIsLangMenuOpen(!isLangMenuOpen)}
                            className={
                                transparentMode
                                    ? "rounded-[10px] h-9 px-2.5 text-[11px] font-bold text-white bg-black/20 backdrop-blur-md border border-white/10 hover:bg-white/10 transition-all shadow-lg uppercase tracking-widest"
                                    : "rounded-[10px] h-9 px-2.5 text-[11px] font-bold text-slate-500 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:text-white dark:hover:bg-zinc-800 transition-all uppercase tracking-widest"
                            }
                        >
                            <Globe className="w-3.5 h-3.5 mr-1.5" />
                            {language}
                        </Button>
                        <AnimatePresence>
                            {isLangMenuOpen && (
                                <motion.div
                                    initial={{ opacity: 0, y: -6, scale: 0.96 }}
                                    animate={{ opacity: 1, y: 0, scale: 1 }}
                                    exit={{ opacity: 0, y: -6, scale: 0.96 }}
                                    transition={{ duration: 0.16, ease: [0.22, 1, 0.36, 1] }}
                                    className={`absolute right-0 mt-2 w-32 rounded-xl shadow-2xl border py-1.5 z-50 overflow-hidden ${transparentMode ? "bg-black/70 backdrop-blur-xl border-white/10" : "bg-white dark:bg-slate-900 border-slate-100 dark:border-slate-800"}`}
                                >
                                    <button onClick={() => { changeLanguage('en'); setIsLangMenuOpen(false); }} className={`w-full px-4 py-2 text-[10px] font-bold text-left hover:bg-blue-50/50 uppercase tracking-widest transition-colors ${transparentMode ? "text-white hover:bg-white/10" : "text-slate-600 hover:text-blue-600 dark:text-slate-300 dark:hover:text-blue-400 dark:hover:bg-slate-800/50"}`}>EN - English</button>
                                    <button onClick={() => { changeLanguage('fr'); setIsLangMenuOpen(false); }} className={`w-full px-4 py-2 text-[10px] font-bold text-left hover:bg-blue-50/50 uppercase tracking-widest transition-colors ${transparentMode ? "text-white hover:bg-white/10" : "text-slate-600 hover:text-blue-600 dark:text-slate-300 dark:hover:text-blue-400 dark:hover:bg-slate-800/50"}`}>FR - Français</button>
                                    <button onClick={() => { changeLanguage('ar'); setIsLangMenuOpen(false); }} className={`w-full px-4 py-2 text-[10px] font-bold text-right hover:bg-blue-50/50 uppercase tracking-widest font-arabic transition-colors ${transparentMode ? "text-white hover:bg-white/10" : "text-slate-600 hover:text-blue-600 dark:text-slate-300 dark:hover:text-blue-400 dark:hover:bg-slate-800/50"}`}>AR - العربية</button>
                                </motion.div>
                            )}
                        </AnimatePresence>
                    </div>
                </div>

                {/* Mobile Menu Button */}
                <button
                    className={`md:hidden p-2 rounded-lg transition-colors ${transparentMode ? "text-white hover:bg-white/20 bg-black/40 backdrop-blur-md border border-white/20 shadow-lg" : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"}`}
                    onClick={() => setMenuOpen(!menuOpen)}
                >
                    {menuOpen ? <X size={24} /> : <Menu size={24} />}
                </button>
            </div>

            {/* Mobile Menu */}
            <AnimatePresence>
                {menuOpen && (
                    <motion.div
                        initial={{ opacity: 0, y: -8 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, y: -8 }}
                        transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
                        className="md:hidden absolute top-[100%] left-0 right-0 bg-white dark:bg-slate-950 border-b border-slate-100 dark:border-slate-800 p-6 space-y-3 shadow-xl"
                    >
                        {navLinks.map((link) => (
                            <Link
                                key={link.path}
                                to={link.path}
                                className={`block py-3.5 px-4 rounded-xl text-[13px] font-bold transition-all ${location.pathname === link.path ? "bg-primary/10 text-primary dark:bg-primary/20 dark:text-blue-400" : "text-slate-600 hover:bg-slate-50 dark:text-slate-300 dark:hover:bg-slate-900"
                                    }`}
                                onClick={() => setMenuOpen(false)}
                            >
                                {link.name}
                            </Link>
                        ))}
                        <div className="h-px bg-slate-100 dark:bg-slate-800 my-2"></div>
                        <div className="flex items-center justify-between px-2 pt-1">
                            <div className="flex items-center gap-1.5">
                                {["en", "fr", "ar"].map((lang) => (
                                    <button
                                        key={lang}
                                        type="button"
                                        onClick={() => { changeLanguage(lang); setMenuOpen(false); }}
                                        className={`px-3 py-1.5 rounded-lg text-[11px] font-bold uppercase tracking-wider transition-colors ${language === lang ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900" : "text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-900"}`}
                                    >
                                        {lang}
                                    </button>
                                ))}
                            </div>
                            <Button
                                variant="ghost"
                                size="icon"
                                onClick={() => setTheme(isDark ? "light" : "dark")}
                                className="rounded-xl w-9 h-9 text-slate-600 dark:text-slate-300"
                                aria-label="Toggle theme"
                            >
                                {isDark ? <Sun className="h-[18px] w-[18px]" /> : <Moon className="h-[18px] w-[18px]" />}
                            </Button>
                        </div>
                    </motion.div>
                )}
            </AnimatePresence>
        </nav>
    );
}
