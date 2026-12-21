import { useEffect, useRef } from "react";

type RGB = [number, number, number];

type Palette3D = {
  accent: RGB;
  accentBright: RGB;
  info: RGB;
  base: RGB;
  ink: RGB;
  lightMode: boolean;
};

type Vec3 = [number, number, number];

function parseCssColor(raw: string, fallback: RGB): RGB {
  const s = raw.trim();
  if (s.startsWith("#")) {
    const hex = s.slice(1);
    if (hex.length === 3) {
      return [
        parseInt(hex[0] + hex[0], 16) / 255,
        parseInt(hex[1] + hex[1], 16) / 255,
        parseInt(hex[2] + hex[2], 16) / 255,
      ];
    }
    if (hex.length >= 6) {
      return [
        parseInt(hex.slice(0, 2), 16) / 255,
        parseInt(hex.slice(2, 4), 16) / 255,
        parseInt(hex.slice(4, 6), 16) / 255,
      ];
    }
  }
  const m = s.match(/rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/i);
  if (m) {
    return [Number(m[1]) / 255, Number(m[2]) / 255, Number(m[3]) / 255];
  }
  return fallback;
}

function mixRgb(a: RGB, b: RGB, t: number): RGB {
  return [
    a[0] + (b[0] - a[0]) * t,
    a[1] + (b[1] - a[1]) * t,
    a[2] + (b[2] - a[2]) * t,
  ];
}

function readPalette(): Palette3D {
  const root = document.documentElement;
  const styles = getComputedStyle(root);
  const lightMode = root.dataset.theme === "light";
  const accent = parseCssColor(
    styles.getPropertyValue("--accent"),
    lightMode ? [0.22, 0.42, 0.78] : [0.56, 0.46, 0.93],
  );
  const base = parseCssColor(
    styles.getPropertyValue("--editor"),
    lightMode ? [0.97, 0.98, 1] : [0.11, 0.11, 0.13],
  );
  const ink = parseCssColor(
    styles.getPropertyValue("--text"),
    lightMode ? [0.14, 0.15, 0.18] : [0.89, 0.89, 0.93],
  );
  const info = parseCssColor(
    styles.getPropertyValue("--theme-info"),
    mixRgb(accent, [0.35, 0.82, 1], 0.45),
  );
  const accentBright = mixRgb(accent, [1, 1, 1], lightMode ? 0.25 : 0.45);
  return { accent, accentBright, info, base, ink, lightMode };
}

function sub(a: Vec3, b: Vec3): Vec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}

function cross(a: Vec3, b: Vec3): Vec3 {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ];
}

function normalize(v: Vec3): Vec3 {
  const len = Math.hypot(v[0], v[1], v[2]) || 1;
  return [v[0] / len, v[1] / len, v[2] / len];
}

function dot(a: Vec3, b: Vec3): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

function pushFacet(
  positions: number[],
  normals: number[],
  colors: number[],
  a: Vec3,
  b: Vec3,
  c: Vec3,
  tint: number,
  outwardHint?: Vec3,
) {
  let n = normalize(cross(sub(b, a), sub(c, a)));
  let v1 = a;
  let v2 = b;
  let v3 = c;
  if (outwardHint && dot(n, outwardHint) < 0) {
    n = [-n[0], -n[1], -n[2]];
    v2 = c;
    v3 = b;
  }
  positions.push(...v1, ...v2, ...v3);
  normals.push(...n, ...n, ...n);
  colors.push(tint, tint, tint);
}

/**
 * Builds the faceted Obscure crystal geometry:
 * - Outer chamfered hexagonal bipyramid-prism (tint 0.0 = obsidian/accent facet)
 * - Inner floating octahedron core (tint 1.0 = luminous crystal core)
 */
function buildCrystalGeometry() {
  const positions: number[] = [];
  const normals: number[] = [];
  const tints: number[] = [];
  const sides = 6;
  const rMid = 0.88;
  const rCap = 0.56;
  const yMid = 0.44;
  const yCap = 0.92;
  const yApex = 1.12;

  const ring = (radius: number, y: number, offset = 0): Vec3[] =>
    Array.from({ length: sides }, (_, i) => {
      const a = (i * Math.PI * 2) / sides + offset;
      return [Math.cos(a) * radius, y, Math.sin(a) * radius];
    });

  const topApex: Vec3 = [0, yApex, 0];
  const botApex: Vec3 = [0, -yApex, 0];
  const topCap = ring(rCap, yCap, 0);
  const topMid = ring(rMid, yMid, 0);
  const botMid = ring(rMid, -yMid, 0);
  const botCap = ring(rCap, -yCap, 0);

  for (let i = 0; i < sides; i++) {
    const j = (i + 1) % sides;
    // Top crown facets
    pushFacet(positions, normals, tints, topApex, topCap[j], topCap[i], 0.18, [0, 1, 0]);
    // Upper bevel
    pushFacet(positions, normals, tints, topCap[i], topCap[j], topMid[j], 0.08, topMid[i]);
    pushFacet(positions, normals, tints, topCap[i], topMid[j], topMid[i], 0.08, topMid[i]);
    // Side walls
    pushFacet(positions, normals, tints, topMid[i], topMid[j], botMid[j], 0.0, topMid[i]);
    pushFacet(positions, normals, tints, topMid[i], botMid[j], botMid[i], 0.0, botMid[i]);
    // Lower bevel
    pushFacet(positions, normals, tints, botMid[i], botMid[j], botCap[j], 0.05, botMid[i]);
    pushFacet(positions, normals, tints, botMid[i], botCap[j], botCap[i], 0.05, botMid[i]);
    // Bottom crown
    pushFacet(positions, normals, tints, botApex, botCap[i], botCap[j], 0.12, [0, -1, 0]);
  }

  const outerCount = positions.length / 3;

  // Inner floating octahedron core
  const cr = 0.34;
  const cy = 0.48;
  const cTop: Vec3 = [0, cy, 0];
  const cBot: Vec3 = [0, -cy, 0];
  const cRing: Vec3[] = [
    [cr, 0, 0],
    [0, 0, cr],
    [-cr, 0, 0],
    [0, 0, -cr],
  ];
  for (let i = 0; i < 4; i++) {
    const j = (i + 1) % 4;
    const hintTop = normalize([cRing[i][0] + cRing[j][0], 0.7, cRing[i][2] + cRing[j][2]]);
    const hintBot = normalize([cRing[i][0] + cRing[j][0], -0.7, cRing[i][2] + cRing[j][2]]);
    pushFacet(positions, normals, tints, cTop, cRing[j], cRing[i], 1.0, hintTop);
    pushFacet(positions, normals, tints, cBot, cRing[i], cRing[j], 0.92, hintBot);
  }

  // Keep clean sculptural prism solids without noisy wireframe cage lines
  const linePositions: number[] = [];
  const lineKinds: number[] = [];

  const addSeg = (p1: Vec3, p2: Vec3, kind: number) => {
    linePositions.push(...p1, ...p2);
    lineKinds.push(kind, kind);
  };

  // Tilted orbital telemetry rings
  const addOrbitRing = (radius: number, tiltX: number, tiltZ: number, kind: number) => {
    const segs = 72;
    const cx = Math.cos(tiltX);
    const sx = Math.sin(tiltX);
    const cz = Math.cos(tiltZ);
    const sz = Math.sin(tiltZ);
    const pt = (theta: number): Vec3 => {
      const x0 = Math.cos(theta) * radius;
      const z0 = Math.sin(theta) * radius;
      const y1 = -z0 * sx;
      const z1 = z0 * cx;
      const x2 = x0 * cz - y1 * sz;
      const y2 = x0 * sz + y1 * cz;
      return [x2, y2, z1];
    };
    for (let i = 0; i < segs; i++) {
      const a = (i * Math.PI * 2) / segs;
      const b = ((i + 1) * Math.PI * 2) / segs;
      addSeg(pt(a), pt(b), kind);
    }
  };
  addOrbitRing(1.42, 1.12, 0.36, 1.0);
  addOrbitRing(1.66, -0.78, -0.48, 0.65);

  // Spatial particle constellation
  const particlePositions: number[] = [];
  const particleSeeds: number[] = [];
  for (let i = 0; i < 42; i++) {
    const phi = Math.acos(1 - (2 * (i + 0.5)) / 42);
    const theta = Math.PI * (1 + Math.sqrt(5)) * i;
    const rad = 1.48 + (i % 5) * 0.19;
    particlePositions.push(
      Math.sin(phi) * Math.cos(theta) * rad,
      Math.cos(phi) * rad * 0.78,
      Math.sin(phi) * Math.sin(theta) * rad,
    );
    particleSeeds.push((i % 7) / 6);
  }

  return {
    positions: new Float32Array(positions),
    normals: new Float32Array(normals),
    tints: new Float32Array(tints),
    vertexCount: positions.length / 3,
    outerCount,
    linePositions: new Float32Array(linePositions),
    lineKinds: new Float32Array(lineKinds),
    lineCount: linePositions.length / 3,
    particlePositions: new Float32Array(particlePositions),
    particleSeeds: new Float32Array(particleSeeds),
    particleCount: particlePositions.length / 3,
  };
}

function makePerspective(fovRad: number, aspect: number, near: number, far: number): Float32Array {
  const f = 1.0 / Math.tan(fovRad / 2);
  const nf = 1 / (near - far);
  return new Float32Array([
    f / aspect, 0, 0, 0,
    0, f, 0, 0,
    0, 0, (far + near) * nf, -1,
    0, 0, 2 * far * near * nf, 0,
  ]);
}

function makeModelMatrix(rx: number, ry: number, tz: number, bobY: number): Float32Array {
  const cx = Math.cos(rx), sx = Math.sin(rx);
  const cy = Math.cos(ry), sy = Math.sin(ry);
  // Column-major T * Rx * Ry
  return new Float32Array([
    cy, sx * sy, -cx * sy, 0,
    0, cx, sx, 0,
    sy, -sx * cy, cx * cy, 0,
    0, bobY, tz, 1,
  ]);
}

const CRYSTAL_VERT = `#version 300 es
precision highp float;
in vec3 aPosition;
in vec3 aNormal;
in float aTint;
uniform mat4 uProj;
uniform mat4 uModel;
out vec3 vNormal;
out vec3 vWorldPos;
out float vTint;
void main() {
  vec4 worldPos = uModel * vec4(aPosition, 1.0);
  vWorldPos = worldPos.xyz;
  vNormal = mat3(uModel) * aNormal;
  vTint = aTint;
  gl_Position = uProj * worldPos;
}`;

const CRYSTAL_FRAG = `#version 300 es
precision highp float;
in vec3 vNormal;
in vec3 vWorldPos;
in float vTint;
uniform vec3 uAccent;
uniform vec3 uAccentBright;
uniform vec3 uInfo;
uniform vec3 uBase;
uniform vec3 uLightDir;
uniform float uLightMode;
out vec4 fragColor;
void main() {
  vec3 N = normalize(vNormal);
  vec3 V = normalize(-vWorldPos);
  vec3 L = normalize(uLightDir);
  vec3 H = normalize(L + V);
  float diff = max(dot(N, L), 0.0);
  float rim = pow(1.0 - max(dot(N, V), 0.0), 2.4);
  float spec = pow(max(dot(N, H), 0.0), 42.0);
  vec3 fillDir = normalize(vec3(-0.7, -0.4, 0.6));
  float fill = max(dot(N, fillDir), 0.0) * 0.25;

  if (vTint > 0.8) {
    vec3 core = mix(uAccent, uAccentBright, 0.52 + diff * 0.48);
    core += uInfo * rim * 0.58 + vec3(1.0) * spec * 0.65;
    fragColor = vec4(core, 0.98);
    return;
  }

  float crownBoost = vTint * 0.45;
  vec3 darkShell = mix(uBase, uAccent, (uLightMode > 0.5 ? 0.22 : 0.16) + crownBoost);
  vec3 facetColor = darkShell * (0.64 + diff * 0.85)
    + mix(uAccent, uInfo, 0.35) * (rim * 0.52 + fill)
    + uAccentBright * (spec * 0.72 + crownBoost * 0.14);
  float alpha = mix(uLightMode > 0.5 ? 0.92 : 0.86, 0.98, rim);
  fragColor = vec4(facetColor, alpha);
} `;

const LINE_VERT = `#version 300 es
precision highp float;
in vec3 aPosition;
in float aKind;
uniform mat4 uProj;
uniform mat4 uModel;
out float vKind;
void main() {
  vKind = aKind;
  gl_Position = uProj * uModel * vec4(aPosition, 1.0);
}`;

const LINE_FRAG = `#version 300 es
precision highp float;
in float vKind;
uniform vec3 uAccentBright;
uniform vec3 uInfo;
uniform float uTime;
out vec4 fragColor;
void main() {
  float pulse = 0.78 + 0.22 * sin(uTime * 1.4 + vKind * 3.14);
  vec3 col = mix(uAccentBright, uInfo, vKind);
  float alpha = vKind > 0.4 ? 0.34 * pulse : 0.68;
  fragColor = vec4(col, alpha);
}`;

const PARTICLE_VERT = `#version 300 es
precision highp float;
in vec3 aPosition;
in float aSeed;
uniform mat4 uProj;
uniform mat4 uModel;
uniform float uTime;
uniform float uDpr;
out float vAlpha;
out float vSeed;
void main() {
  vec3 p = aPosition;
  p.y += sin(uTime * 0.9 + aSeed * 6.28) * 0.06;
  vec4 wp = uModel * vec4(p, 1.0);
  gl_Position = uProj * wp;
  gl_PointSize = (2.1 + aSeed * 2.1) * uDpr * clamp(3.6 / max(1.0, -wp.z), 0.7, 1.6);
  vAlpha = 0.35 + 0.45 * (0.5 + 0.5 * sin(uTime * 1.4 + aSeed * 9.0));
  vSeed = aSeed;
}`;

const PARTICLE_FRAG = `#version 300 es
precision highp float;
in float vAlpha;
in float vSeed;
uniform vec3 uAccentBright;
uniform vec3 uInfo;
out vec4 fragColor;
void main() {
  vec2 c = gl_PointCoord * 2.0 - 1.0;
  float d = dot(c, c);
  if (d > 1.0) discard;
  float soft = pow(1.0 - d, 1.8);
  vec3 col = mix(uAccentBright, uInfo, vSeed);
  fragColor = vec4(col, soft * vAlpha);
}`;

function compileShader(gl: WebGL2RenderingContext, type: number, source: string): WebGLShader {
  const shader = gl.createShader(type);
  if (!shader) throw new Error("Failed to allocate shader");
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const info = gl.getShaderInfoLog(shader) || "Shader compile error";
    gl.deleteShader(shader);
    throw new Error(info);
  }
  return shader;
}

function linkProgram(gl: WebGL2RenderingContext, vertSrc: string, fragSrc: string): WebGLProgram {
  const vs = compileShader(gl, gl.VERTEX_SHADER, vertSrc);
  const fs = compileShader(gl, gl.FRAGMENT_SHADER, fragSrc);
  const prog = gl.createProgram();
  if (!prog) {
    gl.deleteShader(vs);
    gl.deleteShader(fs);
    throw new Error("Failed to allocate program");
  }
  gl.attachShader(prog, vs);
  gl.attachShader(prog, fs);
  gl.linkProgram(prog);
  gl.deleteShader(vs);
  gl.deleteShader(fs);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
    const info = gl.getProgramInfoLog(prog) || "Program link error";
    gl.deleteProgram(prog);
    throw new Error(info);
  }
  return prog;
}

/** 2D-projected 3D software fallback when WebGL2 is unavailable in restricted environments. */
function drawFallbackPrism(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
  rx: number,
  ry: number,
  bobY: number,
  palette: Palette3D,
  geo: ReturnType<typeof buildCrystalGeometry>,
) {
  ctx.clearRect(0, 0, width, height);
  const cx = width * 0.5;
  const cy = height * 0.5 + bobY * 56;
  const scale = Math.min(width, height) * 0.255;
  const cosX = Math.cos(rx), sinX = Math.sin(rx);
  const cosY = Math.cos(ry), sinY = Math.sin(ry);

  const project = (x: number, y: number, z: number): [number, number, number] => {
    const x1 = x * cosY + z * sinY;
    const z1 = -x * sinY + z * cosY;
    const y2 = y * cosX - z1 * sinX;
    const z2 = y * sinX + z1 * cosX;
    const depth = 3.8 - z2;
    const p = scale * (3.8 / Math.max(1.2, depth));
    return [cx + x1 * p, cy - y2 * p, z2];
  };

  const toCss = (rgb: RGB, alpha: number) =>
    `rgba(${Math.round(rgb[0] * 255)}, ${Math.round(rgb[1] * 255)}, ${Math.round(rgb[2] * 255)}, ${alpha})`;

  // Ambient aura
  const glow = ctx.createRadialGradient(cx, cy, scale * 0.15, cx, cy, scale * 1.9);
  glow.addColorStop(0, toCss(palette.accent, palette.lightMode ? 0.22 : 0.28));
  glow.addColorStop(0.55, toCss(palette.info, 0.08));
  glow.addColorStop(1, toCss(palette.accent, 0));
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);

  // Orbit wireframe + prism edges
  ctx.lineWidth = 1.1;
  for (let i = 0; i < geo.lineCount; i += 2) {
    const i0 = i * 3;
    const i1 = (i + 1) * 3;
    const [x1, y1] = project(geo.linePositions[i0], geo.linePositions[i0 + 1], geo.linePositions[i0 + 2]);
    const [x2, y2] = project(geo.linePositions[i1], geo.linePositions[i1 + 1], geo.linePositions[i1 + 2]);
    const kind = geo.lineKinds[i];
    ctx.strokeStyle = kind > 0.4 ? toCss(palette.info, 0.34) : toCss(palette.accentBright, 0.56);
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
  }

  // Painter-sorted facets
  const tris: { pts: [number, number][]; z: number; shade: number; core: boolean }[] = [];
  for (let i = 0; i < geo.vertexCount; i += 3) {
    const b = i * 3;
    const p1 = project(geo.positions[b], geo.positions[b + 1], geo.positions[b + 2]);
    const p2 = project(geo.positions[b + 3], geo.positions[b + 4], geo.positions[b + 5]);
    const p3 = project(geo.positions[b + 6], geo.positions[b + 7], geo.positions[b + 8]);
    const nx = geo.normals[b], ny = geo.normals[b + 1], nz = geo.normals[b + 2];
    const rnx = nx * cosY + nz * sinY;
    const rnz = -nx * sinY + nz * cosY;
    const rny = ny * cosX - rnz * sinX;
    const rnz2 = ny * sinX + rnz * cosX;
    const shade = Math.max(0, rnx * 0.45 + rny * 0.72 + rnz2 * 0.52);
    tris.push({
      pts: [[p1[0], p1[1]], [p2[0], p2[1]], [p3[0], p3[1]]],
      z: (p1[2] + p2[2] + p3[2]) / 3,
      shade,
      core: geo.tints[i] > 0.8,
    });
  }
  tris.sort((a, b) => a.z - b.z);
  for (const tri of tris) {
    ctx.beginPath();
    ctx.moveTo(tri.pts[0][0], tri.pts[0][1]);
    ctx.lineTo(tri.pts[1][0], tri.pts[1][1]);
    ctx.lineTo(tri.pts[2][0], tri.pts[2][1]);
    ctx.closePath();
    if (tri.core) {
      ctx.fillStyle = toCss(mixRgb(palette.accent, palette.accentBright, 0.35 + tri.shade * 0.65), 0.96);
    } else {
      const col = mixRgb(palette.base, palette.accent, 0.16 + tri.shade * 0.44);
      ctx.fillStyle = toCss(col, palette.lightMode ? 0.9 : 0.88);
    }
    ctx.fill();
  }
}

export function SpatialPrism3D({
  pointerTarget,
}: {
  pointerTarget?: { x: number; y: number };
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const pointerRef = useRef({ x: 0, y: 0 });

  useEffect(() => {
    if (pointerTarget) {
      pointerRef.current.x = pointerTarget.x;
      pointerRef.current.y = pointerTarget.y;
    }
  }, [pointerTarget]);

  useEffect(() => {
    const host = hostRef.current;
    const canvas = canvasRef.current;
    if (!host || !canvas) return;

    const geo = buildCrystalGeometry();
    let palette = readPalette();
    const reduceQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let reduced = reduceQuery.matches;

    let rx = 0.32;
    let ry = -0.58;
    let vx = 0;
    let vy = 0;
    let dragging = false;
    let lastX = 0;
    let lastY = 0;
    let activePointerId: number | null = null;
    let elapsed = 0;
    let lastTs = performance.now();
    let rafId = 0;
    let disposed = false;

    const themeObserver = new MutationObserver(() => {
      palette = readPalette();
      scheduleFrame();
    });
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["style", "data-theme", "data-contrast"],
    });

    // Try WebGL2 first; gracefully degrade to 2D Canvas 3D projection if unavailable.
    let gl: WebGL2RenderingContext | null = null;
    try {
      gl = canvas.getContext("webgl2", {
        alpha: true,
        antialias: true,
        powerPreference: "high-performance",
        premultipliedAlpha: true,
      });
    } catch {
      gl = null;
    }

    type GLResources = {
      crystalProg: WebGLProgram;
      lineProg: WebGLProgram;
      particleProg: WebGLProgram;
      crystalVao: WebGLVertexArrayObject;
      lineVao: WebGLVertexArrayObject;
      particleVao: WebGLVertexArrayObject;
      buffers: WebGLBuffer[];
    };

    let glRes: GLResources | null = null;
    let contextLost = false;
    const ctx2d = !gl ? canvas.getContext("2d") : null;

    const initGL = (context: WebGL2RenderingContext): GLResources | null => {
      try {
        const crystalProg = linkProgram(context, CRYSTAL_VERT, CRYSTAL_FRAG);
        const lineProg = linkProgram(context, LINE_VERT, LINE_FRAG);
        const particleProg = linkProgram(context, PARTICLE_VERT, PARTICLE_FRAG);
        const buffers: WebGLBuffer[] = [];

        const makeVbo = (data: Float32Array) => {
          const buf = context.createBuffer();
          if (!buf) throw new Error("VBO failed");
          context.bindBuffer(context.ARRAY_BUFFER, buf);
          context.bufferData(context.ARRAY_BUFFER, data, context.STATIC_DRAW);
          buffers.push(buf);
          return buf;
        };

        const crystalVao = context.createVertexArray()!;
        context.bindVertexArray(crystalVao);
        const posBuf = makeVbo(geo.positions);
        const normBuf = makeVbo(geo.normals);
        const tintBuf = makeVbo(geo.tints);
        const aPos = context.getAttribLocation(crystalProg, "aPosition");
        const aNorm = context.getAttribLocation(crystalProg, "aNormal");
        const aTint = context.getAttribLocation(crystalProg, "aTint");
        context.bindBuffer(context.ARRAY_BUFFER, posBuf);
        context.enableVertexAttribArray(aPos);
        context.vertexAttribPointer(aPos, 3, context.FLOAT, false, 0, 0);
        context.bindBuffer(context.ARRAY_BUFFER, normBuf);
        context.enableVertexAttribArray(aNorm);
        context.vertexAttribPointer(aNorm, 3, context.FLOAT, false, 0, 0);
        context.bindBuffer(context.ARRAY_BUFFER, tintBuf);
        context.enableVertexAttribArray(aTint);
        context.vertexAttribPointer(aTint, 1, context.FLOAT, false, 0, 0);

        const lineVao = context.createVertexArray()!;
        context.bindVertexArray(lineVao);
        const linePosBuf = makeVbo(geo.linePositions);
        const lineKindBuf = makeVbo(geo.lineKinds);
        const lPos = context.getAttribLocation(lineProg, "aPosition");
        const lKind = context.getAttribLocation(lineProg, "aKind");
        context.bindBuffer(context.ARRAY_BUFFER, linePosBuf);
        context.enableVertexAttribArray(lPos);
        context.vertexAttribPointer(lPos, 3, context.FLOAT, false, 0, 0);
        context.bindBuffer(context.ARRAY_BUFFER, lineKindBuf);
        context.enableVertexAttribArray(lKind);
        context.vertexAttribPointer(lKind, 1, context.FLOAT, false, 0, 0);

        const particleVao = context.createVertexArray()!;
        context.bindVertexArray(particleVao);
        const partPosBuf = makeVbo(geo.particlePositions);
        const partSeedBuf = makeVbo(geo.particleSeeds);
        const pPos = context.getAttribLocation(particleProg, "aPosition");
        const pSeed = context.getAttribLocation(particleProg, "aSeed");
        context.bindBuffer(context.ARRAY_BUFFER, partPosBuf);
        context.enableVertexAttribArray(pPos);
        context.vertexAttribPointer(pPos, 3, context.FLOAT, false, 0, 0);
        context.bindBuffer(context.ARRAY_BUFFER, partSeedBuf);
        context.enableVertexAttribArray(pSeed);
        context.vertexAttribPointer(pSeed, 1, context.FLOAT, false, 0, 0);

        context.bindVertexArray(null);
        return {
          crystalProg,
          lineProg,
          particleProg,
          crystalVao,
          lineVao,
          particleVao,
          buffers,
        };
      } catch {
        return null;
      }
    };

    const cleanupGL = (context: WebGL2RenderingContext, res: GLResources | null) => {
      if (!res) return;
      res.buffers.forEach((b) => context.deleteBuffer(b));
      context.deleteVertexArray(res.crystalVao);
      context.deleteVertexArray(res.lineVao);
      context.deleteVertexArray(res.particleVao);
      context.deleteProgram(res.crystalProg);
      context.deleteProgram(res.lineProg);
      context.deleteProgram(res.particleProg);
    };

    if (gl) {
      glRes = initGL(gl);
    }

    let width = 1;
    let height = 1;
    let dpr = 1;

    const updateSize = () => {
      const rect = host.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = Math.max(1, Math.round(rect.width));
      height = Math.max(1, Math.round(rect.height));
      const bw = Math.max(1, Math.round(width * dpr));
      const bh = Math.max(1, Math.round(height * dpr));
      if (canvas.width !== bw || canvas.height !== bh) {
        canvas.width = bw;
        canvas.height = bh;
      }
      if (gl) {
        gl.viewport(0, 0, bw, bh);
      }
    };

    const renderFrame = (now: number) => {
      rafId = 0;
      if (disposed) return;

      const dt = Math.min(0.05, Math.max(0.001, (now - lastTs) / 1000));
      lastTs = now;

      if (!reduced) {
        elapsed += dt;
        if (!dragging) {
          ry += (0.28 + vy) * dt;
          rx += vx * dt;
          const targetRx = 0.32 + pointerRef.current.y * 0.24;
          rx += (targetRx - rx) * Math.min(1, dt * 3.2);
          vy *= Math.pow(0.08, dt);
          vx *= Math.pow(0.08, dt);
        }
      }

      const bobY = reduced ? 0 : Math.sin(elapsed * 1.15) * 0.055;
      const hoverYaw = reduced ? 0 : pointerRef.current.x * 0.28;

      if (gl && glRes && !contextLost) {
        const aspect = width / Math.max(1, height);
        const proj = makePerspective(0.68, aspect, 0.1, 20);
        const model = makeModelMatrix(rx, ry + hoverYaw, -4.35, bobY);
        const coreModel = makeModelMatrix(rx * 1.15, -(ry * 1.65) + hoverYaw, -4.35, bobY * 1.35);

        gl.clearColor(0, 0, 0, 0);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        gl.enable(gl.DEPTH_TEST);
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

        // 1. Particles
        gl.depthMask(false);
        gl.useProgram(glRes.particleProg);
        gl.bindVertexArray(glRes.particleVao);
        gl.uniformMatrix4fv(gl.getUniformLocation(glRes.particleProg, "uProj"), false, proj);
        gl.uniformMatrix4fv(gl.getUniformLocation(glRes.particleProg, "uModel"), false, model);
        gl.uniform1f(gl.getUniformLocation(glRes.particleProg, "uTime"), elapsed);
        gl.uniform1f(gl.getUniformLocation(glRes.particleProg, "uDpr"), dpr);
        gl.uniform3fv(gl.getUniformLocation(glRes.particleProg, "uAccentBright"), palette.accentBright);
        gl.uniform3fv(gl.getUniformLocation(glRes.particleProg, "uInfo"), palette.info);
        gl.drawArrays(gl.POINTS, 0, geo.particleCount);

        // 2. Inner core + Outer shell (back-to-front translucent depth)
        gl.depthMask(true);
        gl.useProgram(glRes.crystalProg);
        gl.bindVertexArray(glRes.crystalVao);
        gl.uniformMatrix4fv(gl.getUniformLocation(glRes.crystalProg, "uProj"), false, proj);
        gl.uniform3fv(gl.getUniformLocation(glRes.crystalProg, "uAccent"), palette.accent);
        gl.uniform3fv(gl.getUniformLocation(glRes.crystalProg, "uAccentBright"), palette.accentBright);
        gl.uniform3fv(gl.getUniformLocation(glRes.crystalProg, "uInfo"), palette.info);
        gl.uniform3fv(gl.getUniformLocation(glRes.crystalProg, "uBase"), palette.base);
        gl.uniform1f(gl.getUniformLocation(glRes.crystalProg, "uLightMode"), palette.lightMode ? 1 : 0);
        gl.uniform3f(
          gl.getUniformLocation(glRes.crystalProg, "uLightDir"),
          0.45 + pointerRef.current.x * 0.5,
          0.85 - pointerRef.current.y * 0.35,
          0.65,
        );

        // Draw core opaque first
        gl.uniformMatrix4fv(gl.getUniformLocation(glRes.crystalProg, "uModel"), false, coreModel);
        gl.drawArrays(gl.TRIANGLES, geo.outerCount, geo.vertexCount - geo.outerCount);

        // Draw outer translucent obsidian shell
        gl.depthMask(false);
        gl.enable(gl.CULL_FACE);
        gl.cullFace(gl.BACK);
        gl.uniformMatrix4fv(gl.getUniformLocation(glRes.crystalProg, "uModel"), false, model);
        gl.drawArrays(gl.TRIANGLES, 0, geo.outerCount);
        gl.disable(gl.CULL_FACE);

        // 3. Wireframe bevel edges & orbital rings
        gl.useProgram(glRes.lineProg);
        gl.bindVertexArray(glRes.lineVao);
        gl.uniformMatrix4fv(gl.getUniformLocation(glRes.lineProg, "uProj"), false, proj);
        gl.uniformMatrix4fv(gl.getUniformLocation(glRes.lineProg, "uModel"), false, model);
        gl.uniform3fv(gl.getUniformLocation(glRes.lineProg, "uAccentBright"), palette.accentBright);
        gl.uniform3fv(gl.getUniformLocation(glRes.lineProg, "uInfo"), palette.info);
        gl.uniform1f(gl.getUniformLocation(glRes.lineProg, "uTime"), elapsed);
        gl.drawArrays(gl.LINES, 0, geo.lineCount);

        gl.depthMask(true);
        gl.bindVertexArray(null);
      } else if (ctx2d) {
        ctx2d.save();
        ctx2d.setTransform(dpr, 0, 0, dpr, 0, 0);
        drawFallbackPrism(ctx2d, width, height, rx, ry + hoverYaw, bobY, palette, geo);
        ctx2d.restore();
      }

      if (!reduced && !document.hidden && width > 4 && height > 4) {
        rafId = requestAnimationFrame(renderFrame);
      }
    };

    const scheduleFrame = () => {
      if (!rafId && !disposed) {
        lastTs = performance.now();
        rafId = requestAnimationFrame(renderFrame);
      }
    };

    updateSize();
    scheduleFrame();

    const ro = new ResizeObserver(() => {
      updateSize();
      scheduleFrame();
    });
    ro.observe(host);

    const onVis = () => {
      if (!document.hidden) scheduleFrame();
      else if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
    };
    document.addEventListener("visibilitychange", onVis);

    const onReduceChange = (e: MediaQueryListEvent) => {
      reduced = e.matches;
      if (reduced && rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
      scheduleFrame();
    };
    reduceQuery.addEventListener("change", onReduceChange);

    const onContextLost = (e: Event) => {
      e.preventDefault();
      contextLost = true;
    };
    const onContextRestored = () => {
      contextLost = false;
      if (gl) {
        glRes = initGL(gl);
        scheduleFrame();
      }
    };
    canvas.addEventListener("webglcontextlost", onContextLost);
    canvas.addEventListener("webglcontextrestored", onContextRestored);

    const onPointerDown = (e: PointerEvent) => {
      if (e.button !== 0) return;
      dragging = true;
      activePointerId = e.pointerId;
      lastX = e.clientX;
      lastY = e.clientY;
      host.setAttribute("data-dragging", "true");
      try {
        host.setPointerCapture(e.pointerId);
      } catch {
        // Ignore if pointer capture is unsupported in synthetic events.
      }
      scheduleFrame();
    };

    const onPointerMove = (e: PointerEvent) => {
      if (!dragging || activePointerId !== e.pointerId) return;
      const dx = e.clientX - lastX;
      const dy = e.clientY - lastY;
      lastX = e.clientX;
      lastY = e.clientY;
      ry += dx * 0.011;
      rx = Math.max(-1.25, Math.min(1.25, rx + dy * 0.009));
      vy = dx * 0.22;
      vx = dy * 0.18;
      if (reduced) scheduleFrame();
    };

    const endDrag = (e: PointerEvent) => {
      if (!dragging || activePointerId !== e.pointerId) return;
      dragging = false;
      activePointerId = null;
      host.removeAttribute("data-dragging");
      try {
        if (host.hasPointerCapture(e.pointerId)) host.releasePointerCapture(e.pointerId);
      } catch {
        // Ignore synthetic event cleanup errors.
      }
    };

    host.addEventListener("pointerdown", onPointerDown);
    host.addEventListener("pointermove", onPointerMove);
    host.addEventListener("pointerup", endDrag);
    host.addEventListener("pointercancel", endDrag);

    return () => {
      disposed = true;
      if (rafId) cancelAnimationFrame(rafId);
      ro.disconnect();
      themeObserver.disconnect();
      document.removeEventListener("visibilitychange", onVis);
      reduceQuery.removeEventListener("change", onReduceChange);
      canvas.removeEventListener("webglcontextlost", onContextLost);
      canvas.removeEventListener("webglcontextrestored", onContextRestored);
      host.removeEventListener("pointerdown", onPointerDown);
      host.removeEventListener("pointermove", onPointerMove);
      host.removeEventListener("pointerup", endDrag);
      host.removeEventListener("pointercancel", endDrag);
      if (gl && glRes) cleanupGL(gl, glRes);
    };
  }, []);

  return (
    <div ref={hostRef} className="welcome-prism-stage" aria-hidden="true">
      <div className="welcome-prism-halo" />
      <canvas ref={canvasRef} className="welcome-prism-canvas" />
      <div className="welcome-prism-ring" />
    </div>
  );
}
