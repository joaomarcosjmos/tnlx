export function Logo() {
  return (
    <svg
      width="37"
      height="37"
      viewBox="0 0 40 40"
      fill="none"
      strokeWidth="4.3"
      strokeLinecap="round"
    >
      <path d="M5 31V17a15 15 0 0 1 30 0v14" stroke="#3478f6" />
      <path d="M12 32V18a8 8 0 0 1 16 0v14" stroke="#94ceff" />
      <path d="M20 21v12" stroke="#e0f6ff" />
    </svg>
  );
}

export function LiquidWave({ id }: { id: string }) {
  return (
    <svg
      aria-hidden="true"
      className="liquid-wave"
      viewBox="0 0 300 110"
      preserveAspectRatio="none"
    >
      <defs>
        <linearGradient id={id} x1="0" x2="0.26" y1="0" y2="1">
          <stop stopColor="currentColor" stopOpacity=".1" />
          <stop offset=".48" stopColor="currentColor" stopOpacity=".64" />
          <stop offset=".56" stopColor="white" stopOpacity=".72" />
          <stop offset=".63" stopColor="currentColor" stopOpacity=".39" />
          <stop offset="1" stopColor="currentColor" stopOpacity=".04" />
        </linearGradient>
      </defs>
      <path
        d="M-10 115 C125 95 150 17 229 66 S316 54 342 37 V140 H-10Z"
        fill={"url(#" + id + ")"}
        opacity=".53"
      />
      <path
        d="M5 110 C115 95 141 26 224 66 S290 100 334 47 V145 H0Z"
        fill={"url(#" + id + ")"}
        opacity=".4"
      />
      <path
        d="M-10 112 C98 61 158 147 242 76 S320 11 345 8 V150 H-10Z"
        fill={"url(#" + id + ")"}
        stroke="currentColor"
        strokeOpacity=".64"
        strokeWidth=".8"
      />
      <path
        d="M62 88 C175 141 243 62 292 26 S312 17 343 16"
        stroke="white"
        opacity=".54"
        strokeWidth=".65"
        fill="none"
      />
    </svg>
  );
}
