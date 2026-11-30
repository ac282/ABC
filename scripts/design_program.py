from server.kinematics import *
import json, random

candidates = [
    ("预取位", (-300, 380, 260), (150, 0, 10)),
    ("预取位B", (-300, 320, 260), (160, 0, 10)),
    ("抓取位", (-340, 220, 250), (180, 0, 15)),
    ("提升位", (-340, 300, 250), (150, 0, 15)),
    ("转移位", (-180, 320, -100), (150, 0, 45)),
    ("放置位", (-120, 220, -260), (180, 0, 45)),
    ("观察位", (0, 400, 300), (120, 0, 0)),
    ("顶部", (-100, 500, 100), (110, 0, 0)),
]
for name, pos, rpy in candidates:
    R = rotation_from_rpy(rpy)
    res = solve_ik([v / 1000 for v in pos], R, READY_JOINTS)
    print(name, 'conv', res['converged'], 'poserr', res['positionErrorMm'], 'orierr', res['orientationErrorDeg'])
    print('  joints', res['joints'])
