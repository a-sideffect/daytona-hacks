// NextStep Map basemap: a quiet vector style over OpenFreeMap tiles (no API key needed).
// Only places, parks, water, roads and train lines are drawn, so the pins stand out.
(() => {
  const C = {
    land: "#f6f7f6",
    built: "#eff1ef",
    park: "#dcebdd",
    water: "#cfe0e8",
    road: "#ffffff",
    roadEdge: "#dfe3e1",
    rail: "#b9c2bf",
    text: "#5b6763",
    waterText: "#587988",
  };
  const FONT = ["Noto Sans Regular"];
  const width = (...stops) => ["interpolate", ["exponential", 1.5], ["zoom"], ...stops];
  const roads = (...classes) => ["match", ["get", "class"], classes, true, false];
  const line = (id, filter, color, lineWidth, extra = {}) => ({
    id,
    type: "line",
    source: "omt",
    "source-layer": "transportation",
    filter,
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": color, "line-width": lineWidth },
    ...extra,
  });
  const name = ["coalesce", ["get", "name:en"], ["get", "name:latin"], ["get", "name"]];
  const label = (id, layer, filter, size, color, extra = {}) => ({
    id,
    type: "symbol",
    source: "omt",
    "source-layer": layer,
    ...(filter ? { filter } : {}),
    layout: { "text-field": name, "text-font": FONT, "text-size": size, "text-max-width": 8, ...extra.layout },
    paint: { "text-color": color, "text-halo-color": "#ffffff", "text-halo-width": 1.4 },
    ...(extra.minzoom ? { minzoom: extra.minzoom } : {}),
  });

  window.NEXTSTEP_MAP_STYLE = {
    version: 8,
    glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    sources: { omt: { type: "vector", url: "https://tiles.openfreemap.org/planet" } },
    layers: [
      { id: "land", type: "background", paint: { "background-color": C.land } },
      { id: "built", type: "fill", source: "omt", "source-layer": "landuse", filter: ["==", ["get", "class"], "residential"], paint: { "fill-color": C.built } },
      { id: "wood", type: "fill", source: "omt", "source-layer": "landcover", filter: ["match", ["get", "class"], ["wood", "grass"], true, false], paint: { "fill-color": C.park, "fill-opacity": 0.8 } },
      { id: "park", type: "fill", source: "omt", "source-layer": "park", paint: { "fill-color": C.park } },
      { id: "water", type: "fill", source: "omt", "source-layer": "water", paint: { "fill-color": C.water } },
      { id: "waterway", type: "line", source: "omt", "source-layer": "waterway", paint: { "line-color": C.water, "line-width": width(11, 0.6, 16, 5) } },
      { id: "building", type: "fill", source: "omt", "source-layer": "building", minzoom: 14.5, paint: { "fill-color": "#e6e9e7" } },
      line("road-minor", roads("minor", "service"), C.road, width(12, 0.4, 14, 1.6, 17, 9), { minzoom: 12 }),
      line("road-main-edge", roads("primary", "secondary", "tertiary", "trunk"), C.roadEdge, width(10, 0.8, 14, 5, 17, 17)),
      line("road-main", roads("primary", "secondary", "tertiary", "trunk"), C.road, width(10, 0.3, 14, 3.6, 17, 14)),
      line("road-fast-edge", roads("motorway"), C.roadEdge, width(9, 1.6, 14, 7.5, 17, 21)),
      line("road-fast", roads("motorway"), C.road, width(9, 0.8, 14, 5.6, 17, 18)),
      line("rail", roads("transit", "rail"), C.rail, width(10, 0.8, 14, 1.6, 17, 2.5)),
      label("water-name", "water_name", null, 12, C.waterText),
      label("road-name", "transportation_name", roads("motorway", "trunk", "primary", "secondary", "tertiary", "minor"), 11, C.text, { minzoom: 14, layout: { "symbol-placement": "line" } }),
      label("area-name", "place", ["all", ["match", ["get", "class"], ["suburb", "quarter", "neighbourhood"], true, false], ["!", ["in", "Constituency", ["to-string", name]]]], ["interpolate", ["linear"], ["zoom"], 11, 11, 15, 14], C.text, { minzoom: 11 }),
      label("town-name", "place", ["match", ["get", "class"], ["town", "village"], true, false], ["interpolate", ["linear"], ["zoom"], 10, 11, 14, 15], C.text),
    ],
  };
})();
