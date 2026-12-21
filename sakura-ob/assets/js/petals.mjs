// A decorative layer only. Never allocate a canvas when motion is disabled.
export function mount({ root, signal }) {
  if (signal.aborted) return;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let canvas, ctx, frame, last, width, height;
  const petals = [];

  function resize() {
    if (!canvas) return;
    width = Math.max(1, canvas.clientWidth);
    height = Math.max(1, canvas.clientHeight);
    // Bound both the pixel buffer and particle count on high-DPI screens.
    const ratio = Math.min(devicePixelRatio || 1, 1.5, Math.sqrt(2000000 / (width * height)));
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    const count = Math.min(width < 768 ? 12 : 36, Math.ceil(width * height / 36000));
    petals.length = 0;
    for (let i = 0; i < count; i++) {
      petals.push({
        x: Math.random() * width, y: Math.random() * height,
        size: 4 + Math.random() * 4, speed: 23 + Math.random() * 25,
        angle: Math.random() * Math.PI * 2, spin: .5 + Math.random(),
      });
    }
  }

  function draw(now) {
    frame = requestAnimationFrame(draw);
    if (now - last < 1000 / 30 - 1) return;
    const seconds = Math.min(.08, (now - last) / 1000);
    last = now;
    ctx.clearRect(0, 0, width, height);
    for (const p of petals) {
      p.angle += seconds * p.spin;
      p.x += seconds * (12 + 20 * Math.sin(p.angle));
      p.y += seconds * p.speed;
      if (p.y > height + 12) { p.y = -12; p.x = Math.random() * width; }
      if (p.x > width + 12) p.x = -12;
      if (p.x < -12) p.x = width + 12;

      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.angle);
      ctx.scale(p.size * (.65 + .35 * Math.sin(p.angle * 1.5)), p.size);
      ctx.fillStyle = p.size > 6 ? "rgba(249,135,172,.38)" : "rgba(239,121,157,.24)";
      ctx.beginPath();
      ctx.moveTo(0, 1);
      ctx.bezierCurveTo(-.9, .4, -.9, -1.35, -.2, -1);
      ctx.lineTo(0, -.75);
      ctx.lineTo(.2, -1);
      ctx.bezierCurveTo(.95, -1.1, .8, .4, 0, 1);
      ctx.fill();
      ctx.restore();
    }
  }

  function stop() {
    if (!canvas) return;
    cancelAnimationFrame(frame);
    window.removeEventListener("resize", resize);
    canvas.remove();
    canvas = ctx = null;
    petals.length = 0;
  }

  function sync() {
    const prefs = document.documentElement.dataset;
    if (document.hidden || reduced.matches || prefs.sakuraMotion === "off" || prefs.sakuraPetals !== "on") {
      stop();
      return;
    }
    if (canvas) return;
    const layer = document.createElement("canvas");
    ctx = layer.getContext("2d");
    if (!ctx) return;
    canvas = layer;
    canvas.className = "sk-petals";
    canvas.setAttribute("aria-hidden", "true");
    root.append(canvas);
    resize();
    window.addEventListener("resize", resize);
    last = performance.now();
    frame = requestAnimationFrame(draw);
  }

  document.addEventListener("sakura:appearance", sync, { signal });
  document.addEventListener("visibilitychange", sync, { signal });
  reduced.addEventListener("change", sync, { signal });
  signal.addEventListener("abort", stop, { once: true });
  sync();
}
