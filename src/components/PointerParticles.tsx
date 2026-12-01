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

const MAX_PARTICLES = 144;
const TRAIL_SPACING = 7;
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
    let particles: Particle[] = [];
    let previous: { x: number; y: number } | null = null;
    let frame: number | null = null;
    let lastFrame = 0;
    let width = 0;
    let height = 0;
    let fill = '';
    let outline = '';
    let accent = '';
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
      fill = style.getPropertyValue('--particle-fill').trim();
      outline = style.getPropertyValue('--particle-outline').trim();
      accent = style.getPropertyValue('--particle-accent').trim();
    };

    const clear = () => {
      if (frame !== null) cancelAnimationFrame(frame);
      frame = null;
      lastFrame = 0;
      previous = null;
      particles = [];
      ripple = null;
      resetCamel();
      context.clearRect(0, 0, width, height);
    };

    const resize = () => {
      clear();
      if (!enabled) return;
      width = window.innerWidth;
      height = window.innerHeight;
      const scale = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * scale);
      canvas.height = Math.round(height * scale);
      context.setTransform(scale, 0, 0, scale, 0, 0);
    };

    const draw = (now: number) => {
      frame = null;
      const elapsed = lastFrame ? Math.min((now - lastFrame) / 1000, 0.034) : 1 / 60;
      lastFrame = now;
      context.clearRect(0, 0, width, height);
      context.fillStyle = fill;
      context.strokeStyle = outline;
      context.lineWidth = 0.5;

      particles = particles.filter(particle => now - particle.born < particle.lifetime);
      for (const particle of particles) {
        const remaining = 1 - (now - particle.born) / particle.lifetime;
        particle.x += particle.vx * elapsed;
        particle.y += particle.vy * elapsed;
        particle.vy += 16 * elapsed;
        const drag = Math.pow(0.97, elapsed * 60);
        particle.vx *= drag;
        particle.vy *= drag;
        context.globalAlpha = Math.min(1, remaining * 1.5) * remaining;
        context.beginPath();
        const { x, y } = particle;
        const size = particle.radius * (0.6 + remaining * 0.4);
        context.fillStyle = particle.sparkle ? accent : fill;
        if (particle.sparkle) {
          context.moveTo(x, y - 2.2 * size);
          context.quadraticCurveTo(x, y, x + 1.5 * size, y);
          context.quadraticCurveTo(x, y, x, y + 2.2 * size);
          context.quadraticCurveTo(x, y, x - 1.5 * size, y);
          context.quadraticCurveTo(x, y, x, y - 2.2 * size);
        } else {
          context.arc(x, y, size, 0, Math.PI * 2);
        }
        context.fill();
        context.stroke();
      }
      if (ripple) {
        const t = (now - ripple.born) / RIPPLE_MS;
        if (t >= 1) ripple = null;
        else {
          const radius = 4 + (1 - (1 - t) ** 3) * (12 + ripple.level * 3);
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

      if (particles.length || ripple) frame = requestAnimationFrame(draw);
      else lastFrame = 0;
    };

    const animate = () => {
      if (particles.length > MAX_PARTICLES) particles.splice(0, particles.length - MAX_PARTICLES);
      if (frame === null) frame = requestAnimationFrame(draw);
    };

    const onMove = (event: PointerEvent) => {
      if (!enabled || document.hidden || event.pointerType !== 'mouse') return;
      const { clientX: x, clientY: y } = event;
      if (!previous) {
        previous = { x, y };
        return;
      }
      const dx = x - previous.x;
      const dy = y - previous.y;
      const distance = Math.hypot(dx, dy);
      if (distance < TRAIL_SPACING) return;
      const count = Math.min(Math.floor(distance / TRAIL_SPACING), 10);
      const now = performance.now();
      for (let i = 1; i <= count; i++) {
        const progress = i / count;
        particles.push({
          x: previous.x + dx * progress + (Math.random() - 0.5) * 5,
          y: previous.y + dy * progress + (Math.random() - 0.5) * 5,
          vx: -dx / distance * 12 + (Math.random() - 0.5) * 16,
          vy: -dy / distance * 12 + (Math.random() - 0.5) * 16,
          radius: 0.9 + Math.random() * 0.9,
          born: now,
          lifetime: 400 + Math.random() * 260,
          sparkle: Math.random() < 0.25,
        });
      }
      previous = { x, y };
      animate();
    };

    const onPress = (event: PointerEvent) => {
      if (!enabled || document.hidden || event.pointerType !== 'mouse' || event.button !== 0) return;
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
      animate();
    };

    const onLeave = (event: PointerEvent) => {
      if (!event.relatedTarget) clear();
    };

    const syncPreferences = () => {
      enabled = !reducedMotion.matches && mouseAvailable.matches;
      clear();
      if (enabled) resize();
      else canvas.width = canvas.height = 0;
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
    document.addEventListener('visibilitychange', clear);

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
      document.removeEventListener('visibilitychange', clear);
    };
  }, []);

  return <canvas ref={canvasRef} className={styles.canvas} data-pointer-particles aria-hidden="true" />;
}
