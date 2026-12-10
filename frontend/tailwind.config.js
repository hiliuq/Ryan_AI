/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        phantom: {
          bg: "#070708",
          surface: "#0d0d10",
          elevated: "#131318",
          border: "#1e1e26",
          borderStrong: "#2e2e3a",
          text: "#e4e4e7",
          muted: "#71717a",
          accent: "#f4f4f5",
          emerald: "#22c55e",
          amber: "#eab308",
          crimson: "#ef4444"
        }
      },
      fontFamily: {
        display: ['"Space Grotesk"', "sans-serif"],
        sans: ['"Inter"', "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "monospace"]
      }
    }
  },
  plugins: []
};
