"""처음 만나는 로보틱스 7장 — 불확실성 속에서 상태 추정 실험.

1) 1D 등속 모델: 측정값만 쓸 때와 칼만 필터를 비교한다.
2) 2D 바퀴 로봇: 바퀴 오도메트리(자이로 바이어스 포함) + 랜드마크 거리 측정.
   추측항법(dead reckoning), EKF, UKF, 파티클 필터의 궤적과 위치 오차를 비교한다.
3) 몬테카를로 NEES: EKF가 정직한 경우, Q를 과소 설정한 경우, 바이어스를 모델링하지 않은 경우.
4) 파티클 퇴화: 재표본화 유무에 따른 유효 표본 수(ESS).
5) RTS 평활기: 1)과 같은 데이터에서 필터와 평활기의 오차 비교.
6) 이산 과정 잡음: 구간 상수 가속도 Q와 연속 백색 가속도를 Van Loan으로 이산화한 Q 비교.
7) 관측성: 선형화한 바퀴 로봇 + GPS 위치 측정의 관측성 행렬 랭크와 특이값.

실행: python experiment.py   (numpy, scipy, matplotlib)
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.stats import chi2

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["axes.formatter.use_mathtext"] = False

OUT = Path(__file__).resolve().parent
DT = 0.1
STEPS = 600                       # 60초
LANDMARKS = np.array([[-5.0, 5.0], [15.0, 0.0], [5.0, 22.0]])
MEAS_EVERY = 10                   # 1초마다 거리 측정
SIG_V, SIG_W = 0.05, 0.02         # 오도메트리 잡음 (m/s, rad/s)
SIG_R = 0.3                       # 거리 측정 잡음 (m)
GYRO_BIAS = 0.02                  # 자이로 바이어스 (rad/s)
P0 = np.diag([0.1**2, 0.1**2, 0.05**2])
SIG_B0 = 0.03                     # 바이어스 초기 불확실성 (rad/s)
SIG_B = 0.001                     # 바이어스 랜덤워크 세기 (rad/s/sqrt(s))


def plain_log(ax):
    """로그 축 눈금을 0.01, 0.1, 1 같은 일반 숫자로 표시한다 (한글 폰트의 U+2212 문제 회피)."""
    from matplotlib.ticker import FuncFormatter
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y:g}"))


def wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


# ---------------------------------------------------------------- 1) 1D 칼만 필터
def kf_1d(seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    dt, n = 0.1, 300
    F = np.array([[1, dt], [0, 1]])
    G = np.array([[0.5 * dt**2], [dt]])
    q_acc, r = 0.5, 1.0                       # 가속도 잡음 표준편차, 위치 측정 표준편차
    Q = G @ G.T * q_acc**2
    H = np.array([[1.0, 0.0]])
    R = np.array([[r**2]])
    x = np.array([0.0, 1.0])
    xh, P = np.array([0.0, 0.0]), np.diag([1.0, 1.0])
    err_meas, err_kf, gains = [], [], []
    for _ in range(n):
        x = F @ x + (G * rng.normal(0, q_acc)).ravel()
        z = x[0] + rng.normal(0, r)
        xh, P = F @ xh, F @ P @ F.T + Q                 # 예측
        S = H @ P @ H.T + R
        K = P @ H.T @ np.linalg.inv(S)
        xh = xh + (K @ (np.array([z]) - H @ xh)).ravel()  # 갱신
        P = (np.eye(2) - K @ H) @ P
        err_meas.append(z - x[0]); err_kf.append(xh[0] - x[0]); gains.append(K[0, 0])
    rm = lambda e: float(np.sqrt(np.mean(np.square(e[50:]))))
    return dict(rmse_meas=rm(err_meas), rmse_kf=rm(err_kf), gain_final=gains[-1],
                sigma_final=float(np.sqrt(P[0, 0])))


# ---------------------------------------------------------------- 2D 로봇 모델
def motion(x, v, w, dt=DT):
    """유니사이클 모델. x는 (n,) 또는 (N,n). n=4이면 4번째 성분은 자이로 바이어스 b이고
    실제 회전 속도는 측정값 w에서 b를 뺀 값으로 본다."""
    x = np.atleast_2d(x).astype(float)
    th = x[:, 2]
    w_eff = w - x[:, 3] if x.shape[1] == 4 else w
    out = x.copy()
    out[:, 0] = x[:, 0] + v * np.cos(th) * dt
    out[:, 1] = x[:, 1] + v * np.sin(th) * dt
    out[:, 2] = wrap(th + w_eff * dt)
    return out


def jac_F(x, v, dt=DT):
    th = x[2]
    F = np.eye(len(x))
    F[0, 2] = -v * np.sin(th) * dt
    F[1, 2] = v * np.cos(th) * dt
    if len(x) == 4:
        F[2, 3] = -dt                          # 바이어스가 heading에 미치는 영향
    return F


def jac_L(x, dt=DT):
    """입력 잡음 (v, w)에 대한 자코비안."""
    th = x[2]
    L = np.zeros((len(x), 2))
    L[0, 0], L[1, 0], L[2, 1] = np.cos(th) * dt, np.sin(th) * dt, dt
    return L


def q_bias(n, dt=DT):
    Q = np.zeros((n, n))
    if n == 4:
        Q[3, 3] = SIG_B**2 * dt                # 바이어스 랜덤워크
    return Q


def init_state(with_bias):
    if with_bias:
        return np.zeros(4), np.diag([0.1**2, 0.1**2, 0.05**2, SIG_B0**2])
    return np.zeros(3), P0.copy()


def h_range(x):
    x = np.atleast_2d(x)
    d = x[:, None, :2] - LANDMARKS[None, :, :]
    return np.linalg.norm(d, axis=2)          # (N, 3)


def jac_H(x):
    d = x[:2] - LANDMARKS
    r = np.linalg.norm(d, axis=1)
    H = np.zeros((len(r), len(x)))
    H[:, 0], H[:, 1] = d[:, 0] / r, d[:, 1] / r
    return H


@dataclass
class Run:
    truth: np.ndarray
    odo: np.ndarray        # (STEPS, 2) 측정된 v, w
    z: dict                # step -> (3,) 거리 측정


def simulate(rng, bias=GYRO_BIAS) -> Run:
    x = np.array([0.0, 0.0, 0.0])
    truth, odo, z = [], [], {}
    for k in range(STEPS):
        t = k * DT
        v, w = 1.0, 0.1 + 0.15 * np.sin(0.1 * t)
        x = motion(x, v, w)[0]
        truth.append(x)
        odo.append([v + rng.normal(0, SIG_V), w + bias + rng.normal(0, SIG_W)])
        if (k + 1) % MEAS_EVERY == 0:
            z[k] = h_range(x)[0] + rng.normal(0, SIG_R, size=3)
    return Run(np.array(truth), np.array(odo), z)


def dead_reckoning(run: Run):
    x = np.zeros(3)
    out = []
    for v, w in run.odo:
        x = motion(x, v, w)[0]
        out.append(x)
    return np.array(out)


def ekf(run: Run, q_scale=1.0, with_bias=False):
    x, P = init_state(with_bias)
    n = len(x)
    M = np.diag([SIG_V**2, SIG_W**2]) * q_scale
    R = np.eye(3) * SIG_R**2
    xs, Ps, nis = [], [], []
    for k, (v, w) in enumerate(run.odo):
        F, L = jac_F(x, v), jac_L(x)
        x = motion(x, v, w)[0]
        P = F @ P @ F.T + L @ M @ L.T + q_bias(n)
        if k in run.z:
            H = jac_H(x)
            y = run.z[k] - h_range(x)[0]
            S = H @ P @ H.T + R
            K = P @ H.T @ np.linalg.inv(S)
            x = x + K @ y
            x[2] = wrap(x[2])
            I_KH = np.eye(n) - K @ H
            P = I_KH @ P @ I_KH.T + K @ R @ K.T         # Joseph 형태
            nis.append(float(y @ np.linalg.solve(S, y)))
        xs.append(x.copy()); Ps.append(P.copy())
    return np.array(xs), np.array(Ps), np.array(nis)


def ukf(run: Run, alpha=1.0, beta=2.0, kappa=0.0, with_bias=True):
    x, P = init_state(with_bias)
    n = len(x)
    lam = alpha**2 * (n + kappa) - n
    wm = np.full(2 * n + 1, 1 / (2 * (n + lam))); wc = wm.copy()
    wm[0] = lam / (n + lam); wc[0] = wm[0] + (1 - alpha**2 + beta)
    M = np.diag([SIG_V**2, SIG_W**2])
    R = np.eye(3) * SIG_R**2

    def sigmas(x, P):
        S = np.linalg.cholesky((n + lam) * P)
        return np.vstack([x, x + S.T, x - S.T])

    def mean_state(X):
        m = wm @ X
        m[2] = np.arctan2(wm @ np.sin(X[:, 2]), wm @ np.cos(X[:, 2]))
        return m

    xs = []
    for k, (v, w) in enumerate(run.odo):
        X = motion(sigmas(x, P), v, w)
        x = mean_state(X)
        d = X - x; d[:, 2] = wrap(d[:, 2])
        L = jac_L(x)
        P = (wc[:, None] * d).T @ d + L @ M @ L.T + q_bias(n)
        if k in run.z:
            X = sigmas(x, P)
            Z = h_range(X)
            zh = wm @ Z
            dz = Z - zh
            dx = X - x; dx[:, 2] = wrap(dx[:, 2])
            S = (wc[:, None] * dz).T @ dz + R
            C = (wc[:, None] * dx).T @ dz
            K = C @ np.linalg.inv(S)
            x = x + K @ (run.z[k] - zh); x[2] = wrap(x[2])
            P = P - K @ S @ K.T
        xs.append(x.copy())
    return np.array(xs)


def systematic_resample(w, rng):
    N = len(w)
    pos = (rng.random() + np.arange(N)) / N
    c = np.cumsum(w); c[-1] = 1.0
    return np.searchsorted(c, pos)


def particle_filter(run: Run, rng, N=1000, resample=True):
    x0, Pi = init_state(True)
    p = rng.multivariate_normal(x0, Pi, size=N)
    w = np.full(N, 1 / N)
    xs, ess = [], []
    for k, (v, wz) in enumerate(run.odo):
        vn = v + rng.normal(0, SIG_V * 1.5, N)            # 약간 부풀린 과정 잡음
        wn = wz + rng.normal(0, SIG_W * 1.5, N)
        th = p[:, 2]
        p = np.column_stack([p[:, 0] + vn * np.cos(th) * DT,
                             p[:, 1] + vn * np.sin(th) * DT,
                             wrap(th + (wn - p[:, 3]) * DT),
                             p[:, 3] + rng.normal(0, SIG_B * np.sqrt(DT), N)])
        if k in run.z:
            r = h_range(p) - run.z[k]
            logw = np.log(w + 1e-300) - 0.5 * np.sum(r**2, axis=1) / SIG_R**2
            logw -= logw.max()
            w = np.exp(logw); w /= w.sum()
            e = 1.0 / np.sum(w**2)
            if resample and e < N / 2:
                idx = systematic_resample(w, rng)
                p, w = p[idx], np.full(N, 1 / N)
        ess.append(1.0 / np.sum(w**2))
        m = w @ p
        m[2] = np.arctan2(w @ np.sin(p[:, 2]), w @ np.cos(p[:, 2]))
        xs.append(m)
    return np.array(xs), np.array(ess)


def pos_err(est, truth):
    return np.linalg.norm(est[:, :2] - truth[:, :2], axis=1)


# ---------------------------------------------------------------- 3) NEES
def nees_case(q_scale, bias, n_mc=50, seed=100, with_bias=False):
    vals = np.zeros((n_mc, STEPS))
    nis_all = []
    for i in range(n_mc):
        run = simulate(np.random.default_rng(seed + i), bias=bias)
        xs, Ps, nis = ekf(run, q_scale=q_scale, with_bias=with_bias)
        if with_bias:
            xs = xs[:, :3]; Ps = Ps[:, :3, :3]          # 위치·자세 3성분만 평가
        e = xs - run.truth
        e[:, 2] = wrap(e[:, 2])
        vals[i] = np.einsum("ti,tij,tj->t", e, np.linalg.inv(Ps), e)
        nis_all.append(nis)
    return vals.mean(axis=0), np.array(nis_all).mean(axis=0)


# ---------------------------------------------------------------- 5) RTS 평활기
def kf_1d_rts(seed: int = 0) -> dict:
    """kf_1d와 같은 난수 순서로 같은 데이터를 만들고, 전방 필터 뒤에 RTS 후방 패스를 돈다."""
    rng = np.random.default_rng(seed)
    dt, n = 0.1, 300
    F = np.array([[1, dt], [0, 1]])
    G = np.array([[0.5 * dt**2], [dt]])
    q_acc, r = 0.5, 1.0
    Q = G @ G.T * q_acc**2
    H = np.array([[1.0, 0.0]])
    R = np.array([[r**2]])
    x = np.array([0.0, 1.0])
    xh, P = np.array([0.0, 0.0]), np.diag([1.0, 1.0])
    xs_true, xp_l, Pp_l, xf_l, Pf_l = [], [], [], [], []
    for _ in range(n):
        x = F @ x + (G * rng.normal(0, q_acc)).ravel()
        z = x[0] + rng.normal(0, r)
        xh, P = F @ xh, F @ P @ F.T + Q
        xp_l.append(xh.copy()); Pp_l.append(P.copy())
        S = H @ P @ H.T + R
        K = P @ H.T @ np.linalg.inv(S)
        xh = xh + (K @ (np.array([z]) - H @ xh)).ravel()
        P = (np.eye(2) - K @ H) @ P
        xf_l.append(xh.copy()); Pf_l.append(P.copy()); xs_true.append(x.copy())
    xs = [None] * n; Ps = [None] * n
    xs[-1], Ps[-1] = xf_l[-1], Pf_l[-1]
    for k in range(n - 2, -1, -1):                     # 후방 패스
        C = Pf_l[k] @ F.T @ np.linalg.inv(Pp_l[k + 1])
        xs[k] = xf_l[k] + C @ (xs[k + 1] - xp_l[k + 1])
        Ps[k] = Pf_l[k] + C @ (Ps[k + 1] - Pp_l[k + 1]) @ C.T
    tr = np.array(xs_true); xf = np.array(xf_l); xsm = np.array(xs)
    rm = lambda e: float(np.sqrt(np.mean(np.square(e[50:]))))
    return dict(rmse_kf=rm(xf[:, 0] - tr[:, 0]), rmse_rts=rm(xsm[:, 0] - tr[:, 0]),
                rmse_kf_v=rm(xf[:, 1] - tr[:, 1]), rmse_rts_v=rm(xsm[:, 1] - tr[:, 1]),
                sig_kf=float(np.sqrt(Pf_l[150][0, 0])), sig_rts=float(np.sqrt(Ps[150][0, 0])))


# ---------------------------------------------------------------- 6) 이산 과정 잡음
def van_loan(Fc, Gc, qc, dt):
    """연속시간 dx = Fc x dt + Gc dw, E[dw dw^T] = qc dt 를 dt 간격으로 이산화한 (Fd, Qd)."""
    from scipy.linalg import expm
    n = Fc.shape[0]
    A = np.zeros((2 * n, 2 * n))
    A[:n, :n] = -Fc
    A[:n, n:] = Gc @ Gc.T * qc
    A[n:, n:] = Fc.T
    B = expm(A * dt)
    Fd = B[n:, n:].T
    Qd = Fd @ B[:n, n:]
    return Fd, Qd


# ---------------------------------------------------------------- 7) 관측성
def observability(v, theta=0.3, dt=DT, k=3):
    F = np.array([[1, 0, -v * dt * np.sin(theta)], [0, 1, v * dt * np.cos(theta)], [0, 0, 1]])
    H = np.array([[1.0, 0, 0], [0, 1.0, 0]])
    O = np.vstack([H @ np.linalg.matrix_power(F, i) for i in range(k)])
    sv = np.linalg.svd(O, compute_uv=False)
    return int(np.linalg.matrix_rank(O, tol=1e-9)), sv


def main():
    # 1) 1D
    r1 = kf_1d()
    print(f"[1D] 측정만 RMSE={r1['rmse_meas']:.3f} m, KF RMSE={r1['rmse_kf']:.3f} m, "
          f"최종 이득 K={r1['gain_final']:.3f}, 최종 σ={r1['sigma_final']:.3f} m")

    # 2) 2D 비교
    rng = np.random.default_rng(7)
    run = simulate(rng)
    dr = dead_reckoning(run)
    xe3, _, _ = ekf(run, with_bias=False)
    xe, Pe, _ = ekf(run, with_bias=True)
    xu = ukf(run)
    xp, ess = particle_filter(run, np.random.default_rng(8))
    _, ess_nr = particle_filter(run, np.random.default_rng(8), resample=False)
    errs = {"추측항법": pos_err(dr, run.truth), "EKF (바이어스 없음)": pos_err(xe3, run.truth),
            "EKF": pos_err(xe, run.truth),
            "UKF": pos_err(xu, run.truth), "파티클 필터": pos_err(xp, run.truth)}
    for k, e in errs.items():
        print(f"[2D] {k} RMSE={np.sqrt(np.mean(e**2)):.3f} m, 최종 오차={e[-1]:.3f} m, 최대={e.max():.3f} m")
    print(f"[2D] EKF 바이어스 추정 최종={xe[-1, 3]:.4f} rad/s (참값 {GYRO_BIAS}), 3σ={3*np.sqrt(Pe[-1,3,3]):.4f}")
    print(f"[PF] 재표본화 있음: 최소 ESS={ess.min():.1f}, 재표본화 없음: 최종 ESS={ess_nr[-1]:.2f}")

    colors = {"추측항법": "#c0392b", "EKF (바이어스 없음)": "#fd8d3c", "EKF": "#2c7fb8", "UKF": "#41ab5d", "파티클 필터": "#8856a7"}
    fig, ax = plt.subplots(figsize=(7, 6.2))
    ax.plot(run.truth[:, 0], run.truth[:, 1], color="black", lw=2.2, label="실제 궤적")
    ax.plot(dr[:, 0], dr[:, 1], color=colors["추측항법"], lw=1.5, ls="--", label="추측항법")
    ax.plot(xe[:, 0], xe[:, 1], color=colors["EKF"], lw=1.3, label="EKF")
    ax.plot(xp[:, 0], xp[:, 1], color=colors["파티클 필터"], lw=1.1, ls=":", label="파티클 필터")
    ax.scatter(LANDMARKS[:, 0], LANDMARKS[:, 1], marker="^", s=90, color="#444", label="랜드마크", zorder=5)
    for k in list(run.z)[::5]:
        c = Pe[k][:2, :2]
        vals, vecs = np.linalg.eigh(c)
        ang = np.degrees(np.arctan2(vecs[1, 1], vecs[0, 1]))
        from matplotlib.patches import Ellipse
        ax.add_patch(Ellipse(xe[k, :2], 2 * 3 * np.sqrt(vals[1]), 2 * 3 * np.sqrt(vals[0]),
                             angle=ang, fill=False, color=colors["EKF"], lw=0.8, alpha=0.7))
    ax.set_aspect("equal"); ax.set_xlabel("x [m]"); ax.set_ylabel("y [m]")
    ax.set_title("바퀴 오도메트리 + 랜드마크 거리 측정 (60초)")
    ax.legend(loc="lower right", fontsize=9); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(OUT / "chart-trajectory.png", dpi=150); plt.close(fig)

    t = np.arange(STEPS) * DT
    fig, ax = plt.subplots(figsize=(8, 4))
    for k, e in errs.items():
        ls = {"추측항법": "--", "UKF": ":"}.get(k, "-")
        ax.plot(t, e, color=colors[k], lw=1.4, ls=ls, label=k)
    ax.set_xlabel("시간 [s]"); ax.set_ylabel("위치 오차 [m]"); ax.set_yscale("log")
    ax.set_ylim(0.005, 50); plain_log(ax)
    ax.set_title("위치 오차: 추측항법은 계속 커지고 필터는 측정마다 되돌아온다")
    ax.legend(fontsize=9); ax.grid(alpha=0.3, which="both")
    fig.tight_layout(); fig.savefig(OUT / "chart-error.png", dpi=150); plt.close(fig)

    # 3) NEES
    n_mc = 50
    lo, hi = chi2.ppf([0.025, 0.975], 3 * n_mc) / n_mc
    cases = {"정직한 모델": (1.0, 0.0), "Q 과소 설정 (x0.1)": (0.1, 0.0),
             "자이로 바이어스 미모델링": (1.0, GYRO_BIAS)}
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ccol = ["#2c7fb8", "#e6550d", "#756bb1"]
    for (name, (qs, b)), c in zip(cases.items(), ccol):
        anees, anis = nees_case(qs, b, n_mc=n_mc)
        inside = np.mean((anees >= lo) & (anees <= hi))
        print(f"[NEES] {name}: 평균 NEES={anees.mean():.2f}, 구간[{lo:.2f},{hi:.2f}] 안 비율={inside:.2f}, "
              f"평균 NIS={anis.mean():.2f}")
        ax.plot(t, anees, color=c, lw=1.3, label=name)
    anees4, anis4 = nees_case(1.0, GYRO_BIAS, n_mc=n_mc, with_bias=True)
    inside4 = np.mean((anees4 >= lo) & (anees4 <= hi))
    print(f"[NEES] 바이어스를 상태에 추가: 평균 NEES={anees4.mean():.2f}, 구간 안 비율={inside4:.2f}, 평균 NIS={anis4.mean():.2f}")
    ax.plot(t, anees4, color="#31a354", lw=1.3, ls="--", label="바이어스를 상태에 추가")
    ax.axhspan(lo, hi, color="#999", alpha=0.25, label="95% 카이제곱 구간")
    ax.axhline(3, color="black", lw=0.8, ls=":")
    ax.set_yscale("log"); ax.set_ylim(0.5, 300); plain_log(ax)
    ax.set_xlabel("시간 [s]"); ax.set_ylabel("평균 NEES (50회)")
    ax.set_title("EKF 일관성 검사: 상태 차원 3이면 평균 NEES는 3 근처여야 한다")
    ax.legend(fontsize=9, loc="upper left"); ax.grid(alpha=0.3, which="both")
    fig.tight_layout(); fig.savefig(OUT / "chart-nees.png", dpi=150); plt.close(fig)
    print(f"[NEES] 95% 구간 (dof=3, 50회 평균): [{lo:.3f}, {hi:.3f}]")

    # 4) ESS
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.plot(t, ess, color="#8856a7", lw=1.3, label="재표본화 (ESS < N/2일 때)")
    ax.plot(t, ess_nr, color="#c0392b", lw=1.3, ls="--", label="재표본화 없음")
    ax.axhline(500, color="black", lw=0.8, ls=":")
    ax.set_yscale("log"); plain_log(ax)
    ax.set_xlabel("시간 [s]"); ax.set_ylabel("유효 표본 수 ESS")
    ax.set_title("파티클 1000개의 가중치 퇴화")
    ax.legend(fontsize=9); ax.grid(alpha=0.3, which="both")
    fig.tight_layout(); fig.savefig(OUT / "chart-ess.png", dpi=150); plt.close(fig)

    # 5) RTS
    rr = kf_1d_rts()
    print(f"[RTS] 위치 RMSE 필터={rr['rmse_kf']:.3f} m, 평활기={rr['rmse_rts']:.3f} m / "
          f"속도 RMSE 필터={rr['rmse_kf_v']:.3f} m/s, 평활기={rr['rmse_rts_v']:.3f} m/s / "
          f"k=150 위치 σ 필터={rr['sig_kf']:.3f} m, 평활기={rr['sig_rts']:.3f} m")

    # 6) Q 이산화
    dt, qa = 0.1, 0.5
    G = np.array([[0.5 * dt**2], [dt]])
    Q_pw = G @ G.T * qa**2
    _, Q_vl = van_loan(np.array([[0.0, 1.0], [0.0, 0.0]]), np.array([[0.0], [1.0]]), qa**2, dt)
    Q_an = qa**2 * np.array([[dt**3 / 3, dt**2 / 2], [dt**2 / 2, dt]])
    np.set_printoptions(precision=3, suppress=False)
    print(f"[Q] 구간 상수 가속도 (sigma_a=0.5): diag={np.diag(Q_pw)}, 상관계수={Q_pw[0,1]/np.sqrt(Q_pw[0,0]*Q_pw[1,1]):.3f}")
    print(f"[Q] 연속 백색 가속도 (q_c=0.25) Van Loan: diag={np.diag(Q_vl)}, 상관계수={Q_vl[0,1]/np.sqrt(Q_vl[0,0]*Q_vl[1,1]):.3f}, 해석해와 최대 차이={np.abs(Q_vl-Q_an).max():.1e}")

    # 7) 관측성
    for v in [0.0, 1.0]:
        rk, sv = observability(v)
        print(f"[관측성] v={v:.1f} m/s: rank(O)={rk}/3, 특이값={np.array2string(sv, precision=4)}")


if __name__ == "__main__":
    main()
