import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Search, X } from "lucide-react";
import { normalizeArabicSearch } from "../lib/quran";
import { isRTL } from "../lib/i18n";

export interface EntityPickerItem {
  value: number;
  /** Main label — e.g. Arabic surah name or "Juz 1". */
  primaryLabel: string;
  /** Optional secondary text — e.g. ayah count. */
  secondaryLabel?: string;
  /** Number shown in the badge — e.g. surah number or juz number. */
  numericLabel: string;
  /** Whether to render the primary label in Amiri serif (Arabic surah names). */
  arabic?: boolean;
}

interface Props {
  items: EntityPickerItem[];
  selectedValue: number | null;
  onSelect: (value: number) => void;
  onClose: () => void;
  title: string;
  searchPlaceholder?: string;
  emptyText?: string;
}

export function EntityPicker({
  items,
  selectedValue,
  onSelect,
  onClose,
  title,
  searchPlaceholder = "",
  emptyText = "",
}: Props) {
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
    if (!q) return items;
    const numeric = Number(q);
    return items.filter((item) => {
      if (!Number.isNaN(numeric) && String(item.value).startsWith(q)) return true;
      return normalizeArabicSearch(item.primaryLabel).includes(q);
    });
  }, [items, query]);

  const handleListKey = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const els = listRef.current?.querySelectorAll<HTMLButtonElement>("[data-picker-item]");
    if (!els?.length) return;
    const active = document.activeElement as HTMLElement | null;
    const idx = active ? Array.from(els).indexOf(active as HTMLButtonElement) : -1;
    const next = e.key === "ArrowDown" ? Math.min(idx + 1, els.length - 1) : Math.max(idx - 1, 0);
    els[next]?.focus();
  };

  return createPortal(
    <div className="fixed inset-0 z-[70] flex items-start justify-center p-4 pt-10 sm:pt-16">
      <button onClick={onClose} className="absolute inset-0 bg-black/50 backdrop-blur-[2px]" aria-label="Close picker" />
      <div
        className="relative w-full max-w-md rounded-3xl border border-stone-700 bg-stone-900 shadow-2xl animate-slide-down overflow-hidden"
        dir={isRTL ? "rtl" : "ltr"}
        role="dialog"
        aria-label={title}
      >
        <div className="flex items-center gap-2 border-b border-stone-700 px-4 py-3">
          <Search size={16} className="text-stone-500 shrink-0" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleListKey}
            placeholder={searchPlaceholder}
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
        <div ref={listRef} className="max-h-[82vh] overflow-y-auto py-1">
          {results.length === 0 && (
            <p className="px-4 py-6 text-center text-sm text-stone-500">{emptyText}</p>
          )}
          {results.map((item) => (
            <button
              key={item.value}
              data-picker-item
              onClick={() => {
                onSelect(item.value);
                onClose();
              }}
              className={`flex w-full items-center gap-3 px-4 py-2.5 text-start transition-colors focus:outline-none ${
                selectedValue === item.value
                  ? "bg-emerald-900/30 text-emerald-300"
                  : "text-stone-200 hover:bg-stone-800 focus:bg-stone-800"
              }`}
            >
              <span className="w-8 h-8 shrink-0 rounded-lg bg-stone-800 border border-stone-700 flex items-center justify-center text-xs font-semibold text-stone-400">
                {item.numericLabel}
              </span>
              <span
                className="flex-1 text-sm font-medium"
                style={item.arabic ? { fontFamily: "'Amiri', serif" } : undefined}
              >
                {item.primaryLabel}
              </span>
              {item.secondaryLabel && (
                <span className="text-xs text-stone-500">{item.secondaryLabel}</span>
              )}
            </button>
          ))}
        </div>
      </div>
    </div>,
    document.body,
  );
}
