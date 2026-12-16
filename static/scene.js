// The "voice core": a soft living sphere that moves with the voice, wrapped in a heartbeat trace.
import * as THREE from '/static/vendor/three.module.js';

const NOISE = `
vec4 perm(vec4 x){return mod(((x*34.)+1.)*x,289.);}
float noise(vec3 p){vec3 a=floor(p),d=p-a;d=d*d*(3.-2.*d);vec4 b=a.xxyy+vec4(0,1,0,1);
vec4 k1=perm(b.xyxy),k2=perm(k1.xyxy+b.zzww),c=k2+a.zzzz,k3=perm(c),k4=perm(c+1.);
vec4 o1=fract(k3*(1./41.)),o2=fract(k4*(1./41.)),o3=o2*d.z+o1*(1.-d.z);vec2 o4=o3.yw*d.x+o3.xz*(1.-d.x);return o4.y*d.y+o4.x*(1.-d.y);}`;

const PALETTE = {
  idle: ['#2b59ff', '#8fd3ff', '#ff8fa0'], listening: ['#2b59ff', '#59c7ff', '#b6e8ff'],
  thinking: ['#4338ca', '#8b9dff', '#d9b8ff'], speaking: ['#2b59ff', '#35c4d8', '#ffc4ba'],
  saved: ['#0c8f63', '#4fd8a5', '#d8ffd0'], alert: ['#c31432', '#ff4f64', '#ffb0a0'],
};

// One heartbeat, x in [0,1): P wave, QRS spike, T wave.
function ecg(x) {
  const g = (c, w, h) => h * Math.exp(-(((x - c) / w) ** 2));
  return g(0.2, 0.035, 0.12) + g(0.36, 0.012, -0.18) + g(0.4, 0.014, 1) + g(0.44, 0.014, -0.34) + g(0.66, 0.06, 0.24);
}

export function createScene(canvas) {
  let renderer;
  try { renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true }); } catch { return null; }
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 100);
  const root = new THREE.Group();
  scene.add(root);

  const col = PALETTE.idle.map((c) => new THREE.Color(c));
  let target = PALETTE.idle.map((c) => new THREE.Color(c));
  const uniforms = { uTime: { value: 0 }, uAmp: { value: 0.1 }, uA: { value: col[0] }, uB: { value: col[1] }, uC: { value: col[2] } };

  root.add(new THREE.Mesh(
    new THREE.IcosahedronGeometry(1.32, 40),
    new THREE.ShaderMaterial({
      uniforms,
      vertexShader: `uniform float uTime,uAmp;varying float vN;varying vec3 vNor,vView;${NOISE}
        vec3 disp(vec3 p){float n=noise(p*1.45+vec3(0,uTime*.55,uTime*.3));float m=noise(p*3.1-vec3(uTime*.8));
          return p*(1.+(n-.5)*(.16+uAmp*.55)+(m-.5)*uAmp*.2);}
        void main(){vec3 p=disp(position);
          vec3 t=normalize(cross(position,vec3(.3,1.,.2))),b=normalize(cross(position,t));
          vec3 pa=disp(normalize(position+t*.02)*length(position)),pb=disp(normalize(position+b*.02)*length(position));
          vec3 nor=normalize(cross(pa-p,pb-p));if(dot(nor,p)<0.)nor=-nor;
          vN=noise(position*1.2+vec3(uTime*.25));vec4 mv=modelViewMatrix*vec4(p,1.);
          vNor=normalize(normalMatrix*nor);vView=-mv.xyz;gl_Position=projectionMatrix*mv;}`,
      fragmentShader: `uniform vec3 uA,uB,uC;varying float vN;varying vec3 vNor,vView;
        void main(){vec3 n=normalize(vNor),v=normalize(vView);
          float f=pow(1.-max(dot(n,v),0.),1.9);
          vec3 base=mix(uA,uB,smoothstep(.25,.75,vN));
          vec3 c=mix(base,uC,f);
          vec3 l=normalize(vec3(-.5,.8,.6));
          c*=.82+.28*max(dot(n,l),0.);
          c+=vec3(1.)*pow(max(dot(reflect(-l,n),v),0.),38.)*.75;
          c=mix(c,vec3(1.),pow(f,3.)*.55);
          gl_FragColor=vec4(c,1.);}`,
    })));

  const ringMat = new THREE.LineBasicMaterial({ color: 0x0c1b3d, transparent: true, opacity: 0.14 });
  const rings = [[2.05, 1.25, 0.2], [2.55, 1.05, -0.5]].map(([r, rx, ry]) => {
    const pts = Array.from({ length: 181 }, (_, i) => {
      const a = (i / 180) * Math.PI * 2;
      return new THREE.Vector3(Math.cos(a) * r, Math.sin(a) * r, 0);
    });
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), ringMat);
    line.rotation.set(rx, ry, 0);
    root.add(line);
    return line;
  });

  const N = 520;
  const beatPos = new Float32Array(N * 3), beatCol = new Float32Array(N * 3);
  const beatGeo = new THREE.BufferGeometry();
  beatGeo.setAttribute('position', new THREE.BufferAttribute(beatPos, 3));
  beatGeo.setAttribute('color', new THREE.BufferAttribute(beatCol, 3));
  const beat = new THREE.Line(beatGeo, new THREE.LineBasicMaterial({ vertexColors: true }));
  beat.rotation.x = -0.36;
  root.add(beat);

  const dot = document.createElement('canvas');
  dot.width = dot.height = 64;
  const d = dot.getContext('2d');
  d.fillStyle = '#fff'; d.beginPath(); d.arc(32, 32, 28, 0, 7); d.fill();
  const cellPos = new Float32Array(150 * 3);
  for (let i = 0; i < 150; i++) {
    const u = Math.random() * 2 - 1, t = Math.random() * Math.PI * 2, r = 1.9 + Math.random() * 1.7, q = Math.sqrt(1 - u * u);
    cellPos.set([Math.cos(t) * q * r, u * r * 0.8, Math.sin(t) * q * r], i * 3);
  }
  const cellGeo = new THREE.BufferGeometry();
  cellGeo.setAttribute('position', new THREE.BufferAttribute(cellPos, 3));
  const cells = new THREE.Points(cellGeo, new THREE.PointsMaterial({ size: 0.055, map: new THREE.CanvasTexture(dot), color: 0x2b59ff, transparent: true, opacity: 0.4, depthWrite: false }));
  root.add(cells);

  let level = 0, smooth = 0, state = 'idle', phase = 0, last = performance.now(), t = 0;
  const mouse = { x: 0, y: 0 };
  addEventListener('pointermove', (e) => { mouse.x = e.clientX / innerWidth - 0.5; mouse.y = e.clientY / innerHeight - 0.5; }, { passive: true });

  function resize() {
    const { clientWidth: w, clientHeight: h } = canvas.parentElement;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    const half = Math.tan((camera.fov * Math.PI) / 360);
    camera.position.z = 3.0 / (half * Math.min(1, camera.aspect));
    camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(canvas.parentElement);
  resize();

  const ink = new THREE.Color('#0c1b3d'), bg = new THREE.Color('#e9edf8'), tmp = new THREE.Color();
  function frame(now) {
    const dt = Math.min((now - last) / 1000, 0.05);
    last = now; t += dt;
    const fake = state === 'speaking' ? 0.42 + 0.3 * Math.sin(t * 9) * Math.sin(t * 3.7) : state === 'thinking' ? 0.22 : state === 'alert' ? 0.6 : 0;
    smooth += (Math.max(level, fake) - smooth) * 0.14;
    const bpm = state === 'alert' ? 128 : state === 'thinking' ? 90 : 66;
    phase = (phase + (dt * bpm) / 60) % 1;
    uniforms.uTime.value = t * (state === 'thinking' ? 1.8 : 1);
    uniforms.uAmp.value = 0.08 + smooth * 0.9 + Math.max(0, ecg(phase)) * 0.07;
    col.forEach((c, i) => c.lerp(target[i], 0.06));

    // heartbeat ring: a trace that sweeps around the core with a fading tail
    const head = (t * 0.16) % 1;
    for (let i = 0; i < N; i++) {
      const u = i / (N - 1), a = u * Math.PI * 2;
      const h = ecg((u * 7) % 1) * (0.26 + smooth * 0.34);
      const r = 2.25 + h * 0.55;
      beatPos.set([Math.cos(a) * r, h * 0.5, Math.sin(a) * r], i * 3);
      const age = (head - u + 1) % 1;
      tmp.copy(state === 'alert' ? col[1] : col[0]).lerp(bg, Math.min(1, age * 1.5));
      if (age > 0.985) tmp.lerp(ink, 0.5);
      beatCol.set([tmp.r, tmp.g, tmp.b], i * 3);
    }
    beatGeo.attributes.position.needsUpdate = beatGeo.attributes.color.needsUpdate = true;

    rings[0].rotation.z += dt * 0.12; rings[1].rotation.z -= dt * 0.08;
    cells.rotation.y += dt * (0.05 + smooth * 0.25);
    cells.material.color.copy(col[0]);
    beat.rotation.y += dt * 0.09;
    root.rotation.y += (mouse.x * 0.55 - root.rotation.y) * 0.04;
    root.rotation.x += (mouse.y * 0.35 - root.rotation.x) * 0.04;
    renderer.render(scene, camera);
  }
  if (reduced) frame(last + 16); else renderer.setAnimationLoop(frame);
  document.addEventListener('visibilitychange', () => !reduced && renderer.setAnimationLoop(document.hidden ? null : frame));

  return {
    setState(s) { state = PALETTE[s] ? s : 'idle'; target = PALETTE[state].map((c) => new THREE.Color(c)); },
    setLevel(v) { level = v; },
  };
}
