import React, { Suspense, lazy, useEffect, useState } from "react";
import { Menu, Moon, Play, Shield, Sun, X } from "lucide-react";
import { useTheme } from "./context/ThemeContext";
import { HomePage, type RouteId } from "./pages/HomePage";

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

const ROUTE_PATHS: Record<RouteId, string> = {
  home: "/",
  "how-it-works": "/how-it-works",
  examples: "/examples",
  studio: "/studio",
  research: "/research",
};

function pathToRoute(pathname: string): RouteId {
  const clean = pathname.replace(/\/+$/, "") || "/";
  if (clean === "/how-it-works") return "how-it-works";
  if (clean === "/examples" || clean === "/benchmarks") return "examples";
  if (clean === "/studio") return "studio";
  if (clean === "/research") return "research";
  return "home";
}

export const App: React.FC = () => {
  const { theme, toggleTheme } = useTheme();
  const [route, setRoute] = useState<RouteId>(() => pathToRoute(window.location.pathname));
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const onPop = () => setRoute(pathToRoute(window.location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigate = (target: RouteId) => {
    setRoute(target);
    setMobileOpen(false);
    const nextPath = ROUTE_PATHS[target];
    if (window.location.pathname !== nextPath) {
      window.history.pushState({}, "", nextPath);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const navLinks: Array<{ id: RouteId; label: string }> = [
    { id: "home", label: "Home" },
    { id: "how-it-works", label: "How It Works" },
    { id: "examples", label: "Examples" },
    { id: "research", label: "Research" },
  ];

  return (
    <div className="flex min-h-screen flex-col">
      {/* Clean Sticky Glass Navbar */}
      <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/85 backdrop-blur-md dark:border-borderc dark:bg-obsidian/85">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <button onClick={() => navigate("home")} className="flex items-center gap-2.5 text-left">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-sm">
              <Shield className="h-4 w-4" />
            </div>
            <span className="text-base font-extrabold tracking-tight text-slate-900 dark:text-white">
              Cali
            </span>
          </button>

          <nav className="hidden items-center gap-1 md:flex">
            {navLinks.map((item) => {
              const active = route === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => navigate(item.id)}
                  className={`rounded-lg px-3.5 py-1.5 text-sm font-medium transition ${
                    active
                      ? "bg-indigo-50 font-semibold text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-200"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-surface dark:hover:text-slate-100"
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </nav>

          <div className="flex items-center gap-2">
            <button
              onClick={toggleTheme}
              aria-label="Toggle Light/Dark theme"
              title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              className="rounded-lg border border-slate-200 bg-slate-50 p-2 text-slate-600 transition hover:border-indigo-400 hover:text-slate-900 dark:border-borderc dark:bg-surface dark:text-slate-300 dark:hover:text-white"
            >
              {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>

            <a
              href="https://github.com/Lazeeez/cali"
              target="_blank"
              rel="noreferrer"
              className="hidden rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:border-indigo-400 dark:border-borderc dark:bg-surface dark:text-slate-200 sm:inline-flex"
            >
              GitHub
            </a>

            <button
              onClick={() => navigate("studio")}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-500"
            >
              <Play className="h-3 w-3" /> Try Live Demo
            </button>

            <button
              onClick={() => setMobileOpen((v) => !v)}
              aria-label="Toggle menu"
              className="rounded-lg border border-slate-200 p-2 text-slate-600 dark:border-borderc dark:text-slate-300 md:hidden"
            >
              {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
          </div>
        </div>

        {mobileOpen && (
          <div className="border-t border-slate-200 bg-white px-4 py-3 dark:border-borderc dark:bg-surface md:hidden">
            <div className="flex flex-col gap-1">
              {navLinks.map((item) => (
                <button
                  key={item.id}
                  onClick={() => navigate(item.id)}
                  className={`rounded-lg px-3 py-2 text-left text-sm font-semibold ${
                    route === item.id
                      ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-200"
                      : "text-slate-700 dark:text-slate-300"
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>
        )}
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6">
        <Suspense
          fallback={
            <div className="flex h-48 items-center justify-center font-mono text-xs text-slate-400">
              Loading...
            </div>
          }
        >
          {route === "home" && <HomePage onNavigate={navigate} />}
          {route === "how-it-works" && <HowItWorksPage />}
          {route === "examples" && <BenchmarksPage />}
          {route === "studio" && <StudioPage />}
          {route === "research" && <ResearchPage />}
        </Suspense>
      </main>

      <footer className="border-t border-slate-200 bg-slate-50/80 dark:border-borderc dark:bg-surface/60">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 py-6 text-xs text-slate-500 dark:text-slate-400 sm:px-6">
          <div className="flex items-center gap-2">
            <Shield className="h-4 w-4 text-indigo-600 dark:text-indigo-400" />
            <strong className="text-slate-800 dark:text-slate-200">Cali</strong>
            <span>· Open-Source AI Model Migration Tester · Zero Backend</span>
          </div>
          <div className="flex items-center gap-5">
            <button onClick={() => navigate("how-it-works")} className="hover:text-indigo-600 dark:hover:text-indigo-300">
              How It Works
            </button>
            <button onClick={() => navigate("examples")} className="hover:text-indigo-600 dark:hover:text-indigo-300">
              Examples
            </button>
            <button onClick={() => navigate("research")} className="hover:text-indigo-600 dark:hover:text-indigo-300">
              Research
            </button>
            <a
              href="https://github.com/Lazeeez/cali"
              target="_blank"
              rel="noreferrer"
              className="hover:text-indigo-600 dark:hover:text-indigo-300"
            >
              GitHub
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
};

export default App;
