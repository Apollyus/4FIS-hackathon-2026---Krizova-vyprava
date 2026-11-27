// Balík d3-force-3d nemá vlastní typy; používá se jen v components/map/Network3D.tsx.
declare module 'd3-force-3d' {
  /* eslint-disable @typescript-eslint/no-explicit-any */
  export const forceSimulation: (nodes?: any[], dimensions?: number) => any
  export const forceLink: (links?: any[]) => any
  export const forceManyBody: () => any
  export const forceCenter: (x?: number, y?: number, z?: number) => any
  export const forceCollide: (radius?: any) => any
}
