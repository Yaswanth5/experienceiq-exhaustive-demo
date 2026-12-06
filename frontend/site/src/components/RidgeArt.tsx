/** Original decoration: overlapping hills. It is not a chart and shows no data. */
export function RidgeArt() {
  return (
    <svg className="ridge-art" viewBox="0 20 320 140" aria-hidden="true" focusable="false">
      <circle cx="244" cy="48" r="22" className="ridge-sun" />
      <path d="M0 120 C60 60 110 70 160 104 S270 90 320 60 V160 H0Z" className="ridge-far" />
      <path d="M0 138 C70 100 130 150 200 120 S290 120 320 104 V160 H0Z" className="ridge-near" />
    </svg>
  );
}
