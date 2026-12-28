'use client';

import { useEffect, useRef } from 'react';

import styles from './PointerParticles.module.css';

type Particle = {
  x: number;
  y: number;
  vx: number;
  vy: number;
  radius: number;
  born: number;
  lifetime: number;
  sparkle: boolean;
};

const MAX_PARTICLES = 64;
const TRAIL_SPACING = 10;
const TRAIL_START_SPEED = 1.35; // CSS pixels per millisecond
const TRAIL_STOP_SPEED = 1.1;
const MIN_SAMPLE_MS = 8;
const IDLE_GAP_MS = 90;
const RIBBON_MS = 220;
const MAX_RIBBON_POINTS = 48;
const SPRITE_TILE = 24;
const MAX_CANVAS_PIXELS = 2_500_000;
type RibbonPoint = {
  x: number; y: number;
  nx: number; ny: number;
  phase: number; energy: number; born: number;
};

function paintRibbon(ctx: CanvasRenderingContext2D, points: RibbonPoint[], now: number, side: number, color: string) {
  if (points.length < 2) return;
  ctx.beginPath();
  // Trace both edges of a tapered band; the two colors undulate out of phase.
  for (const edge of [1, -1]) {
    for (let j = 0; j < points.length; j++) {
      const index = edge === 1 ? j : points.length - 1 - j;
      const p = points[index];
      const age = Math.max(0, (now - p.born) / RIBBON_MS);
      const bloom = Math.sin(Math.PI * age);
      const wave = Math.sin(p.phase + age * 3 + side * 0.9);
      const spread = (3 + p.energy * 11) * (0.35 + bloom) * (0.78 + wave * 0.24);
      const tailTaper = Math.min(1, index / 8);
      const halfWidth = tailTaper * (1 - age) * (0.4 + (1 + p.energy * 1.5) * bloom);
      const offset = side * spread + edge * halfWidth;
      const x = p.x + p.nx * offset;
      const y = p.y + p.ny * offset;
      if (j === 0 && edge === 1) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
  }
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.globalAlpha = 0.4 * Math.max(0, 1 - (now - points[points.length - 1].born) / RIBBON_MS);
  ctx.fill();
}

const CLICKS_TO_WINK = 5;
const CLICK_GAP_MS = 650;
const RIPPLE_MS = 460;

export default function PointerParticles() {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const context = canvas?.getContext('2d');
    if (!canvas || !context) return;

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const mouseAvailable = window.matchMedia('(any-hover: hover) and (any-pointer: fine)');
    let enabled = false;
    const particles: Particle[] = [];
    let previous: { x: number; y: number; time: number } | null = null;
    const ribbon: RibbonPoint[] = [];
    let pendingMove = false;
    let trailing = false;
    let pointerX = 0;
    let pointerY = 0;
    let pointerTime = 0;
    let phase = 0;
    let frame: number | null = null;
    let lastFrame = 0;
    let width = 0;
    let height = 0;
    let accent = '';
    let violet = '';
    let left = Infinity;
    let top = Infinity;
    let right = -Infinity;
    let bottom = -Infinity;
    const sprites = document.createElement('canvas');
    sprites.width = SPRITE_TILE * 2;
    sprites.height = SPRITE_TILE;
    const spriteContext = sprites.getContext('2d');
    let lastPress = -Infinity;
    let streak = 0;
    let ripple: { x: number; y: number; born: number; level: number } | null = null;
    let camelTimers: number[] = [];
    const root = document.documentElement;

    const resetCamel = () => {
      camelTimers.forEach(id => window.clearTimeout(id));
      camelTimers = [];
      root.classList.remove(styles.camelCursor, styles.winking);
      streak = 0;
      lastPress = -Infinity;
    };

    const showCamel = () => {
      root.classList.add(styles.camelCursor);
      const wink = () => root.classList.add(styles.winking);
      const openEyes = () => root.classList.remove(styles.winking);
      camelTimers = [
        window.setTimeout(wink, 230),
        window.setTimeout(openEyes, 700),
        window.setTimeout(wink, 1590),
        window.setTimeout(openEyes, 1980),
        window.setTimeout(resetCamel, 3000),
      ];
    };

    const readPalette = () => {
      const style = getComputedStyle(canvas);
      const fill = style.getPropertyValue('--particle-fill').trim();
      const outline = style.getPropertyValue('--particle-outline').trim();
      accent = style.getPropertyValue('--particle-accent').trim();
      violet = style.getPropertyValue('--trail-violet').trim();
      if (!spriteContext) return;
      // Rasterize the two shapes once per palette, then stamp them at varying sizes and opacity.
      const g = spriteContext;
      g.clearRect(0, 0, sprites.width, sprites.height);
      g.strokeStyle = outline;
      g.lineWidth = 1;
      g.fillStyle = fill;
      g.beginPath();
      g.arc(12, 12, 4, 0, Math.PI * 2);
      g.fill();
      g.stroke();
      g.fillStyle = accent;
      g.beginPath();
      g.moveTo(36, 3);
      g.quadraticCurveTo(36, 12, 42, 12);
      g.quadraticCurveTo(36, 12, 36, 21);
      g.quadraticCurveTo(36, 12, 30, 12);
      g.quadraticCurveTo(36, 12, 36, 3);
      g.fill();
      g.stroke();
    };

    const include = (x: number, y: number, radius: number) => {
      left = Math.min(left, x - radius);
      top = Math.min(top, y - radius);
      right = Math.max(right, x + radius);
      bottom = Math.max(bottom, y + radius);
    };

    const clearPaint = () => {
      if (left === Infinity) return;
      const x = Math.max(0, Math.floor(left));
      const y = Math.max(0, Math.floor(top));
      const w = Math.min(width, Math.ceil(right)) - x;
      const h = Math.min(height, Math.ceil(bottom)) - y;
      if (w > 0 && h > 0) context.clearRect(x, y, w, h);
      left = top = Infinity;
      right = bottom = -Infinity;
    };

    const clear = () => {
      if (frame !== null) cancelAnimationFrame(frame);
      frame = null;
      lastFrame = 0;
      previous = null;
      pendingMove = false;
      trailing = false;
      ribbon.length = 0;
      phase = 0;
      particles.length = 0;
      ripple = null;
      resetCamel();
      clearPaint();
    };

    const sizeCanvas = () => {
      width = window.innerWidth;
      height = window.innerHeight;
      const pixelBudgetScale = Math.sqrt(MAX_CANVAS_PIXELS / Math.max(1, width * height));
      const scale = Math.min(window.devicePixelRatio || 1, 1.5, pixelBudgetScale);
      canvas.width = Math.floor(width * scale);
      canvas.height = Math.floor(height * scale);
      context.setTransform(canvas.width / Math.max(width, 1), 0, 0, canvas.height / Math.max(height, 1), 0, 0);
    };

    const releaseCanvas = () => {
      clear();
      canvas.width = canvas.height = 0;
    };

    const resize = () => {
      if (canvas.width) releaseCanvas();
    };

    const draw = () => {
      // The frame timestamp can precede the click handled during a busy frame.
      // Sample the same clock as the click, after all queued input.
      const now = performance.now();
      frame = null;
      if (pendingMove) {
        pendingMove = false;
        emitTrail(pointerX, pointerY, pointerTime);
      }
      if (!canvas.width) return;
      const elapsed = lastFrame ? Math.min((now - lastFrame) / 1000, 0.034) : 1 / 60;
      lastFrame = now;
      clearPaint();
      let expired = 0;
      while (expired < ribbon.length && now - ribbon[expired].born >= RIBBON_MS) expired++;
      if (expired) ribbon.splice(0, expired);
      // Both ribbon edges stay within 48 CSS pixels of their sampled centerline.
      for (const point of ribbon) include(point.x, point.y, 48);
      paintRibbon(context, ribbon, now, 1, accent);
      paintRibbon(context, ribbon, now, -1, violet);
      const drag = Math.pow(0.97, elapsed * 60);
      let live = 0;
      for (const particle of particles) {
        const remaining = 1 - (now - particle.born) / particle.lifetime;
        if (remaining <= 0) continue;
        particles[live++] = particle;
        particle.x += particle.vx * elapsed;
        particle.y += particle.vy * elapsed;
        particle.vy += 16 * elapsed;
        particle.vx *= drag;
        particle.vy *= drag;
        context.globalAlpha = Math.min(1, remaining * 1.5) * remaining;
        const { x, y } = particle;
        const size = particle.radius * (0.6 + remaining * 0.4);
        const radius = size * 3;
        context.drawImage(sprites, particle.sparkle ? SPRITE_TILE : 0, 0, SPRITE_TILE, SPRITE_TILE,
          x - radius, y - radius, radius * 2, radius * 2);
        include(x, y, radius + 2);
      }
      particles.length = live;
      if (ripple) {
        const t = (now - ripple.born) / RIPPLE_MS;
        if (t >= 1) ripple = null;
        else {
          const radius = 4 + (1 - (1 - t) ** 3) * (12 + ripple.level * 3);
          include(ripple.x, ripple.y, radius + 7);
          context.globalAlpha = (1 - t) ** 2;
          context.strokeStyle = accent;
          context.lineWidth = 1.5;
          context.beginPath();
          context.arc(ripple.x, ripple.y, radius, 0, Math.PI * 2);
          context.stroke();
          // Each quick click lights one more segment around the outer ring.
          for (let i = 0; i < ripple.level; i++) {
            const start = -Math.PI / 2 + i * 2 * Math.PI / CLICKS_TO_WINK + t * 0.45;
            context.beginPath();
            context.arc(ripple.x, ripple.y, radius + 4, start, start + 0.75);
            context.stroke();
          }
        }
      }
      context.globalAlpha = 1;

      if (particles.length || ribbon.length || ripple) frame = requestAnimationFrame(draw);
      else lastFrame = 0;
    };

    const limitParticles = () => {
      if (particles.length > MAX_PARTICLES) particles.splice(0, particles.length - MAX_PARTICLES);
    };

    const animate = () => {
      if (frame === null) frame = requestAnimationFrame(draw);
    };

    const emitTrail = (x: number, y: number, now: number) => {
      if (!previous) return;
      const dt = now - previous.time;
      if (dt < MIN_SAMPLE_MS) return;
      const startX = previous.x;
      const startY = previous.y;
      const dx = x - previous.x;
      const dy = y - previous.y;
      // Keep tracking quiet moves so they cannot accumulate into a false flick.
      previous.x = x;
      previous.y = y;
      previous.time = now;
      const distance = Math.hypot(dx, dy);
      const speed = distance / dt;
      if (dt > IDLE_GAP_MS || speed < (trailing ? TRAIL_STOP_SPEED : TRAIL_START_SPEED)) {
        trailing = false;
        return;
      }
      if (!trailing) ribbon.length = 0;
      trailing = true;
      if (!canvas.width) sizeCanvas();
      const count = Math.max(1, Math.min(Math.floor(distance / TRAIL_SPACING), 8));
      const energy = Math.min(1, speed / 3);
      const nx = -dy / distance;
      const ny = dx / distance;
      for (let i = 1; i <= count; i++) {
        const progress = i / count;
        const px = startX + dx * progress;
        const py = startY + dy * progress;
        phase += distance / count / 22;
        ribbon.push({ x: px, y: py, nx, ny, energy, phase, born: now - (1 - progress) * Math.min(dt, 40) });
        // Keep the ribbon continuous; only a few points need to shed paired glints.
        if (i !== count) continue;
        // Shed glints from both flanks, outward from the local direction of travel.
        for (const side of [-1, 1]) {
          const offset = side * (3 + Math.random() * (5 + 12 * energy));
          const drift = side * (12 + Math.random() * (24 + energy * 56));
          particles.push({
            x: px + nx * offset, y: py + ny * offset,
            vx: nx * drift - dx / distance * 15, vy: ny * drift - dy / distance * 15,
            radius: 0.6 + Math.random() * (0.5 + energy * 0.4),
            born: now, lifetime: 140 + Math.random() * 120,
            sparkle: Math.random() < 0.38,
          });
        }
      }
      if (ribbon.length > MAX_RIBBON_POINTS) ribbon.splice(0, ribbon.length - MAX_RIBBON_POINTS);
      limitParticles();
    };

    const onMove = (event: PointerEvent) => {
      if (!enabled || document.hidden || event.pointerType !== 'mouse') return;
      pointerX = event.clientX;
      pointerY = event.clientY;
      pointerTime = event.timeStamp;
      if (!previous) {
        previous = { x: pointerX, y: pointerY, time: pointerTime };
        return;
      }
      pendingMove = true;
      animate();
    };

    const onPress = (event: PointerEvent) => {
      if (!enabled || document.hidden || event.pointerType !== 'mouse' || event.button !== 0) return;
      if (!canvas.width) sizeCanvas();
      const now = performance.now();
      streak = now - lastPress <= CLICK_GAP_MS ? Math.min(streak + 1, CLICKS_TO_WINK) : 1;
      lastPress = now;
      ripple = { x: event.clientX, y: event.clientY, born: now, level: streak };
      if (streak === CLICKS_TO_WINK && !camelTimers.length) showCamel();
      for (let i = 0; i < 24; i++) {
        const angle = i / 24 * Math.PI * 2 + (Math.random() - 0.5) * 0.3;
        const speed = 35 + Math.random() * 95;
        particles.push({
          x: event.clientX + Math.cos(angle) * 3,
          y: event.clientY + Math.sin(angle) * 3,
          vx: Math.cos(angle) * speed,
          vy: Math.sin(angle) * speed,
          radius: 1 + Math.random() * 1.2,
          born: now,
          lifetime: 550 + Math.random() * 300,
          sparkle: i % 3 === 0,
        });
      }
      limitParticles();
      animate();
    };

    const onLeave = (event: PointerEvent) => {
      if (!event.relatedTarget) clear();
    };

    const syncPreferences = () => {
      enabled = !reducedMotion.matches && mouseAvailable.matches;
      releaseCanvas();
    };

    readPalette();
    syncPreferences();
    const themeObserver = new MutationObserver(readPalette);
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class'] });
    reducedMotion.addEventListener('change', syncPreferences);
    mouseAvailable.addEventListener('change', syncPreferences);
    window.addEventListener('pointermove', onMove, { passive: true });
    window.addEventListener('pointerdown', onPress, { passive: true });
    window.addEventListener('pointerout', onLeave, { passive: true });
    window.addEventListener('resize', resize);
    window.addEventListener('scroll', clear, { passive: true });
    window.addEventListener('blur', clear);
    document.addEventListener('visibilitychange', releaseCanvas);

    return () => {
      clear();
      themeObserver.disconnect();
      reducedMotion.removeEventListener('change', syncPreferences);
      mouseAvailable.removeEventListener('change', syncPreferences);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerdown', onPress);
      window.removeEventListener('pointerout', onLeave);
      window.removeEventListener('resize', resize);
      window.removeEventListener('scroll', clear);
      window.removeEventListener('blur', clear);
      document.removeEventListener('visibilitychange', releaseCanvas);
    };
  }, []);

  return <canvas ref={canvasRef} width={0} height={0} className={styles.canvas} data-pointer-particles aria-hidden="true" />;
}
