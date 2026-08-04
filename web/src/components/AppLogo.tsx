interface AppLogoProps {
  /** Pixel size of the square logo. */
  size?: number;
  className?: string;
}

/**
 * Brand mark. Always Arabic calligraphy — intentionally NOT translated,
 * so it stays identical across all locales.
 */
export function AppLogo({ size = 32, className = "" }: AppLogoProps) {
  return (
    <div
      className={`flex items-center justify-center select-none bg-gradient-to-br from-emerald-500 via-emerald-600 to-emerald-800 text-white shadow-lg ring-1 ring-white/15 ${className}`}
      style={{ width: size, height: size, borderRadius: size * 0.3 }}
      dir="rtl"
      lang="ar"
      role="img"
      aria-label="Quran Hifz Aid"
    >
      <span
        className="leading-none"
        style={{
          fontFamily: "'Amiri Quran', 'Amiri', serif",
          fontSize: size * 0.44,
          // Optical nudge: Arabic glyphs sit slightly high in their line box.
          transform: "translateY(4%)",
          textShadow: "0 1px 2px rgb(0 0 0 / 0.25)",
        }}
      >
        قُرْآن
      </span>
    </div>
  );
}
