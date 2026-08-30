import { useMemo, type CSSProperties } from "react";
import { Loader2, Mic } from "lucide-react";
import type { SessionMode, VersePayload } from "../types";
import { t, isRTL } from "../lib/i18n";
import { SurahNavigatorTrigger } from "./SurahNavigator";
import { MushafPage } from "./MushafPage";
import type { QuranReciterId } from "../lib/api";

interface Props {
  verse: VersePayload | null;
  state: string;
  mode: SessionMode;
  legacyLayout?: boolean;
  detectHint?: string | null;
  turnHint?: string | null;
  sessionActive?: boolean;
  autoDetect?: boolean;
  locationLabel?: string | null;
  onLocationClick?: () => void;
  onPageChange?: (pageNumber: number, surah: number, ayah: number) => void;
  /** Teacher mode (default): show the whole verse while the user recites. */
  revealVerse?: boolean;
  revealPage?: boolean;
  blurPage?: boolean;
  allowVerseActions?: boolean;
  mobileChromeVisible?: boolean;
  reciterId: QuranReciterId;
}

export function VerseDisplay({ verse, state, mode, legacyLayout, detectHint, turnHint, sessionActive, autoDetect, locationLabel, onLocationClick, onPageChange, revealVerse, revealPage, blurPage, allowVerseActions, mobileChromeVisible, reciterId }: Props) {
  const words = useMemo(() => {
    if (!verse || typeof verse.text !== "string") return [];
    return verse.text.split(/\s+/).filter(Boolean);
  }, [verse]);

  const currentWord = verse?.word_index ?? -1;
  const appReciting = state === "app_reciting";
  const compactLayout = mode === "quiz" || legacyLayout;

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
  const guidanceLabel = turnHint ?? stateLabel;
  const guidanceColor = turnHint ? "text-sky-400" : stateColors[state] ?? "text-stone-400";

  const renderQuizWords = () => words.map((word, i) => {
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
  });

  return (
    <div className={`flex w-full flex-col items-center ${compactLayout ? "gap-3 px-0 py-4 sm:gap-4 sm:px-4 sm:py-6" : "gap-2 px-0 py-1 sm:px-1 sm:py-2"}`}>
      {compactLayout && locationLabel && (
        <div className="text-center">
          {onLocationClick ? (
            <SurahNavigatorTrigger label={locationLabel} onOpen={onLocationClick} />
          ) : (
            <span className="text-sm font-medium text-stone-400">{locationLabel}</span>
          )}
        </div>
      )}

      {compactLayout && turnHint && (
        <p className="text-xs font-semibold uppercase tracking-wide text-sky-400/90" dir={isRTL ? "rtl" : "ltr"}>
          {turnHint}
        </p>
      )}

      {compactLayout ? (
        <>
          <div
            className="w-full max-w-3xl break-words whitespace-normal text-right text-2xl leading-loose sm:text-3xl md:text-4xl"
            dir="rtl"
            lang="ar"
            style={{ fontFamily: "'Amiri Quran', 'Amiri', serif", overflowWrap: "anywhere" }}
          >
            {words.length > 0 ? renderQuizWords() : (
              <span className="block text-center text-xl text-stone-400" dir={isRTL ? "rtl" : "ltr"}>
                {t(["verse", "startRecitingHint"])}
              </span>
            )}
          </div>

          {!appReciting && verse?.next_verse && (
            <div className="w-full max-w-3xl border-t border-stone-700 pt-5" dir={isRTL ? "rtl" : "ltr"}>
              <p className="mb-2 text-center text-sm font-medium text-stone-400">
                {verse.next_verse.surah_name} — {verse.next_verse.surah}:{verse.next_verse.ayah}
              </p>
              <p
                className="select-none text-right text-xl leading-loose text-stone-500 sm:text-2xl"
                dir="rtl"
                lang="ar"
                style={{ fontFamily: "'Amiri Quran', 'Amiri', serif", filter: "blur(4px)" }}
              >
                {verse.next_verse.text}
              </p>
            </div>
          )}
        </>
      ) : verse ? (
        <MushafPage
          verse={verse}
          state={state}
          revealVerse={revealVerse}
          revealPage={revealPage}
          blurPage={blurPage}
          allowVerseActions={allowVerseActions}
          mobileChromeVisible={mobileChromeVisible}
          reciterId={reciterId}
          onLocationClick={onLocationClick}
          onPageChange={onPageChange}
        />
      ) : autoDetect ? (
        <div className="flex min-h-[calc(100dvh-9rem)] w-full items-center justify-center px-4 pb-20" dir={isRTL ? "rtl" : "ltr"}>
          <div className="flex w-full max-w-md flex-col items-center text-center">
            <div className={`mb-6 flex h-20 w-20 items-center justify-center rounded-full border ${
              sessionActive
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-500 shadow-lg shadow-emerald-950/20"
                : "border-stone-700 bg-stone-900/80 text-stone-400"
            }`}>
              <Mic size={32} className={sessionActive ? "animate-pulse" : ""} />
            </div>
            <h2 className="text-2xl font-semibold tracking-tight text-stone-200 sm:text-3xl">
              {t(["verse", "autoDetectTitle"])}
            </h2>
            <p className="mt-3 max-w-sm text-sm leading-relaxed text-stone-400 sm:text-base">
              {t(["verse", "autoDetectDescription"])}
            </p>
            {sessionActive ? (
              <div
                className="mt-6 inline-flex items-center gap-2 rounded-full border border-stone-700 bg-stone-900/90 px-4 py-2 text-sm font-semibold shadow-lg"
                role="status"
                aria-live="polite"
              >
                <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" aria-hidden="true" />
                <span className={guidanceColor}>{guidanceLabel}</span>
              </div>
            ) : (
              <p className="mt-6 text-sm font-medium text-emerald-500">{t(["verse", "startRecitingHint"])}</p>
            )}
          </div>
        </div>
      ) : (
        <div className="flex min-h-[calc(100dvh-9rem)] items-center justify-center gap-2 text-base text-stone-400" dir={isRTL ? "rtl" : "ltr"}>
          <Loader2 size={20} className="animate-spin text-emerald-500" />
          <span>{t(["verse", "loadingPage"])}</span>
        </div>
      )}

      {!compactLayout && sessionActive && verse && (
        <div className="pointer-events-none fixed inset-x-0 bottom-[5.25rem] z-30 flex justify-center px-4 sm:bottom-24">
          <div
            className="inline-flex items-center gap-2 rounded-full border border-stone-700 bg-stone-900/95 px-4 py-2 text-sm font-semibold shadow-xl backdrop-blur-md"
            role="status"
            aria-live="polite"
            dir={isRTL ? "rtl" : "ltr"}
          >
            <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" aria-hidden="true" />
            <span className={guidanceColor}>{guidanceLabel}</span>
          </div>
        </div>
      )}

      {compactLayout && (
        <div className="flex items-center gap-4 text-sm">
          <span className={stateColors[state] ?? "text-stone-500"} dir={isRTL ? "rtl" : "ltr"}>
            {stateLabel}
          </span>
        </div>
      )}
    </div>
  );
}
