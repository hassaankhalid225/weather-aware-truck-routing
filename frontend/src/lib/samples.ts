import type { Place } from './types'

/** Preset trips that show different weather situations. */
export const SAMPLE_TRIPS: { label: string; note: string; origin: Place; destination: Place }[] = [
  {
    label: 'Chicago → Denver',
    note: 'Plains crossing',
    origin: { label: 'Chicago, Illinois, United States', lat: 41.8781, lon: -87.6298 },
    destination: { label: 'Denver, Colorado, United States', lat: 39.7392, lon: -104.9903 },
  },
  {
    label: 'Dallas → Atlanta',
    note: 'Gulf storms',
    origin: { label: 'Dallas, Texas, United States', lat: 32.7767, lon: -96.797 },
    destination: { label: 'Atlanta, Georgia, United States', lat: 33.749, lon: -84.388 },
  },
  {
    label: 'Salt Lake City → Denver',
    note: 'Winter mountains',
    origin: { label: 'Salt Lake City, Utah, United States', lat: 40.7608, lon: -111.891 },
    destination: { label: 'Denver, Colorado, United States', lat: 39.7392, lon: -104.9903 },
  },
  {
    label: 'Milwaukee → Chicago',
    note: 'Short haul',
    origin: { label: 'Milwaukee, Wisconsin, United States', lat: 43.0389, lon: -87.9065 },
    destination: { label: 'Chicago, Illinois, United States', lat: 41.8781, lon: -87.6298 },
  },
]
