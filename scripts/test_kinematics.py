from server.kinematics import *
import time, random

print('home pose', pose_from_joints(HOME_JOINTS))
print('ready pose', pose_from_joints(READY_JOINTS))
print('joint frames y', [round(float(f[1, 3]), 3) for f in fk_frames(HOME_JOINTS)])

random.seed(3)
ok = 0
fails = []
t0 = time.time()
for i in range(12):
    q = [random.uniform(lo, hi) for lo, hi in JOINT_LIMITS]
    q[0] = random.uniform(-90, 90)
    q[1] = random.uniform(-70, 50)
    q[2] = random.uniform(10, 120)
    q[4] = random.uniform(-60, 90)
    p, R = fk(q)
    res = solve_ik(p, R, HOME_JOINTS)
    if res['converged']:
        ok += 1
    else:
        fails.append((res['positionErrorMm'], res['orientationErrorDeg'], q, res['joints']))
    print(i, 'poserr', res['positionErrorMm'], 'orierr', res['orientationErrorDeg'], 'conv', res['converged'])
print('ok', ok, '/', 12, 'time', round(time.time() - t0, 2), 's')
if fails:
    print('worst', fails[:2])
