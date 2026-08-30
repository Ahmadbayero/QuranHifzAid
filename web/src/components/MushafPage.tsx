import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import { AlertCircle, BookOpenCheck, Check, ChevronDown, ChevronLeft, ChevronRight, Copy, ListChecks, Loader2, Pause, Play, X } from "lucide-react";
import { getMushafPage, getMushafPageForVerse, getVerseAudioUrl, type MushafPage as MushafPageData, type MushafVerse, type MushafWord, type QuranReciterId } from "../lib/api";
import { QURAN_METADATA } from "../lib/quran";
import { t } from "../lib/i18n";
import type { VersePayload } from "../types";

interface Props {
  verse: VersePayload;
  state: string;
  revealVerse?: boolean;
  revealPage?: boolean;
  blurPage?: boolean;
  allowVerseActions?: boolean;
  mobileChromeVisible?: boolean;
  reciterId: QuranReciterId;
  onLocationClick?: () => void;
  onPageChange?: (pageNumber: number, surah: number, ayah: number) => void;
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

function mushafVerseText(verse: MushafVerse) {
  return verse.words
    .filter((word) => word.char_type_name === "word")
    .map((word) => word.text_qpc_hafs)
    .filter(Boolean)
    .join(" ");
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

export function MushafPage({ verse, state, revealVerse, revealPage, blurPage, allowVerseActions, mobileChromeVisible = true, reciterId, onLocationClick, onPageChange }: Props) {
  const [page, setPage] = useState<MushafPageData | null>(null);
  const [fontName, setFontName] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [dragOffset, setDragOffset] = useState(0);
  const [dragging, setDragging] = useState(false);
  const [selectedVerse, setSelectedVerse] = useState<MushafVerse | null>(null);
  const [actionAnchor, setActionAnchor] = useState<{ x: number; y: number; below: boolean } | null>(null);
  const [audioPlaying, setAudioPlaying] = useState(false);
  const [audioLoading, setAudioLoading] = useState(false);
  const [actionStatus, setActionStatus] = useState<"copied" | "audio_error" | null>(null);
  const [selectionMode, setSelectionMode] = useState<"verses" | "surahs" | null>(null);
  const [selectedVerseKeys, setSelectedVerseKeys] = useState<Set<string>>(() => new Set());
  const [selectedSurahs, setSelectedSurahs] = useState<Set<number>>(() => new Set());
  const [playbackProgress, setPlaybackProgress] = useState<{ current: number; total: number } | null>(null);
  const requestIdRef = useRef(0);
  const pageRef = useRef<MushafPageData | null>(null);
  const pageBufferRef = useRef(new Map<number, MushafPageData>());
  const touchStartRef = useRef<{ x: number; y: number } | null>(null);
  const longPressRef = useRef<{ timer: number; x: number; y: number } | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const audioRequestRef = useRef(0);
  const statusTimerRef = useRef(0);
  const trackedVerseKey = `${verse.surah}:${verse.ayah}`;

  useEffect(() => {
    document.body.classList.add("mushaf-mobile-active");
    return () => {
      document.body.classList.remove("mushaf-mobile-active");
    };
  }, []);

  const clearLongPress = useCallback(() => {
    if (longPressRef.current) window.clearTimeout(longPressRef.current.timer);
    longPressRef.current = null;
  }, []);

  const stopVerseAudio = useCallback(() => {
    audioRequestRef.current += 1;
    const audio = audioRef.current;
    if (audio) {
      audio.pause();
      audio.currentTime = 0;
    }
    setAudioLoading(false);
    setAudioPlaying(false);
    setPlaybackProgress(null);
  }, []);

  const closeVerseActions = useCallback(() => {
    clearLongPress();
    setSelectedVerse(null);
    setActionAnchor(null);
    setActionStatus(null);
  }, [clearLongPress]);

  useEffect(() => () => {
    clearLongPress();
    audioRequestRef.current += 1;
    audioRef.current?.pause();
    window.clearTimeout(statusTimerRef.current);
  }, [clearLongPress]);

  useEffect(() => {
    if (allowVerseActions) return;
    closeVerseActions();
    stopVerseAudio();
    setSelectionMode(null);
    setSelectedVerseKeys(new Set());
    setSelectedSurahs(new Set());
  }, [allowVerseActions, closeVerseActions, stopVerseAudio]);

  useEffect(() => {
    if (!selectedVerse) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") closeVerseActions();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [closeVerseActions, selectedVerse]);

  const openVerseActions = useCallback((targetVerse: MushafVerse, x: number, y: number) => {
    if (!allowVerseActions) return;
    if (selectedVerse?.verse_key !== targetVerse.verse_key) stopVerseAudio();
    const halfWidth = 120;
    setSelectedVerse(targetVerse);
    setActionAnchor({
      x: Math.min(window.innerWidth - halfWidth, Math.max(halfWidth, x)),
      y,
      below: y < 110,
    });
    setActionStatus(null);
  }, [allowVerseActions, selectedVerse?.verse_key, stopVerseAudio]);

  const beginLongPress = useCallback((event: React.PointerEvent, targetVerse: MushafVerse) => {
    if (!allowVerseActions || selectionMode || (event.pointerType === "mouse" && event.button !== 0)) return;
    clearLongPress();
    const { clientX: x, clientY: y } = event;
    const timer = window.setTimeout(() => {
      longPressRef.current = null;
      openVerseActions(targetVerse, x, y);
    }, 550);
    longPressRef.current = { timer, x, y };
  }, [allowVerseActions, clearLongPress, openVerseActions, selectionMode]);

  const moveLongPress = useCallback((event: React.PointerEvent) => {
    const press = longPressRef.current;
    if (!press || Math.hypot(event.clientX - press.x, event.clientY - press.y) < 10) return;
    clearLongPress();
  }, [clearLongPress]);

  const copySelectedVerse = useCallback(async () => {
    if (!selectedVerse) return;
    const text = mushafVerseText(selectedVerse);
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const textarea = document.createElement("textarea");
      textarea.value = text;
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand("copy");
      document.body.removeChild(textarea);
    }
    window.clearTimeout(statusTimerRef.current);
    setActionStatus("copied");
    statusTimerRef.current = window.setTimeout(() => setActionStatus(null), 1800);
  }, [selectedVerse]);

  const playVerseQueue = useCallback((queue: Array<{ surah: number; ayah: number }>) => {
    if (!queue.length) return;
    stopVerseAudio();
    const requestId = ++audioRequestRef.current;
    const audio = audioRef.current ?? new Audio();
    let index = 0;
    audioRef.current = audio;
    setActionStatus(null);
    setPlaybackProgress({ current: 1, total: queue.length });

    const playCurrent = () => {
      if (requestId !== audioRequestRef.current) return;
      const item = queue[index];
      audio.src = getVerseAudioUrl(reciterId, item.surah, item.ayah);
      setAudioLoading(true);
      void audio.play()
        .then(() => {
          if (requestId !== audioRequestRef.current) return;
          setAudioLoading(false);
          setAudioPlaying(true);
        })
        .catch(() => {
          if (requestId !== audioRequestRef.current) return;
          setAudioLoading(false);
          setAudioPlaying(false);
          setPlaybackProgress(null);
          setActionStatus("audio_error");
        });
    };

    audio.onended = () => {
      if (requestId !== audioRequestRef.current) return;
      index += 1;
      if (index >= queue.length) {
        setAudioLoading(false);
        setAudioPlaying(false);
        setPlaybackProgress(null);
        return;
      }
      setPlaybackProgress({ current: index + 1, total: queue.length });
      playCurrent();
    };
    audio.onerror = () => {
      if (requestId !== audioRequestRef.current) return;
      setAudioLoading(false);
      setAudioPlaying(false);
      setPlaybackProgress(null);
      setActionStatus("audio_error");
    };
    playCurrent();
  }, [reciterId, stopVerseAudio]);

  const toggleVerseAudio = useCallback(() => {
    if (!selectedVerse) return;
    if (audioPlaying || audioLoading) {
      stopVerseAudio();
      return;
    }
    playVerseQueue([{ surah: selectedVerse.chapter_id, ayah: selectedVerse.verse_number }]);
  }, [audioLoading, audioPlaying, playVerseQueue, selectedVerse, stopVerseAudio]);

  const showPage = useCallback(async (request: Promise<MushafPageData>, showLoading = true) => {
    const requestId = ++requestIdRef.current;
    if (showLoading) setLoading(true);
    setError(null);
    try {
      const nextPage = await request;
      if (requestId !== requestIdRef.current) return;
      closeVerseActions();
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
  }, [closeVerseActions]);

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
    const firstVerse = page.verses[0];
    if (firstVerse) onPageChange?.(page.page_number, firstVerse.chapter_id, firstVerse.verse_number);
  }, [onPageChange, page]);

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
  const selectedPlaybackVerses = useMemo(() => {
    const result: Array<{ surah: number; ayah: number }> = [];
    for (const surah of selectedSurahs) {
      const ayahCount = QURAN_METADATA.surahs[surah - 1]?.ayah_count ?? 0;
      for (let ayah = 1; ayah <= ayahCount; ayah += 1) result.push({ surah, ayah });
    }
    for (const verseKey of selectedVerseKeys) {
      const [surah, ayah] = verseKey.split(":").map(Number);
      if (!selectedSurahs.has(surah)) result.push({ surah, ayah });
    }
    return result.sort((left, right) => left.surah - right.surah || left.ayah - right.ayah);
  }, [selectedSurahs, selectedVerseKeys]);

  const toggleSelection = useCallback((targetVerse: MushafVerse) => {
    if (selectionMode === "verses") {
      setSelectedVerseKeys((current) => {
        const next = new Set(current);
        if (next.has(targetVerse.verse_key)) next.delete(targetVerse.verse_key);
        else next.add(targetVerse.verse_key);
        return next;
      });
      return;
    }
    if (selectionMode === "surahs") {
      setSelectedSurahs((current) => {
        const next = new Set(current);
        if (next.has(targetVerse.chapter_id)) next.delete(targetVerse.chapter_id);
        else next.add(targetVerse.chapter_id);
        return next;
      });
    }
  }, [selectionMode]);

  const beginSelection = useCallback((nextMode: "verses" | "surahs") => {
    if (!selectedVerse) return;
    setSelectionMode(nextMode);
    if (nextMode === "verses") {
      setSelectedVerseKeys((current) => new Set(current).add(selectedVerse.verse_key));
    } else {
      setSelectedSurahs((current) => new Set(current).add(selectedVerse.chapter_id));
    }
    closeVerseActions();
  }, [closeVerseActions, selectedVerse]);

  const cancelSelection = useCallback(() => {
    stopVerseAudio();
    setSelectionMode(null);
    setSelectedVerseKeys(new Set());
    setSelectedSurahs(new Set());
  }, [stopVerseAudio]);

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
    <>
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
        if (Math.hypot(horizontalDistance, verticalDistance) >= 10) clearLongPress();
        if (Math.abs(horizontalDistance) <= Math.abs(verticalDistance)) return;
        setDragOffset(Math.max(-90, Math.min(90, horizontalDistance)));
      }}
      onTouchEnd={(event) => {
        clearLongPress();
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
        clearLongPress();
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
                      const isQueued = selectionMode === "verses"
                        ? selectedVerseKeys.has(item.verse.verse_key)
                        : selectionMode === "surahs" && selectedSurahs.has(item.verse.chapter_id);
                      const verseActionsClass = allowVerseActions
                        ? ` qcf-verse-action-word${selectedVerse?.verse_key === item.verse.verse_key ? " qcf-verse-selected" : ""}${isQueued ? " qcf-verse-queued" : ""}`
                        : "";
                      return (
                        <span
                          key={`${item.verse.verse_key}-${item.word.position}`}
                          className={`${appearance.className}${item.word.char_type_name === "end" ? " qcf-ayah-end" : ""}${verseActionsClass}`}
                          style={{
                            ...appearance.style,
                            fontFamily: useQcfGlyph ? `'${fontName}'` : "'UthmanicHafs', 'Amiri Quran', serif",
                          }}
                          onPointerDown={(event) => beginLongPress(event, item.verse)}
                          onPointerMove={moveLongPress}
                          onPointerUp={clearLongPress}
                          onPointerCancel={clearLongPress}
                          onClick={(event) => {
                            if (!selectionMode) return;
                            event.stopPropagation();
                            toggleSelection(item.verse);
                          }}
                          onContextMenu={(event) => {
                            if (!allowVerseActions) return;
                            event.preventDefault();
                            clearLongPress();
                            if (selectionMode) toggleSelection(item.verse);
                            else openVerseActions(item.verse, event.clientX, event.clientY);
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

    {selectionMode && allowVerseActions && createPortal(
      <div className={`mobile-reading-selection fixed inset-x-0 bottom-20 z-[70] flex justify-center px-3 sm:bottom-24${mobileChromeVisible ? "" : " mobile-chrome-hidden"}`}>
        <div className="flex w-full max-w-md items-center gap-2 rounded-2xl border border-stone-700 bg-stone-900/95 p-2 shadow-2xl shadow-black/30 backdrop-blur-md">
          <button
            type="button"
            onClick={cancelSelection}
            className="rounded-xl p-2 text-stone-500 transition-colors hover:bg-stone-800 hover:text-stone-200"
            aria-label={t(["verse", "cancelSelection"])}
          >
            <X size={17} />
          </button>
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-semibold text-stone-200">
              {t(["verse", selectionMode === "verses" ? "selectingVerses" : "selectingSurahs"])}
            </p>
            <p className="text-[11px] text-stone-500">
              {playbackProgress
                ? t(["verse", "playingSelection"], { current: String(playbackProgress.current), total: String(playbackProgress.total) })
                : t(["verse", "selectedCount"], { count: String(selectedPlaybackVerses.length) })}
            </p>
          </div>
          <button
            type="button"
            onClick={() => {
              if (audioPlaying || audioLoading) stopVerseAudio();
              else playVerseQueue(selectedPlaybackVerses);
            }}
            disabled={!selectedPlaybackVerses.length}
            className={`flex items-center gap-1.5 rounded-xl px-3 py-2 text-xs font-bold text-white transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
              audioPlaying || audioLoading ? "bg-red-500 hover:bg-red-600" : "bg-emerald-600 hover:bg-emerald-700"
            }`}
          >
            {audioLoading ? <Loader2 size={16} className="animate-spin" /> : audioPlaying ? <Pause size={16} /> : <Play size={16} fill="currentColor" />}
            {t(["verse", audioPlaying || audioLoading ? "stopVerse" : "playSelected"])}
          </button>
        </div>
      </div>,
      document.body,
    )}

    {selectedVerse && actionAnchor && allowVerseActions && createPortal(
      <div className="fixed inset-0 z-[80] pointer-events-none" role="presentation">
        <button
          type="button"
          className="absolute inset-0 pointer-events-auto cursor-default"
          onClick={closeVerseActions}
          aria-label={t(["verse", "closeVerseActions"])}
        />
        <div
          className="pointer-events-auto fixed grid w-56 grid-cols-2 gap-1.5 rounded-2xl border border-stone-700 bg-stone-900/95 p-1.5 shadow-2xl shadow-black/30 backdrop-blur-md animate-fade-in"
          style={{
            left: actionAnchor.x,
            top: actionAnchor.below ? actionAnchor.y + 18 : actionAnchor.y - 18,
            transform: actionAnchor.below ? "translateX(-50%)" : "translate(-50%, -100%)",
          }}
          role="dialog"
          aria-label={t(["verse", "verseActions"])}
        >
          <span
            className={`pointer-events-none absolute left-1/2 h-3 w-3 -translate-x-1/2 rotate-45 border-stone-700 bg-stone-900 ${
              actionAnchor.below ? "-top-1.5 border-l border-t" : "-bottom-1.5 border-b border-r"
            }`}
            aria-hidden="true"
          />
          <button
            type="button"
            onClick={toggleVerseAudio}
            className={`relative z-10 flex items-center justify-center gap-1.5 rounded-xl px-2 py-2.5 text-xs font-semibold transition-colors ${
              audioPlaying
                ? "bg-red-500/15 text-red-400 hover:bg-red-500/20"
                : actionStatus === "audio_error"
                  ? "bg-red-500/10 text-red-400"
                  : "bg-emerald-600 text-white hover:bg-emerald-700"
            }`}
            title={actionStatus === "audio_error" ? t(["verse", "verseAudioFailed"]) : undefined}
          >
            {audioLoading ? <Loader2 size={16} className="animate-spin" /> : audioPlaying ? <Pause size={16} /> : <Play size={16} fill="currentColor" />}
            {t(["verse", audioPlaying || audioLoading ? "stopVerse" : "playVerse"])}
          </button>
          <button
            type="button"
            onClick={() => void copySelectedVerse()}
            className={`relative z-10 flex items-center justify-center gap-1.5 rounded-xl px-2 py-2.5 text-xs font-semibold transition-colors ${
              actionStatus === "copied"
                ? "bg-emerald-500/15 text-emerald-500"
                : "bg-stone-800 text-stone-200 hover:bg-stone-700"
            }`}
          >
            {actionStatus === "copied" ? <Check size={16} /> : <Copy size={16} />}
            {t(["verse", actionStatus === "copied" ? "copiedVerse" : "copyVerse"])}
          </button>
          <button
            type="button"
            onClick={() => beginSelection("verses")}
            className="relative z-10 flex items-center justify-center gap-1.5 rounded-xl bg-stone-800 px-2 py-2.5 text-xs font-semibold text-stone-200 transition-colors hover:bg-stone-700"
          >
            <ListChecks size={16} />
            {t(["verse", "selectVerses"])}
          </button>
          <button
            type="button"
            onClick={() => beginSelection("surahs")}
            className="relative z-10 flex items-center justify-center gap-1.5 rounded-xl bg-stone-800 px-2 py-2.5 text-xs font-semibold text-stone-200 transition-colors hover:bg-stone-700"
          >
            <BookOpenCheck size={16} />
            {t(["verse", "selectSurahs"])}
          </button>
          {actionStatus === "audio_error" && (
            <span className="sr-only" role="alert">{t(["verse", "verseAudioFailed"])}</span>
          )}
        </div>
      </div>,
      document.body,
    )}
    </>
  );
}
