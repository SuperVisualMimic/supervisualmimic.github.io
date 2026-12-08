// Draws the simulator's state with three.js: the robot's visual meshes, the
// boxes, the ground, the route the terrain's clip took over it, and what the
// policy's depth camera sees.
import * as THREE from 'three';
import { OrbitControls } from '../vendor/three/OrbitControls.js';
import { RoomEnvironment } from '../vendor/three/RoomEnvironment.js';
import { headingOf } from './commander.js';
import { RECORDED_FINISH_RADIUS } from './crossing.js';

const GEOM_BOX = 6;

const THEMES = {
  dark: {
    background: 0x0a0d12, fog: [16, 58], exposure: 1.1, environment: 0.5,
    floor: ['#0e1319', '#1b2531', '#2a394b'],
    sky: 0x9db7d9, ground: 0x0a0d12, hemisphere: 0.5, key: 2.6, rim: [0x5aa2ff, 2.0],
    edge: [0xdcebff, 0.4], label: ['rgba(10, 14, 20, 0.78)', '#e8eef6'],
  },
  light: {
    background: 0xeef2f6, fog: [20, 70], exposure: 1.0, environment: 0.9,
    floor: ['#e3e8ee', '#d2d9e1', '#bcc6d1'],
    sky: 0xffffff, ground: 0xb0b8c4, hemisphere: 1.0, key: 2.2, rim: [0xbfd7ff, 0.5],
    edge: [0x1c2530, 0.3], label: ['rgba(255, 255, 255, 0.86)', '#1c2530'],
  },
};

const DEPTH_STOPS = [
  [1.0, 0.96, 0.7], [1.0, 0.62, 0.11], [0.9, 0.22, 0.27], [0.48, 0.17, 0.75], [0.11, 0.21, 0.34],
];

// Colour of a depth from near (0, warm) to far (1, cool), as [r, g, b] in 0..1.
export function depthColor(t) {
  const x = Math.min(Math.max(t, 0), 1) * (DEPTH_STOPS.length - 1);
  const i = Math.min(Math.floor(x), DEPTH_STOPS.length - 2), f = x - i;
  const a = DEPTH_STOPS[i], b = DEPTH_STOPS[i + 1];
  return [a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), a[2] + f * (b[2] - a[2])];
}

const HEIGHT_STOPS = [[0.2, 0x2dd4bf], [0.6, 0x38bdf8], [0.95, 0xa78bfa], [1.35, 0xfb923c]];

// Boxes are coloured by how high their top is: low steps to the tall wall.
function heightColor(top) {
  const color = new THREE.Color();
  if (top <= HEIGHT_STOPS[0][0]) return color.setHex(HEIGHT_STOPS[0][1]);
  for (let i = 1; i < HEIGHT_STOPS.length; i++) {
    if (top <= HEIGHT_STOPS[i][0]) {
      const f = (top - HEIGHT_STOPS[i - 1][0]) / (HEIGHT_STOPS[i][0] - HEIGHT_STOPS[i - 1][0]);
      return color.setHex(HEIGHT_STOPS[i - 1][1]).lerp(new THREE.Color(HEIGHT_STOPS[i][1]), f);
    }
  }
  return color.setHex(HEIGHT_STOPS[HEIGHT_STOPS.length - 1][1]);
}

// One metre of floor: a fine line every half metre, a stronger one every metre.
function gridTexture([base, minor, major], anisotropy) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 256;
  const context = canvas.getContext('2d');
  context.fillStyle = base;
  context.fillRect(0, 0, 256, 256);
  context.fillStyle = minor;
  context.fillRect(127, 0, 2, 256);
  context.fillRect(0, 127, 256, 2);
  context.fillStyle = major;
  context.fillRect(0, 0, 256, 3);
  context.fillRect(0, 0, 3, 256);
  const texture = new THREE.CanvasTexture(canvas);
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  texture.repeat.set(240, 240);
  texture.anisotropy = anisotropy;
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function labelSprite(text, [fill, ink]) {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 112;
  const context = canvas.getContext('2d');
  context.font = '600 52px system-ui, sans-serif';
  const width = Math.min(context.measureText(text).width + 64, 512);
  context.fillStyle = fill;
  context.beginPath();
  context.roundRect((512 - width) / 2, 12, width, 88, 44);
  context.fill();
  context.fillStyle = ink;
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.fillText(text, 256, 58);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  // The same size on screen however near the camera comes.
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial(
    { map: texture, depthTest: false, transparent: true, sizeAttenuation: false }));
  sprite.scale.set(0.16, 0.035, 1);
  sprite.renderOrder = 10;
  return sprite;
}

// A flat 5 cm stripe. Advancing its draw range reveals the route already covered.
function routeStripe(points, color) {
  const vertices = [], indices = [];
  points.forEach((p, i) => {
    const before = points[Math.max(0, i - 1)], after = points[Math.min(i + 1, points.length - 1)];
    const dx = after.x - before.x, dy = after.y - before.y;
    const scale = 0.025 / (Math.hypot(dx, dy) || 1);
    vertices.push(p.x - dy * scale, p.y + dx * scale, p.z, p.x + dy * scale, p.y - dx * scale, p.z);
    if (i > 0) {
      const j = 2 * i;
      indices.push(j - 2, j - 1, j, j, j - 1, j + 1);
    }
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
  geometry.setIndex(indices);
  geometry.setDrawRange(0, 0);
  return new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide }));
}

export class Viewer {
  // robotMesh: the robot's visual meshes (assets/robot.bin.gz), laid out as
  // sim.meta.robot_mesh lists them.
  constructor(container, sim, depthCamera, theme, robotMesh, runHud) {
    THREE.Object3D.DEFAULT_UP.set(0, 0, 1);
    this.sim = sim;
    this.depthCamera = depthCamera;
    this.runHud = runHud;
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    container.appendChild(this.renderer.domElement);

    this.scene = new THREE.Scene();
    this.scene.fog = new THREE.Fog(0x000000, 10, 50);
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    this.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    this.camera = new THREE.PerspectiveCamera(42, 1, 0.05, 250);
    this.camera.position.set(-1.6, -4.4, 1.9);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.target.set(0, 0, 0.8);
    this.controls.enableDamping = true;
    this.controls.maxPolarAngle = 0.495 * Math.PI;
    this.controls.minDistance = 1.2;
    this.controls.maxDistance = 30;

    this.hemisphere = new THREE.HemisphereLight(0xffffff, 0x000000, 1);
    this.key = new THREE.DirectionalLight(0xffffff, 2);
    this.key.castShadow = true;
    this.key.shadow.mapSize.set(2048, 2048);
    this.key.shadow.bias = -0.0004;
    const shadow = this.key.shadow.camera;
    shadow.left = shadow.bottom = -6;
    shadow.right = shadow.top = 6;
    shadow.near = 1;
    shadow.far = 40;
    this.rim = new THREE.DirectionalLight(0xffffff, 1);
    this.scene.add(this.hemisphere, this.key, this.key.target, this.rim, this.rim.target);

    this.floor = new THREE.Mesh(
      new THREE.PlaneGeometry(240, 240), new THREE.MeshStandardMaterial({ roughness: 0.92 }));
    this.floor.receiveShadow = true;
    this.scene.add(this.floor);

    this.geoms = [];
    this.parts = [];
    this.boxes = new Map();
    this._buildRobot(robotMesh);
    this._build();
    this._buildCameraView();
    this.course = null;
    this.names = [];
    this.labels = [];
    this.overlay = null;
    this.mode = 'follow';
    this._last = new THREE.Vector3();
    this._first = true;
    this._yaw = 0;
    this.setTheme(theme);
    this.resize();
    window.addEventListener('resize', () => this.resize());
    new ResizeObserver(() => this._frameCamera()).observe(runHud);
  }

  // The robot: each mesh rides on its body. The file is 16-bit words, their low
  // bytes first and then their high bytes. Per mesh: its vertices on a 16-bit
  // grid over its bounding box, each as the step from the vertex before with
  // the sign in the lowest bit; then its triangles, each corner as 0 for the
  // next vertex not yet used or as how far back from it (tools/build_assets.py).
  _buildRobot(bytes) {
    const count = bytes.length >> 1;
    let at = 0;
    const word = () => bytes[at] | (bytes[count + at++] << 8);
    for (const part of this.sim.meta.robot_mesh) {
      const positions = new Float32Array(3 * part.vertices);
      const scale = part.low.map((low, axis) => (part.high[axis] - low) / 65535);
      const grid = [0, 0, 0];
      for (let v = 0; v < part.vertices; v++) {
        for (let axis = 0; axis < 3; axis++) {
          const step = word();
          grid[axis] = (grid[axis] + ((step >>> 1) ^ -(step & 1))) & 0xffff;
          positions[3 * v + axis] = part.low[axis] + scale[axis] * grid[axis];
        }
      }
      const indices = new Uint16Array(3 * part.faces);
      let unused = 0;
      for (let i = 0; i < indices.length; i++) {
        const back = word();
        indices[i] = back === 0 ? unused++ : unused - back;
      }
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
      geometry.setIndex(new THREE.BufferAttribute(indices, 1));
      geometry.computeVertexNormals();
      const [r, g, b] = part.color;
      // The robot's shell is painted metal, its joints and soles dark rubber.
      const bright = 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.4;
      const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({
        color: new THREE.Color().setRGB(r, g, b, THREE.SRGBColorSpace),
        roughness: bright ? 0.38 : 0.62, metalness: bright ? 0.45 : 0.15,
      }));
      mesh.receiveShadow = true;
      mesh.castShadow = true;
      mesh.matrixAutoUpdate = false;
      this.scene.add(mesh);
      this.parts.push({ body: part.body, mesh });
    }
  }

  // The boxes of the terrain.
  _build() {
    const model = this.sim.model;
    const type = model.geom_type;
    const boxGeometry = new THREE.BoxGeometry(1, 1, 1);
    const edgeGeometry = new THREE.EdgesGeometry(boxGeometry);
    this.sim.meta.boxes.geoms.forEach((g, slot) => {
      if (type[g] !== GEOM_BOX) throw new Error(`geom ${g} is not a box`);
      const mesh = new THREE.Mesh(
        boxGeometry, new THREE.MeshStandardMaterial({ roughness: 0.72, metalness: 0.05 }));
      mesh.receiveShadow = true;
      mesh.add(new THREE.LineSegments(edgeGeometry, new THREE.LineBasicMaterial({ transparent: true })));
      this.boxes.set(slot, mesh);
      mesh.castShadow = true;
      mesh.matrixAutoUpdate = false;
      this.scene.add(mesh);
      this.geoms.push({ id: g, mesh });
    });
  }

  // What the policy's camera sees: its field of view as a wire cone, and the
  // point each pixel's ray meets, in the colours of the depth image.
  _buildCameraView() {
    const count = this.depthCamera.numPixels;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(3 * count), 3));
    geometry.setAttribute('color', new THREE.BufferAttribute(new Float32Array(3 * count), 3));
    this.cloud = new THREE.Points(geometry, new THREE.PointsMaterial({
      size: 0.028, vertexColors: true, transparent: true, opacity: 0.9, depthWrite: false,
    }));
    this.cloud.frustumCulled = false;
    const cone = new THREE.BufferGeometry();
    cone.setAttribute('position', new THREE.BufferAttribute(new Float32Array(3 * 16), 3));
    this.cone = new THREE.LineSegments(
      cone, new THREE.LineBasicMaterial({ color: 0xffc857, transparent: true, opacity: 0.75 }));
    this.cone.frustumCulled = false;
    this.cameraView = new THREE.Group();
    this.cameraView.add(this.cloud, this.cone);
    this.scene.add(this.cameraView);
  }

  _updateCameraView() {
    const { origin, directions, distance, rayCos, numPixels, width, height } = this.depthCamera;
    const { near, far } = this.depthCamera.camera;
    const position = this.cloud.geometry.attributes.position, color = this.cloud.geometry.attributes.color;
    for (let i = 0; i < numPixels; i++) {
      const metres = distance[i] * rayCos[i];
      if (metres >= far || metres < near) {
        position.setXYZ(i, 0, 0, -1e4);
        continue;
      }
      position.setXYZ(i,
        origin[0] + directions[3 * i] * distance[i],
        origin[1] + directions[3 * i + 1] * distance[i],
        origin[2] + directions[3 * i + 2] * distance[i]);
      const [r, g, b] = depthColor((metres - near) / (far - near));
      color.setXYZ(i, r, g, b);
    }
    position.needsUpdate = true;
    color.needsUpdate = true;
    // The cone: from the camera to the corners of its image one metre out.
    const corners = [0, width - 1, numPixels - 1, (height - 1) * width].map((i) => [
      origin[0] + directions[3 * i] / rayCos[i],
      origin[1] + directions[3 * i + 1] / rayCos[i],
      origin[2] + directions[3 * i + 2] / rayCos[i],
    ]);
    const line = this.cone.geometry.attributes.position;
    corners.forEach((corner, k) => {
      const next = corners[(k + 1) % 4];
      line.setXYZ(4 * k, origin[0], origin[1], origin[2]);
      line.setXYZ(4 * k + 1, ...corner);
      line.setXYZ(4 * k + 2, ...corner);
      line.setXYZ(4 * k + 3, ...next);
    });
    line.needsUpdate = true;
  }

  setCameraView(shown) {
    this.cameraView.visible = shown;
  }

  setTheme(name) {
    const theme = this.theme = THEMES[name] ?? THEMES.dark;
    this.scene.background = new THREE.Color(theme.background);
    this.scene.fog.color.setHex(theme.background);
    [this.scene.fog.near, this.scene.fog.far] = theme.fog;
    this.scene.environmentIntensity = theme.environment;
    this.renderer.toneMappingExposure = theme.exposure;
    this.hemisphere.color.setHex(theme.sky);
    this.hemisphere.groundColor.setHex(theme.ground);
    this.hemisphere.intensity = theme.hemisphere;
    this.key.intensity = theme.key;
    this.rim.color.setHex(theme.rim[0]);
    this.rim.intensity = theme.rim[1];
    this.floor.material.map?.dispose();
    this.floor.material.map = gridTexture(theme.floor, this.renderer.capabilities.getMaxAnisotropy());
    this.floor.material.needsUpdate = true;
    this.edgeColor = new THREE.Color(theme.edge[0]);
    this.routeColor = new THREE.Color(getComputedStyle(document.documentElement).getPropertyValue('--accent').trim());
    for (const mesh of this.boxes.values()) {
      mesh.children[0].material.color.copy(this.edgeColor);
      mesh.children[0].material.opacity = theme.edge[1];
    }
    if (this.course) this._buildCourseOverlay();
  }

  // The boxes in their colours, the route over them and a label per obstacle.
  showCourse(course, names) {
    this.course = course;
    this.names = names;
    this.crossedAt = course.obstacles.map(() => -Infinity);
    this._first = true;
    this._buildCourseOverlay();
  }

  _buildCourseOverlay() {
    const { course, names } = this;
    course.boxes.forEach((box, slot) => {
      this.boxes.get(slot)?.material.color.copy(heightColor(box[2] + 0.5 * box[9]));
    });
    if (this.overlay) {
      this.scene.remove(this.overlay);
      this.overlay.traverse((object) => {
        object.geometry?.dispose();
        object.material?.map?.dispose();
        object.material?.dispose();
      });
    }
    const overlay = this.overlay = new THREE.Group();
    const points = course.path.map(([x, y]) => new THREE.Vector3(x, y, 0.02));
    const route = this.remainingRoute = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints(points),
      new THREE.LineDashedMaterial({ color: this.routeColor, dashSize: 0.22, gapSize: 0.14, transparent: true, opacity: 0.7 }));
    route.computeLineDistances();
    this.coveredRoute = routeStripe(points, this.routeColor);
    const radius = course.finishRadius ?? RECORDED_FINISH_RADIUS;
    const end = new THREE.Mesh(
      new THREE.RingGeometry(radius - 0.04, radius + 0.04, 64),
      new THREE.MeshBasicMaterial({ color: this.routeColor, side: THREE.DoubleSide }));
    end.position.set(course.end[0], course.end[1], 0.021);
    overlay.add(route, this.coveredRoute, end);
    this.labels = [];
    course.obstacles.forEach((obstacle, index) => {
      const boxes = obstacle.boxes.map((k) => course.boxes[k]);
      if (boxes.length === 0) return;
      const sprite = labelSprite(`${index + 1}  ${names[index]}`, this.theme.label);
      this.labels[index] = sprite;
      sprite.position.set(
        boxes.reduce((sum, box) => sum + box[0], 0) / boxes.length,
        boxes.reduce((sum, box) => sum + box[1], 0) / boxes.length,
        Math.max(...boxes.map((box) => box[2] + 0.5 * box[9])) + 0.4);
      overlay.add(sprite);
    });
    this.scene.add(overlay);
  }

  updateRoute({ crossed, entered, percent, routeFrame }, clock) {
    const count = this.course.path.length;
    const reached = percent === 100 ? count - 1 : routeFrame;
    this.remainingRoute.geometry.setDrawRange(reached, count - reached);
    this.coveredRoute.geometry.setDrawRange(0, 6 * reached);
    this.directorObstacle = crossed.indexOf(false);
    this.directorCrossing = entered[this.directorObstacle] ?? false;
    crossed.forEach((done, index) => {
      if (done && this.crossedAt[index] === -Infinity) this.crossedAt[index] = clock;
      const age = clock - this.crossedAt[index];
      const pulse = Math.max(0, 1 - age / 0.8);
      for (const slot of this.course.obstacles[index].boxes) {
        const edge = this.boxes.get(slot).children[0].material;
        edge.color.copy(this.edgeColor).lerp(this.routeColor, pulse);
        edge.opacity = THREE.MathUtils.lerp(this.theme.edge[1], 1, pulse);
      }
      // Keep the side shot through touchdown before framing the next approach.
      if (age < 0.9) {
        this.directorObstacle = index;
        this.directorCrossing = true;
      }
      if (this.labels[index]) this.labels[index].material.opacity = done ? 0.3 : 1;
    });
  }

  // 'follow' keeps the angle the mouse set, 'chase' rides behind the robot,
  // 'side' beside it, and 'free' leaves the camera where it is.
  setCameraMode(mode) {
    this.mode = mode;
    this.controls.enabled = mode === 'follow' || mode === 'free';
    this._first = true;
    this._frameCamera();
  }

  resize() {
    const element = this.renderer.domElement.parentElement;
    const width = element.clientWidth || 1280, height = element.clientHeight || 720;
    this.renderer.setSize(width, height);
    this._frameCamera();
  }

  _frameCamera() {
    const { clientWidth: width, clientHeight: height } = this.renderer.domElement;
    if (!width || !height) return;
    this.camera.aspect = width / height;
    this.camera.zoom = 1;
    if (this.mode === 'director') {
      // Compose in the visible area above the pad, including when Drive is opened in the embed.
      const bottom = Math.min(height * 0.45, height - this.runHud.getBoundingClientRect().top + 10);
      const top = Math.min(36, height * 0.08);
      this.camera.zoom = (height - bottom - top) / height;
      this.camera.setViewOffset(width, height, 0, (bottom - top) / 2, width, height);
    } else {
      this.camera.clearViewOffset();
    }
  }

  _aimDirector(pelvis, yaw) {
    const obstacle = this.course.obstacles[this.directorObstacle];
    const entry = obstacle ? this.course.path[obstacle.first] : this.course.end;
    const dx = entry[0] - pelvis.x, dy = entry[1] - pelvis.y;
    const distance = Math.hypot(dx, dy);
    const side = this.directorCrossing ? 1 : obstacle ? 1 - THREE.MathUtils.smoothstep(distance, 0.45, 1.9) : 0;
    // Use the crossing direction here so a roll of the pelvis cannot swing the camera.
    const approach = distance > 0.35 ? Math.atan2(dy, dx) : yaw;
    let bearing = approach;
    if (obstacle) {
      const turn = Math.atan2(obstacle.heading[1], obstacle.heading[0]) - approach;
      bearing += side * Math.atan2(Math.sin(turn), Math.cos(turn));
    }
    const shotAngle = bearing - Math.PI * (0.74 - 0.24 * side);
    const now = performance.now() / 1000;
    const elapsed = Math.min(0.1, now - (this.directorTime ?? now));
    this.directorTime = now;
    const ease = this._first ? 1 : 1 - Math.exp(-5 * elapsed);
    if (this._first) this.directorAngle = shotAngle;
    const turn = shotAngle - this.directorAngle;
    this.directorAngle += ease * Math.atan2(Math.sin(turn), Math.cos(turn));

    const aspect = this.camera.aspect;
    const lead = Math.min(distance, aspect < 0.8 ? 0.85 : 1.55) * (0.52 - 0.34 * side);
    const target = new THREE.Vector3(pelvis.x + lead * Math.cos(bearing), pelvis.y + lead * Math.sin(bearing),
      Math.max(0.65, pelvis.z * 0.87));
    this.controls.target.lerp(target, ease);
    const range = (4.7 - 0.9 * side) * Math.max(1, 0.78 / aspect);
    const eye = target.clone().add(new THREE.Vector3(range * Math.cos(this.directorAngle),
      range * Math.sin(this.directorAngle), 1.35 - 0.45 * side));
    this.camera.position.lerp(eye, ease);
    this.camera.lookAt(this.controls.target);
  }

  _aim() {
    const qpos = this.sim.data.qpos;
    const pelvis = new THREE.Vector3(qpos[0], qpos[1], Math.max(qpos[2], 0.5));
    // The heading the camera goes by turns slowly: a vault spins the pelvis.
    const yaw = headingOf(qpos.subarray(3, 7));
    if (this._first) this._yaw = yaw;
    this._yaw += 0.04 * Math.atan2(Math.sin(yaw - this._yaw), Math.cos(yaw - this._yaw));
    const ahead = new THREE.Vector3(Math.cos(this._yaw), Math.sin(this._yaw), 0);
    if (this.mode === 'follow') {
      if (this._first) {
        const offset = this.camera.position.clone().sub(this.controls.target);
        this.controls.target.copy(pelvis);
        this.camera.position.copy(pelvis).add(offset);
      } else {
        const delta = pelvis.clone().sub(this._last);
        this.controls.target.add(delta);
        this.camera.position.add(delta);
      }
      this.controls.update();
    } else if (this.mode === 'director') {
      this._aimDirector(pelvis, this._yaw);
    } else if (this.mode === 'free') {
      this.controls.update();
    } else {
      const wanted = this.mode === 'chase'
        ? pelvis.clone().addScaledVector(ahead, -3.6).add(new THREE.Vector3(0, 0, 1.25))
        : pelvis.clone().add(new THREE.Vector3(ahead.y, -ahead.x, 0).multiplyScalar(4.8))
          .add(new THREE.Vector3(0, 0, 0.7));
      wanted.z = Math.max(wanted.z, 0.4);
      this.camera.position.lerp(wanted, this._first ? 1 : 0.07);
      this.controls.target.lerp(
        pelvis.clone().addScaledVector(ahead, this.mode === 'chase' ? 1.0 : 0.3), this._first ? 1 : 0.2);
      this.camera.lookAt(this.controls.target);
    }
    this._first = false;
    this._last.copy(pelvis);
    this._aimLights(pelvis, ahead);
  }

  _aimLights(pelvis, ahead) {
    this.key.position.copy(pelvis).add(new THREE.Vector3(-4, -6, 12));
    this.key.target.position.copy(pelvis);
    this.rim.position.copy(pelvis).addScaledVector(ahead, 6).add(new THREE.Vector3(0, 0, 4));
    this.rim.target.position.copy(pelvis);
  }

  render() {
    const { sim } = this;
    const xpos = sim.data.geom_xpos, xmat = sim.data.geom_xmat, size = sim.model.geom_size;
    for (const { id, mesh } of this.geoms) {
      const p = 3 * id, r = 9 * id;
      mesh.visible = xpos[p + 2] > -100;
      const sx = 2 * size[p], sy = 2 * size[p + 1], sz = 2 * size[p + 2];
      mesh.matrix.set(
        xmat[r] * sx, xmat[r + 1] * sy, xmat[r + 2] * sz, xpos[p],
        xmat[r + 3] * sx, xmat[r + 4] * sy, xmat[r + 5] * sz, xpos[p + 1],
        xmat[r + 6] * sx, xmat[r + 7] * sy, xmat[r + 8] * sz, xpos[p + 2],
        0, 0, 0, 1);
      mesh.matrixWorldNeedsUpdate = true;
    }
    this._poseRobot(sim.data.xpos, sim.data.xmat);
    if (this.cameraView.visible) this._updateCameraView();
    this._aim();
    this.renderer.render(this.scene, this.camera);
  }

  _poseRobot(pos, mat) {
    for (const { body, mesh } of this.parts) {
      const p = 3 * body, r = 9 * body;
      mesh.matrix.set(
        mat[r], mat[r + 1], mat[r + 2], pos[p],
        mat[r + 3], mat[r + 4], mat[r + 5], pos[p + 1],
        mat[r + 6], mat[r + 7], mat[r + 8], pos[p + 2],
        0, 0, 0, 1);
      mesh.matrixWorldNeedsUpdate = true;
    }
  }

  renderReplay(frame, obstacle) {
    this._poseRobot(frame.pos, frame.mat);
    const target = new THREE.Vector3().fromArray(frame.pos, 3 * this.sim.meta.root_body);
    target.z = Math.max(0.65, target.z * 0.9);
    const [dx, dy] = obstacle.heading;
    const range = 3.9 * Math.max(1, 0.78 / this.camera.aspect);
    const camera = this.replayCamera ??= new THREE.PerspectiveCamera();
    camera.copy(this.camera, false);
    camera.zoom = 1;
    camera.clearViewOffset();
    camera.position.set(target.x + dy * range, target.y - dx * range, target.z + 1.05);
    camera.lookAt(target);
    this._aimLights(target, new THREE.Vector3(dx, dy, 0));
    const sight = this.cameraView.visible;
    this.cameraView.visible = this.overlay.visible = false;
    this.renderer.render(this.scene, camera);
    this.cameraView.visible = sight;
    this.overlay.visible = true;
  }

  snapshot() {
    this.render();
    return this.renderer.domElement.toDataURL('image/png');
  }
}
