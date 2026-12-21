import { PHASE_DEVELOPMENT_SERVER } from "next/constants.js";
export default function config(phase) {
  const dev = phase === PHASE_DEVELOPMENT_SERVER;
  return {
    ...(dev
      ? {
          async rewrites() {
            return [
              {
                source: "/api/:path*",
                destination: "http://127.0.0.1:8765/api/:path*",
              },
            ];
          },
        }
      : { output: "export" }),
    devIndicators: false,
    images: { unoptimized: true },
  };
}
