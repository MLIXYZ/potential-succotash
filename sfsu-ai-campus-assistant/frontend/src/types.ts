// Backend contract (backend/app/main.py), requires a signed-in session cookie:
//   POST /api/chat  { message, history?: [{ role, content }], timezone? }  ->  { answer, sources: [{ title, url }], location? }
//   POST /api/chat/stream  same request  ->  the same reply as it is written, one JSON object per line:
//     { type: "delta", text } (or { type: "reset" }: discard the text so far; { type: "status", text }: what it is looking up), then { type: "done", answer, sources, location? }, or { type: "error" }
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

export interface ChatResponse {
  answer: string;
  sources?: Source[];
  location?: MapLocation;
  steps?: LookupStep[];
}

export type ChatMessage =
  | { role: "user"; text: string }
  | {
      role: "assistant";
      text: string;
      sources?: Source[];
      location?: MapLocation;
      steps?: LookupStep[];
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
