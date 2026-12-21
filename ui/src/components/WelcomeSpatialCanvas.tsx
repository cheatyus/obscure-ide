import { Component, useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { PerformanceMonitor } from "@react-three/drei";
import * as THREE from "three";

type PaletteSpec = {
  accent: string;
  info: string;
  editor: string;
  text: string;
  light: boolean;
  highContrast: boolean;
  version: number;
};

function readCssColor(style: CSSStyleDeclaration, prop: string, fallback: string) {
  const raw = style.getPropertyValue(prop).trim();
  return raw || fallback;
}

function readPalette(version: number): PaletteSpec {
  if (typeof document === "undefined") {
    return {
      accent: "#4daafc",
      info: "#75beff",
      editor: "#1e1e1e",
      text: "#e4e4e7",
      light: false,
      highContrast: false,
      version,
    };
  }
  const root = document.documentElement;
  const style = getComputedStyle(root);
  return {
    accent: readCssColor(style, "--accent", "#4daafc"),
    info: readCssColor(style, "--theme-info", "#75beff"),
    editor: readCssColor(style, "--editor", "#1e1e1e"),
    text: readCssColor(style, "--text", "#e4e4e7"),
    light: root.dataset.theme === "light",
    highContrast: root.dataset.contrast === "high",
    version,
  };
}

const PARTICLE_VERT = /* glsl */ `
uniform float uTime;
uniform float uPixelRatio;
attribute float aSeed;
varying float vAlpha;

void main() {
  float phase = aSeed * 6.28318 + uTime * (0.24 + aSeed * 0.18);
  vec3 pos = position;
  pos.x += sin(phase) * 0.06;
  pos.y += cos(phase * 1.15) * 0.05;
  pos.z += sin(phase * 0.85) * 0.05;
  vec4 mv = modelViewMatrix * vec4(pos, 1.0);
  vAlpha = 0.25 + 0.65 * (0.5 + 0.5 * sin(phase * 1.4));
  gl_PointSize = clamp((7.0 + aSeed * 8.0) * uPixelRatio / max(1.2, -mv.z), 1.5, 7.5);
  gl_Position = projectionMatrix * mv;
}
`;

const PARTICLE_FRAG = /* glsl */ `
uniform vec3 uColor;
varying float vAlpha;

void main() {
  vec2 c = gl_PointCoord - 0.5;
  float r2 = dot(c, c) * 4.0;
  if (r2 > 1.0) discard;
  float soft = (1.0 - r2) * (1.0 - r2);
  gl_FragColor = vec4(uColor, soft * vAlpha * 0.55);
}
`;

class CanvasErrorBoundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(err: unknown) {
    if (typeof console !== "undefined") console.warn("[WelcomeSpatialCanvas] fallback:", err);
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

function SpatialSculpture({
  palette,
  pointerRef,
  dragStateRef,
  pulseRef,
  reducedMotion,
}: {
  palette: PaletteSpec;
  pointerRef: RefObject<{ x: number; y: number }>;
  dragStateRef: RefObject<{
    dragging: boolean;
    yawOffset: number;
    pitchOffset: number;
    velX: number;
    velY: number;
  }>;
  pulseRef: RefObject<number>;
  reducedMotion: boolean;
}) {
  const { gl, invalidate } = useThree();
  const rootGroup = useRef<THREE.Group>(null);
  const crownUpper = useRef<THREE.Mesh>(null);
  const crownLower = useRef<THREE.Mesh>(null);
  const accentBand = useRef<THREE.Mesh>(null);
  const ringOuter = useRef<THREE.Mesh>(null);
  const ringInner = useRef<THREE.Mesh>(null);

  const particleMaterial = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: PARTICLE_VERT,
        fragmentShader: PARTICLE_FRAG,
        transparent: true,
        depthWrite: false,
        blending: THREE.NormalBlending,
        uniforms: {
          uTime: { value: 0 },
          uPixelRatio: { value: Math.min(window.devicePixelRatio || 1, 2) },
          uColor: { value: new THREE.Color("#4daafc") },
        },
      }),
    [],
  );

  const particlesGeometry = useMemo(() => {
    const count = 20;
    const positions = new Float32Array(count * 3);
    const seeds = new Float32Array(count);
    for (let i = 0; i < count; i++) {
      const golden = i * 2.3999632;
      const radius = 1.08 + ((i * 29) % 100) / 100 * 0.42;
      const tilt = ((i % 7) / 7 - 0.5) * 1.15;
      positions[i * 3] = Math.cos(golden) * radius;
      positions[i * 3 + 1] = tilt;
      positions[i * 3 + 2] = Math.sin(golden) * radius;
      seeds[i] = ((i * 37) % 100) / 100;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geo.setAttribute("aSeed", new THREE.BufferAttribute(seeds, 1));
    return geo;
  }, []);

  /* Sculpted chamfered architectural monolith halves via Lathe profile (8 clean facets, zero round eyes) */
  const halfPrismGeometry = useMemo(() => {
    const pts = [
      new THREE.Vector2(0.0, 0.025),
      new THREE.Vector2(0.41, 0.025),
      new THREE.Vector2(0.46, 0.085),
      new THREE.Vector2(0.46, 0.44),
      new THREE.Vector2(0.32, 0.62),
      new THREE.Vector2(0.11, 0.72),
      new THREE.Vector2(0.0, 0.72),
    ];
    const geo = new THREE.LatheGeometry(pts, 8);
    geo.computeVertexNormals();
    return geo;
  }, []);

  useEffect(() => {
    return () => {
      particlesGeometry.dispose();
      particleMaterial.dispose();
      halfPrismGeometry.dispose();
    };
  }, [particlesGeometry, particleMaterial, halfPrismGeometry]);

  useEffect(() => {
    particleMaterial.uniforms.uColor.value.set(palette.accent);
    particleMaterial.uniforms.uPixelRatio.value = gl.getPixelRatio();
    invalidate();
  }, [palette, particleMaterial, gl, invalidate]);

  const phaseRef = useRef(0);

  useFrame((_state, rawDelta) => {
    const delta = Math.min(rawDelta, 0.08);
    if (!reducedMotion) {
      phaseRef.current += delta;
    }
    const time = phaseRef.current;
    particleMaterial.uniforms.uTime.value = time;

    if (pulseRef.current > 0.001) {
      pulseRef.current = THREE.MathUtils.damp(pulseRef.current, 0, 6.0, delta);
    } else if (pulseRef.current !== 0) {
      pulseRef.current = 0;
    }

    const drag = dragStateRef.current;
    if (!drag.dragging) {
      drag.yawOffset += drag.velX * 0.92;
      drag.pitchOffset = THREE.MathUtils.clamp(drag.pitchOffset + drag.velY * 0.92, -0.75, 0.75);
      drag.velX = THREE.MathUtils.damp(drag.velX, 0, 4.8, delta);
      drag.velY = THREE.MathUtils.damp(drag.velY, 0, 4.8, delta);
      if (reducedMotion && (Math.abs(drag.velX) > 0.0005 || Math.abs(drag.velY) > 0.0005)) {
        invalidate();
      }
    }

    const group = rootGroup.current;
    if (group) {
      const targetRotY = (reducedMotion ? 0.62 : time * 0.24) + drag.yawOffset + (pointerRef.current?.x ?? 0) * 0.22;
      const targetRotX = 0.22 + drag.pitchOffset - (pointerRef.current?.y ?? 0) * 0.14;
      group.rotation.y = reducedMotion
        ? targetRotY
        : THREE.MathUtils.damp(group.rotation.y, targetRotY, 7.5, delta);
      group.rotation.x = reducedMotion
        ? targetRotX
        : THREE.MathUtils.damp(group.rotation.x, targetRotX, 7.5, delta);
      group.position.y = reducedMotion ? 0 : Math.sin(time * 1.1) * 0.032;
      group.scale.setScalar(1 + pulseRef.current * 0.04);
    }

    const breath = pulseRef.current * 0.04 + (reducedMotion ? 0 : Math.sin(time * 1.35) * 0.012);
    if (crownUpper.current) {
      crownUpper.current.position.y = breath;
    }
    if (crownLower.current) {
      crownLower.current.position.y = -breath;
    }
    if (accentBand.current && !reducedMotion) {
      accentBand.current.rotation.y = -time * 0.45;
    }
    if (ringInner.current) {
      ringInner.current.rotation.z = reducedMotion ? 0.35 : time * 0.18;
    }
    if (ringOuter.current) {
      ringOuter.current.rotation.z = reducedMotion ? -0.42 : -time * 0.12;
    }
  });

  const bodyTint = palette.light ? "#dce4f0" : "#1f2733";
  const ringTint = palette.light ? "#475569" : "#8b98ab";

  return (
    <>
      <hemisphereLight
        args={[palette.light ? "#ffffff" : "#94b8ff", palette.light ? "#cbd5e1" : "#0b101b", palette.light ? 1.15 : 0.85]}
      />
      <directionalLight position={[3.2, 4.4, 3.8]} intensity={palette.light ? 1.85 : 2.35} color="#ffffff" />
      <directionalLight position={[-3.8, -2.0, 2.8]} intensity={1.15} color={palette.accent} />
      <directionalLight position={[0.4, 2.2, -3.6]} intensity={0.95} color={palette.info} />
      <pointLight position={[0, 0, 0.9]} intensity={palette.light ? 0.6 : 1.1} distance={4.5} color={palette.accent} />

      <group ref={rootGroup}>
        {/* Upper brushed titanium monolith prism */}
        <mesh ref={crownUpper} geometry={halfPrismGeometry}>
          <meshStandardMaterial
            color={bodyTint}
            metalness={palette.light ? 0.36 : 0.68}
            roughness={palette.light ? 0.3 : 0.28}
            flatShading
          />
        </mesh>

        {/* Mirrored lower prism half */}
        <mesh ref={crownLower} geometry={halfPrismGeometry} rotation={[Math.PI, Math.PI / 8, 0]}>
          <meshStandardMaterial
            color={bodyTint}
            metalness={palette.light ? 0.36 : 0.68}
            roughness={palette.light ? 0.3 : 0.28}
            flatShading
          />
        </mesh>

        {/* Calibrated internal accent core channel */}
        <mesh ref={accentBand}>
          <octahedronGeometry args={[0.31, 0]} />
          <meshStandardMaterial
            color={palette.accent}
            emissive={palette.accent}
            emissiveIntensity={palette.highContrast ? 0.55 : palette.light ? 0.26 : 0.48}
            metalness={0.25}
            roughness={0.22}
          />
        </mesh>

        {/* Hairline precision orbital instruments */}
        <mesh ref={ringInner} rotation={[Math.PI * 0.34, 0.24, 0]}>
          <torusGeometry args={[0.96, 0.005, 16, 128]} />
          <meshStandardMaterial
            color={palette.accent}
            emissive={palette.accent}
            emissiveIntensity={0.22}
            metalness={0.72}
            roughness={0.26}
          />
        </mesh>

        <mesh ref={ringOuter} rotation={[-Math.PI * 0.28, -0.36, 0.28]}>
          <torusGeometry args={[1.19, 0.0036, 12, 128]} />
          <meshStandardMaterial
            color={ringTint}
            metalness={0.78}
            roughness={0.28}
          />
        </mesh>
      </group>

      {!palette.highContrast && (
        <points geometry={particlesGeometry} material={particleMaterial} />
      )}
    </>
  );
}

export function WelcomeSpatialCanvas({
  pointerRef,
  fallback,
  onInteract,
}: {
  pointerRef: RefObject<{ x: number; y: number }>;
  fallback: ReactNode;
  onInteract?: () => void;
}) {
  const [themeVersion, setThemeVersion] = useState(0);
  const [reducedMotion, setReducedMotion] = useState(() =>
    typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const [dpr, setDpr] = useState<number | [number, number]>([1, 2]);
  const [contextLost, setContextLost] = useState(false);

  const palette = useMemo(() => readPalette(themeVersion), [themeVersion]);

  const dragStateRef = useRef({
    dragging: false,
    yawOffset: 0.25,
    pitchOffset: 0.05,
    velX: 0,
    velY: 0,
    lastX: 0,
    lastY: 0,
    pointerId: -1,
  });
  const pulseRef = useRef(0);
  const canvasDomRef = useRef<HTMLCanvasElement | null>(null);
  const invalidateRef = useRef<() => void>(() => {});

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const syncMotion = () => setReducedMotion(mq.matches);
    syncMotion();
    mq.addEventListener("change", syncMotion);

    const observer = new MutationObserver(() => setThemeVersion((v) => v + 1));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["style", "data-theme", "data-contrast"],
    });
    return () => {
      mq.removeEventListener("change", syncMotion);
      observer.disconnect();
    };
  }, []);

  useEffect(() => {
    const canvas = canvasDomRef.current;
    if (!canvas) return;
    const onLost = (event: Event) => {
      event.preventDefault();
      setContextLost(true);
    };
    const onRestored = () => {
      setContextLost(false);
      setThemeVersion((v) => v + 1);
    };
    canvas.addEventListener("webglcontextlost", onLost);
    canvas.addEventListener("webglcontextrestored", onRestored);
    return () => {
      canvas.removeEventListener("webglcontextlost", onLost);
      canvas.removeEventListener("webglcontextrestored", onRestored);
    };
  }, []);

  if (contextLost) {
    return <>{fallback}</>;
  }

  return (
    <CanvasErrorBoundary fallback={fallback}>
      <div
        className="welcome-r3f-stage"
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          dragStateRef.current.dragging = true;
          dragStateRef.current.pointerId = event.pointerId;
          dragStateRef.current.lastX = event.clientX;
          dragStateRef.current.lastY = event.clientY;
          dragStateRef.current.velX = 0;
          dragStateRef.current.velY = 0;
          pulseRef.current = 0.85;
          onInteract?.();
          invalidateRef.current();
        }}
        onPointerMove={(event) => {
          const drag = dragStateRef.current;
          if (!drag.dragging || drag.pointerId !== event.pointerId) return;
          const dx = event.clientX - drag.lastX;
          const dy = event.clientY - drag.lastY;
          drag.lastX = event.clientX;
          drag.lastY = event.clientY;
          drag.yawOffset += dx * 0.0085;
          drag.pitchOffset = THREE.MathUtils.clamp(drag.pitchOffset + dy * 0.006, -0.75, 0.75);
          drag.velX = dx * 0.003;
          drag.velY = dy * 0.0022;
          invalidateRef.current();
        }}
        onPointerUp={(event) => {
          const drag = dragStateRef.current;
          if (drag.pointerId === event.pointerId) {
            drag.dragging = false;
            drag.pointerId = -1;
            if (event.currentTarget.hasPointerCapture(event.pointerId)) {
              event.currentTarget.releasePointerCapture(event.pointerId);
            }
          }
        }}
        onPointerCancel={(event) => {
          dragStateRef.current.dragging = false;
          dragStateRef.current.pointerId = -1;
          if (event.currentTarget.hasPointerCapture(event.pointerId)) {
            event.currentTarget.releasePointerCapture(event.pointerId);
          }
        }}
      >
        <Canvas
          dpr={dpr}
          resize={{ scroll: false, debounce: { scroll: 50, resize: 80 } }}
          frameloop={reducedMotion ? "demand" : "always"}
          shadows={false}
          camera={{ position: [0, 0, 5.1], fov: 32, near: 0.1, far: 30 }}
          gl={{
            alpha: true,
            antialias: true,
            powerPreference: "high-performance",
            toneMapping: THREE.ACESFilmicToneMapping,
            toneMappingExposure: 1.0,
          }}
          onCreated={({ gl, invalidate }) => {
            canvasDomRef.current = gl.domElement;
            invalidateRef.current = invalidate;
          }}
        >
          <PerformanceMonitor
            flipflops={3}
            onDecline={() => setDpr(1)}
            onIncline={() => setDpr([1, 2])}
            onFallback={() => setDpr(1)}
          />

          <SpatialSculpture
            palette={palette}
            pointerRef={pointerRef}
            dragStateRef={dragStateRef}
            pulseRef={pulseRef}
            reducedMotion={reducedMotion}
          />
        </Canvas>
      </div>
    </CanvasErrorBoundary>
  );
}
