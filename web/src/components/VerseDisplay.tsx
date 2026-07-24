import { useMemo } from "react";
import type { VersePayload } from "../types";

interface Props {
  verse: VersePayload | null;
  state: string;
  confidence: number;
}

export function VerseDisplay({ verse, state, confidence }: Props) {
  const words = useMemo(() => {
    if (!verse || typeof verse.text !== "string") return [];
    return verse.text.split(/\s+/).filter(Boolean);
  }, [verse]);

  const currentWord = verse?.word_index ?? -1;

  const stateColors: Record<string, string> = {
    idle: "text-stone-500",
    listening: "text-emerald-600",
    detecting: "text-amber-600",
    locked: "text-emerald-600",
    correcting: "text-red-500",
    verifying: "text-amber-600",
    lost: "text-orange-500",
  };

  return (
    <div className="flex flex-col items-center gap-6 px-4 py-8 w-full">
      {verse && (
        <div className="text-center">
          <span className="text-sm font-medium text-stone-500">
            {verse.surah_name} — {verse.surah}:{verse.ayah}
          </span>
        </div>
      )}

      <div
        className="w-full max-w-3xl text-right text-2xl sm:text-3xl md:text-4xl leading-loose break-words whitespace-normal"
        dir="rtl"
        lang="ar"
        style={{ fontFamily: "'Amiri Quran', 'Amiri', serif", overflowWrap: "anywhere" }}
      >
        {words.length > 0 ? (
          words.map((word, i) => {
            let className = "text-stone-800";
            if (i < currentWord) className = "text-emerald-700";
            else if (i === currentWord) className = "text-amber-600 font-bold";
            return (
              <span key={i} className={className}>
                {word}{i < words.length - 1 ? "\u00A0" : ""}
              </span>
            );
          })
        ) : (
          <span className="text-stone-500 text-xl text-center block">
            ابدأ التلاوة وسيتم التعرف على الموضع تلقائياً
          </span>
        )}
      </div>

      {(verse?.expected?.length || verse?.heard?.length) && (
        <div className="w-full max-w-3xl rounded-2xl border border-stone-200 bg-white p-4 text-right shadow-sm" dir="rtl" lang="ar">
          {verse.detail && (
            <p className="mb-3 text-sm text-stone-500">{verse.detail}</p>
          )}
          {verse.expected?.length ? (
            <p className="text-sm text-red-600">
              <span className="text-stone-500">المتوقع: </span>
              {verse.expected.join(" ")}
            </p>
          ) : null}
          {verse.heard?.length ? (
            <p className="mt-2 text-sm text-amber-600">
              <span className="text-stone-500">المسموع: </span>
              {verse.heard.join(" ")}
            </p>
          ) : null}
        </div>
      )}

      {verse?.next_verse && (
        <div className="w-full max-w-3xl border-t border-stone-200 pt-5" dir="rtl" lang="ar">
          <p className="mb-2 text-sm font-medium text-stone-500">
            الآية التالية — {verse.next_verse.surah_name} {verse.next_verse.surah}:{verse.next_verse.ayah}
          </p>
          <p
            className="text-right text-xl sm:text-2xl leading-loose text-stone-400"
            style={{ fontFamily: "'Amiri Quran', 'Amiri', serif" }}
          >
            {verse.next_verse.text}
          </p>
        </div>
      )}

      <div className="flex items-center gap-4 text-sm">
        <span className={stateColors[state] ?? "text-stone-500"}>
          {state === "idle" && "في الانتظار"}
          {state === "listening" && "يستمع..."}
          {state === "detecting" && "يبحث عن الموضع..."}
          {state === "locked" && "متتبع"}
          {state === "correcting" && "تصحيح التلاوة..."}
          {state === "verifying" && "تحقق من التصحيح..."}
          {state === "lost" && "فقد التتبع - يعيد البحث"}
        </span>
        {confidence > 0 && state === "locked" && (
          <span className="text-stone-500">
            {(confidence * 100).toFixed(0)}%
          </span>
        )}
      </div>
    </div>
  );
}
