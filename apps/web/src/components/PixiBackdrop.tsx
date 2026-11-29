import { useEffect, useRef } from "react";
import { Application, Graphics } from "pixi.js";

export function PixiBackdrop() {
  const hostRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;

    let cancelled = false;
    let app: Application | null = null;
    let observer: ResizeObserver | null = null;
    let canvas: HTMLCanvasElement | null = null;

    const mount = async () => {
      const instance = new Application();
      await instance.init({
        resizeTo: host,
        backgroundAlpha: 0,
        antialias: true,
        autoDensity: true,
        resolution: Math.min(window.devicePixelRatio || 1, 2)
      });
      if (cancelled) {
        instance.destroy();
        return;
      }
      app = instance;
      canvas = instance.canvas;
      canvas.className = "pixi-canvas";
      host.appendChild(canvas);

      const draw = () => {
        if (!app) return;
        const width = Math.max(host.clientWidth, 1);
        const height = Math.max(host.clientHeight, 1);
        app.stage.removeChildren();

        const glow = new Graphics();
        glow.circle(width * 0.72, height * 0.3, Math.min(width, height) * 0.34)
          .fill({ color: 0x5b5bd6, alpha: 0.12 });
        glow.circle(width * 0.72, height * 0.3, Math.min(width, height) * 0.25)
          .fill({ color: 0x7c8eff, alpha: 0.08 });

        const orbit = new Graphics();
        orbit.circle(width * 0.72, height * 0.3, Math.min(width, height) * 0.28)
          .stroke({ color: 0xa9b5ff, alpha: 0.15, width: 1 });
        orbit.circle(width * 0.72, height * 0.3, Math.min(width, height) * 0.36)
          .stroke({ color: 0xa9b5ff, alpha: 0.07, width: 1 });

        const stars = new Graphics();
        for (let index = 0; index < 74; index += 1) {
          const x = (index * 137.5 + 23) % width;
          const y = (index * 83.1 + 41) % height;
          const radius = index % 9 === 0 ? 1.8 : 0.8;
          stars.circle(x, y, radius).fill({ color: 0xe7ebff, alpha: index % 3 === 0 ? 0.68 : 0.28 });
        }
        app.stage.addChild(glow, orbit, stars);
      };

      observer = new ResizeObserver(draw);
      observer.observe(host);
      draw();
    };

    void mount();
    return () => {
      cancelled = true;
      observer?.disconnect();
      if (canvas?.parentElement === host) host.removeChild(canvas);
      app?.destroy();
    };
  }, []);

  return <div className="pixi-backdrop" ref={hostRef} aria-hidden="true" />;
}
