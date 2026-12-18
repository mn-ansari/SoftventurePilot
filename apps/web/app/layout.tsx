import type { Metadata } from "next";
import "./style.css";
import "./connections.css";

export const metadata: Metadata = { title: "SoftVentures · Publishing Agent" };
export default function Layout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
