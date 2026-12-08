import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import {
  AuthError,
  fetchSession as realFetchSession,
  login as realLogin,
  logout as realLogout,
} from "../api";
import AppRoutes from "../routes";
import { AuthProvider } from "./AuthContext";

// Only the network-facing functions are replaced; AuthError stays real so the
// page can still tell an expected failure from a bug.
vi.mock("../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api")>()),
  fetchSession: vi.fn(),
  login: vi.fn(),
  logout: vi.fn(),
}));

const fetchSession = vi.mocked(realFetchSession);
const login = vi.mocked(realLogin);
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

const CHAT_HEADING = "What would you like to know about SFSU?";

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

  it("shows the gator badge above the title, like the start screen", async () => {
    renderAt("/");

    await screen.findByRole("button", { name: "Sign in" });
    expect(screen.getByTestId("gator-badge")).toHaveAttribute("src", "/icon-192.png");
  });

  it("offers no way to create an account", async () => {
    renderAt("/");

    await screen.findByRole("button", { name: "Sign in" });
    expect(screen.queryByText(/create (an )?account/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/sign up/i)).not.toBeInTheDocument();
  });

  it("returns to the sign-in page after signing out of /chat", async () => {
    fetchSession.mockResolvedValue({ email: "gator@sfsu.edu" });
    renderAt("/chat");

    await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(logout).toHaveBeenCalled();
  });
});
