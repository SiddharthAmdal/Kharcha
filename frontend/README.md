# Kharcha — Spend smarter, save more

Kharcha is a responsive student-finance co-pilot frontend built with React, TypeScript, Vite, Tailwind CSS and Lucide icons. Its home, Speak & Log, Ask Kharcha and Voice & What-if views call a FastAPI service; this repository does not include the API server.

## Run locally

Install dependencies with `pnpm install` and start the development server with `pnpm run dev`. The default service base is `http://localhost:8000/api/v1`; set `VITE_API_BASE_URL` to override it. A persistent `kharcha_demo_<random>` identifier is created in local storage and sent as `X-Demo-Session` on each service request. See `.env.example` for the optional `VITE_SARVAM_AGENT_APP_ID` used by the Call Kharcha widget mount point.

Run `pnpm run build` to type-check and compile the production frontend.

## Service integration

The interface expects the API routes summarized in the attached product brief. Values are only displayed when returned by the service; an empty API response is not replaced with mock account data. Voice and image routes submit standard `FormData` requests without manually setting multipart headers. Audio is played only after the user presses its play control.
