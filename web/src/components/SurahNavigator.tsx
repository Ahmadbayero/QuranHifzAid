import { useEffect, useMemo, useState } from "react";
import { ChevronDown } from "lucide-react";
import type { SurahSummary } from "../types";
import { t } from "../lib/i18n";
import { fetchSurahAyahs } from "../lib/quran";
import { EntityPicker, type EntityPickerItem } from "./EntityPicker";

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
  currentAyah?: number | null;
  onSelect: (surah: number, ayah: number) => void;
  onClose: () => void;
}

export function SurahNavigator({ surahs, currentSurah, currentAyah, onSelect, onClose }: Props) {
  const [stage, setStage] = useState<"surah" | "ayah">("surah");
  const [selectedSurah, setSelectedSurah] = useState(currentSurah ?? 1);
  const [ayahItems, setAyahItems] = useState<EntityPickerItem[]>([]);
  const surah = surahs.find((item) => item.number === selectedSurah);

  const surahItems: EntityPickerItem[] = useMemo(
    () => surahs.map((item) => ({
      value: item.number,
      primaryLabel: item.name,
      secondaryLabel: String(item.ayah_count),
      numericLabel: String(item.number),
      arabic: true,
    })),
    [surahs],
  );

  useEffect(() => {
    if (!surah) {
      setAyahItems([]);
      return;
    }
    let cancelled = false;
    setAyahItems(
      Array.from({ length: surah.ayah_count }, (_, index) => index + 1).map((ayah) => ({
        value: ayah,
        primaryLabel: String(ayah),
        numericLabel: String(ayah),
      })),
    );
    fetchSurahAyahs(surah.number)
      .then((ayahs) => {
        if (cancelled) return;
        setAyahItems(
          ayahs.map((ayah) => ({
            value: ayah.ayah,
            primaryLabel: ayah.text,
            numericLabel: String(ayah.ayah),
            arabic: true,
          })),
        );
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [stage, surah]);

  if (stage === "surah") {
    return (
      <EntityPicker
        key="surah"
        items={surahItems}
        selectedValue={selectedSurah}
        onSelect={(value) => {
          if (value !== selectedSurah) setAyahItems([]);
          setSelectedSurah(value);
          setStage("ayah");
        }}
        onClose={onClose}
        closeOnSelect={false}
        title={t(["navigator", "title"])}
        searchPlaceholder={t(["navigator", "searchPlaceholder"])}
        emptyText={t(["navigator", "empty"])}
      />
    );
  }

  return (
    <EntityPicker
      key="ayah"
      items={ayahItems}
      selectedValue={selectedSurah === currentSurah ? currentAyah ?? 1 : 1}
      onSelect={(ayah) => onSelect(selectedSurah, ayah)}
      onClose={onClose}
      onBack={() => setStage("surah")}
      title={t(["navigator", "ayahTitle"])}
      searchPlaceholder={t(["navigator", "ayahSearchPlaceholder"])}
      emptyText={t(["navigator", "ayahEmpty"])}
    />
  );
}
