/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: {
          main: '#090B0A',
          secondary: '#111512',
          elevated: '#171C18',
        },
        accent: {
          lime: '#B8FF5C',
          mint: '#66E5B5',
        },
        ink: {
          primary: '#F3F5F2',
          muted: '#9AA39B',
        },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      borderColor: {
        subtle: 'rgba(255, 255, 255, 0.09)',
      },
      boxShadow: {
        soft: '0 10px 30px -10px rgba(0, 0, 0, 0.65)',
        panel: '0 20px 50px -16px rgba(0, 0, 0, 0.78)',
      },
    },
  },
  plugins: [],
}
