import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'

const D2R = Math.PI / 180
const G = {
  baseHeight: 0.165,
  link1: 0.31,
  link2: 0.285,
  wristOffset: 0.048,
  flangeOffset: 0.066,
  toolLength: 0.112,
}

const COLORS = {
  ground: 0x181b16,
  plate: 0x272a23,
  shell: 0xe4ded0,
  shellShade: 0xc8c0b0,
  graphite: 0x252821,
  graphiteLight: 0x3e4238,
  orange: 0xef5b24,
  orangeDeep: 0xb83b14,
  copper: 0xb9794b,
  steel: 0x999b91,
  rubber: 0x11130f,
  pcb: 0x1f6b4f,
}

function material(color, roughness = 0.55, metalness = 0.15) {
  return new THREE.MeshStandardMaterial({ color, roughness, metalness })
}

function addShadow(mesh, cast = true, receive = false) {
  mesh.castShadow = cast
  mesh.receiveShadow = receive
  return mesh
}

function cylinder(radiusTop, radiusBottom, height, mat, segments = 40) {
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(radiusTop, radiusBottom, height, segments), mat)
  mesh.castShadow = true
  mesh.receiveShadow = true
  return mesh
}

function bearing(width, radius, mat, accentMat) {
  const group = new THREE.Group()
  const geom = new THREE.CylinderGeometry(radius, radius, width, 48)
  geom.rotateX(Math.PI / 2)
  const body = new THREE.Mesh(geom, mat)
  addShadow(body, true, true)
  group.add(body)

  const rimGeom = new THREE.TorusGeometry(radius * 0.72, 0.0035, 8, 48)
  const rim = new THREE.Mesh(rimGeom, accentMat)
  rim.position.z = width / 2 + 0.001
  group.add(rim)
  const backRim = rim.clone()
  backRim.position.z = -width / 2 - 0.001
  group.add(backRim)

  const hubGeom = new THREE.CylinderGeometry(radius * 0.28, radius * 0.28, width + 0.01, 32)
  hubGeom.rotateX(Math.PI / 2)
  const hub = new THREE.Mesh(hubGeom, mat)
  group.add(hub)
  return group
}

function boltRing(group, count, radius, y, mat, size = 0.007, zOffset = 0) {
  const geo = new THREE.CylinderGeometry(size, size, 0.008, 6)
  for (let i = 0; i < count; i += 1) {
    const angle = (i / count) * Math.PI * 2
    const bolt = new THREE.Mesh(geo, mat)
    bolt.position.set(Math.cos(angle) * radius, y, Math.sin(angle) * radius + zOffset)
    bolt.castShadow = true
    group.add(bolt)
  }
}

function createClawFingerGeometry() {
  const shape = new THREE.Shape()
  shape.moveTo(0.008, 0.000)
  shape.lineTo(0.038, 0.000)
  shape.quadraticCurveTo(0.052, 0.045, 0.048, 0.085)
  shape.quadraticCurveTo(0.044, 0.116, 0.030, 0.136)
  shape.quadraticCurveTo(0.018, 0.151, 0.006, 0.143)
  shape.quadraticCurveTo(-0.003, 0.134, 0.004, 0.120)
  shape.quadraticCurveTo(0.020, 0.100, 0.018, 0.072)
  shape.quadraticCurveTo(0.016, 0.035, 0.008, 0.000)
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth: 0.034,
    bevelEnabled: true,
    bevelSegments: 3,
    bevelSize: 0.0026,
    bevelThickness: 0.0026,
    curveSegments: 20,
  })
  geometry.translate(0, 0, -0.017)
  return geometry
}

function createCarbonTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = 256
  canvas.height = 256
  const ctx = canvas.getContext('2d')
  ctx.fillStyle = '#d7d8cf'
  ctx.fillRect(0, 0, 256, 256)
  ctx.lineWidth = 2
  for (let i = -256; i < 512; i += 8) {
    ctx.strokeStyle = i % 16 === 0 ? 'rgba(80, 84, 76, 0.20)' : 'rgba(255, 255, 255, 0.16)'
    ctx.beginPath()
    ctx.moveTo(i, 0)
    ctx.lineTo(i + 256, 256)
    ctx.stroke()
    ctx.beginPath()
    ctx.moveTo(i + 256, 0)
    ctx.lineTo(i, 256)
    ctx.stroke()
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.wrapS = THREE.RepeatWrapping
  texture.wrapT = THREE.RepeatWrapping
  texture.repeat.set(2.4, 4.2)
  texture.anisotropy = 8
  return texture
}

function createBrushedTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = 256
  canvas.height = 256
  const ctx = canvas.getContext('2d')
  ctx.fillStyle = '#d4d5cd'
  ctx.fillRect(0, 0, 256, 256)
  for (let i = 0; i < 700; i += 1) {
    const x = Math.random() * 256
    const y = Math.random() * 256
    const length = 18 + Math.random() * 120
    ctx.strokeStyle = `rgba(${Math.random() > 0.5 ? '255,255,250' : '74,78,70'}, ${0.05 + Math.random() * 0.12})`
    ctx.beginPath()
    ctx.moveTo(x, y)
    ctx.lineTo(x, y + length)
    ctx.stroke()
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.wrapS = THREE.RepeatWrapping
  texture.wrapT = THREE.RepeatWrapping
  texture.repeat.set(1.6, 3.5)
  texture.anisotropy = 8
  return texture
}

function createFloorTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 512
  const ctx = canvas.getContext('2d')
  const gradient = ctx.createRadialGradient(256, 256, 20, 256, 256, 260)
  gradient.addColorStop(0, '#30332a')
  gradient.addColorStop(0.38, '#242720')
  gradient.addColorStop(0.72, '#1a1d17')
  gradient.addColorStop(1, '#12140f')
  ctx.fillStyle = gradient
  ctx.fillRect(0, 0, 512, 512)
  for (let i = 0; i < 2400; i += 1) {
    const alpha = Math.random() * 0.025
    ctx.fillStyle = `rgba(255, 245, 220, ${alpha})`
    ctx.fillRect(Math.random() * 512, Math.random() * 512, 1, 1)
  }
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.anisotropy = 8
  return texture
}

function createPlaqueTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 256
  const ctx = canvas.getContext('2d')
  ctx.fillStyle = '#20231d'
  ctx.fillRect(0, 0, 512, 256)
  ctx.strokeStyle = '#77796c'
  ctx.lineWidth = 3
  ctx.strokeRect(12, 12, 488, 232)
  ctx.fillStyle = '#ece6d8'
  ctx.font = '700 48px Archivo, Arial, sans-serif'
  ctx.fillText('AXIS A6', 34, 86)
  ctx.fillStyle = '#ef5b24'
  ctx.fillRect(34, 108, 84, 8)
  ctx.fillStyle = '#a9ab9e'
  ctx.font = '500 24px "IBM Plex Mono", monospace'
  ctx.fillText('CELL 07  /  SER. 06-0217', 34, 158)
  ctx.fillStyle = '#6f7265'
  ctx.font = '400 18px "IBM Plex Mono", monospace'
  ctx.fillText('6 AXIS COLLABORATIVE ARM', 34, 196)
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.anisotropy = 8
  return texture
}

function createLabelTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 192
  const ctx = canvas.getContext('2d')
  ctx.clearRect(0, 0, canvas.width, canvas.height)
  ctx.fillStyle = '#242720'
  ctx.font = '600 62px Archivo, Arial, sans-serif'
  ctx.fillText('AXIS  A6', 26, 86)
  ctx.fillStyle = '#e65420'
  ctx.fillRect(26, 110, 92, 9)
  ctx.fillStyle = '#53554b'
  ctx.font = '500 28px "IBM Plex Mono", monospace'
  ctx.fillText('SER. 06-0217', 26, 160)
  const texture = new THREE.CanvasTexture(canvas)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.anisotropy = 8
  return texture
}

function addCable(parent, points, radius = 0.009) {
  const curve = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)))
  const tube = new THREE.Mesh(
    new THREE.TubeGeometry(curve, 32, radius, 8, false),
    new THREE.MeshStandardMaterial({ color: COLORS.rubber, roughness: 0.92, metalness: 0.05 }),
  )
  tube.castShadow = true
  parent.add(tube)
  return tube
}

export class ArmScene {
  constructor(canvas, { onMarkers, onReady } = {}) {
    this.canvas = canvas
    this.onMarkers = onMarkers
    this.onReady = onReady
    this.disposed = false
    this.current = [30, -5, 60, 25, 70, 0]
    this.desired = [...this.current]
    this.targetJoints = [...this.current]
    this.markerClock = 0
    this.reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
    this.trailPoints = []
    this.cameraTween = null
    this.motion = null
    this.gripperMotion = null
    this.commandDurationMs = 0.8
    this.gripperDurationMs = 0.8
    this.viewName = 'iso'

    this.scene = new THREE.Scene()
    this.scene.background = new THREE.Color(COLORS.ground)
    this.scene.fog = new THREE.Fog(COLORS.ground, 3.6, 7.4)

    this.camera = new THREE.PerspectiveCamera(31, 1, 0.05, 30)
    this.camera.position.set(1.75, 1.42, 1.98)

    this.renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
    })
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.8))
    this.renderer.outputColorSpace = THREE.SRGBColorSpace
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping
    this.renderer.toneMappingExposure = 1.08
    this.renderer.shadowMap.enabled = true
    this.renderer.shadowMap.type = THREE.PCFShadowMap

    this.controls = new OrbitControls(this.camera, canvas)
    this.controls.enableDamping = true
    this.controls.dampingFactor = 0.08
    this.controls.target.set(0, 0.57, 0)
    this.controls.minDistance = 0.75
    this.controls.maxDistance = 3.4
    this.controls.maxPolarAngle = Math.PI * 0.495
    this.controls.enablePan = false
    this.controls.rotateSpeed = 0.55
    this.controls.zoomSpeed = 0.7
    this.controls.update()

    this._setupEnvironment()
    this._setupLights()
    this._buildFloor()
    this.arm = this._buildArm()
    this.scene.add(this.arm.root)

    this._buildTargetMarker()
    this._buildTrail()
    this._applyArmAngles(this.current)
    this._prepareOverlayPositions()

    this._lastFrame = performance.now()
    this._onResize = this.resize.bind(this)
    this.resizeObserver = new ResizeObserver(this._onResize)
    this.resizeObserver.observe(canvas.parentElement)
    this.resize()

    if (!this.reducedMotion) {
      this.cameraTween = {
        from: this.camera.position.clone(),
        to: new THREE.Vector3(1.75, 1.42, 1.98),
        start: performance.now(),
        duration: 900,
      }
      this.camera.position.set(1.88, 1.54, 2.12)
    }

    this.renderer.setAnimationLoop(() => this._tick())
    this.onReady?.()
  }

  _setupEnvironment() {
    const pmrem = new THREE.PMREMGenerator(this.renderer)
    const room = new RoomEnvironment()
    this.environmentTexture = pmrem.fromScene(room, 0.04).texture
    this.scene.environment = this.environmentTexture
    this.scene.environmentIntensity = 0.78
    room.dispose?.()
    pmrem.dispose()
  }

  _setupLights() {
    const hemi = new THREE.HemisphereLight(0xfff1db, 0x151713, 1.15)
    this.scene.add(hemi)

    const key = new THREE.DirectionalLight(0xffe7cd, 2.6)
    key.position.set(2.6, 3.8, 2.4)
    key.castShadow = true
    key.shadow.mapSize.set(2048, 2048)
    key.shadow.camera.left = -1.7
    key.shadow.camera.right = 1.7
    key.shadow.camera.top = 2.2
    key.shadow.camera.bottom = -0.5
    key.shadow.camera.near = 0.2
    key.shadow.camera.far = 8
    key.shadow.bias = -0.00015
    key.shadow.normalBias = 0.012
    this.scene.add(key)

    const fill = new THREE.DirectionalLight(0xb8cfd6, 1.05)
    fill.position.set(-2.4, 1.2, 1.2)
    this.scene.add(fill)

    const rim = new THREE.DirectionalLight(0x5f9dff, 0.7)
    rim.position.set(-1.8, 0.9, -2.2)
    this.scene.add(rim)

    const top = new THREE.SpotLight(0xfff3dd, 7.5, 7, Math.PI / 5, 0.62, 1.3)
    top.position.set(0.2, 4.2, 0.8)
    top.target.position.set(0, 0.45, 0)
    this.scene.add(top)
    this.scene.add(top.target)

    const pedestalGlow = new THREE.PointLight(0x3f86ff, 0.5, 1.7, 2)
    pedestalGlow.position.set(0, 0.18, 0.3)
    this.scene.add(pedestalGlow)

    const clawGlow = new THREE.PointLight(0xffdfba, 0.55, 1.1, 2)
    clawGlow.position.set(0.6, 1.28, 0.48)
    this.scene.add(clawGlow)

    const coolRim = new THREE.DirectionalLight(0xa9c0cf, 0.38)
    coolRim.position.set(-1.4, 1.55, -1.25)
    this.scene.add(coolRim)
  }

  _buildFloor() {
    const floor = new THREE.Mesh(
      new THREE.CircleGeometry(3.4, 80),
      new THREE.MeshStandardMaterial({ map: createFloorTexture(), roughness: 0.9, metalness: 0.08 }),
    )
    floor.rotation.x = -Math.PI / 2
    floor.position.y = -0.004
    floor.receiveShadow = true
    this.scene.add(floor)

    const plate = new THREE.Mesh(
      new THREE.CylinderGeometry(0.84, 0.86, 0.012, 80),
      new THREE.MeshStandardMaterial({ color: COLORS.plate, roughness: 0.7, metalness: 0.25 }),
    )
    plate.position.y = 0.002
    plate.receiveShadow = true
    plate.castShadow = true
    this.scene.add(plate)

    const grid = new THREE.GridHelper(5, 50, 0x3a3e35, 0x2a2e27)
    grid.position.y = 0.0105
    for (const mat of Array.isArray(grid.material) ? grid.material : [grid.material]) {
      mat.transparent = true
      mat.opacity = 0.55
    }
    this.scene.add(grid)
    this.grid = grid

    const ringMat = new THREE.LineBasicMaterial({ color: 0x8f8d7e, transparent: true, opacity: 0.23 })
    for (const radius of [0.58, 0.85]) {
      const points = []
      for (let i = 0; i <= 128; i += 1) {
        const angle = (i / 128) * Math.PI * 2
        points.push(new THREE.Vector3(Math.cos(angle) * radius, 0.014, Math.sin(angle) * radius))
      }
      const ring = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), ringMat)
      this.scene.add(ring)
    }

    const arcMat = new THREE.LineDashedMaterial({
      color: COLORS.orange,
      transparent: true,
      opacity: 0.36,
      dashSize: 0.018,
      gapSize: 0.014,
    })
    const arcPoints = []
    for (let i = 0; i <= 90; i += 1) {
      const angle = -0.4 + (i / 90) * Math.PI * 1.25
      arcPoints.push(new THREE.Vector3(Math.cos(angle) * 0.97, 0.015, Math.sin(angle) * 0.97))
    }
    const arc = new THREE.Line(new THREE.BufferGeometry().setFromPoints(arcPoints), arcMat)
    arc.computeLineDistances()
    this.scene.add(arc)

    const datumMat = new THREE.LineBasicMaterial({ color: 0xb3ae9f, transparent: true, opacity: 0.17 })
    const datumPoints = [
      new THREE.Vector3(-1.25, 0.012, 0),
      new THREE.Vector3(1.25, 0.012, 0),
      new THREE.Vector3(0, 0.012, -1.25),
      new THREE.Vector3(0, 0.012, 1.25),
    ]
    const datum = new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(datumPoints), datumMat)
    this.scene.add(datum)

    const tickMat = new THREE.LineBasicMaterial({ color: 0xd6d0c2, transparent: true, opacity: 0.3 })
    const ticks = []
    for (let i = -10; i <= 10; i += 1) {
      const off = i * 0.1
      if (Math.abs(off) < 0.34) continue
      const length = i % 5 === 0 ? 0.035 : 0.016
      ticks.push(new THREE.Vector3(off, 0.013, 0.99), new THREE.Vector3(off, 0.013, 0.99 + length))
    }
    this.scene.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(ticks), tickMat))
  }
  _buildArm() {
    const carbonMap = createCarbonTexture()
    const brushMap = createBrushedTexture()
    const shell = new THREE.MeshPhysicalMaterial({
      color: 0x22241f,
      roughness: 0.46,
      metalness: 0.4,
      clearcoat: 0.24,
      clearcoatRoughness: 0.4,
      envMapIntensity: 0.82,
    })
    const shellShade = new THREE.MeshPhysicalMaterial({
      color: 0x171914,
      roughness: 0.55,
      metalness: 0.32,
      clearcoat: 0.16,
      clearcoatRoughness: 0.5,
      envMapIntensity: 0.68,
    })
    const graphite = new THREE.MeshStandardMaterial({
      color: 0x0f110e,
      map: carbonMap,
      roughness: 0.5,
      metalness: 0.45,
      envMapIntensity: 0.9,
    })
    const graphiteSoft = new THREE.MeshStandardMaterial({
      color: 0x1a1c17,
      map: carbonMap,
      roughness: 0.56,
      metalness: 0.3,
      envMapIntensity: 0.68,
    })
    const gripperBlack = new THREE.MeshPhysicalMaterial({
      color: 0x1b1d19,
      roughness: 0.5,
      metalness: 0.22,
      clearcoat: 0.32,
      clearcoatRoughness: 0.42,
      envMapIntensity: 0.78,
    })
    const fingerBlack = new THREE.MeshStandardMaterial({
      color: 0x0c0e0b,
      roughness: 0.76,
      metalness: 0.12,
      envMapIntensity: 0.3,
    })
    const orange = new THREE.MeshPhysicalMaterial({
      color: 0x4b4e45,
      roughness: 0.44,
      metalness: 0.55,
      clearcoat: 0.18,
      clearcoatRoughness: 0.45,
      envMapIntensity: 0.85,
    })
    const servoRed = new THREE.MeshPhysicalMaterial({
      color: 0x952e27,
      roughness: 0.42,
      metalness: 0.24,
      clearcoat: 0.3,
      clearcoatRoughness: 0.4,
      envMapIntensity: 0.8,
    })
    const blueLed = new THREE.MeshStandardMaterial({
      color: 0x0a1a26,
      roughness: 0.3,
      metalness: 0.2,
      emissive: 0x3f9dff,
      emissiveIntensity: 2.2,
    })
    const copper = new THREE.MeshStandardMaterial({
      color: 0xa4a59b,
      roughness: 0.32,
      metalness: 0.7,
      envMapIntensity: 1.05,
    })
    const steel = new THREE.MeshStandardMaterial({
      color: 0xc9cbc1,
      map: brushMap,
      roughness: 0.28,
      metalness: 0.82,
      envMapIntensity: 1.2,
    })
    const rubber = material(COLORS.rubber, 0.92, 0.03)
    const pcb = material(COLORS.pcb, 0.58, 0.08)
    const redPcb = material(0x8a2f26, 0.5, 0.12)
    const glass = new THREE.MeshPhysicalMaterial({
      color: 0x07161d,
      roughness: 0.05,
      metalness: 0.35,
      clearcoat: 1,
      clearcoatRoughness: 0.05,
      envMapIntensity: 1.5,
    })
    const led = new THREE.MeshStandardMaterial({
      color: 0x0a1a26,
      roughness: 0.3,
      metalness: 0.15,
      emissive: 0x4aa8ff,
      emissiveIntensity: 2.2,
    })
    const ledGreen = new THREE.MeshStandardMaterial({
      color: 0x0c2c18,
      roughness: 0.3,
      metalness: 0.1,
      emissive: 0x4fd18b,
      emissiveIntensity: 1.5,
    })
    this.materials = { shell, shellShade, graphite, graphiteSoft, gripperBlack, fingerBlack, orange, servoRed, blueLed, copper, steel, rubber, pcb, redPcb, glass, led, ledGreen }

    const root = new THREE.Group()
    root.rotation.y = 0.12

    const plinth = new THREE.Group()
    const lower = cylinder(0.31, 0.34, 0.035, graphite, 64)
    lower.position.y = 0.0175
    plinth.add(lower)
    const deck = cylinder(0.275, 0.3, 0.022, graphiteSoft, 64)
    deck.position.y = 0.046
    plinth.add(deck)
    const plinthRim = new THREE.Mesh(new THREE.TorusGeometry(0.292, 0.003, 8, 80), blueLed)
    plinthRim.rotation.x = Math.PI / 2
    plinthRim.position.y = 0.0585
    plinth.add(plinthRim)
    boltRing(plinth, 8, 0.252, 0.059, steel, 0.008)
    const plaque = new THREE.Mesh(new RoundedBoxGeometry(0.22, 0.074, 0.01, 3, 0.004), graphiteSoft)
    plaque.position.set(0, 0.049, 0.318)
    addShadow(plaque)
    plinth.add(plaque)
    const plaqueFace = new THREE.Mesh(
      new THREE.PlaneGeometry(0.205, 0.061),
      new THREE.MeshBasicMaterial({ map: createPlaqueTexture(), toneMapped: false }),
    )
    plaqueFace.position.set(0, 0.049, 0.3235)
    plinth.add(plaqueFace)
    const baseGlow = new THREE.Mesh(
      new THREE.RingGeometry(0.335, 0.395, 96),
      new THREE.MeshBasicMaterial({
        color: 0x3f86ff,
        transparent: true,
        opacity: 0.14,
        side: THREE.DoubleSide,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
      }),
    )
    baseGlow.rotation.x = -Math.PI / 2
    baseGlow.position.y = 0.003
    plinth.add(baseGlow)
    const baseLedRing = new THREE.Mesh(new THREE.TorusGeometry(0.287, 0.0018, 6, 80), blueLed)
    baseLedRing.rotation.x = Math.PI / 2
    baseLedRing.position.y = 0.061
    plinth.add(baseLedRing)

    // Black base plate with the green ESP32 controller board seen in the
    // reference photos, plus the four clear suction cups under the plate.
    const controllerBoard = new THREE.Group()
    controllerBoard.position.set(-0.145, 0.06, 0.225)
    controllerBoard.rotation.y = -0.3
    plinth.add(controllerBoard)
    const boardRed = new THREE.Mesh(new RoundedBoxGeometry(0.155, 0.004, 0.105, 2, 0.002), redPcb)
    boardRed.position.y = 0.002
    controllerBoard.add(boardRed)
    const boardGreen = new THREE.Mesh(new RoundedBoxGeometry(0.145, 0.005, 0.096, 2, 0.002), pcb)
    boardGreen.position.y = 0.006
    controllerBoard.add(boardGreen)
    const boardChip = new THREE.Mesh(new RoundedBoxGeometry(0.028, 0.007, 0.02, 2, 0.001), graphite)
    boardChip.position.set(-0.025, 0.012, -0.006)
    controllerBoard.add(boardChip)
    const boardUsb = new THREE.Mesh(new RoundedBoxGeometry(0.024, 0.01, 0.04, 2, 0.001), steel)
    boardUsb.position.set(0.06, 0.012, -0.015)
    controllerBoard.add(boardUsb)
    for (const x of [-0.055, -0.035, -0.015, 0.005]) {
      const ledDot = new THREE.Mesh(new THREE.BoxGeometry(0.006, 0.003, 0.004), x < -0.04 ? ledGreen : led)
      ledDot.position.set(x, 0.011, 0.032)
      controllerBoard.add(ledDot)
    }
    for (const x of [-0.062, 0.062]) {
      for (const z of [-0.038, 0.038]) {
        const boardScrew = new THREE.Mesh(new THREE.CylinderGeometry(0.0022, 0.0022, 0.002, 6), steel)
        boardScrew.position.set(x, 0.011, z)
        controllerBoard.add(boardScrew)
      }
    }
    for (const x of [-0.045, -0.032, -0.019]) {
      const header = new THREE.Mesh(new THREE.BoxGeometry(0.008, 0.007, 0.022), graphite)
      header.position.set(x, 0.012, -0.026)
      controllerBoard.add(header)
    }
    const boardCap = cylinder(0.007, 0.007, 0.012, steel, 12)
    boardCap.position.set(0.035, 0.015, 0.01)
    controllerBoard.add(boardCap)
    const boardLed = new THREE.Mesh(new THREE.BoxGeometry(0.005, 0.003, 0.003), blueLed)
    boardLed.position.set(-0.05, 0.012, 0.012)
    controllerBoard.add(boardLed)
    addCable(plinth, [
      [-0.13, 0.066, 0.21],
      [-0.1, 0.085, 0.11],
      [-0.045, 0.1, 0.045],
    ], 0.0035)

    const cupMaterial = new THREE.MeshPhysicalMaterial({
      color: 0xd9d7ca,
      transparent: true,
      opacity: 0.2,
      roughness: 0.18,
      metalness: 0,
      clearcoat: 1,
      clearcoatRoughness: 0.08,
    })
    for (let i = 0; i < 4; i += 1) {
      const angle = Math.PI / 4 + (i * Math.PI) / 2
      const cup = cylinder(0.032, 0.038, 0.005, cupMaterial, 32)
      cup.position.set(Math.cos(angle) * 0.325, 0.004, Math.sin(angle) * 0.325)
      plinth.add(cup)
    }

    const basePlate = cylinder(0.36, 0.38, 0.018, graphite, 8)
    basePlate.position.y = 0.009
    plinth.add(basePlate)
    const basePlateTop = cylinder(0.335, 0.345, 0.008, graphiteSoft, 8)
    basePlateTop.position.y = 0.021
    plinth.add(basePlateTop)
    boltRing(plinth, 8, 0.318, 0.023, steel, 0.008)

    root.add(plinth)

    const j1 = new THREE.Group()
    const baseFoot = cylinder(0.195, 0.225, 0.028, graphiteSoft, 56)
    baseFoot.position.y = 0.071
    j1.add(baseFoot)
    const baseBody = cylinder(0.135, 0.185, 0.068, graphite, 56)
    baseBody.position.y = 0.114
    j1.add(baseBody)

    const baseServoMount = new THREE.Mesh(new RoundedBoxGeometry(0.12, 0.06, 0.055, 3, 0.005), graphite)
    baseServoMount.position.set(0, 0.09, 0.13)
    j1.add(baseServoMount)
    const baseServo = new THREE.Mesh(new RoundedBoxGeometry(0.095, 0.058, 0.045, 3, 0.006), servoRed)
    baseServo.position.set(0, 0.116, 0.15)
    baseServo.castShadow = true
    j1.add(baseServo)
    const baseServoHorn = cylinder(0.017, 0.017, 0.008, steel, 24)
    baseServoHorn.rotation.x = Math.PI / 2
    baseServoHorn.position.set(0, 0.116, 0.174)
    j1.add(baseServoHorn)
    const servoLabel = new THREE.Mesh(
      new THREE.BoxGeometry(0.052, 0.018, 0.0015),
      new THREE.MeshStandardMaterial({ color: 0xe6e1d4, roughness: 0.62, metalness: 0.05 }),
    )
    servoLabel.position.set(0, 0.108, 0.1735)
    j1.add(servoLabel)
    addCable(j1, [
      [0.026, 0.1, 0.16],
      [0.08, 0.085, 0.11],
      [0.12, 0.07, 0.04],
    ], 0.0035)
    for (const x of [-0.033, 0.033]) {
      const servoBolt = new THREE.Mesh(new THREE.CylinderGeometry(0.0032, 0.0032, 0.003, 6), steel)
      servoBolt.rotation.x = Math.PI / 2
      servoBolt.position.set(x, 0.118, 0.174)
      j1.add(servoBolt)
    }
    const baseShell = cylinder(0.146, 0.158, 0.025, shell, 56)
    baseShell.position.y = 0.159
    j1.add(baseShell)
    const baseCollar = cylinder(0.198, 0.198, 0.014, graphiteSoft, 56)
    baseCollar.position.y = 0.057
    j1.add(baseCollar)
    const baseSeam = new THREE.Mesh(new THREE.TorusGeometry(0.176, 0.0025, 6, 56), blueLed)
    baseSeam.rotation.x = Math.PI / 2
    baseSeam.position.y = 0.074
    j1.add(baseSeam)
    const shoulderNeck = cylinder(0.102, 0.128, 0.045, graphiteSoft, 48)
    shoulderNeck.position.y = 0.145
    j1.add(shoulderNeck)
    const yokePlate = new RoundedBoxGeometry(0.13, 0.075, 0.018, 3, 0.006)
    for (const z of [-0.094, 0.094]) {
      const yoke = new THREE.Mesh(yokePlate, graphiteSoft)
      yoke.position.set(0, 0.172, z)
      addShadow(yoke)
      j1.add(yoke)
    }
    const j1Mark = new THREE.Mesh(new THREE.BoxGeometry(0.014, 0.035, 0.002), blueLed)
    j1Mark.position.set(0, 0.126, 0.183)
    j1.add(j1Mark)
    boltRing(j1, 6, 0.155, 0.081, steel, 0.0065)
    root.add(j1)

    const j2 = new THREE.Group()
    j2.position.y = G.baseHeight
    j1.add(j2)
    const shoulderBearing = bearing(0.188, 0.083, graphite, blueLed)
    j2.add(shoulderBearing)
    const shoulderDisc = cylinder(0.069, 0.069, 0.194, steel, 40)
    shoulderDisc.rotation.z = Math.PI / 2
    j2.add(shoulderDisc)
    const shoulderGuard = new THREE.Mesh(new RoundedBoxGeometry(0.09, 0.052, 0.035, 3, 0.01), shellShade)
    shoulderGuard.position.set(0, 0.055, 0.073)
    addShadow(shoulderGuard)
    j2.add(shoulderGuard)

    const upperArm = new THREE.Mesh(new RoundedBoxGeometry(0.098, 0.285, 0.126, 5, 0.032), shell)
    upperArm.position.y = 0.158
    addShadow(upperArm)
    j2.add(upperArm)
    const upperSpine = new THREE.Mesh(new RoundedBoxGeometry(0.064, 0.235, 0.133, 4, 0.022), graphiteSoft)
    upperSpine.position.set(0, 0.15, -0.011)
    addShadow(upperSpine)
    j2.add(upperSpine)
    const upperStripe = new THREE.Mesh(new THREE.BoxGeometry(0.112, 0.012, 0.141), graphite)
    upperStripe.position.set(0, 0.255, -0.005)
    j2.add(upperStripe)
    for (let i = 0; i < 4; i += 1) {
      const vent = new THREE.Mesh(new THREE.BoxGeometry(0.043, 0.004, 0.006), rubber)
      vent.position.set(0, 0.105 + i * 0.028, -0.082)
      j2.add(vent)
    }
    const upperSeam = new THREE.Mesh(new THREE.BoxGeometry(0.003, 0.19, 0.003), graphite)
    upperSeam.position.set(0.0505, 0.155, 0.055)
    j2.add(upperSeam)

    const upperCutout = new THREE.Mesh(new RoundedBoxGeometry(0.052, 0.138, 0.003, 2, 0.002), rubber)
    upperCutout.position.set(0, 0.163, 0.0645)
    j2.add(upperCutout)
    for (const y of [0.093, 0.233]) {
      const rail = new THREE.Mesh(new THREE.BoxGeometry(0.064, 0.004, 0.004), steel)
      rail.position.set(0, y, 0.066)
      j2.add(rail)
    }
    for (const x of [-0.03, 0.03]) {
      const rail = new THREE.Mesh(new THREE.BoxGeometry(0.004, 0.144, 0.004), steel)
      rail.position.set(x, 0.163, 0.066)
      j2.add(rail)
    }
    const shoulderLed = new THREE.Mesh(new THREE.BoxGeometry(0.032, 0.003, 0.003), blueLed)
    shoulderLed.position.set(-0.02, 0.025, 0.068)
    j2.add(shoulderLed)
    for (const side of [-1, 1]) {
      for (let i = 0; i < 5; i += 1) {
        const linkBolt = new THREE.Mesh(new THREE.CylinderGeometry(0.0037, 0.0037, 0.0026, 6), steel)
        linkBolt.rotation.z = Math.PI / 2
        linkBolt.position.set(side * 0.051, 0.042 + i * 0.055, 0.032)
        j2.add(linkBolt)
      }
    }
    for (const x of [-0.026, 0.026]) {
      for (const y of [0.097, 0.229]) {
        const cutBolt = new THREE.Mesh(new THREE.CylinderGeometry(0.0034, 0.0034, 0.003, 6), steel)
        cutBolt.rotation.x = Math.PI / 2
        cutBolt.position.set(x, y, 0.067)
        j2.add(cutBolt)
      }
    }
    const upperCutoutBack = new THREE.Mesh(new RoundedBoxGeometry(0.052, 0.138, 0.003, 2, 0.002), rubber)
    upperCutoutBack.position.set(0, 0.163, -0.0645)
    j2.add(upperCutoutBack)
    const upperSideLed = new THREE.Mesh(new THREE.BoxGeometry(0.003, 0.058, 0.002), blueLed)
    upperSideLed.position.set(0.052, 0.15, 0.052)
    j2.add(upperSideLed)
    for (const z of [-0.074, 0.074]) {
      const bolt = new THREE.Mesh(new THREE.CylinderGeometry(0.004, 0.004, 0.003, 6), steel)
      bolt.rotation.x = Math.PI / 2
      bolt.position.set(0, 0.276, z)
      j2.add(bolt)
    }
    const labelPlane = new THREE.Mesh(
      new THREE.PlaneGeometry(0.135, 0.051),
      new THREE.MeshBasicMaterial({ map: createLabelTexture(), transparent: true, toneMapped: false }),
    )
    labelPlane.rotation.y = Math.PI / 2
    labelPlane.position.set(0.0535, 0.18, 0.012)
    j2.add(labelPlane)
    addCable(j2, [
      [-0.016, 0.038, -0.078],
      [-0.035, 0.13, -0.095],
      [-0.026, 0.265, -0.082],
    ], 0.009)

    const j3 = new THREE.Group()
    j3.position.y = G.link1
    j2.add(j3)
    const elbowBearing = bearing(0.184, 0.074, graphite, blueLed)
    j3.add(elbowBearing)
    const forearm = new THREE.Mesh(new RoundedBoxGeometry(0.087, 0.24, 0.105, 5, 0.026), shell)
    forearm.position.y = 0.135
    addShadow(forearm)
    j3.add(forearm)
    const forearmDark = new THREE.Mesh(new RoundedBoxGeometry(0.06, 0.21, 0.11, 4, 0.018), graphiteSoft)
    forearmDark.position.set(0, 0.14, 0.007)
    addShadow(forearmDark)
    j3.add(forearmDark)
    const forearmMark = new THREE.Mesh(new THREE.BoxGeometry(0.012, 0.12, 0.112), graphite)
    forearmMark.position.set(-0.045, 0.155, 0)
    j3.add(forearmMark)
    const forearmSeam = new THREE.Mesh(new THREE.BoxGeometry(0.003, 0.17, 0.003), graphite)
    forearmSeam.position.set(0.045, 0.14, 0.053)
    j3.add(forearmSeam)

    const forearmCutout = new THREE.Mesh(new RoundedBoxGeometry(0.042, 0.115, 0.003, 2, 0.002), rubber)
    forearmCutout.position.set(0, 0.142, 0.0535)
    j3.add(forearmCutout)
    for (const y of [0.083, 0.201]) {
      const rail = new THREE.Mesh(new THREE.BoxGeometry(0.052, 0.0035, 0.0035), steel)
      rail.position.set(0, y, 0.055)
      j3.add(rail)
    }
    for (const x of [-0.024, 0.024]) {
      const rail = new THREE.Mesh(new THREE.BoxGeometry(0.0035, 0.121, 0.0035), steel)
      rail.position.set(x, 0.142, 0.055)
      j3.add(rail)
    }
    const elbowLed = new THREE.Mesh(new THREE.BoxGeometry(0.026, 0.003, 0.003), blueLed)
    elbowLed.position.set(0.02, 0.016, 0.056)
    j3.add(elbowLed)
    for (const side of [-1, 1]) {
      for (let i = 0; i < 5; i += 1) {
        const linkBolt = new THREE.Mesh(new THREE.CylinderGeometry(0.0035, 0.0035, 0.0026, 6), steel)
        linkBolt.rotation.z = Math.PI / 2
        linkBolt.position.set(side * 0.045, 0.024 + i * 0.055, 0.028)
        j3.add(linkBolt)
      }
    }
    for (const x of [-0.021, 0.021]) {
      for (const y of [0.086, 0.198]) {
        const cutBolt = new THREE.Mesh(new THREE.CylinderGeometry(0.0032, 0.0032, 0.003, 6), steel)
        cutBolt.rotation.x = Math.PI / 2
        cutBolt.position.set(x, y, 0.056)
        j3.add(cutBolt)
      }
    }
    const forearmCutoutBack = new THREE.Mesh(new RoundedBoxGeometry(0.042, 0.115, 0.003, 2, 0.002), rubber)
    forearmCutoutBack.position.set(0, 0.142, -0.0535)
    j3.add(forearmCutoutBack)
    const forearmSideLed = new THREE.Mesh(new THREE.BoxGeometry(0.003, 0.045, 0.002), blueLed)
    forearmSideLed.position.set(0.046, 0.14, 0.048)
    j3.add(forearmSideLed)
    for (let i = 0; i < 3; i += 1) {
      const vent = new THREE.Mesh(new THREE.BoxGeometry(0.034, 0.004, 0.005), rubber)
      vent.position.set(0, 0.09 + i * 0.026, 0.058)
      j3.add(vent)
    }
    const elbowTrim = new THREE.Mesh(new THREE.TorusGeometry(0.094, 0.003, 8, 48), copper)
    elbowTrim.rotation.x = Math.PI / 2
    elbowTrim.position.y = 0.012
    j3.add(elbowTrim)
    addCable(j3, [
      [0.012, 0.03, -0.065],
      [0.025, 0.12, -0.078],
      [0.008, 0.245, -0.06],
    ], 0.007)

    const j4 = new THREE.Group()
    j4.position.y = G.link2
    j3.add(j4)
    const wristRoll = cylinder(0.055, 0.05, 0.065, shellShade, 40)
    wristRoll.position.y = 0.024
    j4.add(wristRoll)
    const wristRing = new THREE.Mesh(new THREE.TorusGeometry(0.052, 0.0035, 8, 40), blueLed)
    wristRing.rotation.x = Math.PI / 2
    wristRing.position.y = 0.057
    j4.add(wristRing)
    const wristLed = new THREE.Mesh(new THREE.TorusGeometry(0.05, 0.0016, 6, 40), blueLed)
    wristLed.rotation.x = Math.PI / 2
    wristLed.position.y = 0.06
    j4.add(wristLed)
    const wristCollar = cylinder(0.061, 0.064, 0.012, graphite, 40)
    wristCollar.position.y = -0.009
    j4.add(wristCollar)
    const wristCopper = new THREE.Mesh(new THREE.TorusGeometry(0.056, 0.0022, 6, 40), copper)
    wristCopper.rotation.x = Math.PI / 2
    wristCopper.position.y = 0.004
    j4.add(wristCopper)
    boltRing(j4, 4, 0.038, 0.061, steel, 0.0035)

    const j5 = new THREE.Group()
    j5.position.y = G.wristOffset
    j4.add(j5)
    const wristBearing = bearing(0.125, 0.049, graphite, blueLed)
    j5.add(wristBearing)
    const wristPitch = new THREE.Mesh(new RoundedBoxGeometry(0.092, 0.068, 0.084, 4, 0.018), shell)
    wristPitch.position.y = 0.034
    j5.add(wristPitch)
    for (const x of [-0.033, 0.033]) {
      const screw = new THREE.Mesh(new THREE.CylinderGeometry(0.0035, 0.0035, 0.003, 6), steel)
      screw.rotation.z = Math.PI / 2
      screw.position.set(x, 0.051, 0.046)
      j5.add(screw)
    }
    addCable(j5, [
      [-0.04, 0.0, -0.03],
      [-0.05, 0.035, -0.02],
      [-0.045, 0.062, -0.005],
    ], 0.0055)

    const j6 = new THREE.Group()
    j6.position.y = G.flangeOffset
    j5.add(j6)
    const flange = cylinder(0.043, 0.047, 0.018, steel, 40)
    flange.position.y = 0.009
    j6.add(flange)
    const flangeRing = new THREE.Mesh(new THREE.TorusGeometry(0.046, 0.0025, 6, 40), blueLed)
    flangeRing.rotation.x = Math.PI / 2
    flangeRing.position.y = 0.018
    j6.add(flangeRing)

    const gripperAdapter = cylinder(0.05, 0.047, 0.013, gripperBlack, 40)
    gripperAdapter.position.y = 0.026
    j6.add(gripperAdapter)
    const adapterRing = new THREE.Mesh(new THREE.TorusGeometry(0.047, 0.0016, 6, 40), blueLed)
    adapterRing.rotation.x = Math.PI / 2
    adapterRing.position.y = 0.033
    j6.add(adapterRing)
    const toolBase = cylinder(0.028, 0.038, 0.038, graphite, 32)
    toolBase.position.y = 0.037
    j6.add(toolBase)
    const toolCollar = new THREE.Mesh(new THREE.TorusGeometry(0.031, 0.0025, 6, 32), copper)
    toolCollar.rotation.x = Math.PI / 2
    toolCollar.position.y = 0.052
    j6.add(toolCollar)
    const toolStem = cylinder(0.018, 0.022, 0.035, steel, 24)
    toolStem.position.y = 0.071
    j6.add(toolStem)
    const gripperNeck = cylinder(0.038, 0.03, 0.026, gripperBlack, 28)
    gripperNeck.position.y = 0.083
    j6.add(gripperNeck)
    const gripperHousing = new THREE.Mesh(new RoundedBoxGeometry(0.108, 0.058, 0.084, 4, 0.011), gripperBlack)
    gripperHousing.position.y = 0.112
    gripperHousing.castShadow = true
    gripperHousing.receiveShadow = true
    j6.add(gripperHousing)
    const gripperPlate = new THREE.Mesh(new RoundedBoxGeometry(0.094, 0.012, 0.074, 3, 0.004), gripperBlack)
    gripperPlate.position.y = 0.143
    gripperPlate.castShadow = true
    j6.add(gripperPlate)
    const servoHousing = new THREE.Mesh(new RoundedBoxGeometry(0.046, 0.052, 0.058, 3, 0.008), gripperBlack)
    servoHousing.position.set(0.064, 0.108, -0.002)
    servoHousing.castShadow = true
    j6.add(servoHousing)
    const servoCap = cylinder(0.018, 0.018, 0.048, steel, 24)
    servoCap.rotation.z = Math.PI / 2
    servoCap.position.set(0.088, 0.108, -0.002)
    j6.add(servoCap)
    const servoTrim = new THREE.Mesh(new THREE.TorusGeometry(0.0182, 0.0016, 7, 28), copper)
    servoTrim.rotation.y = Math.PI / 2
    servoTrim.position.set(0.112, 0.108, -0.002)
    j6.add(servoTrim)
    for (const x of [-0.038, 0.038]) {
      const screw = new THREE.Mesh(new THREE.CylinderGeometry(0.0035, 0.0035, 0.003, 6), steel)
      screw.position.set(x, 0.149, -0.026)
      j6.add(screw)
    }
    for (const x of [-0.045, 0.045]) {
      for (const z of [-0.027, 0.027]) {
        const bodyBolt = new THREE.Mesh(new THREE.CylinderGeometry(0.0032, 0.0032, 0.0025, 8), steel)
        bodyBolt.rotation.x = Math.PI / 2
        bodyBolt.position.set(x, 0.139, z)
        j6.add(bodyBolt)
      }
    }
    const bodySeam = new THREE.Mesh(new THREE.BoxGeometry(0.086, 0.0018, 0.0018), blueLed)
    bodySeam.position.set(0, 0.138, 0.0435)
    j6.add(bodySeam)
    const gripperLed = new THREE.Mesh(new THREE.BoxGeometry(0.042, 0.0025, 0.002), blueLed)
    gripperLed.position.set(0, 0.127, 0.0435)
    j6.add(gripperLed)
    for (const x of [-0.04, 0.04]) {
      const gripBolt = new THREE.Mesh(new THREE.CylinderGeometry(0.0032, 0.0032, 0.003, 6), steel)
      gripBolt.rotation.x = Math.PI / 2
      gripBolt.position.set(x, 0.095, 0.043)
      j6.add(gripBolt)
    }
    const bodyBadge = new THREE.Mesh(new RoundedBoxGeometry(0.027, 0.009, 0.0015, 2, 0.001), steel)
    bodyBadge.position.set(0, 0.118, 0.0435)
    j6.add(bodyBadge)
    const badgeLed = new THREE.Mesh(new THREE.BoxGeometry(0.006, 0.003, 0.001), blueLed)
    badgeLed.position.set(-0.008, 0.118, 0.0445)
    j6.add(badgeLed)
    for (let i = 0; i < 4; i += 1) {
      const vent = new THREE.Mesh(new THREE.BoxGeometry(0.052, 0.0026, 0.002), graphite)
      vent.position.set(0, 0.106 - i * 0.0075, 0.0432)
      j6.add(vent)
    }
    const palmLed = new THREE.Mesh(new THREE.SphereGeometry(0.0032, 12, 8), led)
    palmLed.position.set(0.034, 0.138, 0.028)
    j6.add(palmLed)

    const fingerGeo = createClawFingerGeometry()
    this.jawMeshes = []
    for (const side of [-1, 1]) {
      const jawGroup = new THREE.Group()
      const finger = new THREE.Mesh(fingerGeo, fingerBlack)
      finger.scale.x = side
      finger.castShadow = true
      finger.receiveShadow = true
      jawGroup.add(finger)

      const gripPad = new THREE.Mesh(new RoundedBoxGeometry(0.006, 0.086, 0.024, 2, 0.002), rubber)
      gripPad.position.set(side * 0.0125, 0.074, 0)
      gripPad.castShadow = true
      jawGroup.add(gripPad)
      const linkage = new THREE.Mesh(new RoundedBoxGeometry(0.007, 0.074, 0.007, 2, 0.002), steel)
      linkage.position.set(side * 0.0275, 0.043, 0.0165)
      linkage.rotation.z = side * 0.08
      linkage.castShadow = true
      jawGroup.add(linkage)
      const linkageBolt = new THREE.Mesh(new THREE.CylinderGeometry(0.0045, 0.0045, 0.004, 8), steel)
      linkageBolt.rotation.x = Math.PI / 2
      linkageBolt.position.set(side * 0.028, 0.079, 0.017)
      jawGroup.add(linkageBolt)
      for (let i = 0; i < 3; i += 1) {
        const fingerGroove = new THREE.Mesh(new THREE.BoxGeometry(0.027, 0.0015, 0.0012), graphite)
        fingerGroove.position.set(side * 0.021, 0.035 + i * 0.029, 0.0176)
        jawGroup.add(fingerGroove)
      }
      for (const y of [0.054, 0.108]) {
        const fingerBolt = new THREE.Mesh(new THREE.CylinderGeometry(0.0031, 0.0031, 0.003, 8), steel)
        fingerBolt.rotation.x = Math.PI / 2
        fingerBolt.position.set(side * 0.021, y, 0.018)
        jawGroup.add(fingerBolt)
      }
      for (const z of [-0.019, 0.019]) {
        const yokePlate = new THREE.Mesh(new RoundedBoxGeometry(0.025, 0.017, 0.003, 2, 0.001), steel)
        yokePlate.position.set(side * 0.008, 0.002, z)
        jawGroup.add(yokePlate)
      }
      const tipPad = new THREE.Mesh(new RoundedBoxGeometry(0.007, 0.024, 0.022, 2, 0.002), rubber)
      tipPad.position.set(side * 0.0065, 0.137, 0)
      tipPad.rotation.z = side * 0.24
      jawGroup.add(tipPad)

      const pivot = new THREE.Mesh(new THREE.CylinderGeometry(0.019, 0.019, 0.036, 24), steel)
      pivot.rotation.x = Math.PI / 2
      pivot.position.y = 0.004
      jawGroup.add(pivot)
      const pivotCap = new THREE.Mesh(new THREE.CylinderGeometry(0.008, 0.008, 0.04, 12), graphite)
      pivotCap.rotation.x = Math.PI / 2
      pivotCap.position.y = 0.004
      jawGroup.add(pivotCap)
      for (const z of [-0.014, 0.014]) {
        const bolt = new THREE.Mesh(new THREE.CylinderGeometry(0.0032, 0.0032, 0.003, 6), steel)
        bolt.rotation.x = Math.PI / 2
        bolt.position.set(side * 0.02, 0.022, z)
        jawGroup.add(bolt)
      }

      jawGroup.position.set(side * 0.031, 0.148, 0)
      j6.add(jawGroup)
      this.jawMeshes.push(jawGroup)
    }

    // The real camera sits centered under the gripper, between the palm and
    // the wrist: black lens body, green carrier, red base board, silver sink.
    const cameraMount = new THREE.Mesh(new RoundedBoxGeometry(0.055, 0.038, 0.042, 3, 0.004), graphite)
    cameraMount.position.set(0, 0.078, -0.012)
    cameraMount.castShadow = true
    j6.add(cameraMount)
    const cameraRed = new THREE.Mesh(new RoundedBoxGeometry(0.06, 0.005, 0.052, 2, 0.002), redPcb)
    cameraRed.position.set(0, 0.056, 0.006)
    cameraRed.castShadow = true
    j6.add(cameraRed)
    const cameraBoard = new THREE.Mesh(new RoundedBoxGeometry(0.058, 0.006, 0.05, 2, 0.002), pcb)
    cameraBoard.position.set(0, 0.061, 0.01)
    cameraBoard.castShadow = true
    j6.add(cameraBoard)
    const heatsink = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.012, 0.03), steel)
    heatsink.position.set(0, 0.071, 0.005)
    heatsink.castShadow = true
    j6.add(heatsink)
    for (let i = -1; i <= 1; i += 1) {
      const fin = new THREE.Mesh(new THREE.BoxGeometry(0.031, 0.006, 0.002), steel)
      fin.position.set(0, 0.076, 0.005 + i * 0.009)
      j6.add(fin)
    }
    const lensBody = new THREE.Mesh(new THREE.CylinderGeometry(0.015, 0.018, 0.03, 32), graphite)
    lensBody.rotation.x = Math.PI / 2
    lensBody.position.set(0, 0.069, 0.054)
    lensBody.castShadow = true
    j6.add(lensBody)
    const lensRing = new THREE.Mesh(new THREE.TorusGeometry(0.015, 0.0018, 8, 32), copper)
    lensRing.position.set(0, 0.069, 0.069)
    j6.add(lensRing)
    const lensGlass = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.003, 32), glass)
    lensGlass.rotation.x = Math.PI / 2
    lensGlass.position.set(0, 0.069, 0.070)
    j6.add(lensGlass)
    for (const x of [-0.022, 0.022]) {
      const ir = new THREE.Mesh(new THREE.SphereGeometry(0.0022, 10, 8), led)
      ir.position.set(x, 0.073, 0.069)
      j6.add(ir)
    }
    const cameraLed = new THREE.Mesh(new THREE.SphereGeometry(0.0022, 10, 8), ledGreen)
    cameraLed.position.set(0.023, 0.065, 0.033)
    j6.add(cameraLed)
    addCable(j6, [
      [0, 0.057, -0.018],
      [0.012, 0.05, -0.028],
      [0.018, 0.074, -0.032],
    ], 0.0035)

    // OpenMV carrier on a front bracket, like the green board under the real claw.
    const cameraBracket = new THREE.Mesh(new RoundedBoxGeometry(0.032, 0.05, 0.035, 3, 0.004), gripperBlack)
    cameraBracket.position.set(0, 0.082, 0.034)
    cameraBracket.castShadow = true
    j6.add(cameraBracket)
    const cameraRedBoard = new THREE.Mesh(new RoundedBoxGeometry(0.062, 0.05, 0.004, 2, 0.0015), redPcb)
    cameraRedBoard.position.set(0, 0.072, 0.055)
    cameraRedBoard.castShadow = true
    j6.add(cameraRedBoard)
    const cameraGreenBoard = new THREE.Mesh(new RoundedBoxGeometry(0.058, 0.046, 0.006, 2, 0.0015), pcb)
    cameraGreenBoard.position.set(0, 0.072, 0.06)
    cameraGreenBoard.castShadow = true
    j6.add(cameraGreenBoard)
    const cameraLens = cylinder(0.0125, 0.0145, 0.024, gripperBlack, 28)
    cameraLens.rotation.x = Math.PI / 2
    cameraLens.position.set(0, 0.075, 0.072)
    j6.add(cameraLens)
    const cameraLensRing = new THREE.Mesh(new THREE.TorusGeometry(0.0125, 0.0018, 8, 32), copper)
    cameraLensRing.position.set(0, 0.075, 0.084)
    j6.add(cameraLensRing)
    const cameraGlass = new THREE.Mesh(new THREE.CylinderGeometry(0.0095, 0.0095, 0.0025, 28), glass)
    cameraGlass.rotation.x = Math.PI / 2
    cameraGlass.position.set(0, 0.075, 0.085)
    j6.add(cameraGlass)
    const cameraBoardLed = new THREE.Mesh(new THREE.SphereGeometry(0.0022, 10, 8), ledGreen)
    cameraBoardLed.position.set(0.022, 0.087, 0.061)
    j6.add(cameraBoardLed)
    for (const x of [-0.018, -0.006, 0.006, 0.018]) {
      const goldPad = new THREE.Mesh(new THREE.BoxGeometry(0.005, 0.003, 0.001), copper)
      goldPad.position.set(x, 0.052, 0.064)
      j6.add(goldPad)
    }
    for (const x of [-0.024, 0.024]) {
      for (const y of [0.054, 0.09]) {
        const boardScrew = new THREE.Mesh(new THREE.CylinderGeometry(0.0024, 0.0024, 0.002, 8), steel)
        boardScrew.rotation.x = Math.PI / 2
        boardScrew.position.set(x, y, 0.064)
        j6.add(boardScrew)
      }
    }
    addCable(j6, [
      [0.016, 0.095, 0.06],
      [0.035, 0.108, 0.045],
      [0.032, 0.126, 0.022],
    ], 0.0028)

    this.gripperCurrent = 68
    this.gripperTarget = 68
    this._applyGripper(68)
    const tcpTipY = 0.285
    const tcpDot = new THREE.Mesh(new THREE.SphereGeometry(0.007, 16, 12), orange)
    tcpDot.position.y = tcpTipY
    j6.add(tcpDot)
    const tcpHalo = new THREE.Mesh(
      new THREE.RingGeometry(0.011, 0.0135, 32),
      new THREE.MeshBasicMaterial({ color: COLORS.orange, transparent: true, opacity: 0.55, side: THREE.DoubleSide }),
    )
    tcpHalo.rotation.x = -Math.PI / 2
    tcpHalo.position.y = tcpTipY
    j6.add(tcpHalo)

    this.jointGroups = [j1, j2, j3, j4, j5, j6]
    this.tcpLocalY = tcpTipY
    this.root = root
    return { root, j1, j2, j3, j4, j5, j6 }
  }

  _buildTargetMarker() {
    this.targetGroup = new THREE.Group()
    const axis = new THREE.AxesHelper(0.11)
    axis.material = new THREE.LineBasicMaterial({ color: 0xf0e9dc, transparent: true, opacity: 0.45 })
    this.targetGroup.add(axis)
    const ring = new THREE.Mesh(
      new THREE.RingGeometry(0.014, 0.016, 32),
      new THREE.MeshBasicMaterial({ color: 0xe65420, transparent: true, opacity: 0.9, side: THREE.DoubleSide }),
    )
    ring.rotation.x = -Math.PI / 2
    ring.position.y = 0.002
    this.targetGroup.add(ring)
    this.targetLineMaterial = new THREE.LineDashedMaterial({
      color: 0xe65420,
      transparent: true,
      opacity: 0.5,
      dashSize: 0.022,
      gapSize: 0.018,
    })
    this.targetLine = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3(0, 0.1, 0)]),
      this.targetLineMaterial,
    )
    this.scene.add(this.targetLine)
    this.scene.add(this.targetGroup)
    this.targetGroup.visible = false
    this.targetLine.visible = false
  }

  _buildTrail() {
    this.trailMax = 90
    this.trailPositions = new Float32Array(this.trailMax * 3)
    this.trailGeometry = new THREE.BufferGeometry()
    this.trailGeometry.setAttribute('position', new THREE.BufferAttribute(this.trailPositions, 3))
    this.trailGeometry.setDrawRange(0, 0)
    this.trail = new THREE.Line(
      this.trailGeometry,
      new THREE.LineBasicMaterial({ color: 0xe65420, transparent: true, opacity: 0.4 }),
    )
    this.scene.add(this.trail)
    this._trailTick = 0
  }

  _applyArmAngles(anglesDeg) {
    for (let i = 0; i < 6; i += 1) {
      const g = this.jointGroups[i]
      const value = anglesDeg[i] * D2R
      if (i === 0 || i === 3 || i === 5) g.rotation.y = value
      else g.rotation.z = value
    }
    this.arm.root.updateMatrixWorld(true)
  }

  _shortestDelta(from, to) {
    let d = (to - from) % 360
    if (d > 180) d -= 360
    if (d < -180) d += 360
    return d
  }

  updateJoints(joints, targetJoints, durationMs = 800) {
    let nextTarget = null
    if (Array.isArray(targetJoints) && targetJoints.length === 6) {
      nextTarget = targetJoints.map(Number)
    } else if (Array.isArray(joints) && joints.length === 6) {
      nextTarget = joints.map(Number)
    }
    if (!nextTarget) return
    this.targetJoints = nextTarget
    this.desired = nextTarget
    const duration = Math.min(3, Math.max(0.12, (Number(durationMs) || 800) / 1000))
    this.commandDurationMs = duration
    if (this.reducedMotion) {
      this.current = [...nextTarget]
      this.motion = null
      return
    }
    const targetChanged =
      !this.motion || nextTarget.some((value, index) => Math.abs(value - this.motion.to[index]) > 0.03)
    const farFromCurrent = nextTarget.some((value, index) => Math.abs(value - this.current[index]) > 0.02)
    if (targetChanged && farFromCurrent) {
      this.motion = {
        from: this.current.slice(),
        to: nextTarget,
        start: performance.now(),
        duration,
      }
    }
  }

  _applyGripper(value) {
    const percent = Math.max(0, Math.min(100, Number(value) || 0))
    const halfGap = 0.0125 + (percent / 100) * 0.0275
    if (this.jawMeshes) {
      this.jawMeshes[0].position.x = -halfGap
      this.jawMeshes[1].position.x = halfGap
    }
  }

  updateGripper(position, target, durationMs = 800) {
    const goal = Number.isFinite(Number(target))
      ? Math.max(0, Math.min(100, Number(target)))
      : Math.max(0, Math.min(100, Number(position) || 0))
    this.gripperTarget = goal
    const duration = Math.min(3, Math.max(0.12, (Number(durationMs) || 800) / 1000))
    this.gripperDurationMs = duration
    if (this.reducedMotion) {
      this.gripperCurrent = goal
      this.gripperMotion = null
      return
    }
    const targetChanged =
      !this.gripperMotion || Math.abs(this.gripperMotion.to - goal) > 0.15
    const farFromCurrent = Math.abs(this.gripperCurrent - goal) > 0.15
    if (targetChanged && farFromCurrent) {
      this.gripperMotion = {
        from: this.gripperCurrent,
        to: goal,
        start: performance.now(),
        duration,
      }
    }
  }

  snapTo(joints) {
    this.current = [...joints]
    this.desired = [...joints]
    this.motion = null
    this._applyArmAngles(this.current)
  }

  setView(name) {
    const views = {
      iso: { position: [1.75, 1.42, 1.98], target: [0, 0.58, 0] },
      front: { position: [0, 1.04, 2.3], target: [0, 0.58, 0] },
      side: { position: [2.3, 1.04, 0.34], target: [0, 0.58, 0] },
      top: { position: [0.01, 2.55, 0.01], target: [0, 0.4, 0] },
    }
    const view = views[name] || views.iso
    this.viewName = name
    if (this.reducedMotion) {
      this.camera.position.set(...view.position)
      this.controls.target.set(...view.target)
      this.controls.update()
      return
    }
    this.cameraTween = {
      from: this.camera.position.clone(),
      fromTarget: this.controls.target.clone(),
      to: new THREE.Vector3(...view.position),
      toTarget: new THREE.Vector3(...view.target),
      start: performance.now(),
      duration: 520,
    }
  }

  setGridVisible(visible) {
    if (this.grid) this.grid.visible = visible
  }

  setTrailVisible(visible) {
    this.trail.visible = visible
    this.trailEnabled = visible
  }

  getProjectedMarkers() {
    const rect = this.canvas.getBoundingClientRect()
    if (!rect.width || !rect.height) return []
    const vector = new THREE.Vector3()
    const markers = []
    this.jointGroups.forEach((group, index) => {
      group.getWorldPosition(vector)
      const projected = vector.clone().project(this.camera)
      markers.push({
        id: 'J' + (index + 1),
        x: (projected.x * 0.5 + 0.5) * rect.width,
        y: (-projected.y * 0.5 + 0.5) * rect.height,
        visible: projected.z < 1,
      })
    })
    const tcp = new THREE.Vector3(0, this.tcpLocalY, 0)
    this.arm.j6.localToWorld(tcp)
    const projected = tcp.clone().project(this.camera)
    markers.push({
      id: 'TCP',
      x: (projected.x * 0.5 + 0.5) * rect.width,
      y: (-projected.y * 0.5 + 0.5) * rect.height,
      visible: projected.z < 1,
    })
    return markers
  }

  _prepareOverlayPositions() {
    this._overlayVector = new THREE.Vector3()
  }
  _tick() {
    if (this.disposed) return
    const now = performance.now()
    const dt = Math.min((now - this._lastFrame) / 1000, 0.06)
    this._lastFrame = now

    if (this.cameraTween) {
      const t = Math.min(1, (now - this.cameraTween.start) / this.cameraTween.duration)
      const eased = 1 - Math.pow(1 - t, 3)
      this.camera.position.lerpVectors(this.cameraTween.from, this.cameraTween.to, eased)
      if (this.cameraTween.fromTarget) {
        this.controls.target.lerpVectors(this.cameraTween.fromTarget, this.cameraTween.toTarget, eased)
      }
      if (t >= 1) this.cameraTween = null
    }

    if (this.motion) {
      const motion = this.motion
      const t = Math.min(1, (now - motion.start) / (motion.duration * 1000))
      const eased = t * t * (3 - 2 * t)
      for (let i = 0; i < 6; i += 1) {
        this.current[i] = motion.from[i] + (motion.to[i] - motion.from[i]) * eased
      }
      if (t >= 1) {
        this.current = [...motion.to]
        this.motion = null
      }
    }
    this._applyArmAngles(this.current)

    if (this.gripperMotion) {
      const motion = this.gripperMotion
      const t = Math.min(1, (now - motion.start) / (motion.duration * 1000))
      const eased = t * t * (3 - 2 * t)
      this.gripperCurrent = motion.from + (motion.to - motion.from) * eased
      if (t >= 1) {
        this.gripperCurrent = motion.to
        this.gripperMotion = null
      }
    }
    this._applyGripper(this.gripperCurrent)

    this.controls.update()
    this._updateTarget()
    this._updateTrail(dt)

    this.renderer.render(this.scene, this.camera)

    this.markerClock += dt
    if (this.markerClock > 0.075) {
      this.markerClock = 0
      const markers = this.getProjectedMarkers()
      this.onMarkers?.(markers)
    }
  }

  _getTcpWorld() {
    const tcp = new THREE.Vector3(0, this.tcpLocalY, 0)
    this.arm.j6.localToWorld(tcp)
    return tcp
  }

  _fkTip(joints) {
    const m = new THREE.Matrix4()
    m.identity()
    const rotY = (deg) => new THREE.Matrix4().makeRotationY(deg * D2R)
    const rotZ = (deg) => new THREE.Matrix4().makeRotationZ(deg * D2R)
    const transY = (value) => new THREE.Matrix4().makeTranslation(0, value, 0)
    const chain = [
      rotY(joints[0]),
      transY(G.baseHeight), rotZ(joints[1]),
      transY(G.link1), rotZ(joints[2]),
      transY(G.link2), rotY(joints[3]),
      transY(G.wristOffset), rotZ(joints[4]),
      transY(G.flangeOffset), rotY(joints[5]),
      transY(G.toolLength),
    ]
    for (const step of chain) m.multiply(step)
    const pos = new THREE.Vector3()
    const quat = new THREE.Quaternion()
    const scale = new THREE.Vector3()
    m.decompose(pos, quat, scale)
    return { pos, quat }
  }

  _updateTarget() {
    if (!this.targetJoints) return
    const currentTcp = this._getTcpWorld()
    const result = this._fkTip(this.targetJoints)
    const distance = currentTcp.distanceTo(result.pos)
    const show = distance > 0.012
    this.targetGroup.visible = show
    this.targetLine.visible = show
    if (!show) return
    this.targetGroup.position.copy(result.pos)
    this.targetGroup.quaternion.copy(result.quat)
    const positions = this.targetLine.geometry.attributes.position
    positions.setXYZ(0, currentTcp.x, currentTcp.y, currentTcp.z)
    positions.setXYZ(1, result.pos.x, result.pos.y, result.pos.z)
    positions.needsUpdate = true
    this.targetLine.computeLineDistances()
  }

  _updateTrail(dt) {
    if (!this.trail.visible) return
    this._trailTick += dt
    if (this._trailTick < 0.08) return
    this._trailTick = 0
    const tcp = this._getTcpWorld()
    const moving = this.current.some((value, index) => Math.abs(value - this.desired[index]) > 0.3)
    if (!moving && this.trailPoints.length === 0) return
    const points = this.trailPoints
    const last = points[points.length - 1]
    if (!last || Math.hypot(tcp.x - last.x, tcp.y - last.y, tcp.z - last.z) > 0.004) {
      points.push({ x: tcp.x, y: tcp.y, z: tcp.z })
    }
    while (points.length > this.trailMax) points.shift()
    for (let i = 0; i < points.length; i += 1) {
      this.trailPositions[i * 3] = points[i].x
      this.trailPositions[i * 3 + 1] = points[i].y
      this.trailPositions[i * 3 + 2] = points[i].z
    }
    this.trailGeometry.setDrawRange(0, points.length)
    this.trailGeometry.attributes.position.needsUpdate = true
    this.trailGeometry.computeBoundingSphere()
  }

  resize() {
    const parent = this.canvas.parentElement
    if (!parent) return
    const width = Math.max(1, parent.clientWidth)
    const height = Math.max(1, parent.clientHeight)
    this.renderer.setSize(width, height, false)
    this.camera.aspect = width / height
    this.camera.updateProjectionMatrix()
  }

  dispose() {
    this.disposed = true
    this.renderer.setAnimationLoop(null)
    this.resizeObserver?.disconnect()
    this.controls.dispose()
    this.scene.traverse((object) => {
      if (object.geometry) object.geometry.dispose?.()
      if (object.material) {
        const mats = Array.isArray(object.material) ? object.material : [object.material]
        for (const mat of mats) {
          if (mat.map) mat.map.dispose?.()
          mat.dispose?.()
        }
      }
    })
    this.environmentTexture?.dispose?.()
    this.renderer.dispose()
  }
}

