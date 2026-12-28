"""처음 만나는 로보틱스 19장 실험: 평면 부유 기저 휴머노이드의 전신 제어.

모델: 몸통(부유 기저 x, z, pitch) + 다리 2개(엉덩이·무릎) + 팔 1개(어깨·팔꿈치) = 9자유도, 구동 관절 6개.
두 발은 점 접촉으로 바닥에 고정되어 있다고 가정한다(접촉 유지 가정).

비교하는 세 가지 전신 제어기
  1) 엄격 우선순위 영공간 사영 (가속도 수준, 부등식 무시)
  2) 가중 QP (동역학·접촉 등식 + 마찰 원뿔·토크 한계 부등식, 과제는 가중합 비용)
  3) 계층적 QP (같은 제약, 과제를 사전식(lexicographic) 순서로 하나씩 푼다)

실행: python experiment.py   (numpy, scipy, matplotlib)
"""
import json
import time

import numpy as np
from scipy.optimize import minimize
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

G = 9.81
NQ = 9          # [xb, zb, th, hL, kL, hR, kR, s, e]
NA = 6          # 구동 관절 수
NF = 4          # 두 발의 (fx, fz)
MU = 0.15       # 마찰 계수 (젖은 바닥 정도로 낮게 잡아 마찰 제약이 먼저 걸리게 한다)
FOOT_X = 0.25    # 두 발의 x 위치 ±0.25 m (앞뒤로 벌린 자세)
TAU_MAX = 150.0 # 관절 토크 한계 [N m]

# ---------------------------------------------------------------- 기구학
def d(phi):
    """절대 각도 phi인 링크 방향 단위벡터 (phi=0이면 아래쪽)."""
    return np.array([np.sin(phi), -np.cos(phi)])

def dp(phi):
    return np.array([np.cos(phi), np.sin(phi)])

def angle_vec(idx):
    """절대 각도 = 몸통 pitch + 지정 관절들의 합. 계수 벡터 c (phi = c @ q)."""
    c = np.zeros(NQ)
    c[2] = 1.0
    for i in idx:
        c[i] = 1.0
    return c

L_T, L_TH, L_SH, L_UA, L_FA = 0.5, 0.4, 0.4, 0.3, 0.3
C_T = angle_vec([])
C_THL, C_SHL = angle_vec([3]), angle_vec([3, 4])
C_THR, C_SHR = angle_vec([5]), angle_vec([5, 6])
C_UA, C_FA = angle_vec([7]), angle_vec([7, 8])

# 점 = 기저 + sum(부호 * 길이 * d(c@q)) 로 표현한다. 몸통은 위쪽이라 부호 -1, 위상 0.
# 어깨 = 골반 - L_T d(th)
def chain(segs):
    return segs

SHOULDER = [(-L_T, C_T)]
PTS = {
    "torso_com": [(-L_T / 2, C_T)],
    "thL_com": [(L_TH / 2, C_THL)],
    "shL_com": [(L_TH, C_THL), (L_SH / 2, C_SHL)],
    "footL": [(L_TH, C_THL), (L_SH, C_SHL)],
    "thR_com": [(L_TH / 2, C_THR)],
    "shR_com": [(L_TH, C_THR), (L_SH / 2, C_SHR)],
    "footR": [(L_TH, C_THR), (L_SH, C_SHR)],
    "ua_com": SHOULDER + [(L_UA / 2, C_UA)],
    "fa_com": SHOULDER + [(L_UA, C_UA), (L_FA / 2, C_FA)],
    "hand": SHOULDER + [(L_UA, C_UA), (L_FA, C_FA)],
    "shoulder": SHOULDER,
    "kneeL": [(L_TH, C_THL)],
    "kneeR": [(L_TH, C_THR)],
    "elbow": SHOULDER + [(L_UA, C_UA)],
}

def point(name, q):
    p = q[:2].copy()
    for l, c in PTS[name]:
        p += l * d(c @ q)
    return p

def point_jac(name, q, qd):
    """위치 p, 자코비안 J (2xNQ), 그리고 Jdot @ qd (2,)."""
    p = q[:2].copy()
    J = np.zeros((2, NQ))
    J[0, 0] = J[1, 1] = 1.0
    jdqd = np.zeros(2)
    for l, c in PTS[name]:
        phi = c @ q
        p += l * d(phi)
        J += l * np.outer(dp(phi), c)
        jdqd += -l * d(phi) * (c @ qd) ** 2  # d'' = -d
    return p, J, jdqd

# 몸체: (질량, 관성, COM 점 이름, 각도 계수)
BODIES = [
    (20.0, 20.0 * L_T ** 2 / 12, "torso_com", C_T),
    (5.0, 5.0 * L_TH ** 2 / 12, "thL_com", C_THL),
    (3.0, 3.0 * L_SH ** 2 / 12, "shL_com", C_SHL),
    (5.0, 5.0 * L_TH ** 2 / 12, "thR_com", C_THR),
    (3.0, 3.0 * L_SH ** 2 / 12, "shR_com", C_SHR),
    (2.0, 2.0 * L_UA ** 2 / 12, "ua_com", C_UA),
    (1.5, 1.5 * L_FA ** 2 / 12, "fa_com", C_FA),
]
MASS = sum(b[0] for b in BODIES)

def cross2(a, b):
    return a[0] * b[1] - a[1] * b[0]

def dynamics(q, qd):
    """M(q), h(q,qd)=C qd + g (Kane 방식: sum m J^T (J qdd + Jdot qd) = 일반화 힘)."""
    M = np.zeros((NQ, NQ))
    h = np.zeros(NQ)
    for m, I, name, c in BODIES:
        _, J, jdqd = point_jac(name, q, qd)
        M += m * J.T @ J + I * np.outer(c, c)
        h += m * J.T @ jdqd + m * J.T @ np.array([0.0, G])
    return M, h

def com_jac(q, qd):
    c = np.zeros(2)
    J = np.zeros((2, NQ))
    jd = np.zeros(2)
    for m, I, name, _ in BODIES:
        p, Jp, jdp = point_jac(name, q, qd)
        c += m * p
        J += m * Jp
        jd += m * jdp
    return c / MASS, J / MASS, jd / MASS

def centroidal_matrix(q):
    """중심 운동량 행렬 A_G (3xNQ): [선운동량 x, z; 질량 중심 기준 각운동량]."""
    c, Jc, _ = com_jac(q, np.zeros(NQ))
    A = np.zeros((3, NQ))
    A[:2] = MASS * Jc
    for m, I, name, cv in BODIES:
        p, Jp, _ = point_jac(name, q, np.zeros(NQ))
        r = p - c
        A[2] += m * (r[0] * Jp[1] - r[1] * Jp[0]) + I * cv
    return A

def contact_jac(q, qd):
    pL, JL, jL = point_jac("footL", q, qd)
    pR, JR, jR = point_jac("footR", q, qd)
    return np.vstack([pL, pR]).ravel(), np.vstack([JL, JR]), np.concatenate([jL, jR])

# ---------------------------------------------------------------- 초기 자세
def initial_state():
    from scipy.optimize import fsolve
    q = np.zeros(NQ)
    q[1] = 0.72
    q[7], q[8] = 0.4, -0.9

    def res(x):
        qq = q.copy()
        qq[3:7] = x
        fl = point("footL", qq)
        fr = point("footR", qq)
        return [fl[0] + FOOT_X, fl[1], fr[0] - FOOT_X, fr[1]]

    x = fsolve(res, [-0.6, 0.6, -0.1, 0.6])
    q[3:7] = x
    # 질량 중심이 두 발 가운데에 오도록 골반 x를 옮기며 다시 맞춘다
    for _ in range(20):
        c, _, _ = com_jac(q, np.zeros(NQ))
        q[0] -= c[0]
        q[3:7] = fsolve(lambda y: res_shift(y, q), q[3:7])
    return q

def res_shift(x, q):
    qq = q.copy()
    qq[3:7] = x
    fl = point("footL", qq)
    fr = point("footR", qq)
    return [fl[0] + FOOT_X, fl[1], fr[0] - FOOT_X, fr[1]]

# ---------------------------------------------------------------- 과제와 목표
KP, KD = 100.0, 20.0
KP_POST, KD_POST = 20.0, 2 * np.sqrt(20.0)
KP_C, KD_C = 400.0, 40.0   # 접촉 드리프트 보정
COM_A, COM_W, COM_T = 0.04, 2 * np.pi * 1.5, 2 / 1.5
HAND_DX, HAND_T0, HAND_T1 = 0.6, 1.6, 2.4

def smooth(s):
    s = np.clip(s, 0, 1)
    return 10 * s ** 3 - 15 * s ** 4 + 6 * s ** 5, (30 * s ** 2 - 60 * s ** 3 + 30 * s ** 4), (60 * s - 180 * s ** 2 + 120 * s ** 3)

def references(t, ref0):
    c0, hand0 = ref0["com"], ref0["hand"]
    # 질량 중심: x 방향 (1-cos) 왕복, COM_T 이후 정지
    if t < COM_T:
        cx = c0[0] + COM_A * (1 - np.cos(COM_W * t)) / 2
        cv = COM_A * COM_W * np.sin(COM_W * t) / 2
        ca = COM_A * COM_W ** 2 * np.cos(COM_W * t) / 2
    else:
        cx, cv, ca = c0[0], 0.0, 0.0
    com = (np.array([cx, c0[1]]), np.array([cv, 0.0]), np.array([ca, 0.0]))
    # 손: HAND_T0~HAND_T1 동안 앞으로 HAND_DX 이동 (팔 길이로는 닿지 않는 거리)
    s, sd, sdd = smooth((t - HAND_T0) / (HAND_T1 - HAND_T0))
    T = HAND_T1 - HAND_T0
    hand = (hand0 + np.array([HAND_DX * s, 0.0]), np.array([HAND_DX * sd / T, 0.0]), np.array([HAND_DX * sdd / T ** 2, 0.0]))
    return com, hand

def tasks(q, qd, t, ref0):
    """각 과제를 (J, b) 꼴로: 원하는 것은 J qdd = b."""
    (cd, cvd, cad), (hd, hvd, had) = references(t, ref0)
    c, Jc, jdc = com_jac(q, qd)
    a_com = cad + KD * (cvd - Jc @ qd) + KP * (cd - c)
    ph, Jh, jdh = point_jac("hand", q, qd)
    a_hand = had + KD * (hvd - Jh @ qd) + KP * (hd - ph)
    Jt = C_T.reshape(1, -1)
    a_t = np.array([-KD * qd[2] - KP * (q[2] - 0.0)])
    Jp = np.zeros((NA, NQ))
    Jp[:, 3:] = np.eye(NA)
    a_p = -KD_POST * qd[3:] - KP_POST * (q[3:] - ref0["q"][3:])
    return {
        "com": (Jc, a_com - jdc, c - cd),
        "torso": (Jt, a_t, np.array([q[2]])),
        "hand": (Jh, a_hand - jdh, ph - hd),
        "posture": (Jp, a_p, None),
    }

ORDER = ["com", "torso", "hand", "posture"]

# ---------------------------------------------------------------- QP 도구
def nullspace_reduce(Aeq, beq, tol=1e-9):
    """Aeq x = beq 의 해를 x = xp + Z y 로 매개화."""
    U, s, Vt = np.linalg.svd(Aeq)
    r = int(np.sum(s > tol * max(1.0, s[0])))
    xp = Vt[:r].T @ ((U[:, :r].T @ beq) / s[:r])
    Z = Vt[r:].T
    return xp, Z, np.linalg.norm(Aeq @ xp - beq)

SCALE = np.concatenate([np.ones(NQ), 100.0 * np.ones(NF)])  # 힘은 100 N 단위로 풀어 조건수를 줄인다

def qp(H, g, Aeq, beq, Ain, bin_, x0):
    """min 1/2 x'Hx + g'x  s.t. Aeq x = beq, Ain x <= bin.
    변수 스케일링 후 등식은 영공간 매개화로 제거하고, 남은 부등식 QP를 SLSQP로 푼다."""
    D = SCALE
    H, g, Aeq, Ain = (H * D).T * D, g * D, Aeq * D, Ain * D
    x0 = x0 / D
    xp, Z, _ = nullspace_reduce(Aeq, beq)
    Hy = Z.T @ H @ Z
    gy = Z.T @ (H @ xp + g)
    Ay = Ain @ Z
    by = bin_ - Ain @ xp
    y0 = Z.T @ (x0 - xp)
    res = minimize(lambda y: 0.5 * y @ Hy @ y + gy @ y, y0, jac=lambda y: Hy @ y + gy,
                   constraints=[{"type": "ineq", "fun": lambda y: by - Ay @ y, "jac": lambda y: -Ay}],
                   method="SLSQP", options={"ftol": 1e-12, "maxiter": 500})
    viol = float(np.max(Ay @ res.x - by, initial=0.0))
    return (xp + Z @ res.x) * D, bool(res.success or viol < 1e-6)

def hard_constraints(q, qd):
    """변수 x = [qdd(9), f(4)]. 등식: 기저 동역학 3행 + 접촉 가속도 4행. 부등식: 마찰·토크."""
    M, h = dynamics(q, qd)
    pc, Jc, jdc = contact_jac(q, qd)
    pc0 = REF0["feet"]
    a_c = -jdc - KD_C * (Jc @ qd) - KP_C * (pc - pc0)
    Aeq = np.vstack([np.hstack([M[:3], -Jc.T[:3]]), np.hstack([Jc, np.zeros((4, NF))])])
    beq = np.concatenate([-h[:3], a_c])
    rows, rhs = [], []
    for k in range(2):
        fx, fz = 9 + 2 * k, 10 + 2 * k
        for sgn in (1, -1):              # sgn*fx - mu fz <= 0
            r = np.zeros(NQ + NF); r[fx] = sgn; r[fz] = -MU; rows.append(r); rhs.append(0.0)
        r = np.zeros(NQ + NF); r[fz] = -1.0; rows.append(r); rhs.append(0.0)   # fz >= 0
    # tau = M[3:] qdd + h[3:] - Jc^T[3:] f ,  |tau| <= TAU_MAX
    Tt = np.hstack([M[3:], -Jc.T[3:]])
    for i in range(NA):
        rows.append(Tt[i]); rhs.append(TAU_MAX - h[3 + i])
        rows.append(-Tt[i]); rhs.append(TAU_MAX + h[3 + i])
    return Aeq, beq, np.array(rows), np.array(rhs), M, h, Jc

def torques(x, M, h, Jc):
    return M[3:] @ x[:NQ] + h[3:] - Jc.T[3:] @ x[NQ:]

def lift(J):
    return np.hstack([J, np.zeros((J.shape[0], NF))])

# ---------------------------------------------------------------- 세 가지 제어기
def ctrl_nullspace(q, qd, t, x_prev):
    """접촉 > CoM > 몸통 > 손 > 자세, 가속도 수준 영공간 사영. 힘은 나중에 최소 노름으로."""
    M, h = dynamics(q, qd)
    pc, Jc, jdc = contact_jac(q, qd)
    a_c = -jdc - KD_C * (Jc @ qd) - KP_C * (pc - REF0["feet"])
    def split(A, tol=1e-6, lam=0.02):
        """감쇠 역행렬(과제 해용)과 행 공간 사영(영공간 갱신용)을 함께 만든다.
        tol 이하 특이값은 영공간이 이미 소진된 방향(수치 잡음)으로 보고 버린다."""
        U, s, Vt = np.linalg.svd(A, full_matrices=False)
        keep = s > tol
        damped = (Vt[keep].T * (s[keep] / (s[keep] ** 2 + lam ** 2))) @ U[:, keep].T
        P = Vt[keep].T @ Vt[keep]
        return damped, P
    Jcp, Pc = split(Jc, lam=0.0)
    qdd = Jcp @ a_c
    N = np.eye(NQ) - Pc
    T = tasks(q, qd, t, REF0)
    for name in ORDER:
        J, b, _ = T[name]
        JN = J @ N
        JNp, P = split(JN)
        qdd = qdd + JNp @ (b - J @ qdd)
        N = N - P
    # 기저 3행: M_b qdd + h_b = Jc_b^T f  → 최소 노름 f
    f = np.linalg.lstsq(Jc.T[:3], M[:3] @ qdd + h[:3], rcond=None)[0]
    x = np.concatenate([qdd, f])
    return x, True

W_DEFAULT = {"com": 10.0, "torso": 1.0, "hand": 1.0, "posture": 0.01}

def ctrl_weighted(q, qd, t, x_prev, W=None):
    W = W or W_DEFAULT
    Aeq, beq, Ain, bin_, M, h, Jc = hard_constraints(q, qd)
    T = tasks(q, qd, t, REF0)
    H = 1e-6 * np.eye(NQ + NF)
    g = np.zeros(NQ + NF)
    for name in ORDER:
        J, b, _ = T[name]
        A = lift(J)
        H += 2 * W[name] * A.T @ A
        g += -2 * W[name] * A.T @ b
    return qp(H, g, Aeq, beq, Ain, bin_, x_prev)

LAM2 = 0.02 ** 2  # 각 단계의 감쇠(영공간 사영의 감쇠 역행렬과 같은 lambda = 0.02)

def ctrl_hqp(q, qd, t, x_prev, lam2=LAM2):
    # 각 단계를 강볼록으로 만드는 정규화. qdd 쪽 lam2는 감쇠 최소제곱(4장)의 감쇠와 같은 역할
    REG = np.diag(np.concatenate([lam2 * np.ones(NQ), 1e-8 * np.ones(NF)]))
    Aeq, beq, Ain, bin_, M, h, Jc = hard_constraints(q, qd)
    T = tasks(q, qd, t, REF0)
    x = x_prev
    ok_all = True
    for k, name in enumerate(ORDER):
        J, b, _ = T[name]
        A = lift(J)
        H = 2 * A.T @ A + REG
        g = -2 * A.T @ b
        x, ok = qp(H, g, Aeq, beq, Ain, bin_, x)
        ok_all &= ok
        # 이 단계의 결과 A x*를 등식으로 고정해 다음 단계가 건드리지 못하게 한다.
        Aeq = np.vstack([Aeq, A])
        beq = np.concatenate([beq, A @ x])
    return x, ok_all

# ---------------------------------------------------------------- 시뮬레이션
def simulate(ctrl, T_END=3.0, dt=0.002, **kw):
    q = REF0["q"].copy()
    qd = np.zeros(NQ)
    x_prev = np.zeros(NQ + NF)
    x_prev[10] = x_prev[12] = MASS * G / 2
    log = {k: [] for k in ["t", "com_err", "torso_err", "hand_err", "ratioL", "ratioR", "fzmin", "taumax", "q", "fails", "fx_total", "fz_total"]}
    n = int(round(T_END / dt))
    for i in range(n + 1):
        t = i * dt
        x, ok = ctrl(q, qd, t, x_prev, **kw)
        x_prev = x
        M, h = dynamics(q, qd)
        _, Jc, _ = contact_jac(q, qd)
        tau = torques(x, M, h, Jc)
        f = x[NQ:]
        T = tasks(q, qd, t, REF0)
        log["t"].append(t)
        log["com_err"].append(np.linalg.norm(T["com"][2]))
        log["torso_err"].append(abs(T["torso"][2][0]))
        log["hand_err"].append(np.linalg.norm(T["hand"][2]))
        # 발이 거의 떠 있으면(fz < 1 N) 마찰 비는 의미가 없으므로 0으로 둔다
        log["ratioL"].append(f[0] / f[1] if f[1] > 1.0 else 0.0)
        log["ratioR"].append(f[2] / f[3] if f[3] > 1.0 else 0.0)
        log["fzmin"].append(min(f[1], f[3]))
        log["taumax"].append(np.max(np.abs(tau)))
        log["fx_total"].append(f[0] + f[2])
        log["fz_total"].append(f[1] + f[3])
        log["q"].append(q.copy())
        log["fails"].append(0 if ok else 1)
        qdd = x[:NQ]
        qd = qd + qdd * dt
        q = q + qd * dt
    return {k: np.array(v) for k, v in log.items()}

# ---------------------------------------------------------------- 검증: 중심 동역학
def check_centroidal(q, qd, x):
    """A_G qdd + Adot_G qd 가 외력 렌치(접촉력 + 중력)와 같은지 수치로 확인."""
    eps = 1e-6
    A = centroidal_matrix(q)
    Adqd = (centroidal_matrix(q + eps * qd) - centroidal_matrix(q - eps * qd)) @ qd / (2 * eps)
    lhs = A @ x[:NQ] + Adqd
    c, _, _ = com_jac(q, qd)
    f = x[NQ:]
    pL, pR = point("footL", q), point("footR", q)
    rhs = np.array([f[0] + f[2], f[1] + f[3] - MASS * G,
                    cross2(pL - c, f[:2]) + cross2(pR - c, f[2:])])
    return lhs, rhs

def stats(log, name):
    t = log["t"]
    pA = t < COM_T + 0.25
    pB = (t >= HAND_T0) & (t <= 3.0)
    rtot = np.abs(log["fx_total"]) / log["fz_total"]
    viol = rtot > MU + 1e-4
    neg = log["fzmin"] < -1e-6
    s = {
        "name": name,
        "com_rms_A": float(np.sqrt(np.mean(log["com_err"][pA] ** 2))),
        "com_max_A": float(np.max(log["com_err"][pA])),
        "com_rms_B": float(np.sqrt(np.mean(log["com_err"][pB] ** 2))),
        "torso_max_B_deg": float(np.degrees(np.max(log["torso_err"][pB]))),
        "hand_final": float(log["hand_err"][-1]),
        "max_ratio_total": float(np.max(rtot)),
        "max_ratio_foot": float(np.max(np.maximum(np.abs(log["ratioL"]), np.abs(log["ratioR"])))),
        "fz_min": float(np.min(log["fzmin"])),
        "friction_viol_steps": int(np.sum(viol)),
        "neg_fz_steps": int(np.sum(neg)),
        "taumax": float(np.max(log["taumax"])),
        "qp_fails": int(np.sum(log["fails"])),
    }
    return s

def main():
    global REF0
    np.random.seed(0)
    q0 = initial_state()
    c0, _, _ = com_jac(q0, np.zeros(NQ))
    REF0 = {"q": q0, "com": c0, "hand": point("hand", q0),
            "feet": np.concatenate([point("footL", q0), point("footR", q0)])}
    print("== 0. 모델 ==")
    print(f"총 질량 {MASS:.1f} kg, 자유도 {NQ} (부유 기저 3 + 구동 {NA}), 접촉력 변수 {NF}")
    print(f"초기 CoM = ({c0[0]:+.4f}, {c0[1]:.4f}) m, 발 = {REF0['feet'].round(4)}")
    M, h = dynamics(q0, np.zeros(NQ))
    print(f"M 대칭 오차 {np.max(np.abs(M - M.T)):.1e}, 최소 고유값 {np.linalg.eigvalsh(M).min():.4f}")
    _, Jc, _ = contact_jac(q0, np.zeros(NQ))
    print(f"접촉 자코비안 Jc 랭크 {np.linalg.matrix_rank(Jc)}, 기저 블록 Jc_b^T 랭크 {np.linalg.matrix_rank(Jc.T[:3])}")
    print(f"정지 상태 중력 일반화 힘 h_b = {h[:3].round(3)} (= [0, m g, *])")
    S = np.hstack([np.zeros((NA, 3)), np.eye(NA)])
    print(f"선택 행렬 S 크기 {S.shape}, S^T tau 는 기저 3행이 항상 0")

    print("\n== 1. 시뮬레이션 (dt=2 ms, 3 s) ==")
    out = {}
    logs = {}
    for name, ctrl in [("nullspace", ctrl_nullspace), ("weighted", ctrl_weighted), ("hqp", ctrl_hqp)]:
        t0 = time.time()
        logs[name] = simulate(ctrl)
        s = stats(logs[name], name)
        s["wall_s"] = round(time.time() - t0, 1)
        out[name] = s
        print(json.dumps(s, ensure_ascii=False))

    print("\n== 2. 중심 동역학 항등식 검증 (HQP 해, t=0.40 s) ==")
    lg = logs["hqp"]
    i = int(round(0.40 / 0.002))
    q, qd_ = lg["q"][i], (lg["q"][i + 1] - lg["q"][i]) / 0.002
    # 해당 시점의 상태로 다시 풀어 x 얻기
    x, _ = ctrl_hqp(q, qd_, 0.40, np.zeros(NQ + NF))
    lhs, rhs = check_centroidal(q, qd_, x)
    print("A_G qdd + Adot qd =", lhs.round(4))
    print("외력 렌치          =", rhs.round(4))
    print(f"최대 차이 {np.max(np.abs(lhs - rhs)):.2e}")
    A = centroidal_matrix(q)
    print(f"A_G 기저 열 블록(3x3) =\n{A[:, :3].round(3)}")
    # 질량행렬 위 3행(기저 행)은 골반점 기준 운동량이다. 기준점만 CoM으로 옮기면 A_G가 된다.
    Mq, _ = dynamics(q, qd_)
    c, _, _ = com_jac(q, qd_)
    r = c - q[:2]
    X = np.array([[1, 0, 0], [0, 1, 0], [r[1], -r[0], 1]])
    print(f"A_G 와 X M[:3] 의 최대 차이 {np.max(np.abs(A - X @ Mq[:3])):.2e}")

    print("\n== 3. 마찰 원뿔 활성 구간 ==")
    for name in ["nullspace", "weighted", "hqp"]:
        lg = logs[name]
        r = np.abs(lg["fx_total"]) / lg["fz_total"]
        act = lg["t"][r > MU - 1e-3]
        if len(act):
            print(f"{name:10s} |sum fx|/sum fz >= mu 구간 {act.min():.3f}~{act.max():.3f} s, 스텝 수 {len(act)}, 최대 비 {r.max():.3f}")
        else:
            print(f"{name:10s} 활성 없음, 최대 비 {r.max():.3f}")
    # 필요한 총 수평력 비 = m*ax / m*(g+az)
    ca_peak = COM_A * COM_W ** 2 / 2
    for name in ["nullspace", "weighted", "hqp"]:
        lg = logs[name]
        sat = lg["t"][lg["taumax"] > TAU_MAX - 0.1]
        print(f"{name:10s} 토크 |tau| >= {TAU_MAX - 0.1:.1f} 스텝 수 {len(sat)}" + (f", 구간 {sat.min():.3f}~{sat.max():.3f} s, 최대 {lg['taumax'].max():.1f}" if len(sat) else ""))
    print(f"CoM 목표 가속도 최대 {ca_peak:.3f} m/s^2, 마찰로 낼 수 있는 최대 mu*g = {MU * G:.3f} m/s^2")

    print("\n== 3b. 감쇠 없는 계층적 QP (lam2 = 1e-6) ==")
    lg = simulate(ctrl_hqp, lam2=1e-6)
    s = stats(lg, "hqp_nodamp")
    sat = lg["t"][lg["taumax"] > TAU_MAX - 0.1]
    print(json.dumps(s, ensure_ascii=False))
    print(f"토크 포화 스텝 수 {len(sat)}" + (f", 구간 {sat.min():.3f}~{sat.max():.3f} s" if len(sat) else ""))

    print("\n== 4. 가중치 스윕 (가중 QP, 손 가중치) ==")
    sweep = []
    for wh in [0.01, 0.1, 1.0, 10.0, 100.0]:
        W = dict(W_DEFAULT)
        W["hand"] = wh
        lg = simulate(ctrl_weighted, W=W)
        s = stats(lg, f"w_hand={wh}")
        sweep.append({"w_hand": wh, "com_rms_B": s["com_rms_B"], "hand_final": s["hand_final"], "torso_max_B_deg": s["torso_max_B_deg"]})
        print(json.dumps(sweep[-1]))
    out["sweep"] = sweep

    plot_errors(logs)
    plot_friction(logs)
    plot_sweep(sweep, out["hqp"], out["nullspace"])
    plot_poses(logs)

LAB = {"nullspace": "영공간 사영 (엄격 우선순위)", "weighted": "가중 QP", "hqp": "계층적 QP"}
COL = {"nullspace": "#888888", "weighted": "#d9822b", "hqp": "#2b6cb0"}

def plot_errors(logs):
    fig, ax = plt.subplots(3, 1, figsize=(8, 7.5), sharex=True)
    for name, lg in logs.items():
        ax[0].plot(lg["t"], lg["com_err"] * 100, color=COL[name], label=LAB[name], lw=1.6)
        ax[1].plot(lg["t"], np.degrees(lg["torso_err"]), color=COL[name], lw=1.6)
        ax[2].plot(lg["t"], lg["hand_err"] * 100, color=COL[name], lw=1.6)
    ax[0].set_ylabel("CoM 오차 (cm)")
    ax[1].set_ylabel("몸통 기울기 오차 (도)")
    ax[2].set_ylabel("손 위치 오차 (cm)")
    ax[2].set_xlabel("시간 (s)")
    for a in ax:
        a.axvspan(0, COM_T, color="#e8f0fa", lw=0)
        a.axvspan(HAND_T0, HAND_T1, color="#fbeee0", lw=0)
        a.grid(alpha=0.3)
    ax[0].text(0.05, 0.92, "구간 A: 빠른 CoM 왕복", transform=ax[0].transAxes, va="top", fontsize=9)
    ax[0].text(0.54, 0.92, "구간 B: 닿지 않는 손 목표", transform=ax[0].transAxes, va="top", fontsize=9)
    ax[0].legend(loc="upper right", fontsize=9)
    ax[0].set_title("과제 우선순위 방식에 따른 과제 오차 (우선순위: CoM > 몸통 > 손)")
    fig.tight_layout()
    fig.savefig("task-errors.png", dpi=130)
    plt.close(fig)

def plot_friction(logs):
    fig, ax = plt.subplots(2, 1, figsize=(8, 5.5), sharex=True)
    for name, lg in logs.items():
        r = np.abs(lg["fx_total"]) / lg["fz_total"]
        ax[0].plot(lg["t"], r, color=COL[name], label=LAB[name], lw=1.6)
        ax[1].plot(lg["t"], lg["fx_total"], color=COL[name], lw=1.6)
    ax[0].axhline(MU, color="k", ls="--", lw=1)
    ax[0].text(0.02, MU + 0.008, f"마찰 계수 mu = {MU}", fontsize=9)
    ax[0].set_ylabel("|합 fx| / 합 fz")
    ax[0].set_ylim(0, 0.25)
    ax[1].axhline(MU * MASS * G, color="k", ls="--", lw=1)
    ax[1].axhline(-MU * MASS * G, color="k", ls="--", lw=1)
    ax[1].set_ylabel("총 수평 접촉력 (N)")
    ax[1].set_xlabel("시간 (s)")
    ax[1].set_xlim(0, 1.6)
    ax[1].text(0.02, MU * MASS * G + 3, "mu x 체중", fontsize=9)
    for a in ax:
        a.grid(alpha=0.3)
    ax[0].legend(fontsize=9, loc="upper right")
    ax[0].set_title("마찰 원뿔 제약: 영공간 사영은 넘고, QP는 경계에 붙는다")
    fig.tight_layout()
    fig.savefig("friction-cone.png", dpi=130)
    plt.close(fig)

def plot_sweep(sweep, hqp, ns):
    fig, ax = plt.subplots(figsize=(6.5, 4.6))
    xs = [s["hand_final"] * 100 for s in sweep]
    ys = [s["com_rms_B"] * 100 for s in sweep]
    ax.plot(xs, ys, "o-", color=COL["weighted"], label="가중 QP (손 가중치 변화)")
    for s, x, y in zip(sweep, xs, ys):
        ax.annotate(f"w={s['w_hand']:g}", (x, y), textcoords="offset points", xytext=(6, 4), fontsize=9)
    ax.plot([hqp["hand_final"] * 100], [hqp["com_rms_B"] * 100], "s", color=COL["hqp"], ms=9, label="계층적 QP")
    ax.set_xlabel("t=3 s 손 위치 오차 (cm)")
    ax.set_ylabel("구간 B CoM 오차 RMS (cm)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=9)
    ax.set_title("가중치는 우선순위를 흉내 낼 뿐이다")
    fig.tight_layout()
    fig.savefig("weight-sweep.png", dpi=130)
    plt.close(fig)

def draw_robot(ax, q, color, alpha=1.0):
    pel = q[:2]
    segs = [(pel, point("shoulder", q)), (pel, point("kneeL", q)), (point("kneeL", q), point("footL", q)),
            (pel, point("kneeR", q)), (point("kneeR", q), point("footR", q)),
            (point("shoulder", q), point("elbow", q)), (point("elbow", q), point("hand", q))]
    for a, b in segs:
        ax.plot([a[0], b[0]], [a[1], b[1]], color=color, lw=2.2, alpha=alpha)
    c, _, _ = com_jac(q, np.zeros(NQ))
    ax.plot(c[0], c[1], "o", color=color, ms=6, alpha=alpha)

def plot_poses(logs):
    fig, ax = plt.subplots(1, 3, figsize=(10, 4.2), sharey=True)
    for k, name in enumerate(["nullspace", "weighted", "hqp"]):
        lg = logs[name]
        a = ax[k]
        draw_robot(a, lg["q"][0], "#bbbbbb")
        draw_robot(a, lg["q"][-1], COL[name])
        hd = REF0["hand"] + np.array([HAND_DX, 0])
        a.plot(hd[0], hd[1], "x", color="crimson", ms=10, mew=2)
        a.axhline(0, color="k", lw=1)
        a.plot([-FOOT_X, FOOT_X], [0, 0], color="k", lw=4)
        a.set_aspect("equal")
        a.set_xlim(-0.5, 1.0)
        a.set_title(LAB[name], fontsize=10)
        a.grid(alpha=0.2)
    ax[0].set_ylabel("z (m)")
    fig.suptitle("t=3 s 자세 (회색: 초기, x: 손 목표, 굵은 선: 지지 구간, 점: CoM)", fontsize=10)
    fig.tight_layout()
    fig.savefig("final-poses.png", dpi=130)
    plt.close(fig)

if __name__ == "__main__":
    main()
