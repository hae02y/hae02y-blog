"""처음 만나는 로보틱스 2장 실험: 공간을 숫자로 다루기.

실험 목록
  1. 오일러각(ZYX) 짐벌락: 오일러 각속도 -> 몸체 각속도 자코비안의 특잇값
  2. 보간 비교: 오일러각 선형 보간 vs 쿼터니언 slerp
  3. 각속도 적분: 단순 오일러 적분 vs 지수 사상(exp map) 적분의 직교성 오차
  4. 쿼터니언 규약 함정: 성분 순서(wxyz/xyzw)와 곱셈 순서 실수
  5. SE(3) 합성·역변환·adjoint 수치 확인
  6. 회전 추정: 오일러각 가우스-뉴턴 vs SO(3) 위 가우스-뉴턴 vs SVD 닫힌 해(Kabsch)
  (5에는 몸체·공간 트위스트와 adjoint 관계 확인도 포함)

실행: python experiment.py  (numpy, scipy, matplotlib 필요)
"""
from __future__ import annotations

import os

import matplotlib
import numpy as np
from scipy.linalg import expm
from scipy.spatial.transform import Rotation

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

def plain_log_ticks(ax) -> None:
    """로그 축 눈금을 mathtext 대신 '1e-14' 형식으로 (한글 폰트의 마이너스 글리프 문제 회피)."""
    from matplotlib.ticker import FuncFormatter, LogLocator
    ax.yaxis.set_major_locator(LogLocator(base=10, numticks=12))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"1e{int(round(np.log10(v)))}" if v > 0 else ""))
    ax.yaxis.set_minor_formatter(FuncFormatter(lambda v, _: ""))


HERE = os.path.dirname(os.path.abspath(__file__))
RNG = np.random.default_rng(0)


# ---------------------------------------------------------------------------
# SO(3) 기본 도구
# ---------------------------------------------------------------------------
def hat(w: np.ndarray) -> np.ndarray:
    """R^3 -> so(3): 3차원 벡터를 반대칭 행렬로."""
    x, y, z = w
    return np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])


def vee(W: np.ndarray) -> np.ndarray:
    """so(3) -> R^3: hat의 역."""
    return np.array([W[2, 1], W[0, 2], W[1, 0]])


def so3_exp(w: np.ndarray) -> np.ndarray:
    """로드리게스 공식. 작은 각에서는 테일러 전개로 안정화."""
    th = np.linalg.norm(w)
    K = hat(w)
    if th < 1e-8:
        return np.eye(3) + K + 0.5 * K @ K
    a = np.sin(th) / th
    b = (1.0 - np.cos(th)) / th**2
    return np.eye(3) + a * K + b * K @ K


def so3_log(R: np.ndarray) -> np.ndarray:
    """SO(3) -> R^3. theta가 pi 근처인 경우는 이 실험에서 다루지 않는다."""
    c = np.clip((np.trace(R) - 1.0) / 2.0, -1.0, 1.0)
    th = np.arccos(c)
    if th < 1e-8:
        return vee(R - R.T) / 2.0
    return th / (2.0 * np.sin(th)) * vee(R - R.T)


def euler_zyx(yaw: float, pitch: float, roll: float) -> np.ndarray:
    """R = Rz(yaw) Ry(pitch) Rx(roll)  (항공·로봇에서 흔한 yaw-pitch-roll)."""
    cz, sz = np.cos(yaw), np.sin(yaw)
    cy, sy = np.cos(pitch), np.sin(pitch)
    cx, sx = np.cos(roll), np.sin(roll)
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    return Rz @ Ry @ Rx


def angle_between(Ra: np.ndarray, Rb: np.ndarray) -> float:
    return float(np.linalg.norm(so3_log(Ra.T @ Rb)))


# ---------------------------------------------------------------------------
# 쿼터니언 (Hamilton 규약, 성분 순서 w, x, y, z)
# ---------------------------------------------------------------------------
def qmul(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    pw, px, py, pz = p
    qw, qx, qy, qz = q
    return np.array([
        pw * qw - px * qx - py * qy - pz * qz,
        pw * qx + px * qw + py * qz - pz * qy,
        pw * qy - px * qz + py * qw + pz * qx,
        pw * qz + px * qy - py * qx + pz * qw,
    ])


def q_to_R(q: np.ndarray) -> np.ndarray:
    w, x, y, z = q / np.linalg.norm(q)
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ])


def R_to_q(R: np.ndarray) -> np.ndarray:
    x, y, z, w = Rotation.from_matrix(R).as_quat()  # scipy 기본 순서는 x, y, z, w
    return np.array([w, x, y, z])


def slerp(q0: np.ndarray, q1: np.ndarray, t: float) -> np.ndarray:
    d = float(np.dot(q0, q1))
    if d < 0.0:  # 이중 덮개: q와 -q는 같은 회전. 짧은 쪽으로 돈다.
        q1, d = -q1, -d
    if d > 0.9995:
        q = q0 + t * (q1 - q0)
        return q / np.linalg.norm(q)
    om = np.arccos(d)
    return (np.sin((1 - t) * om) * q0 + np.sin(t * om) * q1) / np.sin(om)


# ---------------------------------------------------------------------------
# 1. 짐벌락: 오일러 각속도 -> 몸체 각속도 자코비안
# ---------------------------------------------------------------------------
def euler_rate_jacobian(e: np.ndarray, h: float = 1e-6) -> np.ndarray:
    """omega_body = J(e) @ e_dot. 열 i는 vee(R^T dR/de_i)."""
    R = euler_zyx(*e)
    J = np.zeros((3, 3))
    for i in range(3):
        d = np.zeros(3)
        d[i] = h
        dR = (euler_zyx(*(e + d)) - euler_zyx(*(e - d))) / (2 * h)
        J[:, i] = vee(R.T @ dR)
    return J


def exp_gimbal_lock() -> None:
    print("\n[1] 짐벌락: ZYX 오일러각 자코비안의 특잇값")
    pitches = np.linspace(0, 90, 181)
    smin, cond = [], []
    for p in pitches:
        J = euler_rate_jacobian(np.array([0.3, np.deg2rad(p), -0.2]))
        s = np.linalg.svd(J, compute_uv=False)
        smin.append(s[-1])
        cond.append(s[0] / max(s[-1], 1e-16))
    for p in [0, 45, 80, 89, 89.9, 90]:
        J = euler_rate_jacobian(np.array([0.3, np.deg2rad(p), -0.2]))
        s = np.linalg.svd(J, compute_uv=False)
        print(f"  pitch={p:5.1f}도  최소 특잇값={s[-1]:.3e}  rank={np.linalg.matrix_rank(J, tol=1e-6)}")

    # pitch=90도에서 서로 다른 (yaw, roll) 조합이 같은 회전을 만든다
    Ra = euler_zyx(np.deg2rad(30), np.deg2rad(90), np.deg2rad(10))
    Rb = euler_zyx(np.deg2rad(50), np.deg2rad(90), np.deg2rad(30))
    print(f"  (30,90,10)과 (50,90,30)의 회전 차이 = {angle_between(Ra, Rb):.2e} rad")
    # 해석식 E(theta, phi)와 수치 자코비안 비교
    ps, th, ph = 0.3, 0.7, -0.2
    E_an = np.array([[-np.sin(th), 0, 1],
                     [np.cos(th) * np.sin(ph), np.cos(ph), 0],
                     [np.cos(th) * np.cos(ph), -np.sin(ph), 0]])
    J = euler_rate_jacobian(np.array([ps, th, ph]))
    print(f"  해석식 E와 수치 자코비안 차이 = {np.abs(J - E_an).max():.2e}, det = {np.linalg.det(J):.6f}, -cos(pitch) = {-np.cos(th):.6f}")

    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.plot(pitches, smin, color="#1f6feb", lw=2)
    ax.set_xlabel("pitch 각도 (도)")
    ax.set_ylabel("자코비안 최소 특잇값")
    ax.set_title("pitch가 90도에 가까워지면 오일러각 자코비안이 퇴화한다")
    ax.axvline(90, color="#888", ls="--", lw=1)
    ax.annotate("rank 3 → 2", xy=(90, 0), xytext=(70, 0.55),
                arrowprops=dict(arrowstyle="->", color="#444"))
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, "gimbal-lock-singular-value.png"), dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2. 보간: 오일러 선형 vs slerp
# ---------------------------------------------------------------------------
def exp_interpolation() -> None:
    print("\n[2] 보간 비교: 오일러 선형 vs slerp")
    e0 = np.deg2rad([0.0, 10.0, 0.0])
    e1 = np.deg2rad([170.0, 85.0, 170.0])
    R0, R1 = euler_zyx(*e0), euler_zyx(*e1)
    q0, q1 = R_to_q(R0), R_to_q(R1)
    geo = angle_between(R0, R1)

    ts = np.linspace(0, 1, 401)
    R_eu = [euler_zyx(*((1 - t) * e0 + t * e1)) for t in ts]
    R_sl = [q_to_R(slerp(q0, q1, t)) for t in ts]

    def speeds(Rs):
        dt = ts[1] - ts[0]
        return np.array([angle_between(Rs[i], Rs[i + 1]) / dt for i in range(len(Rs) - 1)])

    v_eu, v_sl = speeds(R_eu), speeds(R_sl)
    len_eu = float(np.sum(v_eu) * (ts[1] - ts[0]))
    len_sl = float(np.sum(v_sl) * (ts[1] - ts[0]))
    print(f"  두 자세 사이 측지 거리 = {np.rad2deg(geo):.2f}도")
    print(f"  오일러 선형 보간 경로 길이 = {np.rad2deg(len_eu):.2f}도, 각속도 최소/최대 = "
          f"{np.rad2deg(v_eu.min()):.1f}/{np.rad2deg(v_eu.max()):.1f} 도/단위시간")
    print(f"  slerp 경로 길이 = {np.rad2deg(len_sl):.2f}도, 각속도 최소/최대 = "
          f"{np.rad2deg(v_sl.min()):.1f}/{np.rad2deg(v_sl.max()):.1f} 도/단위시간")

    tm = 0.5 * (ts[1:] + ts[:-1])
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.plot(tm, np.rad2deg(v_eu), color="#d1242f", lw=2, label="오일러각 선형 보간")
    ax.plot(tm, np.rad2deg(v_sl), color="#1f6feb", lw=2, label="쿼터니언 slerp")
    ax.set_xlabel("보간 변수 t")
    ax.set_ylabel("회전 속도 (도 / 단위 t)")
    ax.set_title("같은 두 자세 사이: slerp는 일정한 속도, 오일러 보간은 속도가 변하며 돌아간다")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, "interpolation-angular-speed.png"), dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 3. 각속도 적분: 단순 오일러 vs exp map
# ---------------------------------------------------------------------------
def omega_body(t: float) -> np.ndarray:
    return np.array([np.sin(t), 0.8 * np.cos(2 * t), 0.5])  # rad/s


def exp_integration() -> None:
    print("\n[3] 각속도 적분: 직교성 오차와 자세 오차 (dt=0.01s, 20s)")
    dt, T = 0.01, 20.0
    n = int(round(T / dt))
    # 기준 해: dt/100 간격 exp 적분 (중점 각속도)
    fine = 100
    R_ref = np.eye(3)
    refs = [R_ref]
    for k in range(n):
        for j in range(fine):
            t = k * dt + (j + 0.5) * dt / fine
            R_ref = R_ref @ so3_exp(omega_body(t) * dt / fine)
        refs.append(R_ref)

    R_naive, R_exp = np.eye(3), np.eye(3)
    q_naive = np.array([1.0, 0, 0, 0])
    orth_naive, orth_exp, orth_q = [0.0], [0.0], [0.0]
    att_naive, att_exp = [0.0], [0.0]
    for k in range(n):
        w = omega_body(k * dt + 0.5 * dt)
        R_naive = R_naive + R_naive @ hat(w) * dt          # R_dot = R [w]x 를 그대로 전진 오일러
        R_exp = R_exp @ so3_exp(w * dt)                      # 증분을 군 위에서 합성
        q_naive = q_naive + 0.5 * qmul(q_naive, np.r_[0.0, w]) * dt  # 정규화 없음
        orth_naive.append(np.linalg.norm(R_naive.T @ R_naive - np.eye(3)))
        orth_exp.append(np.linalg.norm(R_exp.T @ R_exp - np.eye(3)))
        orth_q.append(abs(np.linalg.norm(q_naive) - 1.0))
        # 자세 오차는 행렬을 SVD로 가장 가까운 회전에 투영한 뒤 비교
        U, _, Vt = np.linalg.svd(R_naive)
        att_naive.append(angle_between(U @ Vt, refs[k + 1]))
        att_exp.append(angle_between(R_exp, refs[k + 1]))

    print(f"  단순 오일러: ||R^T R - I||_F = {orth_naive[-1]:.3e}, det = {np.linalg.det(R_naive):.4f}, "
          f"자세 오차 = {np.rad2deg(att_naive[-1]):.3f}도")
    print(f"  exp map    : ||R^T R - I||_F = {orth_exp[-1]:.3e}, det = {np.linalg.det(R_exp):.12f}, "
          f"자세 오차 = {np.rad2deg(att_exp[-1]):.5f}도")
    print(f"  쿼터니언 단순 적분(정규화 없음): | ||q|| - 1 | = {orth_q[-1]:.3e}")

    ts = np.arange(n + 1) * dt
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.semilogy(ts[1:], np.array(orth_naive[1:]), color="#d1242f", lw=2, label="단순 오일러 R ← R + R[ω]× dt")
    ax.semilogy(ts[1:], np.maximum(np.array(orth_exp[1:]), 1e-17), color="#1f6feb", lw=2, label="exp 적분 R ← R·Exp(ω dt)")
    ax.set_xlabel("시간 (초)")
    ax.set_ylabel("||R^T R - I||_F (로그 축)")
    ax.set_title("같은 각속도, 같은 dt: 단순 적분은 회전행렬에서 벗어난다")
    ax.legend(loc="center right")
    ax.grid(alpha=0.3, which="both")
    plain_log_ticks(ax)
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, "integration-orthogonality-error.png"), dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 4. 쿼터니언 규약 함정
# ---------------------------------------------------------------------------
def exp_quaternion_conventions() -> None:
    print("\n[4] 쿼터니언 규약 함정")
    # z축 90도 회전. Hamilton (w, x, y, z)
    q_wxyz = np.array([np.cos(np.pi / 4), 0.0, 0.0, np.sin(np.pi / 4)])
    r_ok = Rotation.from_quat(q_wxyz, scalar_first=True)
    r_bad = Rotation.from_quat(q_wxyz)  # scipy 기본은 x, y, z, w로 해석
    print(f"  올바른 해석: 회전각 {np.rad2deg(r_ok.magnitude()):.1f}도, 축 {np.round(r_ok.as_rotvec() / r_ok.magnitude(), 3)}")
    print(f"  순서 착오  : 회전각 {np.rad2deg(r_bad.magnitude()):.1f}도, 축 {np.round(r_bad.as_rotvec() / r_bad.magnitude(), 3)}")

    # 곱셈 순서: q_a ⊗ q_b 와 q_b ⊗ q_a
    qa = R_to_q(euler_zyx(np.deg2rad(90), 0, 0))
    qb = R_to_q(euler_zyx(0, 0, np.deg2rad(90)))
    d = angle_between(q_to_R(qmul(qa, qb)), q_to_R(qmul(qb, qa)))
    print(f"  qa⊗qb 와 qb⊗qa 의 회전 차이 = {np.rad2deg(d):.1f}도")

    # 이중 덮개: q와 -q
    print(f"  q와 -q의 회전 차이 = {angle_between(q_to_R(qa), q_to_R(-qa)):.2e} rad")
    # 우리 Hamilton 구현과 scipy 결과 일치 확인
    print(f"  Hamilton 구현 vs scipy 행렬 차이 = {np.abs(q_to_R(qa) - Rotation.from_quat(qa, scalar_first=True).as_matrix()).max():.2e}")


# ---------------------------------------------------------------------------
# 5. SE(3): 합성, 역변환, adjoint
# ---------------------------------------------------------------------------
def se3(R: np.ndarray, p: np.ndarray) -> np.ndarray:
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = R, p
    return T


def se3_inv(T: np.ndarray) -> np.ndarray:
    R, p = T[:3, :3], T[:3, 3]
    return se3(R.T, -R.T @ p)


def se3_hat(xi: np.ndarray) -> np.ndarray:
    """xi = (rho, phi): 앞 3개가 병진, 뒤 3개가 회전 (Solà et al. 순서)."""
    M = np.zeros((4, 4))
    M[:3, :3] = hat(xi[3:])
    M[:3, 3] = xi[:3]
    return M


def se3_adjoint(T: np.ndarray) -> np.ndarray:
    R, p = T[:3, :3], T[:3, 3]
    A = np.zeros((6, 6))
    A[:3, :3] = R
    A[:3, 3:] = hat(p) @ R
    A[3:, 3:] = R
    return A


def exp_se3() -> None:
    print("\n[5] SE(3) 합성·역변환·adjoint")
    T_world_base = se3(euler_zyx(np.deg2rad(30), 0, 0), np.array([2.0, 1.0, 0.0]))
    T_base_cam = se3(euler_zyx(0, np.deg2rad(20), 0), np.array([0.3, 0.0, 0.5]))
    p_cam = np.array([0.0, 0.0, 1.5, 1.0])  # 카메라 좌표계의 점
    T_world_cam = T_world_base @ T_base_cam
    p_world = T_world_cam @ p_cam
    p_back = se3_inv(T_world_cam) @ p_world
    print(f"  p_world = {np.round(p_world[:3], 4)}")
    print(f"  역변환 왕복 오차 = {np.abs(p_back - p_cam).max():.2e}")
    wrong = T_base_cam @ T_world_base @ p_cam
    print(f"  합성 순서를 뒤집으면 점 위치 차이 = {np.linalg.norm(wrong[:3] - p_world[:3]):.4f} m")
    print(f"  np.linalg.inv와 닫힌 역변환 차이 = {np.abs(np.linalg.inv(T_world_cam) - se3_inv(T_world_cam)).max():.2e}")

    xi = RNG.normal(size=6) * 0.3
    lhs = T_world_cam @ expm(se3_hat(xi)) @ se3_inv(T_world_cam)
    rhs = expm(se3_hat(se3_adjoint(T_world_cam) @ xi))
    print(f"  T Exp(xi) T^-1 vs Exp(Ad_T xi) 차이 = {np.abs(lhs - rhs).max():.2e}")

    w = RNG.normal(size=3)
    print(f"  로드리게스 vs scipy expm 차이 = {np.abs(so3_exp(w) - expm(hat(w))).max():.2e}")
    print(f"  log(exp(w)) 왕복 오차 = {np.abs(so3_log(so3_exp(w)) - w).max():.2e}  (|w|={np.linalg.norm(w):.3f})")

    # SE(3) Exp의 V 행렬, SO(3) 오른쪽 자코비안 확인 (고정 벡터 사용)
    th_v = np.array([0.4, -0.9, 0.3])
    rho = np.array([1.0, 2.0, -0.5])
    t = np.linalg.norm(th_v)
    K = hat(th_v)
    V = np.eye(3) + (1 - np.cos(t)) / t**2 * K + (t - np.sin(t)) / t**3 * K @ K
    print(f"  SE(3) Exp 병진 = V rho 확인 차이 = {np.abs(expm(se3_hat(np.r_[rho, th_v]))[:3, 3] - V @ rho).max():.2e}")
    Jr = np.eye(3) - (1 - np.cos(t)) / t**2 * K + (t - np.sin(t)) / t**3 * K @ K
    d = 1e-6 * np.array([0.3, -0.2, 0.5])
    print(f"  Exp(th+d) vs Exp(th)Exp(Jr d) 차이 = {np.abs(so3_exp(th_v + d) - so3_exp(th_v) @ so3_exp(Jr @ d)).max():.2e}")

    # 트위스트: 몸체 V_b = vee(T^-1 dT/dt), 공간 V_s = vee(dT/dt T^-1), V_s = Ad_T V_b (난수 사용 안 함)
    xi0 = np.array([0.5, 0.1, -0.4, 0.2, -0.1, 0.3])

    def T_of(tt: float) -> np.ndarray:
        return T_world_cam @ expm(se3_hat(xi0 * tt))

    t0, h = 0.7, 1e-6
    Tt = T_of(t0)
    dT = (T_of(t0 + h) - T_of(t0 - h)) / (2 * h)

    def se3_vee(M: np.ndarray) -> np.ndarray:
        return np.r_[M[:3, 3], vee(M[:3, :3])]

    Vb = se3_vee(se3_inv(Tt) @ dT)
    Vs = se3_vee(dT @ se3_inv(Tt))
    print(f"  몸체 트위스트 V_b - xi0 차이 = {np.abs(Vb - xi0).max():.2e}")
    print(f"  공간 트위스트 V_s - Ad_T V_b 차이 = {np.abs(Vs - se3_adjoint(Tt) @ Vb).max():.2e}")
    p_body = np.array([0.1, -0.2, 1.5, 1.0])
    pdot_fd = dT @ p_body
    p_s = Tt @ p_body
    pdot_tw = np.cross(Vs[3:], p_s[:3]) + Vs[:3]
    print(f"  점 속도 dp/dt vs w_s x p + v_s 차이 = {np.abs(pdot_fd[:3] - pdot_tw).max():.2e}")


# ---------------------------------------------------------------------------
# 6. 회전 추정: 오일러각 GN vs SO(3) GN
# ---------------------------------------------------------------------------
def gn_so3(P, Q, R, iters=15):
    """SO(3) 위 가우스-뉴턴: R <- R Exp(delta), d(Rp)/d(delta) = -R [p]x."""
    errs, conds = [R], []
    for _ in range(iters):
        H, g = np.zeros((3, 3)), np.zeros(3)
        for p, q in zip(P, Q):
            J = -R @ hat(p)
            H += J.T @ J
            g += J.T @ (R @ p - q)
        conds.append(np.linalg.cond(H))
        R = R @ so3_exp(-np.linalg.solve(H, g))
        errs.append(R)
    return errs, conds


def gn_euler(P, Q, e, iters=15):
    """오일러각 가우스-뉴턴: e <- e + delta. 자코비안 = (-R [p]x) @ J_euler(e)."""
    errs, conds = [euler_zyx(*e)], []
    for _ in range(iters):
        H, g = np.zeros((3, 3)), np.zeros(3)
        R = euler_zyx(*e)
        Jg = euler_rate_jacobian(e)
        for p, q in zip(P, Q):
            J = (-R @ hat(p)) @ Jg
            H += J.T @ J
            g += J.T @ (R @ p - q)
        conds.append(np.linalg.cond(H))
        e = e - np.linalg.lstsq(H, g, rcond=None)[0]
        errs.append(euler_zyx(*e))
    return errs, conds


def kabsch(P: np.ndarray, Q: np.ndarray) -> np.ndarray:
    """min sum ||R p_i - q_i||^2 의 닫힌 해. H = sum q_i p_i^T = U S V^T, R = U diag(1,1,det(UV^T)) V^T."""
    H = Q.T @ P
    U, _, Vt = np.linalg.svd(H)
    D = np.diag([1.0, 1.0, np.sign(np.linalg.det(U @ Vt))])
    return U @ D @ Vt


def exp_rotation_fit() -> None:
    print("\n[6] 점 대응으로 회전 추정: 오일러각 GN vs SO(3) 위 GN")
    P = RNG.normal(size=(30, 3))
    noise = 0.01 * RNG.normal(size=(30, 3))
    e_init = np.deg2rad([10.0, 60.0, 10.0])
    results = {}
    for pitch in [45.0, 89.5, 89.99]:
        R_true = euler_zyx(np.deg2rad(40), np.deg2rad(pitch), np.deg2rad(-30))
        Q = P @ R_true.T + noise
        Rm, cm = gn_so3(P, Q, euler_zyx(*e_init))
        Re, ce = gn_euler(P, Q, e_init.copy())
        em = [np.rad2deg(angle_between(R, R_true)) for R in Rm]
        ee = [np.rad2deg(angle_between(R, R_true)) for R in Re]
        results[pitch] = (em, ee, cm, ce)
        print(f"  참 pitch={pitch}도")
        print("    SO(3) GN 오차(도): " + ", ".join(f"{x:.3g}" for x in em[:6]))
        print("    오일러 GN 오차(도): " + ", ".join(f"{x:.3g}" for x in ee[:6]))
        print(f"    15회 후: SO(3) {em[-1]:.4f}도 / 오일러 {ee[-1]:.4f}도")
        print(f"    마지막 반복 정규방정식 조건수: SO(3) {cm[-1]:.3g} / 오일러 {ce[-1]:.3g}")
        print(f"    반복 중 최대 조건수: SO(3) {max(cm):.3g} / 오일러 {max(ce):.3g}")
        R_k = kabsch(P, Q)
        print(f"    SVD 닫힌 해(Kabsch): 오차 {np.rad2deg(angle_between(R_k, R_true)):.4f}도, "
              f"SO(3) GN 15회 결과와 차이 {np.rad2deg(angle_between(R_k, Rm[-1])):.2e}도")

    em, ee, cm, ce = results[89.99]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
    ax = axes[0]
    ax.semilogy(range(len(ee)), ee, "o-", color="#d1242f", lw=2, label="오일러각 GN (e ← e + δ)")
    ax.semilogy(range(len(em)), em, "s--", color="#1f6feb", lw=2, label="SO(3) GN (R ← R·Exp(δ))")
    ax.set_xlabel("반복 횟수")
    ax.set_ylabel("참 회전과의 각도 오차 (도)")
    ax.set_title("오차: 둘 다 잡음 수준까지 수렴")
    ax.legend()
    ax.grid(alpha=0.3, which="both")
    plain_log_ticks(ax)
    ax = axes[1]
    ax.semilogy(range(1, len(ce) + 1), ce, "o-", color="#d1242f", lw=2, label="오일러각 GN")
    ax.semilogy(range(1, len(cm) + 1), cm, "s--", color="#1f6feb", lw=2, label="SO(3) GN")
    ax.set_xlabel("반복 횟수")
    ax.set_ylabel("정규방정식 H의 조건수")
    ax.set_title("조건수: 오일러각은 해 근처에서 나빠진다")
    ax.legend()
    ax.grid(alpha=0.3, which="both")
    plain_log_ticks(ax)
    fig.suptitle("참 자세 pitch 89.99도에서 회전 추정")
    fig.tight_layout()
    fig.savefig(os.path.join(HERE, "rotation-fit-convergence.png"), dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    exp_gimbal_lock()
    exp_interpolation()
    exp_integration()
    exp_quaternion_conventions()
    exp_se3()
    exp_rotation_fit()
