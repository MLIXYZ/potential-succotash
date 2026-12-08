// Single place that talks to the backend, so a contract change touches one file.
// The request/response shapes live in types.ts.
import type { AuthCredentials, ChatMessage, ChatResponse, User } from "./types";

export class ChatError extends Error {}

// An abort is a deliberate cancel, not a failure the user should see.
export function isAbort(err: unknown): boolean {
  return (err as { name?: unknown } | null)?.name === "AbortError";
}

const HISTORY_TURNS = 6;
const HISTORY_CHARS = 4000;

const UNAVAILABLE = "The assistant is temporarily unavailable. Please try again in a moment.";
const INTERRUPTED = "The answer was interrupted. Please try again.";

type StreamEvent =
  | { type: "delta"; text: string }
  | { type: "reset" }
  | { type: "status"; text: string }
  | ({ type: "done" } & ChatResponse)
  | { type: "error" };

// Reads /api/chat/stream: one JSON object per line. `onText` gets the answer so
// far each time more arrives, `onStatus` a line like "Reading ..." when the
// assistant looks something up; the returned value is the final, complete reply.
async function readStream(
  res: Response,
  onText?: (text: string) => void,
  onStatus?: (status: string) => void,
): Promise<ChatResponse> {
  if (!res.body) throw new ChatError(INTERRUPTED);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let text = "";
  let done: ChatResponse | null = null;

  const handle = (line: string) => {
    if (!line.trim()) return;
    const event = JSON.parse(line) as StreamEvent;
    if (event.type === "delta") {
      text += event.text;
      onText?.(text);
    } else if (event.type === "reset") {
      text = "";
      onText?.(text);
    } else if (event.type === "status") {
      onStatus?.(event.text);
    } else if (event.type === "done") {
      done = {
        answer: event.answer,
        sources: event.sources,
        location: event.location,
        steps: event.steps,
        timings: event.timings,
      };
    } else if (event.type === "error") {
      throw new ChatError(UNAVAILABLE);
    }
  };

  try {
    for (;;) {
      const chunk = await reader.read();
      buffer += decoder.decode(chunk.value, { stream: !chunk.done });
      const lines = buffer.split("\n");
      buffer = chunk.done ? "" : (lines.pop() ?? "");
      lines.forEach(handle);
      if (chunk.done) break;
    }
  } catch (err) {
    if (isAbort(err) || err instanceof ChatError) throw err;
    throw new ChatError(INTERRUPTED);
  }
  if (!done) throw new ChatError(INTERRUPTED);
  return done;
}

export async function sendMessage(
  message: string,
  previous: ChatMessage[] = [],
  signal?: AbortSignal,
  onText?: (text: string) => void,
  onStatus?: (status: string) => void,
): Promise<ChatResponse> {
  const history = previous
    .slice(-HISTORY_TURNS)
    .map((m) => ({ role: m.role, content: m.text.slice(0, HISTORY_CHARS) }))
    .filter((turn) => turn.content.length > 0);

  let res: Response;
  try {
    res = await fetch("/api/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // The browser's IANA zone (e.g. "America/Los_Angeles") so answers use the user's "today".
      body: JSON.stringify({
        message,
        history,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      }),
      signal,
    });
  } catch (err) {
    if (isAbort(err)) throw err;
    throw new ChatError("Can't reach the assistant. Check your connection and try again.");
  }

  if (!res.ok) {
    // 401: session missing/expired (chat requires sign-in),
    // 502: retrieval or Claude failed, 422: bad input.
    const messages: Record<number, string> = {
      401: "Your session has expired. Please sign in again.",
      502: UNAVAILABLE,
    };
    throw new ChatError(
      messages[res.status] ?? "Something went wrong with that question. Please try again.",
    );
  }
  return readStream(res, onText, onStatus);
}

// ---------------------------------------------------------------------------
// Auth
// ---------------------------------------------------------------------------

export class AuthError extends Error {}

// Dev-only stand-in for when the backend isn't running or has no auth yet. It is
// opt-in (VITE_MOCK_AUTH=true) because the backend now implements the real
// endpoints, and it is tied to import.meta.env.DEV so a production build can
// never fall into fake auth, whatever the variable says.
export const MOCK_AUTH = import.meta.env.DEV && import.meta.env.VITE_MOCK_AUTH === "true";

const MOCK_KEY = "campus-assistant:mock-user";

// sessionStorage can throw (blocked storage, private modes), so every access is
// guarded. The only cost of a failure is that the mock session won't survive a reload.
function readMockUser(): User | null {
  try {
    const raw = sessionStorage.getItem(MOCK_KEY);
    return raw ? (JSON.parse(raw) as User) : null;
  } catch {
    return null;
  }
}

function writeMockUser(user: User | null): void {
  try {
    if (user) sessionStorage.setItem(MOCK_KEY, JSON.stringify(user));
    else sessionStorage.removeItem(MOCK_KEY);
  } catch {
    // Ignored: see readMockUser.
  }
}

async function authFetch(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(`/api/auth/${path}`, init);
  } catch {
    throw new AuthError("Can't reach the server. Check your connection and try again.");
  }
}

function postCredentials(path: string, creds: AuthCredentials): Promise<Response> {
  return authFetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(creds),
  });
}

async function readUser(res: Response): Promise<User> {
  return ((await res.json()) as { user: User }).user;
}

export async function login(creds: AuthCredentials): Promise<User> {
  if (MOCK_AUTH) {
    const user = { email: creds.email.trim().toLowerCase() };
    writeMockUser(user);
    return user;
  }
  const res = await postCredentials("login", creds);
  if (!res.ok) {
    const messages: Record<number, string> = {
      401: "Incorrect email or password.",
      403: "Couldn't verify you're human. Please complete the check and try again.",
    };
    throw new AuthError(messages[res.status] ?? "Couldn't sign you in. Please try again.");
  }
  return readUser(res);
}

// Asked once on page load to restore an existing session. Any failure, including
// being offline, simply means "not signed in", so this never throws.
export async function fetchSession(): Promise<User | null> {
  if (MOCK_AUTH) return readMockUser();
  try {
    const res = await fetch("/api/auth/me");
    return res.ok ? await readUser(res) : null;
  } catch {
    return null;
  }
}

// Signing out must always succeed locally: if the request fails the user still
// leaves the app, and the cookie expires on its own.
export async function logout(): Promise<void> {
  if (MOCK_AUTH) {
    writeMockUser(null);
    return;
  }
  try {
    await authFetch("logout", { method: "POST" });
  } catch {
    // Ignored: see above.
  }
}
