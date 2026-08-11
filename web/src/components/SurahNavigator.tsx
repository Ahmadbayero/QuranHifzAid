import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronDown, Search, X } from "lucide-react";
import type { SurahSummary } from "../types";
import { normalizeArabicSearch } from "../lib/quran";
import { t, isRTL } from "../lib/i18n";

interface TriggerProps {
  label: string;
  onOpen: () => void;
}

export function SurahNavigatorTrigger({ label, onOpen }: TriggerProps) {
  return (
    <button
      onClick={onOpen}
      className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-sm font-medium text-stone-400 hover:text-emerald-400 hover:bg-stone-800/60 transition-colors"
      aria-haspopup="dialog"
      title={t(["navigator", "openHint"])}
    >
      <span>{label}</span>
      <ChevronDown size={14} />
    </button>
  );
}

interface Props {
  surahs: SurahSummary[];
  currentSurah?: number | null;
  onSelect: (surah: SurahSummary) => void;
  onClose: () => void;
}

export function SurahNavigator({ surahs, currentSurah, onSelect, onClose }: Props) {
  const [query, setQuery] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    inputRef.current?.focus();
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [onClose]);

  const results = useMemo(() => {
    const q = normalizeArabicSearch(query);
    if (!q) return surahs;
    const numeric = Number(q);
    return surahs.filter((s) => {
      if (!Number.isNaN(numeric) && String(s.number).startsWith(q)) return true;
      return normalizeArabicSearch(s.name).includes(q);
    });
  }, [surahs, query]);

  const handleListKey = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const items = listRef.current?.querySelectorAll<HTMLButtonElement>("[data-surah-item]");
    if (!items?.length) return;
    const active = document.activeElement as HTMLElement | null;
    const idx = active ? Array.from(items).indexOf(active as HTMLButtonElement) : -1;
    const next = e.key === "ArrowDown" ? Math.min(idx + 1, items.length - 1) : Math.max(idx - 1, 0);
    items[next]?.focus();
  };

  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-start justify-center p-4 pt-16 sm:pt-24">
      <button onClick={onClose} className="absolute inset-0 bg-black/50 backdrop-blur-[2px]" aria-label="Close navigator" />
      <div
        className="relative w-full max-w-md rounded-3xl border border-stone-700 bg-stone-900 shadow-2xl animate-slide-down overflow-hidden"
        dir={isRTL ? "rtl" : "ltr"}
        role="dialog"
        aria-label={t(["navigator", "title"])}
      >
        <div className="flex items-center gap-2 border-b border-stone-700 px-4 py-3">
          <Search size={16} className="text-stone-500 shrink-0" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleListKey}
            placeholder={t(["navigator", "searchPlaceholder"])}
            className="flex-1 bg-transparent text-sm text-stone-100 placeholder:text-stone-500 focus:outline-none"
          />
          <button
            onClick={onClose}
            className="rounded-full p-1.5 text-stone-500 hover:bg-stone-800 hover:text-stone-200 transition-colors"
            aria-label="Close"
          >
            <X size={14} />
          </button>
        </div>
        <div ref={listRef} className="max-h-[60vh] overflow-y-auto py-1">
          {results.length === 0 && (
            <p className="px-4 py-6 text-center text-sm text-stone-500">{t(["navigator", "empty"])}</p>
          )}
          {results.map((s) => (
            <button
              key={s.number}
              data-surah-item
              onClick={() => {
                onSelect(s);
                onClose();
              }}
              className={`flex w-full items-center gap-3 px-4 py-2.5 text-start transition-colors focus:outline-none ${
                currentSurah === s.number
                  ? "bg-emerald-900/30 text-emerald-300"
                  : "text-stone-200 hover:bg-stone-800 focus:bg-stone-800"
              }`}
            >
              <span className="w-8 h-8 shrink-0 rounded-lg bg-stone-800 border border-stone-700 flex items-center justify-center text-xs font-semibold text-stone-400">
                {s.number}
              </span>
              <span className="flex-1 text-sm font-medium" style={{ fontFamily: "'Amiri', serif" }}>
                {s.name}
              </span>
              <span className="text-xs text-stone-500">{s.ayah_count}</span>
            </button>
          ))}
        </div>
      </div>
    </div>,
    document.body,
  );
}
