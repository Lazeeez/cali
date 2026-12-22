/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        display: ['"Plus Jakarta Sans"', "Inter", "system-ui", "sans-serif"],
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        obsidian: "#09090b",
        surface: "#111114",
        elevated: "#18181b",
        borderc: "#27272a",
      },
      boxShadow: {
        card: "0 1px 2px rgba(9,9,11,0.04), 0 8px 24px -10px rgba(9,9,11,0.08)",
        "card-hover": "0 2px 6px rgba(9,9,11,0.06), 0 16px 32px -12px rgba(9,9,11,0.12)",
        "dark-card": "inset 0 1px 0 rgba(255,255,255,0.05), 0 12px 32px -12px rgba(0,0,0,0.65)",
      },
    },
  },
  plugins: [],
};
