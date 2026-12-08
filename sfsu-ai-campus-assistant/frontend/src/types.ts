// Backend contract (backend/app/main.py), requires a signed-in session cookie:
//   POST /api/chat  { message, history?: [{ role, content }], timezone? }  ->  { answer, sources: [{ title, url }], location? }
//   POST /api/chat/stream  same request  ->  the same reply as it is written, one JSON object per line:
//     { type: "delta", text } (or { type: "reset" }: discard the text so far; { type: "status", text }: what it is looking up), then { type: "done", answer, sources, location?, steps?, timings }, or { type: "error" }
// `sources` lists only the documents the answer cites. `location` is sent for
// "where is ..." questions that match a verified campus building.

export interface Source {
  title: string;
  url: string;
}

export interface MapPoint {
  name: string;
  lat: number;
  lon: number;
}

// `points` and `distanceMeters` are sent for "how far is A from B" questions:
// two buildings to pin and join with a line, and the straight-line distance.
export interface MapLocation {
  name: string;
  mapQuery?: string;
  lat?: number;
  lon?: number;
  points?: MapPoint[];
  distanceMeters?: number;
}

// One lookup the assistant made while answering: a page it read or a search it
// ran, whether it got anything back, and the address if there is one to open.
export interface LookupStep {
  label: string;
  url?: string | null;
  ok: boolean;
}

// How long one step of answering took (backend/app/services/timing.py).
export type StageKind =
  | "rewrite" // turning a follow-up into a standalone question
  | "rag" // the database search
  | "places" // OpenStreetMap place lookup for how-far questions
  | "model" // one Claude round: choosing lookups or writing the answer
  | "page" // reading a page with a plain request
  | "browser" // reading a page with the headless browser
  | "search" // searching an SFSU site
  | "cache"; // a page read earlier, from the lookup cache

export interface Stage {
  label: string;
  kind: StageKind | string;
  ms: number;
}

// `totalMs` is the wait the user saw, measured in the browser from sending
// to the finished answer; `serverMs` and `stages` come from the backend.
export interface ResponseTimings {
  totalMs: number;
  serverMs?: number;
  stages: Stage[];
}

export interface ChatResponse {
  answer: string;
  sources?: Source[];
  location?: MapLocation;
  steps?: LookupStep[];
  timings?: { total_ms: number; stages: Stage[] };
}

export type ChatMessage =
  | { role: "user"; text: string }
  | {
      role: "assistant";
      text: string;
      sources?: Source[];
      location?: MapLocation;
      steps?: LookupStep[];
      timings?: ResponseTimings;
    };

// Auth contract (backend/app/auth.py). There is no signup: the team creates
// accounts with `python -m app.manage`. Passwords are hashed with bcrypt on the
// server; the frontend only ever sends the plain password over the connection.
//   POST /api/auth/login   { email, password } -> { user }
//   POST /api/auth/logout                      -> 204
//   GET  /api/auth/me                          -> { user }, or 401 when signed out
// The session lives in an httpOnly cookie, so the frontend never sees a token.
export interface User {
  email: string;
}

export interface AuthCredentials {
  email: string;
  password: string;
  turnstile_token?: string;
}
