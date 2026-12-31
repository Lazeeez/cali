import React, { Suspense, lazy, useEffect, useState } from "react";
import { ArrowUpRight, Menu, Moon, Play, Sun, X } from "lucide-react";
import { useTheme } from "./context/ThemeContext";
import { HomePage, type RouteId } from "./pages/HomePage";
import { PATH_ROUTES, ROUTE_PATHS } from "./routes";

const HowItWorksPage = lazy(() =>
  import("./pages/HowItWorksPage").then((m) => ({ default: m.HowItWorksPage }))
);
const BenchmarksPage = lazy(() =>
  import("./pages/BenchmarksPage").then((m) => ({ default: m.BenchmarksPage }))
);
const StudioPage = lazy(() =>
  import("./pages/StudioPage").then((m) => ({ default: m.StudioPage }))
);
const ResearchPage = lazy(() =>
  import("./pages/ResearchPage").then((m) => ({ default: m.ResearchPage }))
);

const BASE_PREFIX = (import.meta.env.BASE_URL || "/").replace(/\/+$/, "");

function pathToRoute(pathname: string): RouteId {
  let clean = pathname;
  if (BASE_PREFIX && clean.startsWith(BASE_PREFIX)) {
    clean = clean.slice(BASE_PREFIX.length) || "/";
  }
  clean = clean.replace(/\/+$/, "") || "/";
  return PATH_ROUTES.get(clean) ?? "home";
}

function routeToFullPath(target: RouteId): string {
  const rel = ROUTE_PATHS[target];
  if (!BASE_PREFIX) return rel;
  return rel === "/" ? `${BASE_PREFIX}/` : `${BASE_PREFIX}${rel}`;
}

const CaliMark: React.FC<{ className?: string }> = ({ className = "h-7 w-7" }) => (
  <svg viewBox="0 0 64 64" fill="none" className={className} aria-hidden="true">
    <rect width="64" height="64" rx="16" className="fill-zinc-950 dark:fill-white" />
    <path
      d="M32 11L49 18.5V33C49 43.6 41.8 51.8 32 55C22.2 51.8 15 43.6 15 33V18.5L32 11Z"
      className="fill-blue-500/20 stroke-blue-400 dark:fill-blue-600/15 dark:stroke-blue-600"
      strokeWidth="2.8"
    />
    <path
      d="M38.5 25C36.8 23 34.6 21.8 32 21.8C26.9 21.8 23.2 26 23.2 31.8C23.2 37.6 26.9 41.8 32 41.8C34.6 41.8 36.8 40.6 38.5 38.6"
      className="stroke-white dark:stroke-zinc-950"
      strokeWidth="3.2"
      strokeLinecap="round"
    />
  </svg>
);

export const App: React.FC = () => {
  const { theme, toggleTheme } = useTheme();
  const [route, setRoute] = useState<RouteId>(() => pathToRoute(window.location.pathname));
  const [mobileOpen, setMobileOpen] = useState(false);
  const [studioLaunch, setStudioLaunch] = useState<{
    mode: "live" | "certificate";
    sampleIndex: number;
  }>({ mode: "live", sampleIndex: 0 });

  useEffect(() => {
    const onPop = () => setRoute(pathToRoute(window.location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigate = (target: RouteId) => {
    if (target === "studio") {
      setStudioLaunch({ mode: "live", sampleIndex: 0 });
    }
    setRoute(target);
    setMobileOpen(false);
    const nextPath = routeToFullPath(target);
    if (window.location.pathname !== nextPath) {
      window.history.pushState({}, "", nextPath);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const openSampleInStudio = (sampleIndex: number) => {
    setStudioLaunch({ mode: "certificate", sampleIndex });
    setRoute("studio");
    setMobileOpen(false);
    const nextPath = routeToFullPath("studio");
    if (window.location.pathname !== nextPath) {
      window.history.pushState({}, "", nextPath);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const navLinks: Array<{ id: RouteId; label: string }> = [
    { id: "home", label: "Overview" },
    { id: "how-it-works", label: "How It Works" },
    { id: "examples", label: "Examples" },
    { id: "research", label: "Research" },
  ];

  return (
    <div className="flex min-h-screen flex-col">
      {/* Refined Sticky Header */}
      <header className="sticky top-0 z-40 border-b border-zinc-200/70 bg-white/80 backdrop-blur-xl dark:border-zinc-800/80 dark:bg-obsidian/80">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <button
            onClick={() => navigate("home")}
            className="group flex items-center gap-2.5 text-left focus:outline-none"
          >
            <CaliMark className="h-8 w-8 transition-transform duration-200 group-hover:scale-105" />
            <div className="flex items-baseline gap-2">
              <span className="font-display text-lg font-extrabold tracking-tight text-zinc-950 dark:text-white">
                Cali
              </span>
              <span className="hidden rounded-full border border-zinc-200 bg-zinc-100 px-2 py-0.5 font-mono text-[10px] font-medium text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400 sm:inline">
                v0.2
              </span>
            </div>
          </button>

          {/* Centered Pill Navigation */}
          <nav
            aria-label="Primary"
            className="hidden items-center gap-0.5 rounded-full border border-zinc-200/90 bg-zinc-100/70 p-1 dark:border-zinc-800 dark:bg-zinc-900/70 md:flex"
          >
            {navLinks.map((item) => {
              const active = route === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => navigate(item.id)}
                  className={`whitespace-nowrap rounded-full px-3.5 py-1.5 text-xs font-semibold transition-all duration-150 lg:px-4 ${
                    active
                      ? "bg-white text-zinc-950 shadow-sm dark:bg-zinc-800 dark:text-white"
                      : "text-zinc-600 hover:text-zinc-950 dark:text-zinc-400 dark:hover:text-zinc-100"
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </nav>

          {/* Right Action Cluster */}
          <div className="flex items-center gap-2">
            <a
              href="https://github.com/Lazeeez/cali"
              target="_blank"
              rel="noreferrer"
              className="hidden items-center gap-1 rounded-xl border border-zinc-200 bg-white px-3 py-1.5 text-xs font-semibold text-zinc-700 transition hover:border-zinc-300 hover:text-zinc-950 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-zinc-700 dark:hover:text-white sm:inline-flex"
            >
              GitHub <ArrowUpRight className="h-3.5 w-3.5 text-zinc-400" />
            </a>

            <button
              onClick={toggleTheme}
              aria-label="Toggle color theme"
              title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              className="flex h-8 w-8 items-center justify-center rounded-xl border border-zinc-200 bg-white text-zinc-600 transition hover:border-zinc-300 hover:text-zinc-950 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300 dark:hover:border-zinc-700 dark:hover:text-white"
            >
              {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            </button>

            <button
              onClick={() => navigate("studio")}
              className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold shadow-sm transition-all duration-150 active:scale-[0.98] ${
                route === "studio"
                  ? "bg-blue-600 text-white hover:bg-blue-500"
                  : "bg-zinc-950 text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200"
              }`}
            >
              <Play className="h-3 w-3 fill-current" /> Studio
            </button>

            <button
              onClick={() => setMobileOpen((v) => !v)}
              aria-label="Toggle menu"
              className="flex h-8 w-8 items-center justify-center rounded-xl border border-zinc-200 text-zinc-700 dark:border-zinc-800 dark:text-zinc-300 md:hidden"
            >
              {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
          </div>
        </div>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="border-t border-zinc-200 bg-white px-4 py-3 dark:border-zinc-800 dark:bg-surface md:hidden">
            <div className="flex flex-col gap-1">
              {navLinks.map((item) => (
                <button
                  key={item.id}
                  onClick={() => navigate(item.id)}
                  className={`rounded-xl px-3.5 py-2.5 text-left text-sm font-semibold transition ${
                    route === item.id
                      ? "bg-zinc-100 text-zinc-950 dark:bg-zinc-800 dark:text-white"
                      : "text-zinc-600 hover:bg-zinc-50 dark:text-zinc-400 dark:hover:bg-zinc-900"
                  }`}
                >
                  {item.label}
                </button>
              ))}
              <a
                href="https://github.com/Lazeeez/cali"
                target="_blank"
                rel="noreferrer"
                className="mt-1 flex items-center justify-between rounded-xl border border-zinc-200 px-3.5 py-2.5 text-sm font-semibold text-zinc-700 dark:border-zinc-800 dark:text-zinc-300"
              >
                GitHub Repository <ArrowUpRight className="h-4 w-4 text-zinc-400" />
              </a>
            </div>
          </div>
        )}
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 sm:px-6 sm:py-12">
        <Suspense
          fallback={
            <div className="flex h-64 flex-col items-center justify-center gap-3">
              <div className="h-6 w-6 animate-spin rounded-full border-2 border-zinc-300 border-t-zinc-900 dark:border-zinc-700 dark:border-t-white" />
              <span className="font-mono text-xs text-zinc-400">Loading workspace...</span>
            </div>
          }
        >
          {route === "home" && <HomePage onNavigate={navigate} />}
          {route === "how-it-works" && <HowItWorksPage onNavigate={navigate} />}
          {route === "examples" && <BenchmarksPage onOpenInStudio={openSampleInStudio} />}
          {route === "studio" && (
            <StudioPage
              initialMode={studioLaunch.mode}
              initialSampleIndex={studioLaunch.sampleIndex}
            />
          )}
          {route === "research" && <ResearchPage />}
        </Suspense>
      </main>

      {/* Product-Grade Multi-Column Footer */}
      <footer className="border-t border-zinc-200/80 bg-white/70 dark:border-zinc-800/80 dark:bg-surface/60">
        <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
          <div className="grid grid-cols-1 gap-8 md:grid-cols-12">
            <div className="space-y-3 md:col-span-5">
              <div className="flex items-center gap-2.5">
                <CaliMark className="h-7 w-7" />
                <span className="font-display text-base font-extrabold tracking-tight text-zinc-950 dark:text-white">
                  Cali
                </span>
              </div>
              <p className="max-w-sm text-xs leading-relaxed text-zinc-500 dark:text-zinc-400">
                Open-source differential migration tester for tool-calling AI agents. Built for
                zero-backend privacy, statistical rigor, and instant CI gating.
              </p>
              <div className="inline-flex items-center gap-2 rounded-full border border-zinc-200 bg-zinc-50 px-2.5 py-1 font-mono text-[11px] text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-400">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                MIT Licensed · Zero Telemetry
              </div>
            </div>

            <div className="space-y-2.5 md:col-span-2 md:col-start-7">
              <div className="text-xs font-semibold text-zinc-950 dark:text-white">Product</div>
              <ul className="space-y-2 text-xs text-zinc-500 dark:text-zinc-400">
                <li>
                  <button onClick={() => navigate("studio")} className="hover:text-zinc-950 dark:hover:text-white">
                    Live Studio
                  </button>
                </li>
                <li>
                  <button
                    onClick={() => navigate("how-it-works")}
                    className="hover:text-zinc-950 dark:hover:text-white"
                  >
                    How It Works
                  </button>
                </li>
                <li>
                  <button onClick={() => navigate("examples")} className="hover:text-zinc-950 dark:hover:text-white">
                    Real Bug Gallery
                  </button>
                </li>
              </ul>
            </div>

            <div className="space-y-2.5 md:col-span-2">
              <div className="text-xs font-semibold text-zinc-950 dark:text-white">Research</div>
              <ul className="space-y-2 text-xs text-zinc-500 dark:text-zinc-400">
                <li>
                  <button onClick={() => navigate("research")} className="hover:text-zinc-950 dark:hover:text-white">
                    MigBench-v1 Paper
                  </button>
                </li>
                <li>
                  <button onClick={() => navigate("examples")} className="hover:text-zinc-950 dark:hover:text-white">
                    40 Enterprise Domains
                  </button>
                </li>
                <li>
                  <button onClick={() => navigate("research")} className="hover:text-zinc-950 dark:hover:text-white">
                    Statistical Guarantees
                  </button>
                </li>
              </ul>
            </div>

            <div className="space-y-2.5 md:col-span-2">
              <div className="text-xs font-semibold text-zinc-950 dark:text-white">Developers</div>
              <ul className="space-y-2 text-xs text-zinc-500 dark:text-zinc-400">
                <li>
                  <a
                    href="https://github.com/Lazeeez/cali"
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 hover:text-zinc-950 dark:hover:text-white"
                  >
                    GitHub <ArrowUpRight className="h-3 w-3" />
                  </a>
                </li>
                <li>
                  <a
                    href="https://github.com/Lazeeez/cali/issues"
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 hover:text-zinc-950 dark:hover:text-white"
                  >
                    Report Issue <ArrowUpRight className="h-3 w-3" />
                  </a>
                </li>
                <li>
                  <a
                    href="https://github.com/Lazeeez/cali/blob/main/action.yml"
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1 hover:text-zinc-950 dark:hover:text-white"
                  >
                    GitHub Action <ArrowUpRight className="h-3 w-3" />
                  </a>
                </li>
              </ul>
            </div>
          </div>

          <div className="mt-10 flex flex-wrap items-center justify-between gap-2 border-t border-zinc-200/70 pt-6 text-[11px] text-zinc-400 dark:border-zinc-800/80 dark:text-zinc-500">
            <span>© {new Date().getFullYear()} Cali · Differential Verification for Tool-Calling Agents</span>
            <span className="font-mono">20 Providers · 50+ Models · BH-FDR α=0.05 · .calidiff.json</span>
          </div>
        </div>
      </footer>
    </div>
  );
};

export default App;
