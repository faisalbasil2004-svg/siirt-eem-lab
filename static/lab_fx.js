(function () {
  // Inject visual layers
  const grid = document.createElement('div');
  grid.className = 'lab-grid-bg';
  document.body.prepend(grid);

  const canvas = document.createElement('canvas');
  canvas.id = 'interactive-circuit';
  document.body.prepend(canvas);

  const prog = document.createElement('div');
  prog.id = 'scroll-progress';
  document.body.prepend(prog);

  // Inject Mini Oscilloscope Widget
  const oscBox = document.createElement('div');
  oscBox.id = 'osc-widget';
  oscBox.innerHTML = `
    <div id="osc-header">
      <span><span class="led-dot led-cyan"></span>OSİLOSKOP CH1</span>
      <span id="osc-freq-lbl">3 Hz</span>
    </div>
    <canvas id="osc-canvas" width="190" height="48"></canvas>
    <div class="osc-controls">
      <div>
        <button type="button" class="osc-btn active" data-wave="sine">SIN</button>
        <button type="button" class="osc-btn" data-wave="square">SQR</button>
        <button type="button" class="osc-btn" data-wave="tri">TRI</button>
      </div>
      <input type="range" id="osc-freq" min="1" max="10" value="3" style="width:65px;padding:0;accent-color:#38bdf8;">
    </div>
  `;
  document.body.appendChild(oscBox);

  let waveType = 'sine';
  let waveFreq = 3;
  let phase = 0;

  oscBox.querySelectorAll('.osc-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      oscBox.querySelectorAll('.osc-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      waveType = btn.dataset.wave;
    });
  });

  const freqSlider = document.getElementById('osc-freq');
  const freqLbl = document.getElementById('osc-freq-lbl');
  if (freqSlider) {
    freqSlider.addEventListener('input', () => {
      waveFreq = parseInt(freqSlider.value, 10);
      freqLbl.textContent = waveFreq + ' Hz';
    });
  }

  // Scroll Progress + Boost
  let scrollBoost = 0;
  let lastY = window.scrollY;
  window.addEventListener('scroll', () => {
    const y = window.scrollY;
    const h = document.documentElement.scrollHeight - window.innerHeight;
    if (h > 0) prog.style.width = Math.min(100, (y / h) * 100) + '%';
    scrollBoost = Math.min(7, Math.abs(y - lastY) * 0.22);
    lastY = y;
  }, { passive: true });

  // Circuit Particle Network
  const ctx = canvas.getContext('2d');
  let w, h;
  const mouse = { x: -9999, y: -9999 };
  function resize() {
    w = canvas.width = window.innerWidth;
    h = canvas.height = window.innerHeight;
  }
  resize();
  window.addEventListener('resize', resize);
  window.addEventListener('mousemove', e => { mouse.x = e.clientX; mouse.y = e.clientY; }, { passive: true });
  window.addEventListener('mouseleave', () => { mouse.x = -9999; mouse.y = -9999; });

  const nodes = Array.from({ length: 34 }, () => ({
    x: Math.random() * w, y: Math.random() * h,
    vx: (Math.random() - 0.5) * 0.55, vy: (Math.random() - 0.5) * 0.55,
    r: Math.random() * 1.6 + 1.2
  }));

  const oscCanvas = document.getElementById('osc-canvas');
  const octx = oscCanvas ? oscCanvas.getContext('2d') : null;

  function render() {
    ctx.clearRect(0, 0, w, h);
    scrollBoost *= 0.92;
    const mult = 1 + scrollBoost;

    for (let i = 0; i < nodes.length; i++) {
      const p = nodes[i];
      p.x += p.vx * mult;
      p.y += p.vy * mult;
      if (p.x < 0 || p.x > w) p.vx *= -1;
      if (p.y < 0 || p.y > h) p.vy *= -1;

      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(56, 189, 248, 0.38)';
      ctx.fill();

      for (let j = i + 1; j < nodes.length; j++) {
        const q = nodes[j];
        const d = Math.hypot(p.x - q.x, p.y - q.y);
        if (d < 130) {
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(q.x, q.y);
          ctx.strokeStyle = `rgba(2, 132, 199, ${0.15 * (1 - d / 130)})`;
          ctx.stroke();
        }
      }

      const md = Math.hypot(p.x - mouse.x, p.y - mouse.y);
      if (md < 165) {
        ctx.beginPath();
        ctx.moveTo(p.x, p.y);
        ctx.lineTo(mouse.x, mouse.y);
        ctx.strokeStyle = `rgba(16, 185, 129, ${0.35 * (1 - md / 165)})`;
        ctx.stroke();
      }
    }

    // Draw Oscilloscope Wave
    if (octx) {
      const ow = oscCanvas.width, oh = oscCanvas.height;
      octx.clearRect(0, 0, ow, oh);
      octx.strokeStyle = 'rgba(56, 189, 248, 0.12)';
      octx.lineWidth = 1;
      octx.beginPath();
      octx.moveTo(0, oh / 2); octx.lineTo(ow, oh / 2);
      octx.moveTo(ow / 2, 0); octx.lineTo(ow / 2, oh);
      octx.stroke();

      octx.strokeStyle = '#10b981';
      octx.lineWidth = 2;
      octx.beginPath();
      for (let x = 0; x < ow; x++) {
        const t = (x / ow) * Math.PI * 2 * waveFreq + phase;
        let val = 0;
        if (waveType === 'sine') val = Math.sin(t);
        else if (waveType === 'square') val = Math.sin(t) >= 0 ? 0.85 : -0.85;
        else val = (2 / Math.PI) * Math.asin(Math.sin(t));
        const y = (oh / 2) - val * (oh * 0.36);
        if (x === 0) octx.moveTo(x, y);
        else octx.lineTo(x, y);
      }
      octx.stroke();
      phase += 0.05 + (scrollBoost * 0.04);
    }

    requestAnimationFrame(render);
  }
  render();
})();
