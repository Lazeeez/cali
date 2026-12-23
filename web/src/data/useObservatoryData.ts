import { useEffect, useState } from "react";
import type { ObservatoryData } from "../types";
import { parseLossless, type LosslessNode } from "../utils/losslessJson";

let cachedData: ObservatoryData | null = null;
let sampleSources: LosslessNode[] = [];
let inflight: Promise<ObservatoryData> | null = null;

export function loadObservatoryData(): Promise<ObservatoryData> {
  if (cachedData) return Promise.resolve(cachedData);
  if (!inflight) {
    inflight = import("./observatoryData.json?raw").then((mod) => {
      cachedData = JSON.parse(mod.default) as ObservatoryData;
      const root = parseLossless(mod.default);
      const samples = root instanceof Map ? root.get("sample_certificates") : null;
      sampleSources = Array.isArray(samples) ? samples : [];
      return cachedData;
    });
  }
  return inflight;
}

/** Sample certificates with number formatting intact, so their hashes can be checked. */
export function sampleCertificateSource(index: number): LosslessNode {
  return sampleSources[index] ?? null;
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
