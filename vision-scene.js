// Reproject the same camera samples between their ray hits and sensor pixels.
// No inference or physics engine is needed to review a recorded pose.
import * as THREE from './web_demo/vendor/three/three.module.js';
import { addRobot } from './web_demo/src/robot-mesh.js';
import { DepthCamera } from './web_demo/src/depth.js';

const smooth = THREE.MathUtils.smoothstep;

function depthPoints(camera) {
  const geometry = new THREE.BufferGeometry();
  const grid = new Float32Array(2 * camera.numPixels);
  for (let i = 0; i < camera.numPixels; i++) {
    grid[2 * i] = ((i % camera.width) + 0.5) / camera.width;
    grid[2 * i + 1] = 1 - (Math.floor(i / camera.width) + 0.5) / camera.height;
  }
  geometry.setAttribute('pixel', new THREE.BufferAttribute(grid, 2));
  const positions = new THREE.BufferAttribute(new Float32Array(3 * camera.numPixels), 3);
  const readings = new THREE.BufferAttribute(new Float32Array(camera.numPixels), 1);
  geometry.setAttribute('position', positions);
  geometry.setAttribute('reading', readings);
  const uniforms = {
    phase: { value: 0 },
    height: { value: 0 },
    rows: { value: camera.height },
    frame: { value: new THREE.Vector2() },
  };
  const material = new THREE.ShaderMaterial({
    uniforms, transparent: true, depthWrite: false,
    vertexShader: `
      attribute vec2 pixel;
      attribute float reading;
      uniform vec2 frame;
      uniform float phase, height, rows;
      varying float value, opacity, flatness;
      void main() {
        value = reading + .5;
        // A wave across the sensor peels the rows off the surfaces.
        flatness = smoothstep(0., .78, phase - .22 * (1. - pixel.y));
        vec4 view = projectionMatrix * modelViewMatrix * vec4(position, 1.);
        // Keep a return just above the surface even at grazing angles.
        view.z -= .00018;
        vec2 image = (pixel * 2. - 1.) * frame;
        gl_Position = mix(view, vec4(image * view.w, 0., view.w), flatness);
        // A value at the far limit is not a measured surface in the scene.
        opacity = value >= 1. ? smoothstep(.25, .9, flatness) : 1.;
        gl_PointSize = mix(max(3., height * .017), height * frame.y / rows, flatness);
      }`,
    fragmentShader: `
      varying float value, opacity, flatness;
      vec3 scale(float t) {
        vec3 a = mix(vec3(1.,.953,.682), vec3(1.,.58,.24), clamp(t * 4., 0., 1.));
        a = mix(a, vec3(1.,.369,.506), clamp(t * 4. - 1., 0., 1.));
        a = mix(a, vec3(.651,.451,1.), clamp(t * 4. - 2., 0., 1.));
        return mix(a, vec3(.259,.541,1.), clamp(t * 4. - 3., 0., 1.));
      }
      void main() {
        vec2 p = abs(2. * gl_PointCoord - 1.);
        float r = length(p);
        float light = 1. - smoothstep(.18, .48, r);
        float halo = pow(max(1. - r, 0.), 2.);
        float cell = 1. - smoothstep(.76, .99, max(p.x, p.y));
        float a = mix(min(1., light + .8 * halo), cell, flatness);
        gl_FragColor = vec4(scale(value) + .22 * halo * (1. - flatness), a * opacity);
      }`,
  });
  const points = new THREE.Points(geometry, material);
  points.frustumCulled = false;
  points.renderOrder = 3;
  return { points, positions, readings, uniforms };
}

// Faint lines at half-metre intervals. The floor fades out at the frame edges.
function studioFloor(box) {
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(48, 48), new THREE.ShaderMaterial({
    uniforms: {
      center: { value: new THREE.Vector2() },
      feet: { value: [new THREE.Vector3(), new THREE.Vector3()] },
      box: { value: new THREE.Vector2(box[0], box[1]) },
      halfSize: { value: new THREE.Vector2(box[7] / 2, box[8] / 2) },
      boxAxis: { value: new THREE.Vector2(box[3] ** 2 - box[6] ** 2, 2 * box[3] * box[6]) },
    },
    vertexShader: `
      varying vec2 floorXY;
      void main() {
        floorXY = (modelMatrix * vec4(position, 1.)).xy;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
      }`,
    fragmentShader: `
      varying vec2 floorXY;
      uniform vec2 center, box, halfSize, boxAxis;
      uniform vec3 feet[2];
      float foot(vec3 at) {
        vec2 delta = (floorXY - at.xy) * vec2(1., 1.6);
        return exp(-30. * dot(delta, delta) - 6. * at.z);
      }
      void main() {
        vec2 q = floorXY * 2.;
        vec2 d = abs(fract(q - .5) - .5) / fwidth(q);
        float grid = 1. - smoothstep(0., 1., min(d.x, d.y));
        float field = length((floorXY - center) * vec2(.85, 1.));
        vec2 delta = floorXY - box;
        vec2 local = vec2(dot(delta, boxAxis), dot(delta, vec2(-boxAxis.y, boxAxis.x)));
        float contact = length(max(abs(local) - halfSize, 0.));
        float shade = 1. - .88 * exp(-11. * contact);
        shade *= 1. - min(.9, foot(feet[0]) + foot(feet[1]));
        vec3 color = vec3(.066,.084,.122) + grid * vec3(.066,.078,.115);
        gl_FragColor = vec4(color * shade * (1. - smoothstep(.2, 2.9, field)), 1.);
      }`,
  }));
  return floor;
}

export function createVisionScene(canvas, meta, record) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;
  const scene = new THREE.Scene();
  const eye = new THREE.PerspectiveCamera(29, 1, 0.05, 24);
  eye.up.set(0, 0, 1);
  const world = new THREE.Group();
  scene.add(world);
  const poseRobot = addRobot(world, record.surfaces);
  const sensor = new DepthCamera(meta);
  const { points, positions, readings, uniforms } = depthPoints(sensor);
  scene.add(points);

  const sun = (color, power, x, y, z) => {
    const light = new THREE.DirectionalLight(color, power);
    light.position.set(x, y, z);
    world.add(light);
  };
  world.add(new THREE.HemisphereLight(0xeaf3ff, 0x616b85, 0.7));
  sun(0xf7faff, 4, 2, -3, 4);
  sun(0x81c5ff, 9, 1, 3, 2);
  sun(0xf0e4ff, 2.25, -4, -2, 1);
  const floor = studioFloor(record.boxes[0]);
  world.add(floor);

  for (const [x, y, z, w, qx, qy, qz, sx, sy, sz] of record.boxes) {
    const box = new THREE.Mesh(
      new THREE.BoxGeometry(sx, sy, sz),
      new THREE.MeshLambertMaterial({ color: 0x18223a }),
    );
    box.position.set(x, y, z);
    box.quaternion.set(qx, qy, qz, w).normalize();
    box.add(new THREE.LineSegments(
      new THREE.EdgesGeometry(box.geometry),
      new THREE.LineBasicMaterial({ color: 0x98b9dc, transparent: true, opacity: 0.78 }),
    ));
    world.add(box);
  }

  // A handful of rays connect the camera to actual returns on the terrain.
  const rayGeometry = new THREE.BufferGeometry();
  const samples = Math.ceil(sensor.width / 10) * Math.ceil(sensor.height / 8);
  const rays = new THREE.BufferAttribute(new Float32Array(6 * samples), 3);
  const light = new THREE.BufferAttribute(new Float32Array(6 * samples), 3);
  rayGeometry.setAttribute('position', rays);
  rayGeometry.setAttribute('color', light);
  const beam = new THREE.LineSegments(rayGeometry, new THREE.LineBasicMaterial({
    vertexColors: true, transparent: true, opacity: 0.18, depthWrite: false, blending: THREE.AdditiveBlending,
  }));
  beam.frustumCulled = false;
  world.add(beam);

  // Fade the background as one layer, so that the meshes keep occluding each other.
  const shade = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.MeshBasicMaterial({
    color: 0, transparent: true, opacity: 0, depthTest: false, depthWrite: false,
  }));
  shade.renderOrder = 2;
  shade.position.z = -1;
  eye.add(shade);
  scene.add(eye);
  let last = null;
  function capture(frame) {
    const data = { xpos: frame.pos, xmat: new Float64Array(frame.mat) };
    poseRobot(data.xpos, data.xmat);
    const feet = floor.material.uniforms.feet.value;
    feet[0].fromArray(frame.pos, 3 * 8);
    feet[1].fromArray(frame.pos, 3 * 14);
    sensor.render({ data, boxes: record.boxes }, readings.array);
    const { origin, distance, directions, rayCos, width, numPixels } = sensor;
    let rayCount = 0;
    for (let i = 0; i < numPixels; i++) {
      const offset = i * 3;
      const range = Math.min(distance[i], meta.camera.far / rayCos[i]);
      const x = origin[0] + range * directions[offset];
      const y = origin[1] + range * directions[offset + 1];
      const z = origin[2] + range * directions[offset + 2];
      positions.setXYZ(i, x, y, z);
      if ((i % width) % 10 === 3 && Math.floor(i / width) % 8 === 4) {
        // A ray with no return in range fades into the distance.
        const hit = readings.array[i] < 0.5;
        light.setXYZ(rayCount, 0.07, 0.28, 1);
        if (hit) light.setXYZ(rayCount + 1, 0.15, 0.31, 0.64);
        else light.setXYZ(rayCount + 1, 0, 0, 0);
        rays.setXYZ(rayCount++, ...origin);
        rays.setXYZ(rayCount++, x, y, z);
      }
    }
    rayGeometry.setDrawRange(0, rayCount);
    readings.needsUpdate = positions.needsUpdate = rays.needsUpdate = light.needsUpdate = true;
  }

  return function draw(index, phase, angle) {
    const frame = record.frames[index];
    if (last !== frame) {
      capture(frame);
      last = frame;
    }
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const ratio = Math.min(2, window.devicePixelRatio);
    if (!w || !h) return;
    if (canvas.width !== Math.floor(w * ratio) || canvas.height !== Math.floor(h * ratio)) {
      renderer.setDrawingBufferSize(w, h, ratio);
      eye.aspect = w / h;
      eye.updateProjectionMatrix();
      uniforms.height.value = canvas.height;
      // Give every pixel the same whole number of screen pixels. This
      // prevents stripes on the flat image, especially on small displays.
      const cell = Math.max(1, Math.floor(0.875 * canvas.height / sensor.height));
      uniforms.frame.value.set(cell * sensor.width / canvas.width, cell * sensor.height / canvas.height);
    }
    uniforms.phase.value = phase;
    const pelvis = frame.pos[3 * meta.root_body];
    const offset = pelvis - record.boxes[0][0];
    const lead = 1.06 - smooth(offset, -1.96, 0.15) + 0.62 * smooth(offset, 0.55, 1.75);
    const x = pelvis + lead;
    const y = frame.pos[3 * meta.root_body + 1];
    floor.material.uniforms.center.value.set(x, y);
    // Come alongside during the vault so that the box doesn't hide the landing.
    const side = smooth(offset, -1.2, 0.45) - smooth(offset, 1, 2.5);
    const azimuth = angle - 0.64 + 0.69 * side - 0.55 * smooth(phase, 0, 1);
    eye.position.set(x + 4.35 * Math.sin(azimuth), y - 4.35 * Math.cos(azimuth), 1.8);
    eye.lookAt(x, y, 0.52 + 0.09 * smooth(offset, -1.45, 0.15));
    world.visible = phase < 0.78;
    shade.visible = phase > 0 && world.visible;
    shade.material.opacity = smooth(phase, 0.06, 0.78);
    points.material.depthTest = phase === 0;
    renderer.render(scene, eye);
  };
}
