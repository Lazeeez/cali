import type { RouteId } from "./pages/HomePage";

export const ROUTE_PATHS: Record<RouteId, string> = {
  home: "/",
  "how-it-works": "/how-it-works",
  examples: "/examples",
  studio: "/studio",
  research: "/research",
};

export const PATH_ROUTES = new Map<string, RouteId>(
  Object.entries(ROUTE_PATHS).map(([id, path]) => [path, id as RouteId])
);
PATH_ROUTES.set("/benchmarks", "examples");
