"""처음 만나는 로보틱스 4장 실험: 자코비안과 역기구학.

3링크 평면 팔을 대상으로 다음을 확인한다.
  1. 기하 자코비안 = 유한차분 자코비안, 공간/물체 자코비안 관계 (PoE)
  2. 정역학 쌍대성 tau = J^T F 를 가상일로 확인
  3. 2링크 해석적 IK (elbow up / down)
  4. 수치 IK: 뉴턴-랩슨(의사역행렬), 자코비안 전치, DLS, SDLS 수렴 비교
  5. 특이점 근처 궤적 추종에서 의사역행렬 vs DLS 관절 속도 폭주
  6. 특이점에 정확히 놓였을 때 모든 PI 계열이 멈추는 현상
  7. 조작성 타원과 Yoshikawa 지표
  8. 영공간 투영으로 관절 한계 회피 (2차 과제)

실행: python experiment.py   (numpy, matplotlib)
"""
from __future__ import annotations

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = ["Apple SD Gothic Neo", "DejaVu Sans"]  # 한글 + 수학 기호 대체 글꼴
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["mathtext.fontset"] = "dejavusans"

L = np.array([1.0, 0.8, 0.6])  # 링크 길이 [m], 최대 도달 거리 2.4
np.set_printoptions(precision=4, suppress=True)


def log_labels(ax) -> None:
    """한글 글꼴에 U+2212 가 없어 로그 눈금을 1e-2 형식 ASCII 로 표기한다."""
    from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter

    ax.yaxis.set_major_locator(LogLocator(base=10))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"1e{int(round(np.log10(v)))}" if v > 0 else ""))
    ax.yaxis.set_minor_formatter(NullFormatter())


# ---------------------------------------------------------------------------
# 순기구학과 자코비안
# ---------------------------------------------------------------------------
def fk_points(q: np.ndarray, lengths: np.ndarray = L) -> np.ndarray:
    """관절 원점들과 손끝 좌표 (n+1, 2)."""
    phi = np.cumsum(q)
    steps = np.stack([lengths * np.cos(phi), lengths * np.sin(phi)], axis=1)
    return np.vstack([np.zeros(2), np.cumsum(steps, axis=0)])


def fk(q: np.ndarray, lengths: np.ndarray = L) -> np.ndarray:
    return fk_points(q, lengths)[-1]


def jacobian(q: np.ndarray, lengths: np.ndarray = L) -> np.ndarray:
    """위치(x, y)에 대한 기하 자코비안 2 x n. 열 i = z x (p_e - p_i)."""
    pts = fk_points(q, lengths)
    pe = pts[-1]
    J = np.zeros((2, len(q)))
    for i in range(len(q)):
        r = pe - pts[i]
        J[:, i] = [-r[1], r[0]]
    return J


def jacobian_full(q: np.ndarray) -> np.ndarray:
    """(x, y, phi) 3 x 3 자코비안. 평면에서는 기하 = 해석 자코비안."""
    return np.vstack([jacobian(q), np.ones(len(q))])


def numeric_jacobian(q: np.ndarray, h: float = 1e-6) -> np.ndarray:
    J = np.zeros((2, len(q)))
    for i in range(len(q)):
        dq = np.zeros(len(q))
        dq[i] = h
        J[:, i] = (fk(q + dq) - fk(q - dq)) / (2 * h)
    return J


# ---------------------------------------------------------------------------
# PoE 로 공간/물체 자코비안 (3장과 이어짐)
# ---------------------------------------------------------------------------
def skew(w: np.ndarray) -> np.ndarray:
    return np.array([[0, -w[2], w[1]], [w[2], 0, -w[0]], [-w[1], w[0], 0]])


def exp_twist(S: np.ndarray, th: float) -> np.ndarray:
    w, v = S[:3], S[3:]
    W = skew(w)
    R = np.eye(3) + np.sin(th) * W + (1 - np.cos(th)) * W @ W
    G = np.eye(3) * th + (1 - np.cos(th)) * W + (th - np.sin(th)) * W @ W
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = G @ v
    return T


def adjoint(T: np.ndarray) -> np.ndarray:
    R, p = T[:3, :3], T[:3, 3]
    Ad = np.zeros((6, 6))
    Ad[:3, :3] = R
    Ad[3:, 3:] = R
    Ad[3:, :3] = skew(p) @ R
    return Ad


def space_body_check(q: np.ndarray) -> dict[str, float]:
    z = np.array([0.0, 0.0, 1.0])
    joint_x = np.concatenate([[0.0], np.cumsum(L)[:-1]])
    S = [np.concatenate([z, -np.cross(z, [x, 0, 0])]) for x in joint_x]
    M = np.eye(4)
    M[0, 3] = L.sum()
    Js = np.zeros((6, 3))
    T = np.eye(4)
    for i in range(3):
        Js[:, i] = adjoint(T) @ S[i]
        T = T @ exp_twist(S[i], q[i])
    Tsb = T @ M
    Jb = adjoint(np.linalg.inv(Tsb)) @ Js
    # 기하 자코비안(손끝 원점의 선속도, 공간 좌표): v_p = v_s + w_s x p
    p = Tsb[:3, 3]
    Jv = Js[3:] + np.cross(Js[:3].T, p).T
    # 물체 자코비안을 공간 좌표로 회전해도 같은 선속도가 나와야 한다
    Jv_from_b = Tsb[:3, :3] @ Jb[3:]
    return {
        "fk_poe_vs_planar": float(np.abs(p[:2] - fk(q)).max()),
        "geom_vs_planar_J": float(np.abs(Jv[:2] - jacobian(q)).max()),
        "body_rotated_vs_geom": float(np.abs(Jv_from_b - Jv).max()),
    }


# ---------------------------------------------------------------------------
# 해석적 IK
# ---------------------------------------------------------------------------
def ik_2link(x: float, y: float, l1: float, l2: float, elbow_up: bool) -> np.ndarray | None:
    c2 = (x * x + y * y - l1 * l1 - l2 * l2) / (2 * l1 * l2)
    if abs(c2) > 1:
        return None
    s2 = np.sqrt(1 - c2 * c2) * (-1 if elbow_up else 1)
    q2 = np.arctan2(s2, c2)
    q1 = np.arctan2(y, x) - np.arctan2(l2 * s2, l1 + l2 * c2)
    return np.array([q1, q2])


def ik_3link_analytic(x: float, y: float, phi: float, elbow_up: bool) -> np.ndarray | None:
    wx, wy = x - L[2] * np.cos(phi), y - L[2] * np.sin(phi)
    q12 = ik_2link(wx, wy, L[0], L[1], elbow_up)
    if q12 is None:
        return None
    return np.array([q12[0], q12[1], phi - q12.sum()])


# ---------------------------------------------------------------------------
# 수치 IK 스텝
# ---------------------------------------------------------------------------
def step_pinv(J: np.ndarray, e: np.ndarray) -> np.ndarray:
    return np.linalg.pinv(J, rcond=1e-12) @ e


def step_transpose(J: np.ndarray, e: np.ndarray) -> np.ndarray:
    g = J.T @ e
    JJte = J @ g
    denom = JJte @ JJte
    alpha = (e @ JJte) / denom if denom > 1e-15 else 0.0
    return alpha * g


def make_step_dls(lam: float):
    def step(J: np.ndarray, e: np.ndarray) -> np.ndarray:
        m = J.shape[0]
        return J.T @ np.linalg.solve(J @ J.T + lam**2 * np.eye(m), e)

    return step


def step_sdls(J: np.ndarray, e: np.ndarray, gamma_max: float = np.pi / 4) -> np.ndarray:
    """Buss & Kim(2005)의 선택적 감쇠를 엔드이펙터 하나에 맞게 단순화한 구현."""
    U, s, Vt = np.linalg.svd(J, full_matrices=False)
    rho = np.linalg.norm(J, axis=0)  # 관절 j 가 손끝을 움직이는 정도
    dq = np.zeros(J.shape[1])
    for i, sigma in enumerate(s):
        if sigma < 1e-10:
            continue
        u, v = U[:, i], Vt[i]
        alpha = u @ e
        N = np.linalg.norm(u)  # 엔드이펙터 하나면 1
        M = (np.abs(v) @ rho) / sigma
        gamma = min(1.0, N / M) * gamma_max
        phi = alpha / sigma * v
        mx = np.abs(phi).max()
        if mx > gamma:
            phi *= gamma / mx
        dq += phi
    mx = np.abs(dq).max()
    if mx > gamma_max:
        dq *= gamma_max / mx
    return dq


def solve_ik(step, q0: np.ndarray, target: np.ndarray, iters: int = 100, tol: float = 1e-6):
    q = q0.copy()
    errs = []
    for _ in range(iters):
        e = target - fk(q)
        errs.append(np.linalg.norm(e))
        if errs[-1] < tol:
            break
        q = q + step(jacobian(q), e)
    return q, np.array(errs)


# ---------------------------------------------------------------------------
# 실험
# ---------------------------------------------------------------------------
def exp_jacobian_checks() -> None:
    print("== 1. 자코비안 검증 ==")
    rng = np.random.default_rng(0)
    worst = 0.0
    for _ in range(100):
        q = rng.uniform(-np.pi, np.pi, 3)
        worst = max(worst, np.abs(jacobian(q) - numeric_jacobian(q)).max())
    print(f"기하 vs 유한차분 자코비안 최대 차이 (100개 자세): {worst:.2e}")
    r = space_body_check(np.array([0.4, -0.7, 1.1]))
    for k, v in r.items():
        print(f"  {k}: {v:.2e}")


def exp_statics() -> None:
    print("== 2. 정역학 tau = J^T F ==")
    q = np.array([0.5, 0.6, -0.4])
    J = jacobian(q)
    F = np.array([0.0, -10.0])  # 손끝에서 아래로 10 N 을 버틴다
    tau = J.T @ F
    rng = np.random.default_rng(1)
    dq = rng.normal(size=3) * 1e-6
    dx = fk(q + dq) - fk(q)
    print(f"F = {F}, tau = {tau} [N m]")
    print(f"가상일 F.dx = {F @ dx:.6e}, tau.dq = {tau @ dq:.6e}")


def exp_analytic_ik() -> None:
    print("== 3. 해석적 IK ==")
    target = np.array([1.2, 1.0])
    phi = 0.3
    for up in (True, False):
        q = ik_3link_analytic(*target, phi, up)
        p = fk(q)
        print(
            f"elbow {'up  ' if up else 'down'}: q = {np.degrees(q)} deg, "
            f"FK 오차 = {np.linalg.norm(p - target):.2e}, phi 오차 = {abs(q.sum() - phi):.2e}"
        )
    print(f"도달 불가 (3.0, 0.5): {ik_3link_analytic(3.0, 0.5, 0.0, True)}")


def exp_convergence() -> dict[str, dict[str, np.ndarray]]:
    print("== 4. 수치 IK 수렴 ==")
    q0 = np.array([0.3, 0.3, 0.3])
    methods = {
        "뉴턴(의사역행렬)": step_pinv,
        "자코비안 전치": step_transpose,
        "DLS λ=0.1": make_step_dls(0.1),
        "DLS λ=0.5": make_step_dls(0.5),
        "SDLS": step_sdls,
    }
    out: dict[str, dict[str, np.ndarray]] = {}
    for tname, target in [("도달 가능 (1.2, 1.0)", np.array([1.2, 1.0])),
                          ("도달 불가 (3.0, 0.5)", np.array([3.0, 0.5]))]:
        out[tname] = {}
        print(f"-- 목표 {tname}")
        for name, step in methods.items():
            q, errs = solve_ik(step, q0, target, iters=100)
            # 반복마다 관절 변화량도 기록
            qq = q0.copy()
            dmax = 0.0
            for _ in range(len(errs)):
                d = step(jacobian(qq), target - fk(qq))
                dmax = max(dmax, np.abs(d).max())
                qq = qq + d
            n_conv = int(np.argmax(errs < 1e-6)) if (errs < 1e-6).any() else -1
            print(
                f"  {name:12s} 반복 {len(errs):3d}, 최종 오차 {errs[-1]:.3e}, "
                f"1e-6 도달 반복 {n_conv}, 한 스텝 최대 |dq| {dmax:.3f} rad"
            )
            out[tname][name] = errs
    return out


def plot_convergence(res: dict[str, dict[str, np.ndarray]], path: str) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    styles = {"뉴턴(의사역행렬)": "-", "자코비안 전치": "--", "DLS λ=0.1": "-.",
              "DLS λ=0.5": ":", "SDLS": (0, (5, 1, 1, 1))}
    for ax, (tname, d) in zip(axes, res.items()):
        for name, errs in d.items():
            ax.plot(np.arange(len(errs)), errs, linestyle=styles[name], lw=1.8, label=name)
        if tname.startswith("도달 가능"):
            ax.set_yscale("log")
            log_labels(ax)
        else:
            best = np.linalg.norm([3.0, 0.5]) - L.sum()
            ax.axhline(best, color="k", lw=1, ls=":")
        ax.set_xlabel("반복 횟수")
        ax.set_ylabel("손끝 위치 오차 [m]")
        ax.set_title(f"목표 {tname}" + ("" if tname.startswith("도달 가능") else "\n점선: 도달 가능한 최소 오차 0.641 m"))
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=9)
    fig.suptitle("3링크 평면 팔 수치 IK 수렴 (시작 자세 q = [0.3, 0.3, 0.3])")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def exp_singular_tracking(path: str) -> None:
    print("== 5. 특이점 근처 궤적 추종 ==")
    dt = 0.01
    T = 4.0
    t = np.arange(0, T + 1e-9, dt)
    # 목표: y=0.2 직선을 따라 x 가 1.6 -> 2.45 -> 1.6 (가운데에서 도달 범위 2.4 밖)
    xs = 1.6 + 0.85 * np.sin(np.pi * t / T)
    targets = np.stack([xs, np.full_like(xs, 0.2)], axis=1)
    vel = np.gradient(targets, dt, axis=0)
    q_init = ik_3link_analytic(1.6, 0.2, 0.0, elbow_up=False)
    K = 5.0  # 피드백 이득 (CLIK)
    runs = {"의사역행렬": step_pinv, "DLS λ=0.05": make_step_dls(0.05), "DLS λ=0.2": make_step_dls(0.2)}
    fig, axes = plt.subplots(3, 1, figsize=(9, 8.2), sharex=True)
    for name, step in runs.items():
        q = q_init.copy()
        qd_norm, err, smin = [], [], []
        for k in range(len(t)):
            J = jacobian(q)
            e = targets[k] - fk(q)
            qd = step(J, vel[k] + K * e)
            qd_norm.append(np.linalg.norm(qd))
            err.append(np.linalg.norm(e))
            smin.append(np.linalg.svd(J, compute_uv=False)[-1])
            q = q + qd * dt
        qd_norm, err, smin = map(np.array, (qd_norm, err, smin))
        print(
            f"  {name:10s} 최대 |qdot| {qd_norm.max():9.2f} rad/s, "
            f"최대 추종 오차 {err.max():.4f} m, 최소 sigma_min {smin.min():.4f}, "
            f"끝 오차 {err[-1]:.4f} m"
        )
        axes[0].plot(t, qd_norm, label=name, lw=1.6)
        axes[1].plot(t, err, label=name, lw=1.6)
        axes[2].plot(t, smin, label=name, lw=1.6)
    reach = np.linalg.norm(targets, axis=1) > L.sum()
    for ax in axes:
        ax.axvspan(t[reach][0], t[reach][-1], color="0.85", lw=0)
        ax.grid(alpha=0.3)
    axes[0].set_yscale("log")
    log_labels(axes[0])
    axes[0].set_ylabel("관절 속도 크기\n‖dq/dt‖ [rad/s]")
    axes[1].set_ylabel("추종 오차 [m]")
    axes[2].set_ylabel(r"최소 특이값 $\sigma_{min}$")
    axes[2].set_xlabel("시간 [s] (회색: 목표가 도달 범위 밖)")
    axes[0].legend(fontsize=9)
    axes[0].set_title("목표가 팔을 끝까지 펴게 만드는 궤적: 의사역행렬 vs DLS")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print(f"  목표가 도달 범위 밖인 구간: {t[reach][0]:.2f}s ~ {t[reach][-1]:.2f}s")


def exp_stuck_at_singularity() -> None:
    print("== 6. 정확히 특이점에서 시작 ==")
    q0 = np.zeros(3)  # 완전히 편 자세
    target = np.array([1.5, 0.0])  # 안쪽으로 당겨야 하는 목표
    J = jacobian(q0)
    print(f"  J(q=0) =\n{J}")
    for name, step in [("의사역행렬", step_pinv), ("전치", step_transpose),
                       ("DLS λ=0.1", make_step_dls(0.1))]:
        q, errs = solve_ik(step, q0, target, iters=50)
        print(f"  {name:10s} 50회 후 오차 {errs[-1]:.4f} m, q = {q}")
    q, errs = solve_ik(make_step_dls(0.1), q0 + np.array([0.0, 0.01, 0.0]), target, iters=50)
    print(f"  q2 를 0.01 rad 흔든 뒤 DLS: 반복 {len(errs)}, 오차 {errs[-1]:.2e}")


def ellipse_pts(J: np.ndarray, scale: float, n: int = 200) -> np.ndarray:
    U, s, _ = np.linalg.svd(J)
    a = np.linspace(0, 2 * np.pi, n)
    circ = np.stack([np.cos(a), np.sin(a)])
    return (U @ np.diag(s) @ circ).T * scale


def exp_manipulability(path: str) -> None:
    print("== 7. 조작성 ==")
    confs = {
        "A 접힌 자세": np.array([0.2, 2.2, 1.4]),
        "B 일반 자세": np.array([0.3, 1.2, 0.9]),
        "C 거의 편 자세": np.array([0.1, 0.15, 0.1]),
    }
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    ax = axes[0]
    colors = ["#1f5fa8", "#c2571a", "#2a7f3f"]
    for (name, q), c in zip(confs.items(), colors):
        pts = fk_points(q)
        J = jacobian(q)
        s = np.linalg.svd(J, compute_uv=False)
        w = np.sqrt(np.linalg.det(J @ J.T))
        print(f"  {name}: sigma = {s}, w = {w:.4f}, 조건수 = {s[0] / s[1]:.1f}")
        ax.plot(pts[:, 0], pts[:, 1], "-o", color=c, lw=2.2, ms=4, label=f"{name} (w={w:.3f})")
        el = ellipse_pts(J, 0.25) + pts[-1]
        ax.plot(el[:, 0], el[:, 1], color=c, lw=1.4)
        if name.startswith("B"):
            # 힘 타원: (J J^T) 의 역 -> 축 길이 1/sigma
            U, s2, _ = np.linalg.svd(J)
            a = np.linspace(0, 2 * np.pi, 200)
            fe = (U @ np.diag(1 / s2) @ np.stack([np.cos(a), np.sin(a)])).T * 0.25 + pts[-1]
            ax.plot(fe[:, 0], fe[:, 1], color=c, lw=1.2, ls="--", label="B 의 힘 타원 (점선)")
    ax.set_aspect("equal")
    ax.set_xlim(-0.6, 2.8)
    ax.set_ylim(-0.6, 2.2)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8.5, loc="upper right")
    ax.set_title("속도 조작성 타원 (‖dq/dt‖=1 의 상, 0.25배 축소)")

    ax = axes[1]
    q2s = np.linspace(-np.pi, np.pi, 721)
    ws, smins = [], []
    for q2 in q2s:
        J = jacobian(np.array([0.0, q2, 0.0]))
        ws.append(np.sqrt(max(np.linalg.det(J @ J.T), 0)))
        smins.append(np.linalg.svd(J, compute_uv=False)[-1])
    ax.plot(np.degrees(q2s), ws, lw=1.8, label=r"$w=\sqrt{\det(JJ^T)}$")
    ax.plot(np.degrees(q2s), smins, lw=1.8, ls="--", label=r"$\sigma_{min}$")
    ax.set_xlabel("q2 [deg] (q1 = q3 = 0)")
    ax.set_title("팔꿈치 각에 따른 조작성")
    ax.grid(alpha=0.3)
    ax.legend()
    i = int(np.argmax(ws))
    print(f"  q1=q3=0 에서 w 최대 q2 = {np.degrees(q2s[i]):.1f} deg, w = {ws[i]:.4f}; q2=0 에서 w = {ws[360]:.2e}")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def exp_nullspace(path: str) -> None:
    print("== 8. 영공간 투영 (관절 한계 회피) ==")
    q_min = np.radians([-90.0, -10.0, -25.0])
    q_max = np.radians([90.0, 120.0, 120.0])
    q_mid = (q_min + q_max) / 2
    span = q_max - q_min

    def grad_limit(q: np.ndarray) -> np.ndarray:
        # H(q) = 1/(2n) sum ((q - mid)/span)^2 의 기울기
        return (q - q_mid) / span**2 / len(q)

    dt = 0.01
    t = np.arange(0, 6 + 1e-9, dt)
    c, r = np.array([1.2, 0.6]), 0.5
    targets = np.stack([c[0] + r * np.cos(2 * np.pi * t / 3), c[1] + r * np.sin(2 * np.pi * t / 3)], 1)
    vel = np.gradient(targets, dt, axis=0)
    # 궤적 첫 점 (1.7, 0.6) 에서 손끝 방향 40도, elbow down 해석해로 시작
    q_init = ik_3link_analytic(*targets[0], np.radians(40.0), elbow_up=False)
    print(f"  시작 자세 {np.degrees(q_init)} deg")
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.3))
    for k0, kname in [(0.0, "주 과제만"), (60.0, "영공간 관절 한계 회피 k=60")]:
        q = q_init.copy()
        Q, E, viol = [], [], 0
        for k in range(len(t)):
            J = jacobian(q)
            Jp = np.linalg.pinv(J)
            e = targets[k] - fk(q)
            N = np.eye(3) - Jp @ J
            qd = Jp @ (vel[k] + 5.0 * e) + N @ (-k0 * grad_limit(q))
            q = q + qd * dt
            Q.append(q.copy())
            E.append(np.linalg.norm(e))
            viol += int(np.any(q < q_min) or np.any(q > q_max))
        Q, E = np.array(Q), np.array(E)
        margin = np.minimum(Q - q_min, q_max - Q).min(axis=1)
        print(
            f"  {kname:22s} 최대 추종 오차 {E.max():.2e} m, 최소 한계 여유 {np.degrees(margin.min()):7.2f} deg, "
            f"한계 위반 스텝 {viol}, q2 최대 {np.degrees(Q[:, 1].max()):.1f} deg"
        )
        axes[0].plot(t, np.degrees(Q[:, 1]), lw=1.8, label=f"q2, {kname}")
        axes[1].plot(t, np.degrees(margin), lw=1.8, label=kname)
    axes[0].axhline(np.degrees(q_max[1]), color="k", lw=1, ls=":")
    axes[0].axhline(np.degrees(q_min[1]), color="k", lw=1, ls=":")
    axes[0].set_ylabel("q2 [deg] (점선: 한계)")
    axes[1].axhline(0, color="k", lw=1)
    axes[1].set_ylabel("가장 가까운 한계까지 여유 [deg]")
    for ax in axes:
        ax.set_xlabel("시간 [s]")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=9)
    fig.suptitle("원 궤적 추종 중 영공간으로 관절 한계 피하기 (손끝 오차는 두 경우 같은 수준)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    import os

    here = os.path.dirname(os.path.abspath(__file__))
    exp_jacobian_checks()
    exp_statics()
    exp_analytic_ik()
    res = exp_convergence()
    plot_convergence(res, os.path.join(here, "ik-convergence.png"))
    exp_singular_tracking(os.path.join(here, "singularity-tracking.png"))
    exp_stuck_at_singularity()
    exp_manipulability(os.path.join(here, "manipulability-ellipses.png"))
    exp_nullspace(os.path.join(here, "nullspace-joint-limits.png"))
