export function Network({ name }: { name: string }) {
  return <Logo network={name} />;
}
export function Logo({ network }: { network: string }) {
  const shapes: Record<string, React.ReactNode> = {
    Facebook: (
      <path d="M14 22V13h3l.5-3.5H14V7.2c0-1.1.3-1.8 1.8-1.8H18V2.2c-.6-.1-1.6-.2-2.9-.2-3 0-5 1.8-5 5v2.5H7V13h3v9Z" />
    ),
    Instagram: (
      <>
        <g fill="none" stroke="currentColor" strokeWidth="2">
          <rect x="3" y="3" width="18" height="18" rx="5" />
          <circle cx="12" cy="12" r="4.2" />
        </g>
        <circle cx="17.6" cy="6.5" r="1.2" />
      </>
    ),
    LinkedIn: (
      <>
        <circle cx="5" cy="5" r="2" />
        <path d="M3 9h4v12H3zm6 0h4v1.7c2-3.3 8-3.1 8 2.9V21h-4v-6.4c0-3.5-4-3.4-4 .1V21H9Z" />
      </>
    ),
    TikTok: (
      <path d="M13 2h3c.4 3 2.1 4.6 5 5v3.6a9 9 0 0 1-5-1.8V16a6.5 6.5 0 1 1-7-6.5V13a3 3 0 1 0 3.5 3V2Z" />
    ),
    Buffer: (
      <path d="m12 2 10 5-10 5L2 7Zm-10 9 2.5-1.2L12 13.5l7.5-3.7L22 11l-10 5Zm0 4 2.5-1.2L12 17.5l7.5-3.7L22 15l-10 5Z" />
    ),
  };
  return (
    <span className={"socialIcon " + network} aria-hidden="true">
      <svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor">
        {shapes[network]}
      </svg>
    </span>
  );
}
