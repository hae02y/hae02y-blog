"""처음 만나는 로보틱스 14장 — VLA 논문 정독용 장난감 실험.

세 가지 실험을 한 파일에서 돌린다. 학습된 VLA나 로봇은 쓰지 않는다.

1. 흐름 정합(flow matching) vs DDPM/DDIM: 두 봉우리 1차원 행동 분포에서
   샘플링 스텝 수에 따른 분포 오차(W1)와 "봉우리 사이" 질량을 잰다.
   - 정확한 속도장/노이즈 예측(혼합 가우시안이라 닫힌 해)을 써서 "학습 오차"를 빼고
     "적분 오차"만 본다.
   - 추가로 RBF 특징 + 최소제곱으로 흐름 정합 목적함수를 실제로 회귀해 본다
     (시간 샘플링: 균등 vs π0식 shifted Beta).
2. 행동 토큰의 자기회귀 분해 vs 차원별 독립 분해: 두 차원이 함께 움직이는
   두 봉우리 분포에서 토큰 NLL과 "엇갈린 조합" 비율을 잰다.
3. 제어 주파수와 토큰 수: 같은 1초 궤적을 5~200 Hz로 샘플링했을 때
   스텝별 256구간 토큰과 DCT(FAST 방식: ortho DCT, 반올림 스케일 10) 계수 수를 비교한다.
4. 평가 통계: 작업당 10회 같은 시행 수에서 성공률 신뢰구간과 두 정책 비교의 p값.

실행: python experiment.py  (numpy, scipy, matplotlib)
"""
from __future__ import annotations

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.fft import dct, idct
from matplotlib.ticker import FuncFormatter
from scipy.stats import beta as beta_dist
from scipy.stats import fisher_exact, wasserstein_distance

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

SEED = 0
OUT = __file__.rsplit("/", 1)[0] if "/" in __file__ else "."

# ---------------------------------------------------------------------------
# 1. 두 봉우리 행동 분포: 장애물을 왼쪽(-1) 또는 오른쪽(+1)으로 피하는 시연
# ---------------------------------------------------------------------------
MEANS = np.array([-1.0, 1.0])
WEIGHTS = np.array([0.5, 0.5])
SIGMA = 0.12
GAP = 0.5  # |a| < GAP 이면 "두 봉우리 사이(정면 돌진)"로 본다


def sample_target(rng: np.random.Generator, n: int) -> np.ndarray:
    k = rng.choice(len(MEANS), size=n, p=WEIGHTS)
    return MEANS[k] + SIGMA * rng.standard_normal(n)


def _posterior_weights(x: np.ndarray, mu: np.ndarray, var: np.ndarray) -> np.ndarray:
    """혼합 성분 k의 사후 확률 w_k(x). mu, var: (n, K) 각 성분의 x_t 주변 평균·분산."""
    logp = np.log(WEIGHTS)[None, :] - 0.5 * (x[:, None] - mu) ** 2 / var - 0.5 * np.log(var)
    logp -= logp.max(axis=1, keepdims=True)
    w = np.exp(logp)
    return w / w.sum(axis=1, keepdims=True)


def fm_velocity_exact(x: np.ndarray, tau) -> np.ndarray:
    """π0 표기: A^tau = tau*A + (1-tau)*eps, u = A - eps, tau=0 노이즈 → tau=1 데이터.
    주변 속도장 v(x, tau) = E[A - eps | A^tau = x] 를 닫힌 해로 계산한다. tau는 스칼라 또는 (n,)."""
    tau = np.broadcast_to(np.asarray(tau, dtype=float), x.shape)[:, None]
    mu = tau * MEANS[None, :]
    var = tau**2 * SIGMA**2 + (1 - tau) ** 2 + 0 * mu
    w = _posterior_weights(x, mu, var)
    resid = x[:, None] - mu
    e_a = MEANS[None, :] + (tau * SIGMA**2 / var) * resid
    e_eps = ((1 - tau) / var) * resid
    return (w * (e_a - e_eps)).sum(axis=1)


def fm_sample(rng: np.random.Generator, n: int, steps: int, velocity) -> np.ndarray:
    x = rng.standard_normal(n)
    dt = 1.0 / steps
    for i in range(steps):
        x = x + dt * velocity(x, i * dt)  # 전진 오일러 (π0 식: A^{tau+d} = A^tau + d*v)
    return x


# DDPM: 선형 beta 스케줄, T=1000 (Ho et al. 2020 기본값)
T_TRAIN = 1000
BETAS = np.linspace(1e-4, 0.02, T_TRAIN)
ALPHA_BAR = np.cumprod(1.0 - BETAS)


def ddpm_eps_exact(x: np.ndarray, ab: float) -> np.ndarray:
    """x_t = sqrt(ab)*x0 + sqrt(1-ab)*eps 에서 E[eps | x_t] (닫힌 해)."""
    mu = np.broadcast_to(np.sqrt(ab) * MEANS, (len(x), len(MEANS)))
    var = np.full_like(mu, ab * SIGMA**2 + (1 - ab))
    w = _posterior_weights(x, mu, var)
    resid = x[:, None] - mu
    e_eps = (np.sqrt(1 - ab) / var) * resid
    return (w * e_eps).sum(axis=1)


def diffusion_sample(rng: np.random.Generator, n: int, steps: int, ddim: bool) -> np.ndarray:
    """학습 스텝 1000개 중 steps개만 골라 샘플링(respacing). ddim=True면 결정적(eta=0)."""
    ts = np.linspace(T_TRAIN - 1, 0, steps).round().astype(int)
    x = rng.standard_normal(n)
    for i, t in enumerate(ts):
        ab_t = ALPHA_BAR[t]
        ab_s = ALPHA_BAR[ts[i + 1]] if i + 1 < steps else 1.0
        eps = ddpm_eps_exact(x, ab_t)
        x0 = (x - np.sqrt(1 - ab_t) * eps) / np.sqrt(ab_t)
        if ddim:
            x = np.sqrt(ab_s) * x0 + np.sqrt(1 - ab_s) * eps
        else:
            beta = 1 - ab_t / ab_s
            mean = (np.sqrt(ab_s) * beta / (1 - ab_t)) * x0 + (np.sqrt(1 - beta) * (1 - ab_s) / (1 - ab_t)) * x
            if i + 1 < steps:
                var = beta * (1 - ab_s) / (1 - ab_t)
                x = mean + np.sqrt(var) * rng.standard_normal(n)
            else:
                x = mean
    return x


class RBFVelocity:
    """흐름 정합 손실 ||v(x,tau) - (A - eps)||^2 를 RBF 특징 선형 모델로 최소제곱 회귀."""

    def __init__(self, nx: int = 31, nt: int = 13, ridge: float = 1e-3) -> None:
        self.cx = np.linspace(-3.0, 3.0, nx)
        self.ct = np.linspace(0.0, 1.0, nt)
        self.sx = self.cx[1] - self.cx[0]
        self.st = self.ct[1] - self.ct[0]
        self.ridge = ridge
        self.w: np.ndarray | None = None

    def features(self, x: np.ndarray, tau: np.ndarray) -> np.ndarray:
        fx = np.exp(-0.5 * ((x[:, None] - self.cx[None, :]) / self.sx) ** 2)
        ft = np.exp(-0.5 * ((tau[:, None] - self.ct[None, :]) / self.st) ** 2)
        f = (fx[:, :, None] * ft[:, None, :]).reshape(len(x), -1)
        return np.hstack([f, x[:, None], np.ones((len(x), 1))])

    def fit(self, x: np.ndarray, tau: np.ndarray, target: np.ndarray, batch: int = 50000) -> "RBFVelocity":
        d = self.features(x[:1], tau[:1]).shape[1]
        ftf, fty = np.zeros((d, d)), np.zeros(d)
        for i in range(0, len(x), batch):  # 메모리를 아끼려고 정규방정식을 배치로 누적
            f = self.features(x[i:i + batch], tau[i:i + batch])
            ftf += f.T @ f
            fty += f.T @ target[i:i + batch]
        self.w = np.linalg.solve(ftf / len(x) + self.ridge * np.eye(d), fty / len(x))
        return self

    def __call__(self, x: np.ndarray, tau: float) -> np.ndarray:
        assert self.w is not None
        return self.features(x, np.full_like(x, tau)) @ self.w


def sample_tau(rng: np.random.Generator, n: int, kind: str) -> np.ndarray:
    if kind == "uniform":
        return rng.uniform(0.0, 1.0, n)
    # π0 부록 B: p(tau) = Beta((s - tau)/s; 1.5, 1), s = 0.999 → 노이즈 쪽(작은 tau)을 강조
    s = 0.999
    return s - s * rng.beta(1.5, 1.0, n)


def fm_training_set(rng: np.random.Generator, n: int, kind: str):
    a = sample_target(rng, n)
    eps = rng.standard_normal(n)
    tau = sample_tau(rng, n, kind)
    x = tau * a + (1 - tau) * eps
    return x, tau, a - eps


def experiment_sampling(rng: np.random.Generator) -> dict:
    n = 20000
    ref = sample_target(rng, 200000)
    steps_list = [1, 2, 4, 8, 10, 16, 32, 64, 128]

    # 학습된 속도장 두 개 (시간 샘플링만 다름)
    learned = {}
    for kind in ("uniform", "beta"):
        x, tau, u = fm_training_set(rng, 400000, kind)
        learned[kind] = RBFVelocity().fit(x, tau, u)

    # 같은 평가 분포(균등 tau)에서 흐름 정합 손실 비교: 정확한 장의 손실 = 줄일 수 없는 분산
    xe, te, ue = fm_training_set(rng, 50000, "uniform")
    loss_exact = float(np.mean((fm_velocity_exact(xe, te) - ue) ** 2))
    loss_learned = {k: float(np.mean((m.features(xe, te) @ m.w - ue) ** 2)) for k, m in learned.items()}

    methods = {
        "FM 오일러 (정확한 장)": lambda r, s: fm_sample(r, n, s, fm_velocity_exact),
        "FM 오일러 (학습, 균등 τ)": lambda r, s: fm_sample(r, n, s, learned["uniform"]),
        "FM 오일러 (학습, π0식 Beta τ)": lambda r, s: fm_sample(r, n, s, learned["beta"]),
        "DDIM (정확한 ε)": lambda r, s: diffusion_sample(r, n, s, ddim=True),
        "DDPM 조상 샘플링 (정확한 ε)": lambda r, s: diffusion_sample(r, n, s, ddim=False),
    }
    res: dict = {"steps": steps_list, "w1": {}, "gap": {}, "samples": {}, "loss_exact": loss_exact, "loss_learned": loss_learned}
    for name, fn in methods.items():
        res["w1"][name], res["gap"][name] = [], []
        for s in steps_list:
            out = fn(np.random.default_rng(SEED + s), s)
            res["w1"][name].append(wasserstein_distance(out, ref))
            res["gap"][name].append(float(np.mean(np.abs(out) < GAP)))
            if s in (1, 2, 4, 10) and ("정확한" in name):
                res["samples"][(name, s)] = out
    res["gap_true"] = float(np.mean(np.abs(ref) < GAP))
    return res


# ---------------------------------------------------------------------------
# 2. 자기회귀 분해 vs 차원별 독립 분해 (256구간 토큰)
# ---------------------------------------------------------------------------
def experiment_factorization(rng: np.random.Generator) -> dict:
    bins = 256

    def make(n: int) -> np.ndarray:
        k = rng.choice(2, size=n)
        center = np.where(k == 0, -0.6, 0.6)
        a = center[:, None] + 0.08 * rng.standard_normal((n, 2))  # 두 차원이 같은 봉우리를 공유
        return np.clip(a, -1, 1 - 1e-9)

    def tok(a: np.ndarray) -> np.ndarray:
        return ((a + 1) / 2 * bins).astype(int)

    tr, te = tok(make(1_000_000)), tok(make(100_000))
    alpha = 0.01
    joint = np.full((bins, bins), alpha)
    np.add.at(joint, (tr[:, 0], tr[:, 1]), 1.0)
    p1 = joint.sum(1) / joint.sum()
    p2 = joint.sum(0) / joint.sum()
    p2_given_1 = joint / joint.sum(1, keepdims=True)

    nll_fact = -np.mean(np.log(p1[te[:, 0]]) + np.log(p2[te[:, 1]]))
    nll_ar = -np.mean(np.log(p1[te[:, 0]]) + np.log(p2_given_1[te[:, 0], te[:, 1]]))

    n = 100_000
    s1 = rng.choice(bins, size=n, p=p1)
    s2_fact = rng.choice(bins, size=n, p=p2)
    cdf = np.cumsum(p2_given_1, axis=1)
    s2_ar = (cdf[s1] < rng.uniform(size=n)[:, None]).sum(axis=1)
    centre = bins / 2
    cross_fact = float(np.mean((s1 < centre) != (s2_fact < centre)))
    cross_ar = float(np.mean((s1 < centre) != (s2_ar < centre)))
    cross_data = float(np.mean((te[:, 0] < centre) != (te[:, 1] < centre)))
    return dict(nll_fact=float(nll_fact), nll_ar=float(nll_ar), cross_fact=cross_fact,
                cross_ar=cross_ar, cross_data=cross_data, ln2=float(np.log(2)))


# ---------------------------------------------------------------------------
# 3. 제어 주파수와 토큰 수: 스텝별 256구간 vs DCT 반올림 (FAST 방식 일부)
# ---------------------------------------------------------------------------
def experiment_rate(rng: np.random.Generator) -> dict:
    rates = [5, 10, 20, 50, 100, 200]
    n_traj, dims = 200, 7
    # 1초 길이, 0.2~2 Hz 사인 3개 합으로 만든 부드러운 궤적 (정규화 범위 [-1, 1] 안)
    freqs = rng.uniform(0.2, 2.0, (n_traj, dims, 3))
    phases = rng.uniform(0, 2 * np.pi, (n_traj, dims, 3))
    amps = rng.uniform(0.1, 0.3, (n_traj, dims, 3))
    out = {k: [] for k in ("rate", "bin_tokens", "repeat", "diff_entropy", "dct_nonzero", "dct_rmse", "bin_rmse")}
    for hz in rates:
        t = np.arange(hz) / hz
        sig = (amps[..., None] * np.sin(2 * np.pi * freqs[..., None] * t + phases[..., None])).sum(axis=2)
        sig = np.clip(sig, -1, 1)  # (n_traj, dims, hz)
        tok = np.minimum(((sig + 1) / 2 * 256).astype(int), 255)
        rec_bin = -1 + (tok + 0.5) / 256 * 2
        d = np.diff(tok, axis=-1).ravel()
        vals, cnt = np.unique(d, return_counts=True)
        p = cnt / cnt.sum()
        coef = np.around(dct(sig, axis=-1, norm="ortho") * 10)
        rec_dct = idct(coef / 10, axis=-1, norm="ortho")
        out["rate"].append(hz)
        out["bin_tokens"].append(hz * dims)
        out["repeat"].append(float(np.mean(d == 0)))
        out["diff_entropy"].append(float(-(p * np.log2(p)).sum()))
        out["dct_nonzero"].append(float(np.mean(np.count_nonzero(coef, axis=-1).sum(axis=-1))))
        out["dct_rmse"].append(float(np.sqrt(np.mean((rec_dct - sig) ** 2))))
        out["bin_rmse"].append(float(np.sqrt(np.mean((rec_bin - sig) ** 2))))
    return out


# ---------------------------------------------------------------------------
# 4. 평가 시행 수와 신뢰구간: 논문의 "10 trials" 가 얼마나 넓은가
# ---------------------------------------------------------------------------
def clopper_pearson(k: int, n: int, level: float = 0.95) -> tuple[float, float]:
    a = 1 - level
    lo = 0.0 if k == 0 else float(beta_dist.ppf(a / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(beta_dist.ppf(1 - a / 2, k + 1, n - k))
    return lo, hi


def experiment_eval_stats() -> dict:
    rows = []
    for k, n in [(7, 10), (9, 10), (35, 50), (45, 50), (119, 170), (153, 170)]:
        lo, hi = clopper_pearson(k, n)
        rows.append((k, n, k / n, lo, hi))
    tests = []
    for (k1, k2, n) in [(7, 9, 10), (35, 45, 50), (119, 153, 170)]:
        _, pval = fisher_exact([[k1, n - k1], [k2, n - k2]])
        tests.append((k1, k2, n, float(pval)))
    return {"ci": rows, "tests": tests}


# ---------------------------------------------------------------------------
# 그림
# ---------------------------------------------------------------------------
COLORS = {
    "FM 오일러 (정확한 장)": "#1f5fbf",
    "FM 오일러 (학습, 균등 τ)": "#7fa7e0",
    "FM 오일러 (학습, π0식 Beta τ)": "#2a9d8f",
    "DDIM (정확한 ε)": "#e76f51",
    "DDPM 조상 샘플링 (정확한 ε)": "#9b2226",
}


PLAIN = FuncFormatter(lambda v, _: f"{v:g}")


def plot_sampling(res: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for name, ys in res["w1"].items():
        axes[0].plot(res["steps"], ys, marker="o", ms=4, color=COLORS[name], label=name,
                     ls="--" if "학습" in name else "-")
        axes[1].plot(res["steps"], res["gap"][name], marker="o", ms=4, color=COLORS[name],
                     ls="--" if "학습" in name else "-")
    axes[1].axhline(res["gap_true"], color="#555", lw=0.8, ls=":")
    for ax in axes:
        ax.set_xscale("log", base=2)
        ax.set_xlabel("샘플링 스텝 수 (네트워크 호출 횟수)")
        ax.grid(alpha=0.3)
    axes[0].set_yscale("log")
    for ax in axes:
        ax.xaxis.set_major_formatter(PLAIN)
    axes[0].yaxis.set_major_formatter(PLAIN)
    axes[0].set_ylabel("목표 분포와의 W1 거리")
    axes[0].set_title("스텝 수에 따른 분포 오차")
    axes[1].set_ylabel("봉우리 사이(|a|<0.5) 비율")
    axes[1].set_title("평균으로 뭉개진 샘플 비율")
    axes[0].legend(fontsize=8, loc="lower left")
    fig.tight_layout()
    fig.savefig(f"{OUT}/fm-vs-ddpm-steps.png", dpi=150)
    plt.close(fig)


def plot_histograms(res: dict) -> None:
    names = ["FM 오일러 (정확한 장)", "DDIM (정확한 ε)", "DDPM 조상 샘플링 (정확한 ε)"]
    steps = [1, 2, 4, 10]
    fig, axes = plt.subplots(len(names), len(steps), figsize=(11, 6.4), sharex=True)
    bins = np.linspace(-2.2, 2.2, 89)
    for i, nm in enumerate(names):
        for j, s in enumerate(steps):
            ax = axes[i, j]
            ax.hist(res["samples"][(nm, s)], bins=bins, color=COLORS[nm], alpha=0.85, density=True)
            ax.set_yticks([])
            if i == 0:
                ax.set_title(f"{s} 스텝")
            if j == 0:
                ax.set_ylabel(nm.replace(" (", "\n("), fontsize=9)
    for ax in axes[-1]:
        ax.set_xlabel("행동 a")
    fig.suptitle("같은 두 봉우리 분포, 적은 스텝에서의 샘플 모양", y=0.995)
    fig.tight_layout()
    fig.savefig(f"{OUT}/sampler-histograms.png", dpi=150)
    plt.close(fig)


def plot_rate(r: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    axes[0].plot(r["rate"], r["bin_tokens"], marker="o", color="#9b2226", label="스텝별 256구간 토큰 수")
    axes[0].plot(r["rate"], r["dct_nonzero"], marker="s", color="#1f5fbf", label="DCT 반올림 후 0이 아닌 계수 수")
    axes[0].set_xscale("log")
    axes[0].set_yscale("log")
    axes[0].xaxis.set_major_formatter(PLAIN)
    axes[0].yaxis.set_major_formatter(PLAIN)
    axes[0].set_xlabel("제어 주파수 (Hz), 1초 청크 · 7차원")
    axes[0].set_ylabel("개수")
    axes[0].set_title("주파수가 오르면 무엇이 늘어나나")
    axes[0].legend(fontsize=9)
    axes[0].grid(alpha=0.3, which="both")
    axes[1].plot(r["rate"], r["repeat"], marker="o", color="#9b2226", label="직전 토큰과 같은 비율")
    axes[1].set_xscale("log")
    axes[1].xaxis.set_major_formatter(PLAIN)
    axes[1].set_ylim(0, 1)
    axes[1].set_xlabel("제어 주파수 (Hz)")
    axes[1].set_ylabel("비율")
    ax2 = axes[1].twinx()
    ax2.plot(r["rate"], r["diff_entropy"], marker="^", color="#555", label="토큰 차분 엔트로피 (bit)")
    ax2.set_ylabel("bit / 토큰")
    axes[1].set_title("스텝별 토큰 하나가 담는 새 정보")
    h1, l1 = axes[1].get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    axes[1].legend(h1 + h2, l1 + l2, fontsize=9, loc="center right")
    axes[1].grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(f"{OUT}/token-rate.png", dpi=150)
    plt.close(fig)


def main() -> None:
    rng = np.random.default_rng(SEED)
    res = experiment_sampling(rng)
    print("== 1. 두 봉우리 분포 샘플링 ==")
    print(f"실제 분포의 봉우리 사이 비율: {res['gap_true']:.4f}")
    print(f"흐름 정합 손실(균등 τ 평가): 정확한 장 {res['loss_exact']:.4f}, "
          + ", ".join(f"학습({k}) {v:.4f}" for k, v in res["loss_learned"].items()))
    header = "steps".ljust(32) + "".join(f"{s:>9d}" for s in res["steps"])
    print("[W1]\n" + header)
    for name, ys in res["w1"].items():
        print(name.ljust(32) + "".join(f"{y:9.4f}" for y in ys))
    print("[gap |a|<0.5]\n" + header)
    for name, ys in res["gap"].items():
        print(name.ljust(32) + "".join(f"{y:9.4f}" for y in ys))
    plot_sampling(res)
    plot_histograms(res)

    f = experiment_factorization(rng)
    print("\n== 2. 자기회귀 vs 독립 분해 (256구간, 2차원) ==")
    print(f"NLL/행동 독립 {f['nll_fact']:.4f} nats, 자기회귀 {f['nll_ar']:.4f} nats, 차이 {f['nll_fact'] - f['nll_ar']:.4f} (ln2 = {f['ln2']:.4f})")
    print(f"엇갈린 조합 비율: 데이터 {f['cross_data']:.4f}, 독립 샘플 {f['cross_fact']:.4f}, 자기회귀 샘플 {f['cross_ar']:.4f}")

    r = experiment_rate(rng)
    print("\n== 3. 제어 주파수와 토큰 ==")
    print("Hz     bin_tok  repeat  dH(bit)  dct_nz  dct_rmse  bin_rmse")
    for i, hz in enumerate(r["rate"]):
        print(f"{hz:<6d} {r['bin_tokens'][i]:7d}  {r['repeat'][i]:.3f}  {r['diff_entropy'][i]:7.3f}  "
              f"{r['dct_nonzero'][i]:6.1f}  {r['dct_rmse'][i]:.4f}    {r['bin_rmse'][i]:.4f}")
    plot_rate(r)

    e = experiment_eval_stats()
    print("\n== 4. 평가 시행 수와 95% 신뢰구간 (Clopper-Pearson) ==")
    for k, n, p, lo, hi in e["ci"]:
        print(f"{k:>3d}/{n:<3d} 성공률 {p:.2f}  95% CI [{lo:.3f}, {hi:.3f}]")
    for k1, k2, n, pval in e["tests"]:
        print(f"{k1}/{n} vs {k2}/{n}: Fisher 정확 검정 양측 p = {pval:.2e}")


if __name__ == "__main__":
    main()
