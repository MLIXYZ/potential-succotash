import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import Button from "@mui/material/Button";
import Card from "@mui/material/Card";
import CardActions from "@mui/material/CardActions";
import Typography from "@mui/material/Typography";
import { brand } from "../theme";
import type { MapLocation } from "../types";

// Shown only when the backend sends `location: { name, mapQuery }`.

// isolation keeps Leaflet's internal z-indexes (400-1000) inside the card, so
// the map can't paint over the sticky composer when it scrolls under it.
const frame: CSSProperties = {
  display: "block",
  width: "100%",
  height: 220,
  border: 0,
  isolation: "isolate",
};

const NOMINATIM = "https://nominatim.openstreetmap.org/search";
const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
const ZOOM = 17;

interface Point {
  lat: number;
  lon: number;
}

const cache = new Map<string, Promise<Point | null>>();

function geocode(query: string): Promise<Point | null> {
  let found = cache.get(query);
  if (!found) {
    const url = `${NOMINATIM}?format=jsonv2&limit=1&q=${encodeURIComponent(query)}`;
    found = fetch(url, { headers: { Accept: "application/json" } })
      .then((res) => (res.ok ? res.json() : []))
      .then((hits: { lat: string; lon: string }[]) =>
        hits.length ? { lat: Number(hits[0].lat), lon: Number(hits[0].lon) } : null,
      )
      .catch(() => {
        cache.delete(query);
        return null;
      });
    cache.set(query, found);
  }
  return found;
}

function LeafletMap({ point, name }: { point: Point; name: string }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!ref.current) return;
    const center: L.LatLngTuple = [point.lat, point.lon];
    const map = L.map(ref.current, { scrollWheelZoom: false }).setView(center, ZOOM);
    L.tileLayer(TILES, { maxZoom: 19, attribution: ATTRIBUTION }).addTo(map);
    L.circleMarker(center, {
      radius: 9,
      weight: 3,
      color: brand.purple,
      fillColor: brand.gold,
      fillOpacity: 1,
    })
      .addTo(map)
      .bindTooltip(name);
    return () => {
      map.remove();
    };
  }, [point.lat, point.lon, name]);

  return <div ref={ref} role="region" aria-label={`Map of ${name}`} style={frame} />;
}

function Placeholder({ name }: { name: string }) {
  return (
    <svg
      viewBox="0 0 600 220"
      role="img"
      aria-label={`Map placeholder showing a pin for ${name}`}
      preserveAspectRatio="xMidYMid slice"
      style={frame}
    >
      <rect width="600" height="220" fill={brand.fog} />
      <rect x="40" y="30" width="150" height="70" fill={brand.sunlight} />
      <rect x="230" y="30" width="120" height="70" fill={brand.sunlight} />
      <rect x="390" y="30" width="170" height="70" fill={brand.sunlight} />
      <rect x="40" y="140" width="210" height="60" fill={brand.sunlight} />
      <rect x="290" y="140" width="270" height="60" fill={brand.sunlight} />
      <rect x="0" y="108" width="600" height="24" fill="#FFFFFF" />
      <rect x="196" y="0" width="28" height="220" fill="#FFFFFF" />
      <path
        d="M300 58c-9 0-16 7-16 16 0 12 16 28 16 28s16-16 16-28c0-9-7-16-16-16z"
        fill={brand.purple}
      />
      <circle cx="300" cy="74" r="6" fill={brand.gold} />
    </svg>
  );
}

export default function MapCard({ location }: { location: MapLocation }) {
  const query = location.mapQuery || location.name;
  const { lat, lon } = location;
  const hasCoordinates = lat !== undefined && lon !== undefined;
  const [found, setFound] = useState<Point | null>(null);

  useEffect(() => {
    if (hasCoordinates) return;
    let current = true;
    setFound(null);
    geocode(query).then((p) => {
      if (current) setFound(p);
    });
    return () => {
      current = false;
    };
  }, [query, hasCoordinates]);

  const point = hasCoordinates ? { lat, lon } : found;

  return (
    <Card variant="outlined" sx={{ borderRadius: 4 }}>
      {point ? (
        <LeafletMap point={point} name={location.name} />
      ) : (
        <Placeholder name={location.name} />
      )}
      <CardActions
        sx={{ flexWrap: "wrap", justifyContent: "space-between", gap: 1.5, px: 2, py: 1.5 }}
      >
        <Typography sx={{ fontWeight: 600 }}>{location.name}</Typography>
        <Button
          variant="outlined"
          href={`https://www.openstreetmap.org/search?query=${encodeURIComponent(query)}`}
          target="_blank"
          rel="noopener noreferrer"
        >
          Open in OpenStreetMap
        </Button>
      </CardActions>
    </Card>
  );
}
