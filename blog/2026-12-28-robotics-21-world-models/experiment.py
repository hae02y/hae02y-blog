"""처음 만나는 로보틱스 21장 실험: 학습한 동역학 앙상블 + CEM-MPC (PETS의 축소판).

실행: python experiment.py   (numpy, matplotlib, 수 분)

과제: 10장과 같은 진자(m=1 kg, l=1 m, b=0.1, 토크 한계 3 N·m, dt=0.05 s)를
      아래(theta=0)에서 위(theta=pi)로 흔들어 올려 유지한다. 한 에피소드 120스텝(6 s).
1) 표본 효율: 앙상블(B=5) CEM-MPC, 단일 모델 CEM-MPC, 참 모델 CEM-MPC(계획기 기준선),
   모델 없는 정책 탐색(정책 파라미터 공간 CEM)을 실제 환경 스텝 수로 비교
2) 모델 착취: 계획기가 예측한 비용과 같은 행동열을 실제로 실행한 비용의 차
3) 누적 오차: 열린 루프 예측 오차를 지평 k에 따라 단일 모델 vs 앙상블 평균으로 비교
4) 인식적 불확실성: 무작위 데이터만으로 학습했을 때 앙상블 불일치가 상태 공간에서 어디서 커지는가
"""
from __future__ import annotations

import time

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

plt.rcParams["font.family"] = ["Apple SD Gothic Neo", "DejaVu Sans"]
plt.rcParams["mathtext.fontset"] = "dejavusans"
plt.rcParams["axes.unicode_minus"] = False

INK = "#1f2937"
ACCENT = "#2563eb"
ACCENT2 = "#dc2626"
GRAY = "#6b7280"
PLAIN = FuncFormatter(lambda v, _: f"{v:g}")  # 로그 축 눈금을 0.01 같은 일반 표기로

# ---------------------------------------------------------------------------
# 환경: 10장의 진자. 각가속도에 작은 과정 잡음(우연적 불확실성)을 넣는다.
# ---------------------------------------------------------------------------
DT, M, L, G, BDAMP = 0.05, 1.0, 1.0, 9.81, 0.1
UMAX, NOISE, T_EP, H = 3.0, 0.01, 120, 20


def wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


def env_step(x, u, rng=None):
    th, thd = x[..., 0], x[..., 1]
    u = np.clip(u, -UMAX, UMAX)
    thdd = (u - BDAMP * thd - M * G * L * np.sin(th)) / (M * L * L)
    nth = th + DT * thd + 0.5 * DT * DT * thdd
    nthd = thd + DT * thdd
    if rng is not None:
        nthd = nthd + NOISE * rng.standard_normal(np.shape(nthd))
    return np.stack([nth, nthd], -1)


def cost(x, u):
    """위(theta=pi)에서 0, 아래에서 2. 속도와 토크에 작은 벌점."""
    return 1 + np.cos(x[..., 0]) + 0.01 * x[..., 1] ** 2 + 0.001 * u ** 2


def model_input(x, u):
    u = np.broadcast_to(u, x.shape[:-1])
    return np.stack([np.cos(x[..., 0]), np.sin(x[..., 0]), x[..., 1] / 8, u / UMAX], -1)


# ---------------------------------------------------------------------------
# 동역학 모델: 랜덤 푸리에 특징 + 릿지 회귀로 상태 변화량 Δx를 예측.
# B개를 각기 다른 특징과 부트스트랩 표본으로 학습하면 앙상블이 된다.
# ---------------------------------------------------------------------------
class Ensemble:
    def __init__(self, rng, B, bootstrap=True, D=200, lengthscale=0.8, lam=1e-3):
        self.B, self.D, self.lam, self.rng, self.bootstrap = B, D, lam, rng, bootstrap
        self.W = rng.standard_normal((B, 4, D)) / lengthscale
        self.c = rng.uniform(0, 2 * np.pi, (B, 1, D))

    def features(self, z):  # z: (B, n, 4)
        f = np.sqrt(2 / self.D) * np.cos(np.matmul(z, self.W) + self.c)
        return np.concatenate([f, z, np.ones(z.shape[:-1] + (1,))], -1)

    def fit(self, X, U, Y):
        n = len(X)
        idx = np.stack([self.rng.integers(0, n, n) if self.bootstrap else np.arange(n)
                        for _ in range(self.B)])
        P = self.features(model_input(X[idx], U[idx]))
        A = np.matmul(P.transpose(0, 2, 1), P) + self.lam * np.eye(P.shape[-1])
        self.beta = np.linalg.solve(A, np.matmul(P.transpose(0, 2, 1), (Y - X)[idx]))
        return self

    def predict(self, x, u):  # x: (B, N, 2) -> 멤버별 다음 상태
        return x + np.matmul(self.features(model_input(x, u)), self.beta)


class TrueModel:
    """계획기 자체의 한계를 재기 위한 기준선: 잡음 없는 참 동역학."""
    B = 1

    def predict(self, x, u):
        return env_step(x, u)


# ---------------------------------------------------------------------------
# CEM-MPC: 행동열 분포를 샘플 -> 모델로 굴려 비용 평가 -> 상위 표본으로 분포 갱신.
# 각 후보를 모든 멤버로 굴려 평균 비용을 쓴다(PETS의 TS-inf에서 잡음 표본을 뺀 형태).
# ---------------------------------------------------------------------------
def cem_plan(model, x0, mu, rng, N=150, iters=3, n_elite=15, alpha=0.1):
    sig = np.full(H, UMAX * 0.6)
    for _ in range(iters):
        A = np.clip(mu + sig * rng.standard_normal((N, H)), -UMAX, UMAX)
        x = np.broadcast_to(x0, (model.B, N, 2)).copy()
        J = np.zeros((model.B, N))
        for t in range(H):
            x = model.predict(x, A[:, t])
            J += cost(x, A[:, t])
        Jm = J.mean(0)
        order = np.argsort(Jm)
        elite = A[order[:n_elite]]
        mu = (1 - alpha) * elite.mean(0) + alpha * mu
        sig = (1 - alpha) * elite.std(0) + alpha * sig
    return mu, Jm[order[0]]


def true_open_loop_cost(x0, A):
    x, J = x0.copy(), 0.0
    for a in A:
        x = env_step(x, a)
        J += cost(x, a)
    return J


def run_episode(policy, rng):
    x = np.zeros(2)
    X, U, Y, C = [], [], [], 0.0
    for t in range(T_EP):
        u = policy(x, t)
        xn = env_step(x, u, rng)
        X.append(x); U.append(u); Y.append(xn)
        C += cost(x, u)
        x = xn
    X = np.array(X)
    success = bool(np.all(np.abs(wrap(X[-40:, 0] - np.pi)) < 0.3))  # 마지막 2초 동안 ±0.3 rad 안
    return X, np.array(U), np.array(Y), C / T_EP, success


def mpc_policy(model, rng, gap_log=None):
    state = {"mu": np.zeros(H)}

    def policy(x, t):
        mu, J_pred = cem_plan(model, x, state["mu"], rng)
        if gap_log is not None and t % 10 == 0:
            gap_log.append(true_open_loop_cost(x, mu) - J_pred)
        state["mu"] = np.r_[mu[1:], 0.0]  # 웜 스타트: 한 칸 밀기
        return mu[0]

    return policy


def model_based(seed, B, bootstrap, n_iter=6):
    rng = np.random.default_rng(seed)
    X, U, Y, c, s = run_episode(lambda x, t: rng.uniform(-UMAX, UMAX), rng)
    data = [X, U, Y]
    log = [dict(steps=T_EP, cost=c, success=s, gap=np.nan)]
    for _ in range(n_iter):
        model = Ensemble(rng, B, bootstrap).fit(*data)
        gaps: list[float] = []
        X, U, Y, c, s = run_episode(mpc_policy(model, rng, gaps), rng)
        data = [np.r_[data[0], X], np.r_[data[1], U], np.r_[data[2], Y]]
        log.append(dict(steps=len(data[0]), cost=c, success=s, gap=float(np.mean(gaps))))
    return log, data


# ---------------------------------------------------------------------------
# 모델 없는 기준선: 정책 u = 3 tanh(theta^T phi(x)) 의 파라미터를 CEM으로 직접 탐색.
# 후보 하나를 평가할 때마다 실제 에피소드 하나(120스텝)를 쓴다.
# ---------------------------------------------------------------------------
def model_free(seed, pop=50, n_elite=10, gens=300, D=100, lengthscale=0.5, s0=2.0, extra=0.05):
    rng = np.random.default_rng(seed)
    W = rng.standard_normal((3, D)) / lengthscale
    c0 = rng.uniform(0, 2 * np.pi, D)

    def phi(x):
        z = np.stack([np.cos(x[..., 0]), np.sin(x[..., 0]), x[..., 1] / 8], -1)
        return np.concatenate([np.sqrt(2 / D) * np.cos(z @ W + c0), z], -1)

    def rollout(theta):
        x = np.zeros((len(theta), 2))
        C = np.zeros(len(theta))
        tail = np.zeros(len(theta), bool)
        ok = np.ones(len(theta), bool)
        for t in range(T_EP):
            u = UMAX * np.tanh(np.einsum("kp,kp->k", phi(x), theta))
            C += cost(x, u)
            if t >= T_EP - 40:
                ok &= np.abs(wrap(x[:, 0] - np.pi)) < 0.3
            x = env_step(x, u, rng)
        return C / T_EP, ok

    P = D + 3
    mu, sig = np.zeros(P), np.full(P, s0)
    steps, log = 0, []
    for _ in range(gens):
        cand = mu + sig * rng.standard_normal((pop, P))
        C, _ = rollout(cand)
        steps += pop * T_EP
        elite = cand[np.argsort(C)[:n_elite]]
        mu, sig = elite.mean(0), elite.std(0) + extra
        Cm, ok = rollout(mu[None])  # 평가용 에피소드는 학습 스텝에 세지 않는다
        log.append(dict(steps=steps, cost=float(Cm[0]), success=bool(ok[0])))
    return log


def first_reach(log, thr=1.0):
    for r in log:
        if r["cost"] <= thr and r["success"]:
            return r["steps"]
    return None


# ---------------------------------------------------------------------------
# 누적 오차: 열린 루프로 k스텝 예측했을 때 각도 오차
# ---------------------------------------------------------------------------
def open_loop_errors(model, X_true, U_true, starts, K):
    """starts에서 실제 행동열을 그대로 넣고 K스텝 굴린다. 반환: (멤버별 오차, 앙상블 평균 오차, 멤버 표준편차)."""
    x = np.broadcast_to(X_true[starts], (model.B, len(starts), 2)).copy()
    err_m = np.zeros((K, model.B, len(starts)))
    err_mean = np.zeros((K, len(starts)))
    spread = np.zeros((K, len(starts)))
    for k in range(K):
        x = model.predict(x, U_true[starts + k])
        truth = X_true[starts + k + 1]
        err_m[k] = np.abs(wrap(x[..., 0] - truth[:, 0]))
        # 앙상블 평균은 각도를 원 위에서 평균한다
        ang = np.arctan2(np.sin(x[..., 0]).mean(0), np.cos(x[..., 0]).mean(0))
        err_mean[k] = np.abs(wrap(ang - truth[:, 0]))
        R = np.hypot(np.sin(x[..., 0]).mean(0), np.cos(x[..., 0]).mean(0))
        spread[k] = np.sqrt(-2 * np.log(np.clip(R, 1e-9, 1)))  # 원형 표준편차
    return err_m, err_mean, spread


def main():
    out_dir = __file__.rsplit("/", 1)[0] if "/" in __file__ else "."
    t_start = time.time()
    seeds = [0, 1, 2]

    # 1) 표본 효율 ---------------------------------------------------------
    print("== 1) 표본 효율 ==")
    ens_logs, single_logs, datasets = [], [], []
    for sd in seeds:
        lg, data = model_based(sd, B=5, bootstrap=True)
        ens_logs.append(lg); datasets.append(data)
        print(f"seed {sd} 앙상블 B=5 :", " ".join(f"{r['cost']:.3f}{'*' if r['success'] else ''}" for r in lg))
        lg1, _ = model_based(sd, B=1, bootstrap=False)
        single_logs.append(lg1)
        print(f"seed {sd} 단일 모델 :", " ".join(f"{r['cost']:.3f}{'*' if r['success'] else ''}" for r in lg1))
    oracle = []
    for sd in seeds:
        rng = np.random.default_rng(100 + sd)
        _, _, _, c, s = run_episode(mpc_policy(TrueModel(), rng), rng)
        oracle.append((c, s))
    print("참 모델 CEM-MPC: 비용", [round(c, 3) for c, _ in oracle], "성공", [s for _, s in oracle])
    mf_logs = [model_free(sd) for sd in seeds]
    for sd, lg in zip(seeds, mf_logs):
        idx = [0, 9, 49, 99, 199, 299]
        print(f"seed {sd} 모델 없는 CEM:", " ".join(f"{lg[i]['steps']}:{lg[i]['cost']:.3f}{'*' if lg[i]['success'] else ''}" for i in idx))
    print("(* = 마지막 2초 동안 ±0.3 rad 유지 성공)")
    print("비용 ≤ 1.0 이면서 성공한 첫 실제 스텝 수:")
    print("  앙상블 :", [first_reach(l) for l in ens_logs])
    print("  단일   :", [first_reach(l) for l in single_logs])
    print("  모델없음:", [first_reach(l) for l in mf_logs])
    print("모델 없는 기준선 마지막 세대 비용:", [round(l[-1]["cost"], 3) for l in mf_logs],
          "최저:", [round(min(r["cost"] for r in l), 3) for l in mf_logs])
    print("앙상블 마지막 반복 비용:", [round(l[-1]["cost"], 3) for l in ens_logs])

    # 2) 모델 착취: 예측 비용과 실제 비용의 차 (첫 MPC 에피소드) -------------
    print("\n== 2) 모델 착취: (실제 열린 루프 비용 - 계획기 예측 비용), H=20 합 ==")
    for name, logs in [("앙상블", ens_logs), ("단일", single_logs)]:
        g1 = [l[1]["gap"] for l in logs]
        glast = [l[-1]["gap"] for l in logs]
        print(f"  {name}: 첫 MPC 에피소드 {np.round(g1, 3)}  마지막 {np.round(glast, 3)}")

    # 3) 누적 오차 ---------------------------------------------------------
    print("\n== 3) 열린 루프 누적 오차 ==")
    K = 40
    rng = np.random.default_rng(7)
    # 시험 궤적: 참 모델 MPC로 만든 스윙업 3개 (학습 데이터와 별개)
    tests = []
    for sd in range(3):
        r2 = np.random.default_rng(200 + sd)
        X, U, _, _, _ = run_episode(mpc_policy(TrueModel(), r2), r2)
        tests.append((X, U))
    # 학습 데이터: seed 0 앙상블 실행의 무작위 1회 + MPC 1회 (240 전이)
    Xd, Ud, Yd = [d[: 2 * T_EP] for d in datasets[0]]
    single = Ensemble(rng, 1, bootstrap=False).fit(Xd, Ud, Yd)
    ens = Ensemble(rng, 5, bootstrap=True).fit(Xd, Ud, Yd)
    starts = np.arange(0, T_EP - K - 1, 2)
    E_single, E_mean, E_member, S_ens = [], [], [], []
    for X, U in tests:
        es, _, _ = open_loop_errors(single, X, U, starts, K)
        em, emean, sp = open_loop_errors(ens, X, U, starts, K)
        E_single.append(es[:, 0]); E_mean.append(emean); E_member.append(em.mean(1)); S_ens.append(sp)
    E_single = np.concatenate(E_single, 1); E_mean = np.concatenate(E_mean, 1)
    E_member = np.concatenate(E_member, 1); S_ens = np.concatenate(S_ens, 1)
    ks = np.arange(1, K + 1)
    for k in [1, 5, 10, 20, 40]:
        print(f"  k={k:2d}: 단일 중앙값 {np.median(E_single[k-1]):.4f}  앙상블평균 {np.median(E_mean[k-1]):.4f}"
              f"  멤버 평균 {np.median(E_member[k-1]):.4f}  rad")
    # 불일치와 실제 오차의 상관 (k=10)
    k = 10
    r = np.corrcoef(S_ens[k - 1], E_mean[k - 1])[0, 1]
    print(f"  k={k}에서 앙상블 퍼짐과 실제 오차의 상관계수 r={r:.3f}")
    # 착취: 퍼짐 상위 25% 구간과 하위 25%의 오차 비교
    q1, q3 = np.quantile(S_ens[k - 1], [0.25, 0.75])
    lo = E_mean[k - 1][S_ens[k - 1] <= q1].mean(); hi = E_mean[k - 1][S_ens[k - 1] >= q3].mean()
    print(f"  퍼짐 하위 25% 시작점의 평균 오차 {lo:.4f}, 상위 25% {hi:.4f} rad")

    # 4) 인식적 불확실성 지도 ------------------------------------------------
    print("\n== 4) 무작위 데이터만으로 학습한 앙상블의 불일치 ==")
    rng4 = np.random.default_rng(3)
    Xr, Ur, Yr, _, _ = run_episode(lambda x, t: rng4.uniform(-UMAX, UMAX), rng4)
    ens_r = Ensemble(rng4, 5, bootstrap=True).fit(Xr, Ur, Yr)
    th_grid = np.linspace(-np.pi, np.pi, 181)
    xg = np.stack([th_grid, np.zeros_like(th_grid)], -1)
    pred = ens_r.predict(np.broadcast_to(xg, (5, len(th_grid), 2)).copy(), np.zeros(len(th_grid)))
    dthd = (pred[..., 1] - 0.0)  # 각속도 변화 예측
    true_dthd = env_step(xg, np.zeros(len(th_grid)))[:, 1]
    std = dthd.std(0)
    near_down = np.abs(wrap(th_grid)) < 0.5
    near_up = np.abs(wrap(th_grid - np.pi)) < 0.5
    print(f"  무작위 에피소드의 |theta| 최대 {np.abs(wrap(Xr[:, 0])).max():.3f} rad")
    print(f"  아래(|theta|<0.5) 평균 불일치 {std[near_down].mean():.5f}, 위(|theta-pi|<0.5) {std[near_up].mean():.5f} rad/s")
    print(f"  아래 평균 절대 오차 {np.abs(dthd.mean(0)-true_dthd)[near_down].mean():.5f}, 위 {np.abs(dthd.mean(0)-true_dthd)[near_up].mean():.5f}")

    # ---------------------------------------------------------------- 차트
    fig, ax = plt.subplots(figsize=(8.4, 4.6))
    for i, lg in enumerate(mf_logs):
        ax.plot([r["steps"] for r in lg], [r["cost"] for r in lg], color=ACCENT2, lw=1.4, alpha=0.75,
                label="모델 없는 정책 탐색 (CEM)" if i == 0 else None)
    for i, lg in enumerate(single_logs):
        ax.plot([r["steps"] for r in lg], [r["cost"] for r in lg], color=INK, lw=1.4, marker="s", ms=5,
                alpha=0.75, label="단일 모델 + CEM-MPC" if i == 0 else None)
    for i, lg in enumerate(ens_logs):
        ax.plot([r["steps"] for r in lg], [r["cost"] for r in lg], color=ACCENT, lw=2, marker="o", ms=6,
                label="앙상블 B=5 + CEM-MPC" if i == 0 else None)
    ax.axhline(np.mean([c for c, _ in oracle]), color=GRAY, ls="--", lw=1.2, label="참 모델 CEM-MPC (계획기 기준)")
    ax.set_xscale("log"); ax.xaxis.set_major_formatter(PLAIN)
    ax.set_xlabel("실제 환경 스텝 수 (로그 축)")
    ax.set_ylabel("에피소드 평균 비용 (낮을수록 좋음)")
    ax.set_title("진자 스윙업: 같은 성능까지 필요한 실제 데이터", color=INK)
    ax.grid(alpha=0.25)
    ax.legend(frameon=False, fontsize=9, loc="upper right")
    fig.tight_layout(); fig.savefig(f"{out_dir}/sample-efficiency.png", dpi=150); plt.close(fig)

    fig, axs = plt.subplots(1, 2, figsize=(10.5, 4.2))
    ax = axs[0]
    ax.plot(ks, np.median(E_single, 1), color=INK, lw=2, label="단일 모델")
    ax.plot(ks, np.median(E_member, 1), color=GRAY, lw=1.5, ls="--", label="앙상블 멤버 평균")
    ax.plot(ks, np.median(E_mean, 1), color=ACCENT, lw=2, label="앙상블 평균 예측")
    ax.fill_between(ks, np.quantile(E_mean, 0.25, 1), np.quantile(E_mean, 0.75, 1), color=ACCENT, alpha=0.15)
    ax.set_yscale("log"); ax.yaxis.set_major_formatter(PLAIN); ax.set_xlabel("예측 지평 k (스텝, 0.05 s)"); ax.set_ylabel("각도 오차 중앙값 [rad]")
    ax.set_title("열린 루프 예측 오차의 누적", color=INK); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=9)
    ax = axs[1]
    ax.scatter(S_ens[k - 1], E_mean[k - 1], s=10, color=ACCENT, alpha=0.5)
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.xaxis.set_major_formatter(PLAIN); ax.yaxis.set_major_formatter(PLAIN)
    ax.set_xlabel("앙상블 퍼짐 (k=10)"); ax.set_ylabel("실제 각도 오차 (k=10) [rad]")
    ax.set_title(f"불일치가 크면 오차도 크다 (r={r:.2f})", color=INK); ax.grid(alpha=0.25)
    fig.tight_layout(); fig.savefig(f"{out_dir}/compounding-error.png", dpi=150); plt.close(fig)

    fig, axs = plt.subplots(2, 1, figsize=(8.4, 5.6), sharex=True, gridspec_kw=dict(height_ratios=[2, 1]))
    ax = axs[0]
    for bi in range(5):
        ax.plot(th_grid, dthd[bi], color=ACCENT, lw=1, alpha=0.6, label="앙상블 멤버" if bi == 0 else None)
    ax.plot(th_grid, true_dthd, color=INK, lw=2, ls="--", label="참 동역학")
    ax.set_ylim(-1.5, 1.5); ax.set_ylabel("다음 각속도 예측 [rad/s]")
    ax.set_title("무작위 행동 120스텝만으로 학습한 앙상블 (θ̇=0, u=0 단면)", color=INK)
    ax.legend(frameon=False, fontsize=9, loc="upper left"); ax.grid(alpha=0.25)
    ax = axs[1]
    ax.hist(wrap(Xr[:, 0]), bins=60, range=(-np.pi, np.pi), color=GRAY)
    ax.set_xlabel("θ [rad] (0 = 아래, ±π = 위)"); ax.set_ylabel("학습 데이터 수"); ax.grid(alpha=0.25)
    fig.tight_layout(); fig.savefig(f"{out_dir}/epistemic-map.png", dpi=150); plt.close(fig)

    print(f"\n총 실행 시간 {time.time() - t_start:.1f} s")


if __name__ == "__main__":
    main()
