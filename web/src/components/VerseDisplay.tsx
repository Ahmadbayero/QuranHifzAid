import { useMemo, type CSSProperties } from "react";
import type { VersePayload } from "../types";
import { t, isRTL } from "../lib/i18n";
import { SurahNavigatorTrigger } from "./SurahNavigator";

interface Props {
  verse: VersePayload | null;
  state: string;
  detectHint?: string | null;
  turnHint?: string | null;
  locationLabel?: string | null;
  onLocationClick?: () => void;
  /** Teacher mode (default): show the whole verse while the user recites. */
  revealVerse?: boolean;
}

export function VerseDisplay({ verse, state, detectHint, turnHint, locationLabel, onLocationClick, revealVerse }: Props) {
  const words = useMemo(() => {
    if (!verse || typeof verse.text !== "string") return [];
    return verse.text.split(/\s+/).filter(Boolean);
  }, [verse]);

  const currentWord = verse?.word_index ?? -1;
  const appReciting = state === "app_reciting";

  const stateColors: Record<string, string> = {
    idle: "text-stone-400",
    listening: "text-emerald-400",
    detecting: "text-amber-400",
    locked: "text-emerald-400",
    correcting: "text-red-400",
    lost: "text-orange-400",
    app_reciting: "text-sky-400",
  };

  const stateLabel = (() => {
    switch (state) {
      case "idle": return t(["state", "idle"]);
      case "listening": return t(["state", "listening"]);
      case "detecting":
        if (detectHint === "detecting_more") return t(["state", "detectingMore"]);
        if (detectHint === "detecting_repeat") return t(["state", "detectingRepeat"]);
        return t(["state", "detecting"]);
      case "locked": return t(["state", "locked"]);
      case "correcting": return t(["state", "correcting"]);
      case "lost": return t(["state", "lost"]);
      case "app_reciting": return t(["state", "app_reciting"]);
      default: return state;
    }
  })();

  return (
    <div className="flex flex-col items-center gap-6 px-4 py-8 w-full">
      {locationLabel && (
        <div className="text-center">
          {onLocationClick ? (
            <SurahNavigatorTrigger label={locationLabel} onOpen={onLocationClick} />
          ) : (
            <span className="text-sm font-medium text-stone-400">{locationLabel}</span>
          )}
        </div>
      )}

      {turnHint && (
        <p className="text-xs font-semibold uppercase tracking-wide text-sky-400/90" dir={isRTL ? "rtl" : "ltr"}>
          {turnHint}
        </p>
      )}

      <div
        className="w-full max-w-3xl text-right text-2xl sm:text-3xl md:text-4xl leading-loose break-words whitespace-normal"
        dir="rtl"
        lang="ar"
        style={{ fontFamily: "'Amiri Quran', 'Amiri', serif", overflowWrap: "anywhere" }}
      >
        {words.length > 0 ? (
          words.map((word, i) => {
            let className = "text-stone-600 select-none";
            let style: CSSProperties = { filter: "blur(3px)" };
            if (appReciting) {
              // The app recites this verse aloud — show it fully.
              className = "text-stone-200";
              style = {};
            } else if (revealVerse) {
              // Learning the verse: keep it all visible, still highlight
              // the recitation position.
              className = "text-stone-200";
              style = {};
              if (i < currentWord) {
                className = "text-emerald-400";
              } else if (i === currentWord) {
                className = "text-amber-400 font-bold";
              }
            } else if (i < currentWord) {
              className = "text-emerald-400";
              style = {};
            } else if (i === currentWord) {
              className = "text-amber-400 font-bold";
              style = {};
            }
            return (
              <span key={i} className={className} style={style}>
                {word}{i < words.length - 1 ? "\u00A0" : ""}
              </span>
            );
          })
        ) : (
          <span className="text-stone-400 text-xl text-center block" dir={isRTL ? "rtl" : "ltr"}>
            {t(["verse", "startRecitingHint"])}
          </span>
        )}
      </div>

      {!appReciting && verse?.next_verse && (
        <div className="w-full max-w-3xl border-t border-stone-700 pt-5" dir={isRTL ? "rtl" : "ltr"}>
          <p className="mb-2 text-sm font-medium text-stone-400">
            {t(["verse", "nextVerse"])} — {verse.next_verse.surah_name} {verse.next_verse.surah}:{verse.next_verse.ayah}
          </p>
          <p
            className="text-right text-xl sm:text-2xl leading-loose text-stone-500 select-none"
            dir="rtl"
            lang="ar"
            style={{ fontFamily: "'Amiri Quran', 'Amiri', serif", filter: "blur(4px)" }}
          >
            {verse.next_verse.text}
          </p>
        </div>
      )}

      <div className="flex items-center gap-4 text-sm">
        <span className={stateColors[state] ?? "text-stone-500"} dir={isRTL ? "rtl" : "ltr"}>
          {stateLabel}
        </span>
      </div>
    </div>
  );
}
