const withAlpha = (variable) => `rgb(var(${variable}) / <alpha-value>)`;

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        cream: {
          DEFAULT: withAlpha("--bg"),
          light: withAlpha("--bg-light"),
          dark: withAlpha("--bg-dark"),
        },
        stone: {
          100: withAlpha("--stone-100"),
          200: withAlpha("--stone-200"),
          300: withAlpha("--stone-300"),
          400: withAlpha("--stone-400"),
          500: withAlpha("--stone-500"),
          600: withAlpha("--stone-600"),
          700: withAlpha("--stone-700"),
          800: withAlpha("--stone-800"),
          900: withAlpha("--stone-900"),
        },
      },
      keyframes: {
        slideDown: {
          "0%": { opacity: "0", transform: "translateY(-8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        fadeUp: {
          "0%": { opacity: "0", transform: "translateY(16px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        fadeIn: {
          "0%": { opacity: "0" },
          "100%": { opacity: "1" },
        },
      },
      animation: {
        "slide-down": "slideDown 0.3s ease-out",
        "fade-up": "fadeUp 0.45s ease-out both",
        "fade-in": "fadeIn 0.4s ease-out both",
      },
    },
  },
  plugins: [],
};
