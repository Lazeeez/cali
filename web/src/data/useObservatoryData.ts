import { useEffect, useState } from "react";
import type { ObservatoryData } from "../types";

let cachedData: ObservatoryData | null = null;
let inflight: Promise<ObservatoryData> | null = null;

export function loadObservatoryData(): Promise<ObservatoryData> {
  if (cachedData) return Promise.resolve(cachedData);
  if (!inflight) {
    inflight = import("./observatoryData.json").then((mod) => {
      cachedData = mod.default as unknown as ObservatoryData;
      return cachedData;
    });
  }
  return inflight;
}

export function useObservatoryData(): ObservatoryData | null {
  const [data, setData] = useState<ObservatoryData | null>(cachedData);

  useEffect(() => {
    if (cachedData) {
      setData(cachedData);
      return;
    }
    let mounted = true;
    loadObservatoryData().then((loaded) => {
      if (mounted) setData(loaded);
    });
    return () => {
      mounted = false;
    };
  }, []);

  return data;
}
