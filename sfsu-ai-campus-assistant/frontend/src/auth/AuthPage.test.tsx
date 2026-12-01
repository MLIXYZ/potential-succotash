import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import {
  AuthError,
  fetchSession as realFetchSession,
  login as realLogin,
  logout as realLogout,
  signup as realSignup,
} from "../api";
import AppRoutes from "../routes";
import { AuthProvider } from "./AuthContext";

// Only the network-facing functions are replaced; AuthError stays real so the
// page can still tell an expected failure from a bug.
vi.mock("../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api")>()),
  fetchSession: vi.fn(),
  login: vi.fn(),
  signup: vi.fn(),
  logout: vi.fn(),
}));

const fetchSession = vi.mocked(realFetchSession);
const login = vi.mocked(realLogin);
const signup = vi.mocked(realSignup);
const logout = vi.mocked(realLogout);

// MemoryRouter stands in for the browser's address bar, so each test can start
// at a chosen URL.
function renderAt(path: string) {
  return render(
    <AuthProvider>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </AuthProvider>,
  );
}

const CHAT_HEADING = "Ask anything about SFSU";

// The labels carry a required-field asterisk, so match by prefix.
async function fillForm(email: string, password: string) {
  await userEvent.type(screen.getByLabelText(/^email/i), email);
  await userEvent.type(screen.getByLabelText(/^password/i), password);
}

describe("routing", () => {
  beforeEach(() => {
    fetchSession.mockResolvedValue(null);
    logout.mockResolvedValue(undefined);
  });

  it("shows the sign-in page at the home URL", async () => {
    renderAt("/");

    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("sends a signed-out visitor from /chat to the sign-in page", async () => {
    renderAt("/chat");

    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByText(CHAT_HEADING)).not.toBeInTheDocument();
  });

  it("sends unknown URLs to the sign-in page", async () => {
    renderAt("/nowhere");

    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("shows /chat to a signed-in user", async () => {
    fetchSession.mockResolvedValue({ email: "gator@sfsu.edu" });
    renderAt("/chat");

    expect(await screen.findByText(CHAT_HEADING)).toBeInTheDocument();
    expect(screen.getByText("gator@sfsu.edu")).toBeInTheDocument();
  });

  it("forwards a signed-in user from the home page to /chat", async () => {
    fetchSession.mockResolvedValue({ email: "gator@sfsu.edu" });
    renderAt("/");

    expect(await screen.findByText(CHAT_HEADING)).toBeInTheDocument();
  });
});

describe("sign-in page", () => {
  beforeEach(() => {
    fetchSession.mockResolvedValue(null);
    logout.mockResolvedValue(undefined);
  });

  it("signs in and lands on /chat", async () => {
    login.mockResolvedValue({ email: "gator@sfsu.edu" });
    renderAt("/");

    await screen.findByRole("button", { name: "Sign in" });
    await fillForm("gator@sfsu.edu", "hunter2hunter2");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText(CHAT_HEADING)).toBeInTheDocument();
    expect(login).toHaveBeenCalledWith({ email: "gator@sfsu.edu", password: "hunter2hunter2" });
  });

  it("shows the AuthError message and stays on the page when sign in fails", async () => {
    login.mockRejectedValue(new AuthError("Incorrect email or password."));
    renderAt("/");

    await screen.findByRole("button", { name: "Sign in" });
    await fillForm("gator@sfsu.edu", "wrongwrong");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
    expect(screen.queryByText(CHAT_HEADING)).not.toBeInTheDocument();
  });

  it("shows a generic message for unexpected errors", async () => {
    login.mockRejectedValue(new Error("boom"));
    renderAt("/");

    await screen.findByRole("button", { name: "Sign in" });
    await fillForm("gator@sfsu.edu", "whatever1");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Unexpected error");
  });

  it("switches to create-account mode, signs up and lands on /chat", async () => {
    signup.mockResolvedValue({ email: "new@sfsu.edu" });
    renderAt("/");

    await userEvent.click(await screen.findByRole("button", { name: "Create an account" }));
    expect(screen.getByText("8 to 72 characters.")).toBeInTheDocument();

    await fillForm("new@sfsu.edu", "longenough1");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText(CHAT_HEADING)).toBeInTheDocument();
    expect(signup).toHaveBeenCalledWith({ email: "new@sfsu.edu", password: "longenough1" });
    expect(login).not.toHaveBeenCalled();
  });

  it("returns to the sign-in page after signing out of /chat", async () => {
    fetchSession.mockResolvedValue({ email: "gator@sfsu.edu" });
    renderAt("/chat");

    await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(logout).toHaveBeenCalled();
  });
});
