module.exports = {
    content: ['../src/tnlx/web/templates/*.html', '../src/tnlx/web/static/app.js'],

    darkMode: 'class',
    theme: {
      extend: {
        colors: {
          /* Surfaces — warm-neutral zincs */
          ink: {
            50:  '#fafaf9',  /* page bg (light)             */
            100: '#f4f4f3',  /* panel / hover (light)       */
            150: '#ececeb',  /* border (light)              */
            200: '#e4e4e3',
            400: '#a0a0a0',  /* muted text                  */
            500: '#737373',  /* secondary text              */
            700: '#3d3d3d',  /* body text (light)           */
            800: '#262626',  /* border (dark)               */
            850: '#1c1c1c',  /* panel / hover (dark)        */
            900: '#141414',  /* page bg (dark)              */
            950: '#0a0a0a',  /* deepest                     */
          },
          /* State channel — used for left edge + dot + label.
             Never as a row background.                                 */
          state: {
            up:          '#5fd39a',  /* mint                            */
            upDim:       '#1e3a2e',
            down:        '#737373',  /* neutral; configured but off     */
            conflict:    '#f0b03a',  /* amber, only attention state     */
            conflictDim: '#3d2e0a',
          },
          /* Sole interactive accent — focus, search, "check" action.   */
          accent: {
            DEFAULT: '#7c83ff',  /* ~oklch(0.72 0.14 270)               */
            soft:    '#3a3f7a',
          },
        },
        fontFamily: {
          sans: ['ui-sans-serif', 'Inter', 'SF Pro Text', 'Segoe UI', 'system-ui', 'sans-serif'],
          mono: ['ui-monospace', 'JetBrains Mono', 'SF Mono', 'Menlo', 'monospace'],
        },
        fontSize: {
          '2xs': ['10.5px', '14px'],
          'xs':  ['11.5px', '16px'],
          'sm':  ['12.5px', '18px'],
          'base':['13.5px', '20px'],
        },
      },
    },
  };
