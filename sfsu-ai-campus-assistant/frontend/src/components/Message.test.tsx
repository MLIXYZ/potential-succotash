import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Message from "./Message";
import type { ChatMessage } from "../types";

const leaflet = vi.hoisted(() => {
  // Return values go in vi.fn(impl), not mockReturnValue: restoreMocks
  // (vite.config.ts) wipes mockReturnValue after each test but keeps impl.
  const layer: Record<string, unknown> = { bindTooltip: vi.fn() };
  layer.addTo = vi.fn(() => layer);
  const map: Record<string, unknown> = { remove: vi.fn() };
  map.setView = vi.fn(() => map);
  map.fitBounds = vi.fn(() => map);
  return {
    map,
    L: {
      map: vi.fn(() => map),
      tileLayer: vi.fn(() => layer),
      circleMarker: vi.fn(() => layer),
      polyline: vi.fn(() => layer),
    },
  };
});
vi.mock("leaflet", () => ({ default: leaflet.L }));

describe("Message", () => {
  it("renders a user bubble without sources", () => {
    render(<Message message={{ role: "user", text: "hello" }} />);
    expect(screen.getByText("hello")).toBeInTheDocument();
    expect(screen.queryByText("Sources")).not.toBeInTheDocument();
  });

  it("links only http(s) sources", () => {
    const message: ChatMessage = {
      role: "assistant",
      text: "Answer",
      sources: [
        { title: "Library", url: "https://library.sfsu.edu/" },
        { title: "Evil", url: "javascript:alert(1)" },
      ],
    };
    render(<Message message={message} />);

    const link = screen.getByRole("link", { name: "Library" });
    expect(link).toHaveAttribute("href", "https://library.sfsu.edu/");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.queryByText("Evil")).not.toBeInTheDocument();
  });

  it("hides the sources row when nothing is linkable", () => {
    const message: ChatMessage = {
      role: "assistant",
      text: "Answer",
      sources: [{ title: "Evil", url: "javascript:alert(1)" }],
    };
    render(<Message message={message} />);
    expect(screen.queryByText("Sources")).not.toBeInTheDocument();
  });

  it("folds the lookups away until asked, then lists and links them", async () => {
    const message: ChatMessage = {
      role: "assistant",
      text: "Arno Puder is the chair.",
      steps: [
        { label: "Searching sfsu.edu for “cs chair”", url: null, ok: false },
        {
          label: "Reading www.sfsu.edu/departments/computer-science",
          url: "https://www.sfsu.edu/departments/computer-science",
          ok: true,
        },
        { label: "Reading evil", url: "javascript:alert(1)", ok: true },
      ],
    };
    render(<Message message={message} />);

    const toggle = screen.getByRole("button", { name: /Used 3 lookups/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText(/Reading www.sfsu.edu/)).not.toBeInTheDocument();

    await userEvent.click(toggle);

    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByRole("link", { name: "Reading www.sfsu.edu/departments/computer-science" }),
    ).toHaveAttribute("href", "https://www.sfsu.edu/departments/computer-science");
    expect(screen.getByText(/Searching sfsu.edu for “cs chair”/)).toHaveTextContent(
      "nothing usable came back",
    );
    expect(screen.queryByRole("link", { name: "Reading evil" })).not.toBeInTheDocument();
  });

  it("shows how long the answer took and opens into each step's time", async () => {
    const message: ChatMessage = {
      role: "assistant",
      text: "Arno Puder is the chair.",
      timings: {
        totalMs: 4230,
        serverMs: 4000,
        stages: [
          { label: "Searching the SFSU database", kind: "rag", ms: 310 },
          { label: "Choosing what to look up", kind: "model", ms: 1200 },
          { label: "Reading www.sfsu.edu/departments/cs", kind: "browser", ms: 1500 },
          { label: "Writing the answer", kind: "model", ms: 990 },
        ],
      },
    };
    render(<Message message={message} />);

    const toggle = screen.getByRole("button", { name: /Took 4.2 s/ });
    expect(screen.queryByText("Searching the SFSU database")).not.toBeInTheDocument();

    await userEvent.click(toggle);

    expect(screen.getByText("Searching the SFSU database")).toBeInTheDocument();
    expect(screen.getByText("310 ms")).toBeInTheDocument();
    expect(screen.getByText("1.5 s")).toBeInTheDocument();
    expect(screen.getByText(/headless browser/)).toBeInTheDocument();
    expect(screen.getByText(/Network and display: 230 ms/)).toBeInTheDocument();
  });

  it("shows no lookup toggle when nothing was looked up", () => {
    render(<Message message={{ role: "assistant", text: "Hi" }} />);
    expect(screen.queryByRole("button", { name: /Used/ })).not.toBeInTheDocument();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows a map card when a location is present", async () => {
    const fetchMock = vi.fn(
      async () => new Response(JSON.stringify([{ lat: "37.7214", lon: "-122.4781" }])),
    );
    vi.stubGlobal("fetch", fetchMock);
    const message: ChatMessage = {
      role: "assistant",
      text: "It's here",
      location: { name: "J. Paul Leonard Library" },
    };
    render(<Message message={message} />);

    expect(screen.getByRole("link", { name: "Open in OpenStreetMap" })).toHaveAttribute(
      "href",
      "https://www.openstreetmap.org/search?query=J.%20Paul%20Leonard%20Library",
    );
    expect(
      await screen.findByRole("region", { name: "Map of J. Paul Leonard Library" }),
    ).toBeInTheDocument();
    expect(leaflet.map.setView).toHaveBeenCalledWith([37.7214, -122.4781], 17);
    expect(fetchMock).toHaveBeenCalledOnce();
  });

  it("uses stored coordinates without looking the place up", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const message: ChatMessage = {
      role: "assistant",
      text: "It's here",
      location: { name: "Burk Hall", lat: 37.7229, lon: -122.47961 },
    };
    render(<Message message={message} />);

    expect(await screen.findByRole("region", { name: "Map of Burk Hall" })).toBeInTheDocument();
    expect(leaflet.map.setView).toHaveBeenCalledWith([37.7229, -122.47961], 17);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("joins two buildings with a line for a distance question", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const library = { name: "Library", lat: 37.7213821, lon: -122.4781507 };
    const mwc = { name: "Mashouf Wellness Center", lat: 37.7228244, lon: -122.4844303 };
    const message: ChatMessage = {
      role: "assistant",
      text: "About 580 m apart",
      location: {
        name: "Library to Mashouf Wellness Center",
        lat: library.lat,
        lon: library.lon,
        points: [library, mwc],
        distanceMeters: 576,
      },
    };
    render(<Message message={message} />);

    expect(
      await screen.findByRole("region", { name: "Map of Library to Mashouf Wellness Center" }),
    ).toBeInTheDocument();
    const path = [
      [library.lat, library.lon],
      [mwc.lat, mwc.lon],
    ];
    expect(leaflet.map.fitBounds).toHaveBeenCalledWith(path, expect.anything());
    expect(leaflet.L.polyline).toHaveBeenCalledWith(path, expect.anything());
    expect(leaflet.L.circleMarker).toHaveBeenCalledTimes(2);
    expect(screen.getByText("About 580 m (0.36 mi) in a straight line")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
