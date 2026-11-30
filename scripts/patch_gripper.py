from pathlib import Path

path = Path(r"D:\机械臂操控系统\web\src\three\armScene.js")
text = path.read_text(encoding="utf-8")

helper = '''function createClawFingerGeometry() {
  const shape = new THREE.Shape()
  shape.moveTo(0.012, 0.000)
  shape.lineTo(0.034, 0.000)
  shape.quadraticCurveTo(0.043, 0.040, 0.038, 0.082)
  shape.quadraticCurveTo(0.034, 0.121, 0.018, 0.145)
  shape.quadraticCurveTo(0.010, 0.156, 0.003, 0.148)
  shape.quadraticCurveTo(-0.002, 0.140, 0.003, 0.127)
  shape.quadraticCurveTo(0.014, 0.103, 0.012, 0.074)
  shape.quadraticCurveTo(0.010, 0.038, 0.012, 0.000)
  const geometry = new THREE.ExtrudeGeometry(shape, {
    depth: 0.026,
    bevelEnabled: true,
    bevelSegments: 2,
    bevelSize: 0.0022,
    bevelThickness: 0.0022,
    curveSegments: 18,
  })
  geometry.translate(0, 0, -0.013)
  return geometry
}

'''
marker = "function createCarbonTexture() {"
if helper.strip() not in text:
    text = text.replace(marker, helper + marker, 1)

start_marker = "    const palm = new THREE.Mesh(new RoundedBoxGeometry(0.085, 0.024, 0.062, 3, 0.008), graphiteSoft)"
end_marker = "    // The real camera sits centered under the gripper"
start = text.find(start_marker)
end = text.find(end_marker)
print("FOUND", start, end)
if start < 0 or end < 0 or end <= start:
    raise SystemExit("GRIPPER_MARKERS_NOT_FOUND")

block = '''    const gripperNeck = cylinder(0.038, 0.03, 0.026, graphiteSoft, 28)
    gripperNeck.position.y = 0.083
    j6.add(gripperNeck)
    const gripperHousing = new THREE.Mesh(new RoundedBoxGeometry(0.108, 0.058, 0.084, 4, 0.011), graphiteSoft)
    gripperHousing.position.y = 0.112
    gripperHousing.castShadow = true
    gripperHousing.receiveShadow = true
    j6.add(gripperHousing)
    const gripperPlate = new THREE.Mesh(new RoundedBoxGeometry(0.094, 0.012, 0.074, 3, 0.004), graphite)
    gripperPlate.position.y = 0.143
    gripperPlate.castShadow = true
    j6.add(gripperPlate)
    const servoHousing = new THREE.Mesh(new RoundedBoxGeometry(0.046, 0.052, 0.058, 3, 0.008), graphite)
    servoHousing.position.set(0.064, 0.108, -0.002)
    servoHousing.castShadow = true
    j6.add(servoHousing)
    const servoCap = cylinder(0.018, 0.018, 0.048, steel, 24)
    servoCap.rotation.z = Math.PI / 2
    servoCap.position.set(0.088, 0.108, -0.002)
    j6.add(servoCap)
    for (const x of [-0.038, 0.038]) {
      const screw = new THREE.Mesh(new THREE.CylinderGeometry(0.0035, 0.0035, 0.003, 6), steel)
      screw.position.set(x, 0.149, -0.026)
      j6.add(screw)
    }
    for (let i = 0; i < 3; i += 1) {
      const vent = new THREE.Mesh(new THREE.BoxGeometry(0.052, 0.003, 0.002), rubber)
      vent.position.set(0, 0.105 - i * 0.009, 0.043)
      j6.add(vent)
    }
    const palmLed = new THREE.Mesh(new THREE.SphereGeometry(0.0032, 12, 8), led)
    palmLed.position.set(0.034, 0.138, 0.028)
    j6.add(palmLed)

    const fingerGeo = createClawFingerGeometry()
    this.jawMeshes = []
    for (const side of [-1, 1]) {
      const jawGroup = new THREE.Group()
      const finger = new THREE.Mesh(fingerGeo, graphite)
      finger.scale.x = side
      finger.castShadow = true
      finger.receiveShadow = true
      jawGroup.add(finger)

      const gripPad = new THREE.Mesh(new RoundedBoxGeometry(0.006, 0.086, 0.024, 2, 0.002), rubber)
      gripPad.position.set(side * 0.0125, 0.074, 0)
      gripPad.castShadow = true
      jawGroup.add(gripPad)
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

'''
text = text[:start] + block + text[end:]
path.write_text(text, encoding="utf-8")
print("WROTE", len(text))
