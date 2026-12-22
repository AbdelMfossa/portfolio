/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: 'class',
  content: [
    './portfolio/templates/**/*.html',
    './templates/**/*.html',
    './portfolio/forms.py',
    './portfolio/static/portfolio/js/**/*.js',
  ],
  // Classes dynamiques utilisées depuis les modèles Django (Skill.color, Experience.color)
  safelist: [
    {
      pattern: /^(bg|text)-(blue|emerald|purple|red|amber|cyan|indigo|slate)-(100|400|500|600|900)(\/30)?$/,
      variants: ['dark', 'marker'],
    },
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'sans-serif'],
      },
    },
  },
  plugins: [],
};
