import { ChevronDown } from "lucide-react";
import type { SurahSummary } from "../types";
import { t } from "../lib/i18n";
import { EntityPicker } from "./EntityPicker";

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
  return (
    <EntityPicker
      items={surahs.map((s) => ({
        value: s.number,
        primaryLabel: s.name,
        secondaryLabel: String(s.ayah_count),
        numericLabel: String(s.number),
        arabic: true,
      }))}
      selectedValue={currentSurah ?? null}
      onSelect={(value) => {
        const surah = surahs.find((s) => s.number === value);
        if (surah) onSelect(surah);
      }}
      onClose={onClose}
      title={t(["navigator", "title"])}
      searchPlaceholder={t(["navigator", "searchPlaceholder"])}
      emptyText={t(["navigator", "empty"])}
    />
  );
}
