export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        page: 'var(--color-page)',
        card: 'var(--color-card)',
        navy: 'var(--color-navy)',
        body: 'var(--color-body)',
        muted: 'var(--color-muted)',
        border: 'var(--color-border)',
        'progress-track': 'var(--color-progress-track)',
        'chip-border': 'var(--color-chip-border)',
        active: 'var(--color-active-bg)',
        'active-ink': 'var(--color-active-text)',
        info: 'var(--color-info-bg)',
        'info-border': 'var(--color-info-border)',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
      },
      maxWidth: {
        content: '960px',
      },
      boxShadow: {
        subtle: 'var(--card-shadow)',
      },
    },
  },
  plugins: [],
};
