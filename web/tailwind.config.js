const withAlpha = (variable) => `rgb(var(${variable}) / <alpha-value>)`;

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        emerald: {
          50: "#f0fdf6",
          100: "#dbfbeb",
          200: "#b8f3d8",
          300: "#84e8bf",
          400: "#46d39e",
          500: "#1eb580",
          600: "#0d9266",
          700: "#0a7553",
          800: "#0a5d43",
          900: "#084c38",
          950: "#032a20",
        },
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
