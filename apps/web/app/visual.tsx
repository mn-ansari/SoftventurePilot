const paths = {
  lock: "M6 10h12a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2ZM7 10V7a5 5 0 1 1 10 0v3m-5 5v2",
  eye: "M2 12Q12 -3 22 12Q12 27 2 12Zm13 0a3 3 0 1 1-6 0a3 3 0 1 1 6 0",
  hide: "m3 3 18 18M9 5.6c5-1.8 10 1 13 6.4l-3 4M5.5 8 2 12q5 9 14 6m-6-8a3 3 0 0 0 4 4",
  arrow: "M4 12h16m-7-7 7 7-7 7",
  compose:
    "M12 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-7M9 15l1-4 9-9 3 3-9 9-4 1Z",
  history:
    "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM8 8h8M8 12h8M8 16h4",
  connections:
    "M8 10a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM2 20v-2a6 5 0 0 1 12 0v2M15 3a3.6 3.6 0 0 1 0 7m2 4q5 0 5 6",
  settings:
    "M4 7h5m5 0h6M4 17h10m5 0h1M14 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Zm5 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z",
  exit: "M10 3H5Q3 3 3 5v14q0 2 2 2h5m-1-9h12m-5-5 5 5-5 5",
  pause: "M8 5v14m8-14v14",
  play: "M6 4v16l13-8Z",
  spark:
    "M10 4C9 10 8 11 2 12c6 1 7 2 8 8 1-6 2-7 8-8-6-1-7-2-8-8Zm9-2v6m-3-3h6m-3 11v4m-2-2h4",
  photo:
    "M3 6q0-2 2-2h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2ZM3 17l5-5 3 3 5-5 5 5M10 9a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0",
  pulse: "M2 12h4l4-9 4 18 4-9h4",
  check: "m5 12 4 4L19 6",
  refresh: "M21 11a9 9 0 1 0-2 7m2-14v7h-7",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0Zm-9-5v5l3 2",
  plus: "M5 12h14M12 5v14",
};
export function Icon({
  name,
  size = 18,
}: {
  name: keyof typeof paths;
  size?: number;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name]} />
    </svg>
  );
}
export function Signal() {
  return (
    <svg
      className="signal"
      viewBox="0 0 1000 300"
      preserveAspectRatio="none"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
    >
      {Array.from({ length: 44 }, (_, i) => (
        <path
          key={i}
          opacity={i % 6 === 0 ? 0.6 : 0.24}
          strokeWidth={i % 6 === 0 ? 1.15 : 0.7}
          strokeDasharray={i % 3 === 0 ? "1 4" : undefined}
          d={`M0 ${130 + i * 2} C180 ${100 - i * 3} 205 ${320 - i * 2} 395 ${165 - i * 1.5} S600 ${-55 + i * 9} 765 ${140 + i * 2} S900 ${235 - i * 5} 1000 ${160 - i}`}
        />
      ))}
    </svg>
  );
}
export function Core() {
  return (
    <div className="core" aria-hidden="true">
      <Signal />
      <svg
        className="orbit"
        viewBox="-300 -300 600 600"
        fill="none"
        stroke="currentColor"
      >
        <circle r="263" opacity=".24" strokeDasharray="1 8" />
        <circle r="237" opacity=".22" />
        <circle
          r="215"
          opacity=".36"
          strokeWidth="6"
          strokeDasharray="1 6.04"
        />
        <circle r="183" opacity=".18" />
        <circle r="157" opacity=".1" strokeWidth="2" />
        <g className="spin">
          <circle r="237" strokeDasharray="47 104 5 8 5 203" strokeWidth="2" />
          <circle
            r="204"
            opacity=".48"
            strokeDasharray="115 526"
            strokeWidth="2"
          />
          <circle cx="-237" r="4" fill="currentColor" />
          <circle cy="237" r="3" fill="currentColor" />
        </g>
        <g transform="rotate(-22)">
          <ellipse rx="297" ry="117" opacity=".52" />
          <ellipse rx="287" ry="127" opacity=".26" />
          <circle cx="297" r="4" fill="currentColor" />
          <circle cx="-251" cy="63" r="3" fill="currentColor" />
        </g>
        {[0, 90, 180, 270].map((a) => (
          <path
            key={a}
            transform={"rotate(" + a + ")"}
            d="M0 -273v20m-6 50h12m-6-6v12M189 183h12m-6-6v12"
            opacity=".8"
          />
        ))}
      </svg>
      <span className="mark" />
    </div>
  );
}
