"""처음 만나는 로보틱스 10장 실험: LQR, iLQR, 선형 MPC.

실행: python experiment.py
의존성: numpy, scipy, matplotlib

1) 카트-폴 선형화 + 유한 구간 리카티 재귀 → 무한 구간 LQR 수렴, 비선형 모델 위 안정화
2) Q/R 가중치 트레이드오프
3) 토크 제한(tanh 스쿼싱) 진자 스윙업 iLQR: 상태 기반 정규화 + 백트래킹 라인 서치
4) 입력 제약 선형 MPC(박스 제약 QP, FISTA) vs 포화(clip) LQR, 트랙 제약 MPC(내부점 QP)와 재귀적 실현 가능성 점검
5) LQR 강건성: 입력 이득 배율과 입력 지연에 대한 안정 범위(연속·이산 비교)
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np
import scipy.linalg as sla
from scipy.optimize import linprog
import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False
np.random.seed(0)

INK = "#1f2937"
ACCENT = "#2563eb"
ACCENT2 = "#dc2626"
GRAY = "#9ca3af"


# ---------------------------------------------------------------------------
# 1. 카트-폴: 비선형 모델, 선형화, 이산화
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CartPole:
    M: float = 1.0   # 카트 질량 [kg]
    m: float = 0.1   # 막대 끝 질점 질량 [kg]
    l: float = 0.5   # 막대 길이 [m]
    g: float = 9.81
    dt: float = 0.02

    def f(self, s: np.ndarray, u: float) -> np.ndarray:
        """연속시간 비선형 동역학. s = [x, theta, xdot, thetadot], theta=0이 똑바로 선 상태."""
        x, th, xd, thd = s
        M, m, l, g = self.M, self.m, self.l, self.g
        sn, cs = np.sin(th), np.cos(th)
        den = M + m * sn**2
        xdd = (u + m * l * thd**2 * sn - m * g * sn * cs) / den
        thdd = (-u * cs - m * l * thd**2 * sn * cs + (M + m) * g * sn) / (l * den)
        return np.array([xd, thd, xdd, thdd])

    def step(self, s: np.ndarray, u: float) -> np.ndarray:
        """RK4 한 스텝 (입력은 dt 동안 일정, ZOH)."""
        h = self.dt
        k1 = self.f(s, u)
        k2 = self.f(s + 0.5 * h * k1, u)
        k3 = self.f(s + 0.5 * h * k2, u)
        k4 = self.f(s + h * k3, u)
        return s + h / 6 * (k1 + 2 * k2 + 2 * k3 + k4)

    def linear_discrete(self) -> tuple[np.ndarray, np.ndarray]:
        """theta=0 근처 선형화 후 ZOH 이산화 (행렬 지수)."""
        M, m, l, g = self.M, self.m, self.l, self.g
        Ac = np.array([
            [0, 0, 1, 0],
            [0, 0, 0, 1],
            [0, -m * g / M, 0, 0],
            [0, (M + m) * g / (M * l), 0, 0],
        ])
        Bc = np.array([[0], [0], [1 / M], [-1 / (M * l)]])
        n, k = Ac.shape[0], Bc.shape[1]
        big = np.zeros((n + k, n + k))
        big[:n, :n], big[:n, n:] = Ac, Bc
        E = sla.expm(big * self.dt)
        return E[:n, :n], E[:n, n:]


def riccati_backward(A, B, Q, R, Qf, N):
    """유한 구간 이산 LQR: P_N = Qf 에서 시작해 거꾸로 N 스텝. K_k, P_k 목록 반환."""
    P = Qf.copy()
    Ps, Ks = [P], []
    for _ in range(N):
        S = R + B.T @ P @ B
        K = np.linalg.solve(S, B.T @ P @ A)
        P = Q + A.T @ P @ A - A.T @ P @ B @ K
        P = 0.5 * (P + P.T)
        Ps.append(P)
        Ks.append(K)
    return Ps[::-1], Ks[::-1]


def dlqr(A, B, Q, R):
    P = sla.solve_discrete_are(A, B, Q, R)
    K = np.linalg.solve(R + B.T @ P @ B, B.T @ P @ A)
    return K, P


def simulate(plant: CartPole, policy, s0, steps):
    with np.errstate(all="ignore"):          # 넘어져 발산하는 시뮬레이션도 끝까지 돌린다
        return _simulate(plant, policy, s0, steps)


def _simulate(plant: CartPole, policy, s0, steps):
    s = np.array(s0, float)
    S, U = [s.copy()], []
    for k in range(steps):
        u = float(policy(s, k))
        s = plant.step(s, u)
        S.append(s.copy())
        U.append(u)
    return np.array(S), np.array(U)


def settle_time(S, dt, tol=0.02):
    """|theta| 가 tol 안으로 들어와 끝까지 유지되는 첫 시각."""
    bad = np.where(np.abs(S[:, 1]) > tol)[0]
    if len(bad) == 0:
        return 0.0
    if bad[-1] == len(S) - 1:
        return float("nan")
    return (bad[-1] + 1) * dt


def part1_lqr(plant: CartPole):
    A, B = plant.linear_discrete()
    Q = np.diag([1.0, 10.0, 0.1, 0.1])
    R = np.array([[0.1]])
    print("== 1. 카트-폴 LQR ==")
    print("A_d =\n", np.round(A, 4))
    print("B_d =", np.round(B.ravel(), 5))
    ctrb = np.hstack([np.linalg.matrix_power(A, i) @ B for i in range(4)])
    print("가제어성 행렬 rank:", np.linalg.matrix_rank(ctrb))
    print("개루프 고유값 |lambda|:", np.round(np.abs(np.linalg.eigvals(A)), 4))

    # 리카티 재귀가 DARE 해로 수렴하는 과정
    K_inf, P_inf = dlqr(A, B, Q, R)
    Ps, Ks = riccati_backward(A, B, Q, R, Qf=np.zeros((4, 4)), N=600)
    diffs = [np.linalg.norm(P - P_inf) / np.linalg.norm(P_inf) for P in Ps[::-1]]
    first = next(i for i, d in enumerate(diffs) if d < 1e-6)
    print(f"리카티 재귀: 상대오차 1e-6 이하 도달까지 거꾸로 {first} 스텝 ({first * plant.dt:.2f} s)")
    print("K_inf =", np.round(K_inf.ravel(), 3))
    print("K_0 (N=600, 재귀) =", np.round(Ks[0].ravel(), 3))
    cl = np.abs(np.linalg.eigvals(A - B @ K_inf))
    print("폐루프 고유값 |lambda|:", np.round(cl, 4))

    s0 = [0.0, 0.3, 0.0, 0.0]
    steps = 250
    S, U = simulate(plant, lambda s, k: -(K_inf @ s)[0], s0, steps)
    print(f"theta0=0.3 rad: 최대 |u| = {np.abs(U).max():.2f} N, "
          f"theta 정착(2e-2) = {settle_time(S, plant.dt):.2f} s, "
          f"최대 카트 변위 = {np.abs(S[:, 0]).max():.3f} m")

    # 비선형 모델에서 어디까지 잡히나 (초기 각도 스캔)
    caught = []
    for th0 in np.arange(0.1, 1.41, 0.05):
        Si, _ = simulate(plant, lambda s, k: -(K_inf @ s)[0], [0, th0, 0, 0], 400)
        ok = np.all(np.isfinite(Si)) and abs(Si[-1, 1]) < 0.02
        caught.append((round(th0, 2), ok))
    max_ok = max(t for t, ok in caught if ok)
    print(f"무제약 LQR이 비선형 카트-폴을 세우는 최대 초기 각도(0.05 간격 스캔): {max_ok:.2f} rad")

    t = np.arange(steps + 1) * plant.dt
    fig, axes = plt.subplots(3, 1, figsize=(8, 7), sharex=True)
    axes[0].plot(t, S[:, 1], color=ACCENT, lw=2)
    axes[0].set_ylabel("막대 각도 θ [rad]")
    axes[1].plot(t, S[:, 0], color=INK, lw=2)
    axes[1].set_ylabel("카트 위치 x [m]")
    axes[2].step(t[:-1], U, where="post", color=ACCENT2, lw=1.8)
    axes[2].set_ylabel("힘 u [N]")
    axes[2].set_xlabel("시간 [s]")
    for ax in axes:
        ax.axhline(0, color=GRAY, lw=0.8)
        ax.grid(alpha=0.25)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_title("무한 구간 LQR로 카트-폴 세우기 (비선형 모델, θ0 = 0.3 rad)", loc="left")
    fig.tight_layout()
    fig.savefig("lqr-cartpole-trajectory.png", dpi=150)
    plt.close(fig)
    return A, B, Q, R, K_inf, P_inf


def part2_tradeoff(plant: CartPole, A, B):
    print("\n== 2. Q/R 트레이드오프 ==")
    Q = np.diag([1.0, 10.0, 0.1, 0.1])
    Rs = np.logspace(-3, 1, 9)
    rows = []
    for r in Rs:
        K, _ = dlqr(A, B, Q, np.array([[r]]))
        S, U = simulate(plant, lambda s, k: -(K @ s)[0], [0, 0.2, 0, 0], 400)
        state_cost = float(np.sum([s @ Q @ s for s in S[:-1]]) * plant.dt)
        rows.append((r, np.abs(U).max(), settle_time(S, plant.dt), state_cost, np.abs(S[:, 0]).max()))
        print(f"R={r:8.4f}  max|u|={rows[-1][1]:7.2f} N  정착={rows[-1][2]:5.2f} s  "
              f"∫x'Qx dt={state_cost:7.3f}  max|x|={rows[-1][4]:.3f} m")
    rows = np.array(rows)

    fig, ax = plt.subplots(1, 2, figsize=(10, 4))
    ax[0].plot(rows[:, 1], rows[:, 3], "o-", color=ACCENT, lw=2)
    for r, umax, _, sc, _ in rows[::2]:
        ax[0].annotate(f"R={r:g}", (umax, sc), textcoords="offset points", xytext=(6, 4), fontsize=9, color=INK)
    ax[0].set_xscale("log")
    ax[0].set_xlabel("최대 입력 |u| [N] (로그)")
    ax[0].set_ylabel("상태 비용 ∫ x'Qx dt")
    ax[0].set_title("입력을 아끼면 상태 오차가 커진다", loc="left")
    ax[1].semilogx(rows[:, 0], rows[:, 2], "o-", color=INK, lw=2)
    ax[1].set_xlabel("입력 가중치 R (로그)")
    ax[1].set_ylabel("θ 정착 시간 [s]")
    ax[1].set_title("R이 커질수록 느리게 세운다", loc="left")
    log_fmt = matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}")
    for a in ax:
        a.xaxis.set_major_formatter(log_fmt)
        a.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        a.grid(alpha=0.25)
        a.spines[["top", "right"]].set_visible(False)
    ax[0].set_xticks([5, 10, 20])
    fig.tight_layout()
    fig.savefig("lqr-qr-tradeoff.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 3. iLQR 진자 스윙업
# ---------------------------------------------------------------------------
class Pendulum:
    """theta=0이 아래로 매달린 상태, pi가 똑바로 선 상태. 토크는 umax*tanh(v)로 제한."""
    m, l, g, b = 1.0, 1.0, 9.81, 0.1
    umax = 3.0
    dt = 0.05

    def torque(self, v):
        return self.umax * np.tanh(v)

    def f(self, x, v):
        th, thd = x
        u = self.torque(v)
        thdd = (u - self.b * thd - self.m * self.g * self.l * np.sin(th)) / (self.m * self.l**2)
        return np.array([th + self.dt * thd + 0.5 * self.dt**2 * thdd, thd + self.dt * thdd])

    def jac(self, x, v):
        th, thd = x
        dt, ml2 = self.dt, self.m * self.l**2
        dthdd_dth = -self.m * self.g * self.l * np.cos(th) / ml2
        dthdd_dthd = -self.b / ml2
        dthdd_dv = self.umax * (1 - np.tanh(v) ** 2) / ml2
        fx = np.array([
            [1 + 0.5 * dt**2 * dthdd_dth, dt + 0.5 * dt**2 * dthdd_dthd],
            [dt * dthdd_dth, 1 + dt * dthdd_dthd],
        ])
        fu = np.array([[0.5 * dt**2 * dthdd_dv], [dt * dthdd_dv]])
        return fx, fu


X_GOAL = np.array([np.pi, 0.0])
Q_RUN = np.diag([0.0, 0.0])
R_RUN = 0.05
Q_F = np.diag([100.0, 10.0])


def running_cost(x, v):
    return 0.5 * R_RUN * v**2


def final_cost(x):
    e = x - X_GOAL
    return 0.5 * e @ Q_F @ e


def rollout(p: Pendulum, x0, V):
    X = [np.array(x0, float)]
    for v in V:
        X.append(p.f(X[-1], v))
    return np.array(X)


def total_cost(X, V):
    return sum(running_cost(x, v) for x, v in zip(X[:-1], V)) + final_cost(X[-1])


def ilqr(p: Pendulum, x0, V0, max_iter=200, tol=1e-7, verbose=True):
    """Tassa et al. 2012의 상태 기반 정규화와 기대 감소량 기반 라인 서치를 따른 iLQR."""
    V = V0.copy()
    N = len(V)
    X = rollout(p, x0, V)
    J = total_cost(X, V)
    mu, delta, mu_min, delta0 = 1.0, 1.0, 1e-6, 2.0
    alphas = 10 ** np.linspace(0, -3, 11)
    history = [J]
    log = []
    for it in range(max_iter):
        # 미분 (러닝 비용은 v에만 의존)
        fxs, fus = zip(*[p.jac(x, v) for x, v in zip(X[:-1], V)])
        # backward pass
        while True:
            Vx = Q_F @ (X[-1] - X_GOAL)
            Vxx = Q_F.copy()
            k = np.zeros(N)
            K = np.zeros((N, 2))
            dV1 = dV2 = 0.0
            ok = True
            for i in range(N - 1, -1, -1):
                fx, fu = fxs[i], fus[i]
                lu, luu = R_RUN * V[i], R_RUN
                Qx = fx.T @ Vx
                Qu = lu + (fu.T @ Vx).item()
                Qxx = fx.T @ Vxx @ fx
                Quu = luu + (fu.T @ Vxx @ fu).item()
                Qux = (fu.T @ Vxx @ fx).ravel()
                Vxx_reg = Vxx + mu * np.eye(2)          # 상태 기반 정규화 (Tassa 식 10)
                Quu_t = luu + (fu.T @ Vxx_reg @ fu).item()
                Qux_t = (fu.T @ Vxx_reg @ fx).ravel()
                if Quu_t <= 0:
                    ok = False
                    break
                k[i] = -Qu / Quu_t
                K[i] = -Qux_t / Quu_t
                dV1 += k[i] * Qu
                dV2 += 0.5 * k[i] ** 2 * Quu
                # 개선된 가치 갱신 (Tassa 식 11)
                Vx = Qx + K[i] * Quu * k[i] + K[i] * Qu + Qux * k[i]
                Vxx = Qxx + Quu * np.outer(K[i], K[i]) + np.outer(K[i], Qux) + np.outer(Qux, K[i])
                Vxx = 0.5 * (Vxx + Vxx.T)
            if ok:
                break
            delta = max(delta0, delta * delta0)
            mu = max(mu_min, mu * delta)
        # forward pass + 라인 서치
        accepted = False
        for a in alphas:
            Xn = [np.array(x0, float)]
            Vn = np.zeros(N)
            for i in range(N):
                Vn[i] = V[i] + a * k[i] + K[i] @ (Xn[i] - X[i])
                Xn.append(p.f(Xn[i], Vn[i]))
            Xn = np.array(Xn)
            Jn = total_cost(Xn, Vn)
            expected = -(a * dV1 + a**2 * dV2)
            z = (J - Jn) / expected if expected > 0 else -1
            if z > 0.1:
                accepted = True
                break
        if accepted:
            dJ = J - Jn
            X, V, J = Xn, Vn, Jn
            delta = min(1 / delta0, delta / delta0)
            mu = mu * delta if mu * delta > mu_min else 0.0
            history.append(J)
            log.append((it + 1, J, a, mu))
            if dJ < tol:
                break
        else:
            delta = max(delta0, delta * delta0)
            mu = max(mu_min, mu * delta)
            log.append((it + 1, J, 0.0, mu))
            if mu > 1e10:
                break
    if verbose:
        for row in log[:8] + log[-2:]:
            print(f"  iter {row[0]:3d}  J={row[1]:10.4f}  alpha={row[2]:.3f}  mu={row[3]:.2e}")
    return X, V, np.array(history), log


def part3_ilqr():
    print("\n== 3. iLQR 진자 스윙업 (토크 제한 3 N·m, mgl = 9.81 N·m) ==")
    p = Pendulum()
    N = 100
    x0 = np.array([0.0, 0.0])
    V0 = np.full(N, 0.0)
    t0 = time.perf_counter()
    X, V, hist, log = ilqr(p, x0, V0)
    dt_ms = (time.perf_counter() - t0) * 1e3
    U = p.torque(V)
    print(f"반복 {len(log)}회 (수락 {len(hist) - 1}회), 비용 {hist[0]:.3f} → {hist[-1]:.4f}, 계산 {dt_ms:.0f} ms")
    print(f"최종 상태 theta={X[-1, 0]:.4f} rad (목표 pi={np.pi:.4f}), thetadot={X[-1, 1]:.4f}")
    print(f"최대 |토크| = {np.abs(U).max():.3f} N·m, 진동 방향 전환 횟수 = {int(np.sum(np.diff(np.sign(X[1:, 1])) != 0))}")

    # 초기 추측 의존성: 다른 초기 입력 몇 개
    print("초기 입력 시퀀스에 따른 최종 비용 (국소 최적):")
    finals = []
    for name, Vinit in [("0", np.zeros(N)), ("+0.5 상수", np.full(N, 0.5)),
                        ("-0.5 상수", np.full(N, -0.5)), ("작은 난수", 0.1 * np.random.randn(N))]:
        Xi, Vi, hi, li = ilqr(p, x0, Vinit, verbose=False)
        finals.append((name, hi[-1], len(li)))
        print(f"  init={name:9s} 최종 J={hi[-1]:9.4f}  반복={len(li)}  theta_N={Xi[-1, 0]:.3f}")

    t = np.arange(N + 1) * p.dt
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    gap = hist[:-1] - hist[-1]          # 마지막 점은 0이라 로그 축에서 뺀다
    ax[0].semilogy(np.arange(len(gap)), gap, "o-", color=ACCENT, lw=2, ms=4)
    ax[0].yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"1e{int(round(np.log10(v)))}"))
    ax[0].set_xlabel("수락된 iLQR 반복")
    ax[0].set_ylabel("J - J_final (로그)")
    ax[0].set_title("iLQR 비용 수렴", loc="left")
    ax[1].plot(t, X[:, 0], color=ACCENT, lw=2, label="θ [rad]")
    ax[1].axhline(np.pi, color=GRAY, ls="--", lw=1)
    ax[1].text(0.1, np.pi - 0.3, "목표 θ = π", color=INK, fontsize=9)
    ax2 = ax[1].twinx()
    ax2.step(t[:-1], U, where="post", color=ACCENT2, lw=1.4, label="토크 [N·m]")
    ax2.set_ylim(-3.6, 3.6)
    ax2.set_ylabel("토크 u [N·m]", color=ACCENT2)
    ax[1].set_xlabel("시간 [s]")
    ax[1].set_ylabel("각도 θ [rad]", color=ACCENT)
    ax[1].set_title("토크 제한 3 N·m로 흔들어 올리기", loc="left")
    for a in ax:
        a.grid(alpha=0.25)
        a.spines[["top"]].set_visible(False)
    fig.tight_layout()
    fig.savefig("ilqr-swingup.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 4. 입력 제약 선형 MPC vs 포화 LQR
# ---------------------------------------------------------------------------
def condensed(A, B, N):
    """X = Sx x0 + Su U  (X = [x1..xN], U = [u0..u_{N-1}])"""
    n, m = B.shape
    Sx = np.zeros((N * n, n))
    Su = np.zeros((N * n, N * m))
    Ak = np.eye(n)
    for i in range(N):
        Ak = A @ Ak
        Sx[i * n:(i + 1) * n] = Ak
        for j in range(i + 1):
            Su[i * n:(i + 1) * n, j * m:(j + 1) * m] = np.linalg.matrix_power(A, i - j) @ B
    return Sx, Su


class BoxMPC:
    """min 0.5 U'HU + (F x0)'U  s.t. |u| <= umax.  FISTA(가속 투영 경사)로 푼다."""

    def __init__(self, A, B, Q, R, P, N, umax):
        Sx, Su = condensed(A, B, N)
        Qbar = sla.block_diag(*([Q] * (N - 1) + [P]))
        Rbar = sla.block_diag(*([R] * N))
        self.H = Su.T @ Qbar @ Su + Rbar
        self.F = Su.T @ Qbar @ Sx
        self.L = np.linalg.eigvalsh(self.H).max()
        self.mu = np.linalg.eigvalsh(self.H).min()
        self.umax, self.N = umax, N
        self.U_prev = np.zeros(N)

    def solve(self, x0, U_init, tol=1e-6, max_iter=5000):
        g0 = self.F @ x0
        U = np.clip(U_init, -self.umax, self.umax)
        Y, t = U.copy(), 1.0
        for it in range(1, max_iter + 1):
            Un = np.clip(Y - (self.H @ Y + g0) / self.L, -self.umax, self.umax)
            tn = 0.5 * (1 + np.sqrt(1 + 4 * t * t))
            Y = Un + (t - 1) / tn * (Un - U)
            if np.linalg.norm(Un - U) < tol * max(1.0, np.linalg.norm(U)):
                U = Un
                break
            U, t = Un, tn
        return U, it

    def __call__(self, x, warm=True):
        init = np.r_[self.U_prev[1:], self.U_prev[-1]] if warm else np.zeros(self.N)
        U, it = self.solve(x, init)
        self.U_prev = U
        return U[0], it


def qp_ipm(H, g, G, h, tol=1e-6, max_iter=60):
    with np.errstate(all="ignore"):
        return _qp_ipm(H, g, G, h, tol, max_iter)


def _qp_ipm(H, g, G, h, tol, max_iter):
    """min 0.5 x'Hx + g'x  s.t. Gx <= h.  메로트라 예측-수정 원-쌍대 내부점법 (밀집 행렬).

    반환: (x, 반복 수, 성공 여부). 제약이 실현 불가능하면 수렴하지 못하고 False를 돌려준다.
    """
    n, mc = H.shape[0], G.shape[0]
    x = np.zeros(n)
    s = np.maximum(h - G @ x, 1.0)
    z = np.ones(mc)

    def max_step(d, v):
        neg = d < 0
        return min(1.0, float(np.min(-v[neg] / d[neg]))) if np.any(neg) else 1.0

    for it in range(1, max_iter + 1):
        rd = H @ x + g + G.T @ z           # 정상성 잔차
        rp = G @ x + s - h                 # 원 실현 가능성 잔차
        mu = s @ z / mc                    # 상보성 (쌍대 간격)
        if (np.linalg.norm(rd, np.inf) < tol * (1 + np.linalg.norm(g, np.inf))
                and np.linalg.norm(rp, np.inf) < tol * (1 + np.linalg.norm(h, np.inf)) and mu < tol):
            return x, it, True
        W = z / s
        try:
            L = np.linalg.cholesky(H + G.T @ (W[:, None] * G))
        except np.linalg.LinAlgError:
            return x, it, False

        def newton(rc):
            rhs = -rd - G.T @ ((-rc + z * rp) / s)
            dx = np.linalg.solve(L.T, np.linalg.solve(L, rhs))
            ds = -rp - G @ dx
            dz = (-rc - z * ds) / s
            return dx, ds, dz

        dx, ds, dz = newton(s * z)                                   # 예측(affine) 단계
        a = min(max_step(ds, s), max_step(dz, z))
        sigma = (((s + a * ds) @ (z + a * dz) / mc) / mu) ** 3
        dx, ds, dz = newton(s * z + ds * dz - sigma * mu)            # 수정 단계
        a = 0.99 * min(max_step(ds, s), max_step(dz, z))
        x, s, z = x + a * dx, s + a * ds, z + a * dz
    return x, max_iter, False


class ConstrainedMPC:
    """입력 제약 |u_i| <= umax 와 예측 카트 위치 제약 |p_i| <= pmax (i = 1..N)를 가진 선형 MPC.

    응축 QP: min 0.5 U'HU + (F x0)'U  s.t.  G U <= h(x0).  풀이는 qp_ipm.
    QP가 실패하면 직전 계획을 한 칸 밀어 쓰는 폴백을 쓰고 실패 횟수를 센다.
    """

    def __init__(self, A, B, Q, R, P, N, umax, pmax):
        Sx, Su = condensed(A, B, N)
        Qbar = sla.block_diag(*([Q] * (N - 1) + [P]))
        Rbar = sla.block_diag(*([R] * N))
        self.H = Su.T @ Qbar @ Su + Rbar
        self.F = Su.T @ Qbar @ Sx
        pos_rows = np.arange(N) * A.shape[0]    # 상태 벡터의 0번째 성분 = 카트 위치
        self.Px, self.Pu = Sx[pos_rows], Su[pos_rows]
        I = np.eye(N)
        self.G = np.vstack([I, -I, self.Pu, -self.Pu])
        self.umax, self.pmax, self.N = umax, pmax, N
        self.U = np.zeros(N)

    def h(self, x0):
        off = self.Px @ x0
        return np.r_[np.full(2 * self.N, self.umax), self.pmax - off, self.pmax + off]

    def __call__(self, x0):
        U, it, ok = qp_ipm(self.H, self.F @ x0, self.G, self.h(x0))
        if ok:
            self.U = U
        else:
            self.U = np.r_[self.U[1:], 0.0]       # 폴백: 직전 계획을 한 칸 민다
        return float(self.U[0]), it, ok


def run_constrained(plant, mpc, th0, steps):
    S, U, its, fails, first_fail = [np.array([0, th0, 0, 0], float)], [], [], 0, None
    times, infeasible = [], 0
    for k in range(steps):
        t0 = time.perf_counter()
        u, it, ok = mpc(S[-1])
        times.append(time.perf_counter() - t0)
        its.append(it)
        if not ok:
            # 솔버 실패인지, 제약 자체가 실현 불가능한지 LP로 확인한다
            lp = linprog(np.zeros(mpc.N), A_ub=mpc.G, b_ub=mpc.h(S[-1]), bounds=[(None, None)] * mpc.N, method="highs")
            infeasible += int(lp.status == 2)
            fails += 1
            first_fail = k if first_fail is None else first_fail
        U.append(u)
        S.append(plant.step(S[-1], u))
        if abs(S[-1][1]) > np.pi / 2:
            break
    return np.array(S), np.array(U), its, fails, first_fail, times, infeasible


def part4_mpc(plant: CartPole, A, B, Q, R, K_inf, P_inf):
    print("\n== 4a. 입력 제약만 있을 때: MPC(FISTA) vs 포화 LQR ==")
    umax = 5.0
    N = 40
    steps = 300
    clipped = lambda s, k: float(np.clip(-(K_inf @ s)[0], -umax, umax))

    def caught(policy, th0):
        S, U = simulate(plant, policy, [0, th0, 0, 0], steps)
        ok = bool(np.all(np.isfinite(S)) and abs(S[-1, 1]) < 0.02 and np.abs(S[:, 1]).max() < np.pi / 2)
        return ok, S, U

    def mpc_policy():
        mpc = BoxMPC(A, B, Q, R, P_inf, N, umax)
        return lambda s, k: mpc(s)[0]

    grid = np.round(np.arange(0.1, 1.01, 0.05), 2)
    lqr_ok = [float(th) for th in grid if caught(clipped, th)[0]]
    mpc_ok = [float(th) for th in grid if caught(mpc_policy(), th)[0]]
    print(f"umax={umax} N, 호라이즌 N={N} ({N * plant.dt:.2f} s)")
    print("포화 LQR 성공 초기 각도:", lqr_ok)
    print("MPC 성공 초기 각도   :", mpc_ok)

    # 웜 스타트 vs 콜드 스타트 (theta0 = 0.35)
    mpc = BoxMPC(A, B, Q, R, P_inf, N, umax)
    iters_warm, times, S = [], [], [np.array([0, 0.35, 0, 0], float)]
    for k in range(steps):
        t0 = time.perf_counter()
        u, it = mpc(S[-1], warm=True)
        times.append(time.perf_counter() - t0)
        iters_warm.append(it)
        S.append(plant.step(S[-1], u))
    S = np.array(S)
    cold = BoxMPC(A, B, Q, R, P_inf, N, umax)
    iters_cold = [cold.solve(s, np.zeros(N))[1] for s in S[:-1]]
    print(f"FISTA 반복 수(theta0=0.35): 웜 스타트 평균 {np.mean(iters_warm):.1f} / 최대 {max(iters_warm)}, "
          f"콜드 스타트 평균 {np.mean(iters_cold):.1f} / 최대 {max(iters_cold)}")
    print(f"FISTA MPC 1스텝 시간(파이썬): 중앙값 {np.median(times) * 1e3:.2f} ms, 최대 {max(times) * 1e3:.2f} ms")
    print(f"응축 QP 헤시안 조건수 = {mpc.L / mpc.mu:.1f}")

    print("\n== 4b. 트랙 길이 제약 추가: MPC(내부점 QP) vs 포화 LQR ==")
    umax, pmax, th0 = 10.0, 0.3, 0.2
    clipped = lambda s, k: float(np.clip(-(K_inf @ s)[0], -umax, umax))
    _, S_l, U_l = caught(clipped, th0)
    print(f"umax={umax} N, |x|<={pmax} m, theta0={th0} rad, N={N}")
    print(f"포화 LQR: 최대 |x| = {np.abs(S_l[:, 0]).max():.3f} m, 최대 |u| = {np.abs(U_l).max():.2f} N, "
          f"theta 정착 = {settle_time(S_l, plant.dt):.2f} s")
    S_m, U_m, its, fails, _, times, _ = run_constrained(plant, ConstrainedMPC(A, B, Q, R, P_inf, N, umax, pmax), th0, steps)
    print(f"제약 MPC: 최대 |x| = {np.abs(S_m[:, 0]).max():.3f} m, 최대 |u| = {np.abs(U_m).max():.2f} N, "
          f"theta 정착 = {settle_time(S_m, plant.dt):.2f} s, QP 실패 {fails}회")
    print(f"내부점법 반복 수: 평균 {np.mean(its):.1f} / 최대 {max(its)}; "
          f"1스텝 시간 중앙값 {np.median(times) * 1e3:.2f} ms, 최대 {max(times) * 1e3:.2f} ms")

    print("재귀적 실현 가능성 점검 (|x|<=0.3 m, |u|<=10 N):")
    for th in (0.2, 0.25, 0.3):
        for NN in (40, 80):
            Sx2, _, _, nf, ff, _, ninf = run_constrained(plant, ConstrainedMPC(A, B, Q, R, P_inf, NN, umax, pmax), th, steps)
            up = len(Sx2) == steps + 1 and abs(Sx2[-1, 1]) < 0.02
            ff_s = f"{ff * plant.dt:.2f} s" if ff is not None else "-"
            print(f"  theta0={th:.2f}, N={NN:3d}: QP 실패 {nf:3d}회(그중 실현 불가능 {ninf}회), 첫 실패 {ff_s:>7s}, "
                  f"실제 최대 |x| {np.abs(Sx2[:, 0]).max():.3f} m, 세움={up}")

    # 모델 불일치를 없애고(선형 플랜트) 같은 실험을 하면 원인이 호라이즌인지 확인할 수 있다
    class LinearPlant:
        dt = plant.dt

        def step(self, s, u):
            return A @ s + B.ravel() * u

    print("선형 플랜트에서 theta0=0.30 (모델 불일치 없음):")
    for NN in (40, 80, 150):
        Sx2, _, _, nf, ff, _, ninf = run_constrained(LinearPlant(), ConstrainedMPC(A, B, Q, R, P_inf, NN, umax, pmax), 0.3, steps)
        fell = abs(Sx2[-1, 1]) > np.pi / 2
        ff_s = f"{ff * plant.dt:.2f} s" if ff is not None else "-"
        print(f"  N={NN:3d}: QP 실패 {nf:3d}회(실현 불가능 {ninf}회), 첫 실패 {ff_s:>7s}, "
              f"최대 |x| {np.abs(Sx2[:, 0]).max():.3f} m, 넘어짐={fell} ({(len(Sx2) - 1) * plant.dt:.2f} s)")

    t = np.arange(steps + 1) * plant.dt
    show = 150
    fig, ax = plt.subplots(3, 1, figsize=(8, 7.5), sharex=True)
    ax[0].plot(t[:show + 1], S_m[:show + 1, 1], color=ACCENT, lw=2, label="MPC")
    ax[0].plot(t[:show + 1], S_l[:show + 1, 1], color=ACCENT2, lw=2, ls="--", label="포화 LQR")
    ax[0].set_ylabel("막대 각도 θ [rad]")
    ax[0].legend(frameon=False)
    ax[0].set_title(f"트랙 제약 |x| ≤ {pmax:g} m, 입력 제약 |u| ≤ {umax:g} N, θ0 = {th0} rad", loc="left")
    ax[1].plot(t[:show + 1], S_m[:show + 1, 0], color=ACCENT, lw=2)
    ax[1].plot(t[:show + 1], S_l[:show + 1, 0], color=ACCENT2, lw=2, ls="--")
    ax[1].axhspan(pmax, 0.6, color=GRAY, alpha=0.2)
    ax[1].axhspan(-0.6, -pmax, color=GRAY, alpha=0.2)
    ax[1].set_ylim(-0.6, 0.6)
    ax[1].set_ylabel("카트 위치 x [m]")
    ax[1].text(t[show] * 0.62, pmax + 0.07, "트랙 밖 (금지 영역)", color=INK, fontsize=9)
    ax[2].step(t[:show], U_m[:show], where="post", color=ACCENT, lw=1.8)
    ax[2].step(t[:show], U_l[:show], where="post", color=ACCENT2, lw=1.4, ls="--")
    ax[2].axhline(umax, color=GRAY, ls=":", lw=1)
    ax[2].axhline(-umax, color=GRAY, ls=":", lw=1)
    ax[2].set_ylabel("힘 u [N]")
    ax[2].set_xlabel("시간 [s]")
    for a in ax:
        a.grid(alpha=0.25)
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig("mpc-vs-clipped-lqr.png", dpi=150)
    plt.close(fig)


def part5_margins(plant: CartPole, A, B, Q, R, K_inf):
    """LQR 강건성: 입력 이득 배율 beta와 입력 지연에 대한 폐루프 안정 범위 (선형 모델)."""
    print("\n== 5. LQR 이득 여유와 지연 여유 (선형 모델) ==")
    M, m, l, g = plant.M, plant.m, plant.l, plant.g
    Ac = np.array([[0, 0, 1, 0], [0, 0, 0, 1], [0, -m * g / M, 0, 0], [0, (M + m) * g / (M * l), 0, 0]])
    Bc = np.array([[0], [0], [1 / M], [-1 / (M * l)]])
    Pc = sla.solve_continuous_are(Ac, Bc, Q, R)
    Kc = np.linalg.solve(R, Bc.T @ Pc)
    betas = np.round(np.arange(0.01, 20.0001, 0.01), 2)
    ok_d = [b for b in betas if np.max(np.abs(np.linalg.eigvals(A - b * B @ K_inf))) < 1]
    ok_c = [b for b in betas if np.max(np.real(np.linalg.eigvals(Ac - b * Bc @ Kc))) < 0]
    print(f"연속시간 LQR: beta 안정 구간 [{min(ok_c):.2f}, {max(ok_c):.2f}] (스캔 0.01~20, 간격 0.01)")
    print(f"이산시간 LQR (dt={plant.dt}): beta 안정 구간 [{min(ok_d):.2f}, {max(ok_d):.2f}]")
    # 입력 지연 d 스텝: u_k = -K x_{k-d}. 상태를 [x_k, x_{k-1}, ..., x_{k-d}]로 늘린다.
    n = A.shape[0]
    max_ok = 0
    for d in range(0, 21):
        N = n * (d + 1)
        Abig = np.zeros((N, N))
        Abig[:n, :n] = A
        Abig[:n, n * d:n * (d + 1)] += -B @ K_inf
        for i in range(1, d + 1):
            Abig[n * i:n * (i + 1), n * (i - 1):n * i] = np.eye(n)
        rho = np.max(np.abs(np.linalg.eigvals(Abig)))
        if rho < 1:
            max_ok = d
        else:
            print(f"지연 {d}스텝({d * plant.dt * 1000:.0f} ms)에서 처음 불안정: 스펙트럼 반경 {rho:.4f}")
            break
    print(f"안정을 유지하는 최대 입력 지연: {max_ok}스텝 ({max_ok * plant.dt * 1000:.0f} ms)")


if __name__ == "__main__":
    cp = CartPole()
    A, B, Q, R, K_inf, P_inf = part1_lqr(cp)
    part2_tradeoff(cp, A, B)
    part3_ilqr()
    part4_mpc(cp, A, B, Q, R, K_inf, P_inf)
    part5_margins(cp, A, B, Q, R, K_inf)
