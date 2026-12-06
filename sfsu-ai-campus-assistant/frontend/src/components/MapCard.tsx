import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import Button from "@mui/material/Button";
import OpenInNewRounded from "@mui/icons-material/OpenInNewRounded";
import PlaceRounded from "@mui/icons-material/PlaceRounded";
import Card from "@mui/material/Card";
import CardActions from "@mui/material/CardActions";
import Link from "@mui/material/Link";
import Typography from "@mui/material/Typography";
import { brand, radius } from "../theme";
import type { MapLocation, MapPoint } from "../types";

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

const PIN = {
  radius: 9,
  weight: 3,
  color: brand.purple,
  fillColor: brand.gold,
  fillOpacity: 1,
};
const METERS_PER_MILE = 1609.344;

function LeafletMap({ point, name }: { point: Point; name: string }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!ref.current) return;
    const center: L.LatLngTuple = [point.lat, point.lon];
    const map = L.map(ref.current, { scrollWheelZoom: false }).setView(center, ZOOM);
    L.tileLayer(TILES, { maxZoom: 19, attribution: ATTRIBUTION }).addTo(map);
    L.circleMarker(center, PIN).addTo(map).bindTooltip(name);
    return () => {
      map.remove();
    };
  }, [point.lat, point.lon, name]);

  return <div ref={ref} role="region" aria-label={`Map of ${name}`} style={frame} />;
}

// Two buildings joined by a straight line, zoomed to fit both.
function RouteMap({ points, name }: { points: MapPoint[]; name: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const key = points.map((p) => `${p.name}:${p.lat},${p.lon}`).join("|");

  useEffect(() => {
    if (!ref.current) return;
    const path: L.LatLngTuple[] = points.map((p) => [p.lat, p.lon]);
    const map = L.map(ref.current, { scrollWheelZoom: false });
    map.fitBounds(path, { padding: [36, 36], maxZoom: ZOOM });
    L.tileLayer(TILES, { maxZoom: 19, attribution: ATTRIBUTION }).addTo(map);
    L.polyline(path, { color: brand.purple, weight: 3, dashArray: "6 8" }).addTo(map);
    points.forEach((p, i) => {
      L.circleMarker(path[i], PIN).addTo(map).bindTooltip(p.name, { permanent: true });
    });
    return () => {
      map.remove();
    };
    // `key` stands in for `points`, which is a new array on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return <div ref={ref} role="region" aria-label={`Map of ${name}`} style={frame} />;
}

function distanceLabel(meters: number): string {
  const miles = meters / METERS_PER_MILE;
  if (meters >= 1000) {
    return `About ${(meters / 1000).toFixed(1)} km (${miles.toFixed(1)} mi) in a straight line`;
  }
  const rounded = Math.round(meters / 10) * 10;
  return `About ${rounded} m (${(meters / METERS_PER_MILE).toFixed(2)} mi) in a straight line`;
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
  const route = location.points && location.points.length >= 2 ? location.points : null;

  return (
    <Card variant="outlined" sx={{ borderRadius: `${radius.card}px` }}>
      {route ? (
        <RouteMap points={route} name={location.name} />
      ) : point ? (
        <LeafletMap point={point} name={location.name} />
      ) : (
        <Placeholder name={location.name} />
      )}
      <CardActions
        sx={{ flexWrap: "wrap", justifyContent: "space-between", gap: 1.5, px: 2, py: 1.5 }}
      >
        <div>
          <Typography sx={{ fontWeight: 600, display: "flex", alignItems: "center", gap: 0.5 }}>
            <PlaceRounded fontSize="small" color="primary" aria-hidden />
            {location.name}
          </Typography>
          {route && location.distanceMeters !== undefined && (
            <Typography variant="body2" color="text.secondary">
              {distanceLabel(location.distanceMeters)}
            </Typography>
          )}
          <Typography variant="caption" color="text.secondary" component="p">
            Map data and locations ©{" "}
            <Link
              href="https://www.openstreetmap.org/copyright"
              target="_blank"
              rel="noopener noreferrer"
              color="inherit"
            >
              OpenStreetMap contributors
            </Link>
            . Positions are approximate.
          </Typography>
        </div>
        <Button
          variant="outlined"
          endIcon={<OpenInNewRounded />}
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
