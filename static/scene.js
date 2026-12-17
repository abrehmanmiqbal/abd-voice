// The patient hologram: a human figure made of light particles. It assembles from the bottom up as the
// intake chart fills, ripples with the voice, and gets a scan sweep when the record is saved.
import * as THREE from '/static/vendor/three.module.js';

const PALETTE = {
  idle: ['#3fd0ff', '#1c5cff'], listening: ['#5ee0ff', '#2a7bff'], thinking: ['#9a8cff', '#4a49d8'],
  speaking: ['#7ff0ff', '#2fb4ff'], saved: ['#3ef0b0', '#12a37a'], alert: ['#ff5470', '#c0102f'],
};

// Capsule-like body parts: [ax,ay,az, bx,by,bz, radiusA, radiusB, widthScale, depthScale]
const PARTS = [
  [0, 1.36, 0.01, 0, 1.56, 0.01, 0.16, 0.15, 1, 1.15], // head
  [0, 1.1, 0, 0, 1.38, 0, 0.075, 0.07, 1, 1], // neck
  [0, 0.6, 0, 0, 1.1, 0, 0.17, 0.2, 1.5, 0.72], // chest
  [0, 0.05, 0, 0, 0.6, 0, 0.14, 0.17, 1.35, 0.78], // waist
  [0, -0.3, 0, 0, 0.05, 0, 0.19, 0.15, 1.35, 0.82], // hips
  [-0.33, 1.08, 0, -0.5, 0.55, 0, 0.075, 0.058, 1, 1], [0.33, 1.08, 0, 0.5, 0.55, 0, 0.075, 0.058, 1, 1], // upper arms
  [-0.5, 0.55, 0, -0.6, 0.02, 0.04, 0.058, 0.042, 1, 1], [0.5, 0.55, 0, 0.6, 0.02, 0.04, 0.058, 0.042, 1, 1], // forearms
  [-0.6, 0.0, 0.04, -0.64, -0.2, 0.06, 0.045, 0.03, 0.8, 1], [0.6, 0.0, 0.04, 0.64, -0.2, 0.06, 0.045, 0.03, 0.8, 1], // hands
  [-0.13, -0.3, 0, -0.16, -1.02, 0, 0.12, 0.078, 1, 1], [0.13, -0.3, 0, 0.16, -1.02, 0, 0.12, 0.078, 1, 1], // thighs
  [-0.16, -1.02, 0, -0.16, -1.7, 0, 0.074, 0.05, 1, 1], [0.16, -1.02, 0, 0.16, -1.7, 0, 0.074, 0.05, 1, 1], // shins
  [-0.16, -1.74, 0.02, -0.16, -1.76, 0.2, 0.05, 0.04, 1, 1], [0.16, -1.74, 0.02, 0.16, -1.76, 0.2, 0.05, 0.04, 1, 1], // feet
];
const Y0 = -1.8, Y1 = 1.62;

function buildFigure(count) {
  const weights = PARTS.map((p) => Math.hypot(p[3] - p[0], p[4] - p[1], p[5] - p[2]) * (p[6] + p[7]) + 0.004);
  const total = weights.reduce((a, b) => a + b, 0);
  const pos = new Float32Array(count * 3), nor = new Float32Array(count * 3), scatter = new Float32Array(count * 3), rnd = new Float32Array(count * 2);
  for (let i = 0; i < count; i++) {
    let r = Math.random() * total, k = 0;
    while (k < PARTS.length - 1 && (r -= weights[k]) > 0) k++;
    const [ax, ay, az, bx, by, bz, ra, rb, sx, sz] = PARTS[k];
    let x, y, z, nx, ny = 0, nz;
    if (Math.random() < 0.22) { // rounded end cap
      const atB = Math.random() < 0.5, [ex, ey, ez, er] = atB ? [bx, by, bz, rb] : [ax, ay, az, ra];
      const u = Math.random() * 2 - 1, th = Math.random() * 6.283, q = Math.sqrt(1 - u * u);
      let vy = u;
      if ((atB && vy < 0) || (!atB && vy > 0)) vy = -vy;
      nx = Math.cos(th) * q; nz = Math.sin(th) * q; ny = vy;
      x = ex + nx * er * sx; y = ey + ny * er; z = ez + nz * er * sz;
    } else {
      const t = Math.random(), a = Math.random() * Math.PI * 2;
      const rad = ra + (rb - ra) * t;
      const surface = Math.random() < 0.85 ? 1 : 0.6 + Math.random() * 0.35;
      nx = Math.cos(a); nz = Math.sin(a);
      x = ax + (bx - ax) * t + nx * sx * rad * surface; y = ay + (by - ay) * t; z = az + (bz - az) * t + nz * sz * rad * surface;
    }
    pos.set([x, y, z], i * 3);
    nor.set([nx, ny, nz], i * 3);
    const u = Math.random() * 2 - 1, th = Math.random() * 6.283, q = Math.sqrt(1 - u * u), sr = 1.6 + Math.random() * 2.4;
    scatter.set([Math.cos(th) * q * sr * 1.1, u * sr * 0.95, Math.sin(th) * q * sr], i * 3);
    rnd.set([Math.random(), Math.random()], i * 2);
  }
  return { pos, nor, scatter, rnd };
}

export function createScene(canvas) {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }); } catch { return null; }
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const small = matchMedia('(max-width: 820px)').matches;
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 100);
  const root = new THREE.Group();
  scene.add(root);

  const COUNT = small ? 9000 : 20000;
  const fig = buildFigure(COUNT);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(fig.pos, 3));
  geo.setAttribute('aNor', new THREE.BufferAttribute(fig.nor, 3));
  geo.setAttribute('aScatter', new THREE.BufferAttribute(fig.scatter, 3));
  geo.setAttribute('aRnd', new THREE.BufferAttribute(fig.rnd, 2));

  const colA = new THREE.Color(PALETTE.idle[0]), colB = new THREE.Color(PALETTE.idle[1]);
  let tA = colA.clone(), tB = colB.clone();
  const U = {
    uTime: { value: 0 }, uBuild: { value: 0 }, uAmp: { value: 0 }, uScan: { value: 9 }, uPx: { value: renderer.getPixelRatio() },
    uA: { value: colA }, uB: { value: colB }, uAlert: { value: 0 },
  };
  const points = new THREE.Points(geo, new THREE.ShaderMaterial({
    uniforms: U, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: `
      uniform float uTime,uBuild,uAmp,uScan,uPx,uAlert;
      attribute vec3 aNor,aScatter;attribute vec2 aRnd;
      varying float vLocal,vGlow,vY,vGhost;
      float ease(float x){return x*x*(3.-2.*x);}
      void main(){
        float order=clamp((position.y-(${Y0.toFixed(2)}))/${(Y1 - Y0).toFixed(2)},0.,1.);
        float ghost=step(aRnd.y,.3);
        float local=ease(clamp((uBuild*1.45-order*.45-aRnd.x*.12)/.55,0.,1.));
        float shown=max(local,ghost);
        vec3 drift=aScatter+vec3(sin(uTime*.35+aRnd.x*40.),cos(uTime*.3+aRnd.y*35.),sin(uTime*.28+aRnd.x*20.))*.22;
        float wave=sin(position.y*7.-uTime*3.2+aRnd.x*1.5)*uAmp*.07+sin(position.y*19.+uTime*5.)*uAmp*.03;
        vec3 body=position+aNor*wave;
        body.x+=sin(uTime*40.+aRnd.y*30.)*uAlert*.01;
        vec3 p=mix(drift,body,shown);
        float sc=abs(position.y-uScan);
        vGlow=smoothstep(.16,0.,sc)*shown;
        vLocal=local;vY=order;vGhost=ghost;
        vec4 mv=modelViewMatrix*vec4(p,1.);
        float size=mix(1.7,2.9,aRnd.y)*(1.+vGlow*2.2+uAmp*.5);
        gl_PointSize=size*uPx*(7./-mv.z)*1.6;
        gl_Position=projectionMatrix*mv;}`,
    fragmentShader: `
      uniform vec3 uA,uB;varying float vLocal,vGlow,vY,vGhost;
      void main(){
        vec2 c=gl_PointCoord-.5;float d=length(c);if(d>.5)discard;
        float a=smoothstep(.5,.05,d);
        vec3 col=mix(uB,uA,vY*.8+.1);
        col=mix(col,vec3(1.),vGlow*.85);
        float alpha=a*mix(.1,1.3,vLocal)*(1.-vGhost*.5)+a*vGhost*.34+a*vGlow;
        gl_FragColor=vec4(col,alpha);}`,
  }));
  points.frustumCulled = false;
  root.add(points);

  // ground rings: a scanner pad under the feet that pulses with the voice
  const ringMat = new THREE.LineBasicMaterial({ color: 0x3fd0ff, transparent: true, opacity: 0.35 });
  const rings = [0.55, 0.9, 1.3].map((r, i) => {
    const pts = Array.from({ length: 129 }, (_, k) => new THREE.Vector3(Math.cos((k / 128) * 6.283) * r, 0, Math.sin((k / 128) * 6.283) * r));
    const m = ringMat.clone();
    m.opacity = 0.34 - i * 0.08;
    const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), m);
    l.position.y = Y0 - 0.04;
    root.add(l);
    return l;
  });

  let level = 0, smooth = 0, state = 'idle', t = 0, last = performance.now(), want = 0, build = 0.14, scanT = -1;
  const mouse = { x: 0, y: 0 };
  addEventListener('pointermove', (e) => { mouse.x = e.clientX / innerWidth - 0.5; mouse.y = e.clientY / innerHeight - 0.5; }, { passive: true });

  function resize() {
    const { clientWidth: w, clientHeight: h } = canvas.parentElement;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    const half = Math.tan((camera.fov * Math.PI) / 360);
    const fit = Math.max(4.4 / (2 * half), 4.6 / (2 * half * Math.min(1, camera.aspect * 1.5)));
    camera.position.set(0, 0.1, fit);
    camera.lookAt(0, 0.05, 0);
    // on wide screens the chart panel sits at the right and the text at the left, so the figure stays centred
    camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(canvas.parentElement);
  resize();

  function frame(now) {
    const dt = Math.min((now - last) / 1000, 0.05);
    last = now; t += dt;
    const fake = state === 'speaking' ? 0.5 + 0.3 * Math.sin(t * 9) * Math.sin(t * 3.7) : state === 'thinking' ? 0.2 : state === 'alert' ? 0.7 : 0;
    smooth += (Math.max(level, fake) - smooth) * 0.14;
    build += (Math.max(want, 0.14) - build) * 0.03;
    if (scanT >= 0) { scanT += dt / 2.6; U.uScan.value = Y1 + 0.2 - scanT * (Y1 - Y0 + 0.4); if (scanT > 1) { scanT = -1; U.uScan.value = 9; } }
    U.uTime.value = t * (state === 'thinking' ? 1.6 : 1);
    U.uBuild.value = build;
    U.uAmp.value = smooth;
    U.uAlert.value += ((state === 'alert' ? 1 : 0) - U.uAlert.value) * 0.1;
    colA.lerp(tA, 0.06); colB.lerp(tB, 0.06);
    rings.forEach((r, i) => { const s = 1 + smooth * 0.35 * (i + 1) * 0.5 + Math.sin(t * 1.4 - i) * 0.02; r.scale.set(s, 1, s); r.material.color.copy(colA); r.rotation.y = t * (0.1 + i * 0.05); });
    root.rotation.y += ((mouse.x * 0.9) - root.rotation.y) * 0.04;
    root.rotation.y += Math.sin(t * 0.3) * 0.0009;
    root.rotation.x += (mouse.y * 0.18 - root.rotation.x) * 0.04;
    renderer.render(scene, camera);
  }
  if (reduced) { build = want = 0.5; frame(last + 16); } else renderer.setAnimationLoop(frame);
  document.addEventListener('visibilitychange', () => !reduced && renderer.setAnimationLoop(document.hidden ? null : frame));

  return {
    setState(s) {
      const next = PALETTE[s] ? s : 'idle';
      if (next === 'saved' && state !== 'saved') { want = 1; if (!reduced) scanT = 0; }
      state = next;
      tA = new THREE.Color(PALETTE[state][0]); tB = new THREE.Color(PALETTE[state][1]);
    },
    setLevel(v) { level = v; },
    setProgress(p) { if (state !== 'saved') want = Math.max(0, Math.min(1, p)) * 0.92; },
    reset() { want = 0; build = Math.min(build, 0.14); scanT = -1; U.uScan.value = 9; },
  };
}
