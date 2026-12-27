const LIB = "https://cdn.jsdelivr.net/npm/maplibre-gl@5.24.2/dist/maplibre-gl";
const HASH = { js: "sha384-X6kbdejl82fAIaiA17OIV7LfhWyT6rQvwuUjE6h1+vcrMM+DMjVkzy6lgHDrNksF", css: "sha384-uTttxo/aOKbdE5RlD/SPzSDoDmNvGlUYPjONi2MN/b7c9HPSvW07OIuyP7uL6jxK" };
const STYLE = "https://tiles.openfreemap.org/styles/positron"; // OpenStreetMap data, no key
const CITY = [[-74.26, 40.49], [-73.7, 40.92]];
const ORIGIN = mercator(-73.95, 40.72); // points are stored relative to this, to keep them exact when zoomed in

function mercator(lon, lat) {
  return [(lon + 180) / 360, 0.5 - Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)) / (2 * Math.PI)];
}

function add(tag, attributes) {
  return new Promise((resolve, reject) => {
    const el = Object.assign(document.createElement(tag), { crossOrigin: "anonymous", onload: resolve, onerror: reject }, attributes);
    document.head.append(el);
  });
}

function library() {
  window.nycMapLibrary ??= Promise.all([
    add("script", { src: LIB + ".js", integrity: HASH.js }),
    add("link", { rel: "stylesheet", href: LIB + ".css", integrity: HASH.css }),
  ]);
  return window.nycMapLibrary;
}

// The points come from the page as: count, then longitude and latitude pairs, then one status byte each.
function unpack(bytes) {
  const buffer = bytes.slice().buffer, n = new Uint32Array(buffer, 0, 1)[0];
  const lonlat = new Float32Array(buffer, 4, 2 * n), status = new Uint8Array(buffer, 4 + 8 * n, n);
  const xy = new Float32Array(2 * n);
  for (let i = 0; i < n; i++) {
    const [x, y] = mercator(lonlat[2 * i], lonlat[2 * i + 1]);
    xy[2 * i] = x - ORIGIN[0];
    xy[2 * i + 1] = y - ORIGIN[1];
  }
  return { n, xy, status };
}

const radius = (zoom) => Math.min(9, Math.max(0.9, 1.1 * 2 ** ((zoom - 11.5) * 0.55)));

function layer(points) {
  let program, vao, at;
  return {
    id: "buildings", type: "custom", renderingMode: "2d",
    onAdd(map, gl) {
      this.map = map;
      const shader = (type, source) => {
        const s = gl.createShader(type);
        gl.shaderSource(s, source);
        gl.compileShader(s);
        gl.attachShader(program, s);
      };
      program = gl.createProgram();
      shader(gl.VERTEX_SHADER, `#version 300 es
        in vec2 xy; in float status; uniform mat4 matrix; uniform float size; out vec3 color;
        void main() {
          gl_Position = matrix * vec4(xy, 0.0, 1.0);
          gl_PointSize = size;
          color = status > 1.5 ? vec3(0.70, 0.15, 0.12) : status > 0.5 ? vec3(0.87, 0.53, 0.0) : vec3(0.47, 0.56, 0.52);
        }`);
      shader(gl.FRAGMENT_SHADER, `#version 300 es
        precision highp float; in vec3 color; uniform float size; out vec4 shown;
        void main() {
          float d = length(gl_PointCoord - 0.5) * size;
          float inside = size < 3.0 ? 0.85 : 0.9 * (1.0 - smoothstep(size * 0.5 - 1.0, size * 0.5, d));
          shown = vec4(color * inside, inside);
        }`);
      gl.linkProgram(program);
      if (!gl.getProgramParameter(program, gl.LINK_STATUS)) console.error("Map dots:", gl.getProgramInfoLog(program));
      at = { matrix: gl.getUniformLocation(program, "matrix"), size: gl.getUniformLocation(program, "size") };
      vao = gl.createVertexArray();
      gl.bindVertexArray(vao);
      for (const [name, data, width, type] of [["xy", points.xy, 2, gl.FLOAT], ["status", points.status, 1, gl.UNSIGNED_BYTE]]) {
        const place = gl.getAttribLocation(program, name);
        gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
        gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
        gl.enableVertexAttribArray(place);
        gl.vertexAttribPointer(place, width, type, false, 0, 0);
      }
      gl.bindVertexArray(null);
    },
    render(gl, { defaultProjectionData }) {
      const m = Array.from(defaultProjectionData.mainMatrix);
      for (let r = 0; r < 4; r++) m[12 + r] += m[r] * ORIGIN[0] + m[4 + r] * ORIGIN[1];
      gl.useProgram(program);
      gl.bindVertexArray(vao);
      gl.uniformMatrix4fv(at.matrix, false, m);
      gl.uniform1f(at.size, 2 * radius(this.map.getZoom()) * devicePixelRatio);
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.disable(gl.DEPTH_TEST);
      gl.drawArrays(gl.POINTS, 0, points.n);
      gl.bindVertexArray(null);
    },
  };
}

// The closest building to a click, if it is within reach of a finger or the pointer.
function closest(map, points, { lngLat }, reach) {
  const [x, y] = mercator(lngLat.lng, lngLat.lat), px = x - ORIGIN[0], py = y - ORIGIN[1];
  let best = -1, least = (reach / (512 * 2 ** map.getZoom())) ** 2;
  for (let i = 0; i < points.n; i++) {
    const dx = points.xy[2 * i] - px, dy = points.xy[2 * i + 1] - py, d = dx * dx + dy * dy;
    if (d <= least) { least = d; best = i; }
  }
  return best;
}

const lnglat = (points, i) => new maplibregl.MercatorCoordinate(points.xy[2 * i] + ORIGIN[0], points.xy[2 * i + 1] + ORIGIN[1]).toLngLat();

function mark(box, i, fly) {
  box.pin?.remove();
  if (i === null || i === undefined) return;
  const spot = lnglat(box.points, i);
  box.pin = new maplibregl.Marker({ color: "#006341" }).setLngLat(spot).addTo(box.map);
  if (fly) box.map.jumpTo({ center: spot, zoom: Math.max(box.map.getZoom(), 16) });
}

export default function ({ data, parentElement, setTriggerValue }) {
  const box = parentElement.querySelector(".map");
  box.send = (i) => setTriggerValue("picked", i);
  if (box.started) {
    if (box.map && data.selected !== box.selected) mark(box, data.selected, true);
    box.selected = data.selected;
    return;
  }
  box.started = true;
  box.selected = data.selected;
  // Whichever of the two components starts first makes the promise.
  if (!window.nycPoints) { const p = window.nycPoints = {}; p.promise = new Promise((done) => { p.resolve = done; }); }
  Promise.all([library(), window.nycPoints.promise]).then(([, bytes]) => {
    const points = (box.points = unpack(bytes));
    const map = (box.map = new maplibregl.Map({
      container: box, style: STYLE, bounds: CITY, minZoom: 8, maxZoom: 18.5,
      maxBounds: [[-75.4, 39.9], [-72.6, 41.5]], dragRotate: false, pitchWithRotate: false, touchPitch: false,
    }));
    map.touchZoomRotate.disableRotation();
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    // Once the style is there: "load" also waits for every street tile, and the dots should not depend on those.
    map.once("style.load", () => { map.addLayer(layer(points)); box.dataset.ready = Math.round(performance.now()); });
    const reach = () => radius(map.getZoom()) + (matchMedia("(pointer: coarse)").matches ? 14 : 5);
    map.on("click", (e) => {
      const i = closest(map, points, e, reach());
      if (i < 0) return;
      box.selected = i;
      mark(box, i, false);
      box.send(i);
    });
    map.on("mousemove", (e) => { map.getCanvas().style.cursor = closest(map, points, e, reach()) < 0 ? "" : "pointer"; });
    // The box may get its final size only now, so fit the city again unless a building is already chosen.
    map.once("style.load", () => { map.resize(); if (box.selected === null) map.fitBounds(CITY, { animate: false }); });
    if (box.selected !== null) mark(box, box.selected, true);
  }).catch((error) => {
    console.error(error);
    box.textContent = "The map could not load. You can still look up an address above.";
  });
}
