import { useMemo } from "react";
import type { VersePayload } from "../types";

interface Props {
  verse: VersePayload | null;
  expectedWords: string[];
  heardWords: string[];
  state: string;
  confidence: number;
}

export function VerseDisplay({ verse, expectedWords, heardWords, state, confidence }: Props) {
  const words = useMemo(() => {
    if (!verse) return [];
    return verse.text.split(/\s+/).filter(Boolean);
  }, [verse]);

  const currentWord = verse?.word_index ?? -1;

  const stateColors: Record<string, string> = {
    idle: "text-slate-400",
    listening: "text-blue-400",
    detecting: "text-amber-400",
    locked: "text-emerald-400",
    correcting: "text-red-400",
    lost: "text-orange-400",
  };

  return (
    <div className="flex flex-col items-center gap-6 px-4 py-8">
      {verse && (
        <div className="text-center">
          <span className="text-sm text-slate-500">
            {verse.surah_name} — {verse.surah}:{verse.ayah}
          </span>
        </div>
      )}

      <div
        className="max-w-3xl text-3xl leading-loose text-right"
        dir="rtl"
        lang="ar"
        style={{ fontFamily: "'Noto Naskh Arabic', 'Amiri', serif" }}
      >
        {words.length > 0 ? (
          words.map((word, i) => {
            let className = "text-slate-300";
            if (i < currentWord) className = "text-emerald-400";
            else if (i === currentWord) className = "text-amber-400 font-bold";
            else if (state === "correcting") className = "text-red-400";
            return (
              <span key={i} className={`${className} mx-1`}>
                {word}
              </span>
            );
          })
        ) : (
          <span className="text-slate-600 text-xl">
            ابدأ التلاوة وسيتم التعرف على الموضع تلقائياً
          </span>
        )}
      </div>

      {state === "correcting" && expectedWords.length > 0 && (
        <div className="rounded-lg bg-red-950/40 border border-red-800/50 px-6 py-4 max-w-2xl">
          <p className="text-red-300 text-sm mb-2">المتوقع:</p>
          <p className="text-2xl text-red-200 text-right" dir="rtl">
            {expectedWords.join(" ")}
          </p>
          {heardWords.length > 0 && (
            <p className="text-red-500/70 text-sm mt-2 text-right" dir="rtl">
              سُمع: {heardWords.join(" ")}
            </p>
          )}
        </div>
      )}

      <div className="flex items-center gap-4 text-sm">
        <span className={stateColors[state] ?? "text-slate-400"}>
          {state === "idle" && "في الانتظار"}
          {state === "listening" && "يستمع..."}
          {state === "detecting" && "يبحث عن الموضع..."}
          {state === "locked" && "متتبع"}
          {state === "correcting" && "تصحيح"}
          {state === "lost" && "فقد التتبع - يعيد البحث"}
        </span>
        {confidence > 0 && state === "locked" && (
          <span className="text-slate-500">
            {(confidence * 100).toFixed(0)}%
          </span>
        )}
      </div>
    </div>
  );
}
