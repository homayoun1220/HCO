/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        background: '#0f0f13',
        card: '#1a1a24',
        // CSS variables (src/index.css) so the public pages can switch to a
        // colour-blind-safe palette; the defaults are the original colours.
        accent: 'rgb(var(--hco-accent) / <alpha-value>)',
        danger: 'rgb(var(--hco-danger) / <alpha-value>)',
        go: 'rgb(var(--hco-go) / <alpha-value>)',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
      },
    },
  },
  plugins: [],
}
