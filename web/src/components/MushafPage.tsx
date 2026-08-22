import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { AlertCircle, ChevronDown, ChevronLeft, ChevronRight, Loader2 } from "lucide-react";
import { getMushafPage, getMushafPageForVerse, type MushafPage as MushafPageData, type MushafVerse, type MushafWord } from "../lib/api";
import { QURAN_METADATA } from "../lib/quran";
import { t } from "../lib/i18n";
import type { VersePayload } from "../types";

interface Props {
  verse: VersePayload;
  state: string;
  revealVerse?: boolean;
  revealPage?: boolean;
  blurPage?: boolean;
  onLocationClick?: () => void;
}

interface LineWord {
  verse: MushafVerse;
  word: MushafWord;
  lexicalIndex: number | null;
}

interface SpecialLine {
  type: "surah" | "bismillah";
  chapterId: number;
}

const qcfFontPromises = new Map<number, Promise<string>>();
const loadedQcfFontNames = new Map<number, string>();
const BISMILLAH = "بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ";

function arabicNumeral(value: number) {
  return String(value).replace(/\d/g, (digit) => "٠١٢٣٤٥٦٧٨٩"[Number(digit)]);
}

function loadQcfPageFont(pageNumber: number, fontUrl: string) {
  const cached = qcfFontPromises.get(pageNumber);
  if (cached) return cached;
  const fontName = `qcf-page-${pageNumber}`;
  if (!("FontFace" in window)) return Promise.resolve(fontName);
  const request = new FontFace(fontName, `url("${fontUrl}")`, { display: "block" })
    .load()
    .then((font) => {
      document.fonts.add(font);
      loadedQcfFontNames.set(pageNumber, fontName);
      return fontName;
    })
    .catch((error) => {
      qcfFontPromises.delete(pageNumber);
      throw error;
    });
  qcfFontPromises.set(pageNumber, request);
  return request;
}

function groupPageLines(page: MushafPageData) {
  const lines = new Map<number, LineWord[]>();
  for (const verse of page.verses) {
    let lexicalIndex = 0;
    for (const word of verse.words) {
      const isLexicalWord = word.char_type_name === "word";
      const item: LineWord = {
        verse,
        word,
        lexicalIndex: isLexicalWord ? lexicalIndex : null,
      };
      if (isLexicalWord) lexicalIndex += 1;
      const line = lines.get(word.line_number) ?? [];
      line.push(item);
      lines.set(word.line_number, line);
    }
  }
  return lines;
}

function getSpecialLines(page: MushafPageData) {
  const lines = new Map<number, SpecialLine>();
  for (const verse of page.verses) {
    if (verse.verse_number !== 1) continue;
    const firstLine = Math.min(...verse.words.map((word) => word.line_number));
    const hasSeparateBismillah = verse.chapter_id !== 1 && verse.chapter_id !== 9;
    const headerLine = firstLine - (hasSeparateBismillah ? 2 : 1);
    if (headerLine >= 1) lines.set(headerLine, { type: "surah", chapterId: verse.chapter_id });
    if (hasSeparateBismillah && firstLine > 1) {
      lines.set(firstLine - 1, { type: "bismillah", chapterId: verse.chapter_id });
    }
  }
  return lines;
}

function verseOrder(verseKey: string) {
  const [surah, ayah] = verseKey.split(":").map(Number);
  return surah * 1000 + ayah;
}

function normalizeAlignmentWord(value: string) {
  return value
    .normalize("NFC")
    .replace(/[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06DC\u06DF-\u06E8\u06EA-\u06ED\u08D4-\u08FF]/g, "")
    .replace(/ـ/g, "")
    .replace(/[آأإٱ]/g, "ا")
    .replace(/ى/g, "ي")
    .replace(/ة/g, "ه")
    .replace(/ؤ/g, "و")
    .replace(/ئ/g, "ي")
    .replace(/[^ء-ي]/g, "");
}

function editDistance(left: string, right: string) {
  const previous = Array.from({ length: right.length + 1 }, (_, index) => index);
  for (let i = 1; i <= left.length; i += 1) {
    let diagonal = previous[0];
    previous[0] = i;
    for (let j = 1; j <= right.length; j += 1) {
      const above = previous[j];
      previous[j] = Math.min(
        previous[j] + 1,
        previous[j - 1] + 1,
        diagonal + (left[i - 1] === right[j - 1] ? 0 : 1),
      );
      diagonal = above;
    }
  }
  return previous[right.length];
}

function alignTrackerWords(trackerWords: string[], qcfWords: MushafWord[], chapterId: number, verseNumber: number) {
  let trackerOffset = 0;
  let normalizedTracker = trackerWords.map(normalizeAlignmentWord);
  const normalizedBismillah = BISMILLAH.split(/\s+/).map(normalizeAlignmentWord);
  const hasTrackerBismillah = normalizedTracker.slice(0, normalizedBismillah.length).join("")
    === normalizedBismillah.join("");
  if (verseNumber === 1 && chapterId !== 1 && chapterId !== 9 && hasTrackerBismillah) {
    normalizedTracker = normalizedTracker.slice(normalizedBismillah.length);
    trackerOffset = normalizedBismillah.length;
  }
  const normalizedQcf = qcfWords.map((word) => normalizeAlignmentWord(word.text_uthmani_simple || word.text_qpc_hafs));
  if (!normalizedTracker.length || !normalizedQcf.length) {
    return normalizedQcf.map((_, index) => ({ start: trackerOffset + index, end: trackerOffset + index }));
  }

  const rows = normalizedTracker.length + 1;
  const columns = normalizedQcf.length + 1;
  const scores = Array.from({ length: rows }, () => Array(columns).fill(Number.POSITIVE_INFINITY));
  const previous: Array<Array<{ i: number; j: number } | null>> = Array.from(
    { length: rows },
    () => Array(columns).fill(null),
  );
  scores[0][0] = 0;

  for (let i = 0; i < normalizedTracker.length; i += 1) {
    for (let j = 0; j < normalizedQcf.length; j += 1) {
      if (!Number.isFinite(scores[i][j])) continue;
      for (let trackerCount = 1; trackerCount <= Math.min(3, normalizedTracker.length - i); trackerCount += 1) {
        for (let qcfCount = 1; qcfCount <= Math.min(3, normalizedQcf.length - j); qcfCount += 1) {
          const trackerText = normalizedTracker.slice(i, i + trackerCount).join("");
          const qcfText = normalizedQcf.slice(j, j + qcfCount).join("");
          const distance = editDistance(trackerText, qcfText) / Math.max(1, trackerText.length, qcfText.length);
          const nextScore = scores[i][j] + distance + (trackerCount + qcfCount - 2) * 0.02;
          const nextI = i + trackerCount;
          const nextJ = j + qcfCount;
          if (nextScore < scores[nextI][nextJ]) {
            scores[nextI][nextJ] = nextScore;
            previous[nextI][nextJ] = { i, j };
          }
        }
      }
    }
  }

  const groups: Array<{ trackerStart: number; trackerCount: number; qcfStart: number; qcfCount: number }> = [];
  let i = normalizedTracker.length;
  let j = normalizedQcf.length;
  while (i > 0 && j > 0) {
    const step = previous[i][j];
    if (!step) break;
    groups.push({
      trackerStart: step.i,
      trackerCount: i - step.i,
      qcfStart: step.j,
      qcfCount: j - step.j,
    });
    i = step.i;
    j = step.j;
  }
  if (i !== 0 || j !== 0) {
    return normalizedQcf.map((_, index) => ({ start: trackerOffset + index, end: trackerOffset + index }));
  }

  const ranges = Array.from({ length: normalizedQcf.length }, (_, index) => ({
    start: trackerOffset + index,
    end: trackerOffset + index,
  }));
  for (const group of groups.reverse()) {
    for (let qcfIndex = 0; qcfIndex < group.qcfCount; qcfIndex += 1) {
      const relativeStart = Math.floor(qcfIndex * group.trackerCount / group.qcfCount);
      const relativeEnd = Math.max(
        relativeStart,
        Math.ceil((qcfIndex + 1) * group.trackerCount / group.qcfCount) - 1,
      );
      ranges[group.qcfStart + qcfIndex] = {
        start: trackerOffset + group.trackerStart + relativeStart,
        end: trackerOffset + group.trackerStart + Math.min(group.trackerCount - 1, relativeEnd),
      };
    }
  }
  return ranges;
}

export function MushafPage({ verse, state, revealVerse, revealPage, blurPage, onLocationClick }: Props) {
  const [page, setPage] = useState<MushafPageData | null>(null);
  const [fontName, setFontName] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [dragOffset, setDragOffset] = useState(0);
  const [dragging, setDragging] = useState(false);
  const requestIdRef = useRef(0);
  const pageRef = useRef<MushafPageData | null>(null);
  const pageBufferRef = useRef(new Map<number, MushafPageData>());
  const touchStartRef = useRef<{ x: number; y: number } | null>(null);
  const trackedVerseKey = `${verse.surah}:${verse.ayah}`;

  useEffect(() => {
    document.body.classList.add("mushaf-mobile-active");
    return () => {
      document.body.classList.remove("mushaf-mobile-active");
    };
  }, []);

  const showPage = useCallback(async (request: Promise<MushafPageData>, showLoading = true) => {
    const requestId = ++requestIdRef.current;
    if (showLoading) setLoading(true);
    setError(null);
    try {
      const nextPage = await request;
      if (requestId !== requestIdRef.current) return;
      pageRef.current = nextPage;
      pageBufferRef.current.set(nextPage.page_number, nextPage);
      setPage(nextPage);
      setFontName(loadedQcfFontNames.get(nextPage.page_number) ?? null);
    } catch (requestError) {
      if (requestId !== requestIdRef.current) return;
      setError(requestError instanceof Error ? requestError.message : t(["verse", "pageLoadError"]));
    } finally {
      if (requestId === requestIdRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (pageRef.current?.verses.some((item) => item.verse_key === trackedVerseKey)) return;
    const bufferedPage = Array.from(pageBufferRef.current.values())
      .find((item) => item.verses.some((bufferedVerse) => bufferedVerse.verse_key === trackedVerseKey));
    if (bufferedPage) {
      void showPage(Promise.resolve(bufferedPage), false);
      return;
    }
    void showPage(getMushafPageForVerse(verse.surah, verse.ayah));
  }, [showPage, trackedVerseKey, verse.surah, verse.ayah]);

  useEffect(() => {
    if (!page) return;
    let current = true;
    loadQcfPageFont(page.page_number, page.font_url)
      .then((loadedFontName) => {
        if (current) setFontName(loadedFontName);
      })
      .catch(() => {
        if (current) setFontName(null);
      });
    for (const bufferedPageNumber of pageBufferRef.current.keys()) {
      if (Math.abs(bufferedPageNumber - page.page_number) > 5) {
        pageBufferRef.current.delete(bufferedPageNumber);
      }
    }
    for (let distance = 1; distance <= 5; distance += 1) {
      for (const bufferedPageNumber of [page.page_number + distance, page.page_number - distance]) {
        if (
          bufferedPageNumber < 1
          || bufferedPageNumber > page.total_pages
          || pageBufferRef.current.has(bufferedPageNumber)
        ) continue;
        void getMushafPage(bufferedPageNumber)
          .then(async (data) => {
            await loadQcfPageFont(data.page_number, data.font_url).catch(() => null);
            if (current) pageBufferRef.current.set(data.page_number, data);
          })
          .catch(() => {});
      }
    }
    return () => {
      current = false;
    };
  }, [page]);

  const navigate = useCallback((offset: number) => {
    if (!page || loading) return;
    const pageNumber = page.page_number + offset;
    if (pageNumber < 1 || pageNumber > page.total_pages) return;
    const bufferedPage = pageBufferRef.current.get(pageNumber);
    void showPage(bufferedPage ? Promise.resolve(bufferedPage) : getMushafPage(pageNumber), !bufferedPage);
  }, [loading, page, showPage]);

  const lines = useMemo(() => page ? groupPageLines(page) : new Map<number, LineWord[]>(), [page]);
  const specialLines = useMemo(() => page ? getSpecialLines(page) : new Map<number, SpecialLine>(), [page]);
  const renderedLineNumbers = useMemo(() => {
    if (!page || page.page_number > 2) return Array.from({ length: 15 }, (_, index) => index + 1);
    return Array.from(new Set([...lines.keys(), ...specialLines.keys()])).sort((left, right) => left - right);
  }, [lines, page, specialLines]);
  const pageContainsTrackedVerse = page?.verses.some((item) => item.verse_key === trackedVerseKey) ?? false;
  const trackedOrder = verseOrder(trackedVerseKey);
  const firstVerse = page?.verses[0] ?? null;
  const pageSurahNumber = pageContainsTrackedVerse ? verse.surah : firstVerse?.chapter_id;
  const pageSurahName = pageSurahNumber ? QURAN_METADATA.surahs[pageSurahNumber - 1]?.name : "";
  const trackedWordRanges = useMemo(() => {
    const trackedVerse = page?.verses.find((item) => item.verse_key === trackedVerseKey);
    if (!trackedVerse) return [];
    return alignTrackerWords(
      verse.tracker_words ?? [],
      trackedVerse.words.filter((word) => word.char_type_name === "word"),
      trackedVerse.chapter_id,
      trackedVerse.verse_number,
    );
  }, [page, trackedVerseKey, verse.tracker_words]);

  const getWordAppearance = (item: LineWord): { className: string; style?: CSSProperties } => {
    const base = "qcf-word text-stone-200";
    if (blurPage && item.word.char_type_name === "word") {
      return { className: "qcf-word select-none text-stone-600", style: { filter: "blur(2.5px)" } };
    }
    if (revealPage || !pageContainsTrackedVerse || item.lexicalIndex === null) return { className: base };
    const itemOrder = verseOrder(item.verse.verse_key);
    if (itemOrder < trackedOrder) return { className: "qcf-word text-stone-300" };
    if (itemOrder > trackedOrder) {
      return { className: "qcf-word select-none text-stone-600", style: { filter: "blur(2.5px)" } };
    }
    if (state === "app_reciting") return { className: base };
    const range = trackedWordRanges[item.lexicalIndex] ?? { start: item.lexicalIndex, end: item.lexicalIndex };
    if (verse.word_index > range.end) return { className: "qcf-word text-emerald-500" };
    if (verse.word_index >= range.start) return { className: "qcf-word text-amber-500" };
    if (revealVerse) return { className: base };
    return { className: "qcf-word select-none text-stone-600", style: { filter: "blur(2.5px)" } };
  };

  return (
    <div
      className="mushaf-stage relative flex w-full items-center justify-center"
      tabIndex={0}
      onKeyDown={(event) => {
        if (event.key === "ArrowLeft") navigate(1);
        if (event.key === "ArrowRight") navigate(-1);
      }}
      onTouchStart={(event) => {
        const touch = event.touches[0];
        if (!touch) return;
        touchStartRef.current = { x: touch.clientX, y: touch.clientY };
        setDragging(true);
      }}
      onTouchMove={(event) => {
        const start = touchStartRef.current;
        const touch = event.touches[0];
        if (!start || !touch) return;
        const horizontalDistance = touch.clientX - start.x;
        const verticalDistance = touch.clientY - start.y;
        if (Math.abs(horizontalDistance) <= Math.abs(verticalDistance)) return;
        setDragOffset(Math.max(-90, Math.min(90, horizontalDistance)));
      }}
      onTouchEnd={(event) => {
        const start = touchStartRef.current;
        const endX = event.changedTouches[0]?.clientX;
        touchStartRef.current = null;
        setDragging(false);
        setDragOffset(0);
        if (!start || endX === undefined) return;
        const distance = endX - start.x;
        if (Math.abs(distance) < 50) return;
        navigate(distance > 0 ? 1 : -1);
      }}
      onTouchCancel={() => {
        touchStartRef.current = null;
        setDragging(false);
        setDragOffset(0);
      }}
    >
      <div
        className={`mushaf-book${dragging ? " is-dragging" : ""}`}
        style={{ transform: `translateX(${dragOffset}px)` }}
      >
      {page && (
        <button
          type="button"
          onClick={() => navigate(-1)}
          disabled={loading || page.page_number <= 1}
          aria-label={t(["verse", "previousPage"])}
          className="mushaf-page-button mushaf-page-previous"
        >
          <ChevronRight size={22} />
        </button>
      )}

      <div className="qcf-page-shell">
        {page && (
          <div className="qcf-page" dir="rtl" lang="ar">
            <div className="qcf-page-meta">
              <span>{t(["verse", "juz"])} {arabicNumeral(firstVerse?.juz_number ?? 1)}</span>
              {onLocationClick ? (
                <button
                  type="button"
                  onClick={onLocationClick}
                  className="qcf-page-location"
                  aria-label={t(["navigator", "openHint"])}
                >
                  <span className="truncate">{pageSurahName}</span>
                  <ChevronDown aria-hidden="true" />
                </button>
              ) : (
                <span className="truncate">{pageSurahName}</span>
              )}
            </div>

            <div
              className={`qcf-page-lines${page.page_number <= 2 ? " qcf-opening-page-lines" : ""}`}
              style={page.page_number <= 2
                ? { gridTemplateRows: `repeat(${renderedLineNumbers.length}, minmax(0, 1fr))` }
                : undefined}
            >
              {renderedLineNumbers.map((lineNumber) => {
                const specialLine = specialLines.get(lineNumber);
                const lineWords = lines.get(lineNumber) ?? [];
                if (specialLine?.type === "surah") {
                  const surahName = QURAN_METADATA.surahs[specialLine.chapterId - 1]?.name;
                  return onLocationClick ? (
                    <button
                      key={lineNumber}
                      type="button"
                      onClick={onLocationClick}
                      className="qcf-line qcf-surah-line qcf-surah-line-button"
                      aria-label={t(["navigator", "openHint"])}
                    >
                      <span>{surahName}</span>
                    </button>
                  ) : (
                    <div key={lineNumber} className="qcf-line qcf-surah-line">
                      <span>{surahName}</span>
                    </div>
                  );
                }
                if (specialLine?.type === "bismillah") {
                  return (
                    <div key={lineNumber} className="qcf-line qcf-bismillah-line">
                      {BISMILLAH}
                    </div>
                  );
                }
                return (
                  <div key={lineNumber} className="qcf-line" data-line={lineNumber}>
                    {lineWords.map((item) => {
                      const appearance = getWordAppearance(item);
                      const range = item.lexicalIndex === null
                        ? null
                        : trackedWordRanges[item.lexicalIndex] ?? { start: item.lexicalIndex, end: item.lexicalIndex };
                      const isCurrentWord = item.verse.verse_key === trackedVerseKey
                        && range !== null
                        && verse.word_index >= range.start
                        && verse.word_index <= range.end;
                      const useQcfGlyph = item.word.char_type_name !== "end" && fontName && item.word.code_v2;
                      return (
                        <span
                          key={`${item.verse.verse_key}-${item.word.position}`}
                          className={`${appearance.className}${item.word.char_type_name === "end" ? " qcf-ayah-end" : ""}`}
                          style={{
                            ...appearance.style,
                            fontFamily: useQcfGlyph ? `'${fontName}'` : "'UthmanicHafs', 'Amiri Quran', serif",
                          }}
                          aria-current={isCurrentWord ? "true" : undefined}
                        >
                          {useQcfGlyph ? item.word.code_v2 : item.word.text_qpc_hafs}
                        </span>
                      );
                    })}
                  </div>
                );
              })}
            </div>

            <div className="qcf-page-number">{arabicNumeral(page.page_number)}</div>
          </div>
        )}

        {loading && (
          <div className="qcf-page-message">
            <Loader2 size={24} className="animate-spin text-emerald-500" />
            <span>{t(["verse", "loadingPage"])}</span>
          </div>
        )}

        {!loading && error && (
          <div className="qcf-page-message text-red-400">
            <AlertCircle size={24} />
            <span>{t(["verse", "pageLoadError"])}</span>
          </div>
        )}
      </div>

      {page && (
        <button
          type="button"
          onClick={() => navigate(1)}
          disabled={loading || page.page_number >= page.total_pages}
          aria-label={t(["verse", "nextPage"])}
          className="mushaf-page-button mushaf-page-next"
        >
          <ChevronLeft size={22} />
        </button>
      )}
      </div>
    </div>
  );
}
