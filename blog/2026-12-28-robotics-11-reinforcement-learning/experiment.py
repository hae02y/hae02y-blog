"""처음 만나는 로보틱스 11장 — 강화학습 실험 (numpy만 사용).

1차원 점 질량을 목표 위치로 보내는 연속 제어 과제에서
  1) REINFORCE, REINFORCE + 가치 기준선, PPO(GAE + clipped objective)를 같은 샘플 수로 비교하고
  2) 같은 정책에서 정책 경사 추정량의 분산과 편향을 비교하며 (기준선, GAE lambda)
  3) 네 가지 보상 설계(희소 / 거리 / 퍼텐셜 셰이핑 / 움직임 보너스)가 실제 과제 성공률에 주는 영향을 본다.

실행:  python experiment.py   (출력 PNG는 이 파일과 같은 폴더에 저장)
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

OUT = os.path.dirname(os.path.abspath(__file__))
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600"]

# ---------------------------------------------------------------- 환경
DT = 0.1          # 제어 주기 [s]
T = 50            # 에피소드 길이 (5초)
A_MAX = 2.0       # 힘(가속도) 한계
GOAL_R = 0.05     # 목표 반경 (희소 보상과 성공 판정에 공통)
GAMMA = 0.99


@dataclass
class Batch:
    obs: np.ndarray      # (N, T, 3)  [x - goal, v, t/T]
    act: np.ndarray      # (N, T)     샘플된 (클립 전) 행동
    rew: np.ndarray      # (N, T)
    x: np.ndarray        # (N, T+1)   위치 기록 (평가용)
    v: np.ndarray        # (N, T+1)


def rollout(w: np.ndarray, log_std: float, n: int, rng: np.random.Generator,
            x0_low: float, x0_high: float, reward: str = "dense") -> Batch:
    """n개 환경을 벡터로 한꺼번에 굴린다 (작은 '대규모 병렬 시뮬레이션')."""
    x = rng.uniform(x0_low, x0_high, size=n)
    v = np.zeros(n)
    obs = np.zeros((n, T, 3))
    act = np.zeros((n, T))
    rew = np.zeros((n, T))
    xs = np.zeros((n, T + 1)); vs = np.zeros((n, T + 1))
    xs[:, 0] = x; vs[:, 0] = v
    std = np.exp(log_std)
    for t in range(T):
        o = np.stack([x, v, np.full(n, t / T)], axis=1)
        mu = o[:, :2] @ w[:2] + w[2]
        a = mu + std * rng.standard_normal(n)
        u = np.clip(a, -A_MAX, A_MAX)           # 액추에이터 포화
        x_new = x + v * DT
        v_new = v + u * DT
        rew[:, t] = reward_fn(reward, x, v, x_new, v_new, u)
        obs[:, t] = o; act[:, t] = a
        x, v = x_new, v_new
        xs[:, t + 1] = x; vs[:, t + 1] = v
    return Batch(obs, act, rew, xs, vs)


def reward_fn(kind: str, x, v, x_new, v_new, u):
    """목표는 x = 0 (관측도 목표 기준 좌표)."""
    if kind == "dense":                 # 거리 제곱 + 작은 행동 비용
        return -(x_new ** 2) - 0.01 * u ** 2
    if kind == "sparse":                # 목표 반경 안에서만 +1
        return (np.abs(x_new) < GOAL_R).astype(float)
    if kind == "potential":             # 희소 + 퍼텐셜 셰이핑 F = γΦ(s') − Φ(s), Φ = −|x|
        return (np.abs(x_new) < GOAL_R) + GAMMA * (-np.abs(x_new)) - (-np.abs(x))
    if kind == "move_bonus":            # 거리 + '움직이라'는 의도의 속도 보너스 (잘못된 셰이핑)
        return -np.abs(x_new) + 0.5 * np.abs(v_new)
    raise ValueError(kind)


def success_rate(b: Batch) -> float:
    """실제 과제 지표: 마지막 1초 동안 목표 반경 GOAL_R 안에 머문 비율."""
    tail = np.abs(b.x[:, -10:]) < GOAL_R
    return float(tail.all(axis=1).mean())


# ---------------------------------------------------------------- 정책 / 가치 함수
def logp_grad(b: Batch, w: np.ndarray, log_std: float):
    """가우시안 정책 log π(a|s)의 파라미터 기울기. 반환 (N,T,4): [dw0, dw1, dw2, dlogσ]."""
    o = b.obs
    mu = o[..., 0] * w[0] + o[..., 1] * w[1] + w[2]
    std2 = np.exp(2 * log_std)
    z = (b.act - mu)
    g = np.empty(o.shape[:2] + (4,))
    g[..., 0] = z / std2 * o[..., 0]
    g[..., 1] = z / std2 * o[..., 1]
    g[..., 2] = z / std2
    g[..., 3] = z ** 2 / std2 - 1.0
    logp = -0.5 * z ** 2 / std2 - log_std - 0.5 * np.log(2 * np.pi)
    return g, logp


def value_features(obs: np.ndarray) -> np.ndarray:
    x, v, tt = obs[..., 0], obs[..., 1], obs[..., 2]
    return np.stack([x * x, v * v, x * v, x, v, np.ones_like(x), tt, tt * tt, tt * x * x,
                     np.abs(x), np.abs(v)], axis=-1)


def fit_value(obs, target, ridge=1e-3):
    f = value_features(obs).reshape(-1, 11)
    y = target.reshape(-1)
    return np.linalg.solve(f.T @ f + ridge * np.eye(11), f.T @ y)


def predict_value(theta, obs):
    return value_features(obs) @ theta


def reward_to_go(rew):
    g = np.zeros_like(rew)
    run = np.zeros(rew.shape[0])
    for t in reversed(range(rew.shape[1])):
        run = rew[:, t] + GAMMA * run
        g[:, t] = run
    return g


def gae(rew, val, last_val, lam):
    """δ_t = r_t + γV(s_{t+1}) − V(s_t),  Â_t = Σ (γλ)^l δ_{t+l}.
    last_val은 마지막 상태 이후의 가치. 이 환경은 관측에 t/T가 있어 에피소드 끝이 예측 가능한
    진짜 종료이므로 0을 넘긴다. 시간이 관측에 없는 time-out이라면 V(s_T)로 부트스트랩해야 한다."""
    n, tt = rew.shape
    adv = np.zeros_like(rew)
    nxt = last_val
    run = np.zeros(n)
    for t in reversed(range(tt)):
        delta = rew[:, t] + GAMMA * nxt - val[:, t]
        run = delta + GAMMA * lam * run
        adv[:, t] = run
        nxt = val[:, t]
    return adv


class Adam:
    def __init__(self, n, lr):
        self.m = np.zeros(n); self.v = np.zeros(n); self.k = 0; self.lr = lr

    def step(self, p, g):  # 경사 '상승'
        self.k += 1
        self.m = 0.9 * self.m + 0.1 * g
        self.v = 0.999 * self.v + 0.001 * g * g
        mh = self.m / (1 - 0.9 ** self.k); vh = self.v / (1 - 0.999 ** self.k)
        return p + self.lr * mh / (np.sqrt(vh) + 1e-8)


def last_obs(b: Batch):
    o = np.stack([b.x[:, -1], b.v[:, -1], np.ones(b.x.shape[0])], axis=1)
    return o


# ---------------------------------------------------------------- 학습 알고리즘
N_ENV = 32           # 반복당 에피소드 수 → 32 × 50 = 1,600 스텝
ITERS = 150
INIT_W = np.array([0.0, 0.0, 0.0])
INIT_LOG_STD = np.log(1.0)


def train(algo: str, seed: int, reward: str = "dense", iters: int = ITERS,
          x0=(-1.0, 1.0)):
    rng = np.random.default_rng(seed)
    p = np.concatenate([INIT_W, [INIT_LOG_STD]])
    opt = Adam(4, lr=0.05)
    ppo_opt = Adam(4, lr=0.01)   # PPO는 한 배치로 8 epoch × 4 minibatch = 32번 갱신한다
    theta = np.zeros(11)
    hist_ret, hist_succ = [], []
    for it in range(iters):
        b = rollout(p[:3], p[3], N_ENV, rng, *x0, reward=reward)
        hist_ret.append(float(b.rew.sum(axis=1).mean()))
        hist_succ.append(success_rate(b))
        g_logp, logp_old = logp_grad(b, p[:3], p[3])
        rtg = reward_to_go(b.rew)
        if algo == "reinforce":
            # 에피소드 전체 수익 G_0를 모든 스텝의 가중치로 쓰는 가장 원시적인 형태
            weight = np.repeat(rtg[:, :1], T, axis=1)
            grad = (g_logp * weight[..., None]).sum(axis=1).mean(axis=0)
            p = opt.step(p, grad)
        elif algo == "reinforce_baseline":
            # 남은 수익(reward-to-go) − V(s_t). V는 '이전' 배치로 맞춘 값이라 기울기 편향이 없다.
            adv = rtg - predict_value(theta, b.obs)
            grad = (g_logp * adv[..., None]).sum(axis=1).mean(axis=0)
            p = opt.step(p, grad)
            theta = fit_value(b.obs, rtg)
        elif algo == "ppo":
            val = predict_value(theta, b.obs)
            adv = gae(b.rew, val, 0.0, lam=0.95)
            ret_target = adv + val
            adv_n = (adv - adv.mean()) / (adv.std() + 1e-8)
            flat_idx = np.arange(N_ENV * T)
            for epoch in range(8):
                rng.shuffle(flat_idx)
                for mb in np.array_split(flat_idx, 4):
                    gl, lp = logp_grad(b, p[:3], p[3])
                    ratio = np.exp(lp - logp_old).reshape(-1)[mb]
                    a_ = adv_n.reshape(-1)[mb]
                    eps = 0.2
                    # min(r·A, clip(r)·A)에서 clip 쪽이 선택되어 상수가 되면 기울기 0
                    clipped = ((a_ > 0) & (ratio > 1 + eps)) | ((a_ < 0) & (ratio < 1 - eps))
                    coef = np.where(clipped, 0.0, ratio * a_)
                    grad = (gl.reshape(-1, 4)[mb] * coef[:, None]).mean(axis=0)
                    p = ppo_opt.step(p, grad)
            theta = fit_value(b.obs, ret_target)
        p[3] = np.clip(p[3], np.log(0.05), np.log(2.0))
    return np.array(hist_ret), np.array(hist_succ), p


# ---------------------------------------------------------------- 실험 1: 학습 곡선
def experiment_learning_curves(seeds=range(5)):
    algos = [("reinforce", "REINFORCE"), ("reinforce_baseline", "REINFORCE + 기준선"),
             ("ppo", "PPO (GAE λ=0.95, ε=0.2)")]
    res = {}
    for key, _ in algos:
        runs = [train(key, s)[0] for s in seeds]
        res[key] = np.array(runs)
    fig, ax = plt.subplots(figsize=(8, 4.6), dpi=150)
    steps = np.arange(ITERS) * N_ENV * T / 1000
    for (key, label), c in zip(algos, COLORS):
        r = res[key]
        m = r.mean(axis=0)
        ax.plot(steps, m, color=c, lw=2, label=label)
        ax.fill_between(steps, r.min(axis=0), r.max(axis=0), color=c, alpha=0.15, lw=0)
    ax.set_xlabel("환경 스텝 (천)")
    ax.set_ylabel("에피소드 수익 (높을수록 좋음)")
    ax.set_title("점 질량 도달 과제: 시드 5개 평균, 음영은 최소~최대")
    ax.grid(alpha=0.25); ax.legend(frameon=False, loc="lower right")
    ax.set_ylim(-12, 0.5)
    for s in ax.spines.values():
        s.set_alpha(0.3)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "rl-learning-curves.png")); plt.close(fig)
    print("\n[실험 1] 학습 곡선 (반복당 1,600 스텝, 150회 = 240,000 스텝)")
    for key, label in algos:
        r = res[key]
        first = r[:, :5].mean(); last = r[:, -10:].mean(axis=1)
        print(f"  {label:28s} 초기 {first:7.2f} → 마지막10회 평균 {last.mean():6.2f} "
              f"(시드별 {np.array2string(last, precision=2)})  시드 간 표준편차 {last.std():.2f}")
    return res


# ---------------------------------------------------------------- 실험 2: 기울기 분산·편향
def experiment_gradient_variance():
    rng = np.random.default_rng(123)
    w = np.array([-1.0, -0.5, 0.0]); log_std = np.log(0.8)   # 중간 정도로 학습된 정책
    # 가치 함수는 별도의 큰 배치로 미리 맞춘다 (추정량 비교 동안 고정)
    big = rollout(w, log_std, 2000, rng, -1, 1)
    theta = fit_value(big.obs, reward_to_go(big.rew))
    # 일부러 부정확한 가치 함수 (λ 편향을 보이기 위해): 계수를 0.5배로 줄인다
    theta_bad = theta * 0.5
    n_batch, n_ep = 1500, 16
    names = ["G_0 (전체 수익)", "reward-to-go", "rtg - V", "GAE λ=1", "GAE λ=0.95",
             "GAE λ=0.5", "GAE λ=0", "GAE λ=0.95 (V 부정확)", "GAE λ=0 (V 부정확)"]
    est = {k: [] for k in names}
    for _ in range(n_batch):
        b = rollout(w, log_std, n_ep, rng, -1, 1)
        g, _ = logp_grad(b, w, log_std)
        rtg = reward_to_go(b.rew)
        val = predict_value(theta, b.obs); lv = 0.0
        valb = predict_value(theta_bad, b.obs); lvb = 0.0

        def gr(weight):
            return (g * weight[..., None]).sum(axis=1).mean(axis=0)
        est["G_0 (전체 수익)"].append(gr(np.repeat(rtg[:, :1], T, axis=1)))
        est["reward-to-go"].append(gr(rtg))
        est["rtg - V"].append(gr(rtg - val))
        for lam in (1.0, 0.95, 0.5, 0.0):
            est[f"GAE λ={lam:g}"].append(gr(gae(b.rew, val, lv, lam)))
        est["GAE λ=0.95 (V 부정확)"].append(gr(gae(b.rew, valb, lvb, 0.95)))
        est["GAE λ=0 (V 부정확)"].append(gr(gae(b.rew, valb, lvb, 0.0)))
    # 기준 기울기: 같은 양을 편향 없이 추정하는 reward-to-go와 rtg - V를 합쳐 평균
    # (G_0는 γ^t 가중이 달라 엄밀히는 조금 다른 양을 추정한다)
    ref = np.mean(np.concatenate([np.array(est[k]) for k in ("reward-to-go", "rtg - V")]), axis=0)
    rows = []
    print("\n[실험 2] 같은 정책에서 기울기 추정량 비교 (배치 16 에피소드 × 1,500회, 파라미터 4개)")
    print(f"  기준 기울기(편향 없는 추정량 평균) = {np.array2string(ref, precision=2)}")
    for k in names:
        e = np.array(est[k])
        var = e.var(axis=0).sum()
        bias = np.linalg.norm(e.mean(axis=0) - ref)
        cos = float(e.mean(axis=0) @ ref / (np.linalg.norm(e.mean(axis=0)) * np.linalg.norm(ref)))
        rows.append((k, var, bias, cos))
        print(f"  {k:24s} 분산합 {var:10.2f}   |평균−기준| {bias:6.2f}   cos(평균, 기준) {cos:5.3f}")
    fig, ax = plt.subplots(figsize=(8, 4.4), dpi=150)
    labels = [r[0] for r in rows]; vars_ = [r[1] for r in rows]
    cols = [COLORS[0] if "부정확" not in l else COLORS[1] for l in labels]
    y = np.arange(len(rows))[::-1]
    ax.barh(y, vars_, color=cols, height=0.6)
    ax.set_xscale("log")
    ax.set_yticks(y); ax.set_yticklabels(labels)
    for yi, r in zip(y, rows):
        ax.text(r[1] * 1.08, yi, f"{r[1]:.1f}  (편향 {r[2]:.1f})", va="center", fontsize=8, color="#191919")
    ax.set_xlabel("기울기 추정량 분산의 합 (로그 축, 작을수록 안정)")
    ax.set_title("같은 정책, 같은 샘플 수에서 추정량별 분산과 편향")
    ax.set_xlim(min(vars_) * 0.5, max(vars_) * 8)
    ax.grid(axis="x", alpha=0.25)
    for s in ax.spines.values():
        s.set_alpha(0.3)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "rl-gradient-variance.png")); plt.close(fig)
    return rows


# ---------------------------------------------------------------- 실험 3: 보상 설계
def experiment_reward_shaping(seeds=range(5)):
    kinds = [("sparse", "희소 보상 (목표 반경 안 +1)"), ("dense", "거리 제곱 페널티"),
             ("potential", "희소 + 퍼텐셜 셰이핑"), ("move_bonus", "거리 + 속도 보너스 (잘못된 셰이핑)")]
    iters = 150
    res = {}
    finals = {}
    for k, _ in kinds:
        succ = []; fin = []
        for s in seeds:
            _, sc, p = train("ppo", s, reward=k, iters=iters, x0=(0.5, 1.5))
            succ.append(sc)
            rng = np.random.default_rng(1000 + s)
            ev = rollout(p[:3], np.log(0.05), 200, rng, 0.5, 1.5, reward=k)  # 거의 결정적으로 평가
            fin.append((success_rate(ev), float(np.abs(ev.x[:, -1]).mean()),
                        float(np.abs(ev.v[:, -10:]).mean()), p.copy()))
        res[k] = np.array(succ); finals[k] = fin
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), dpi=150, gridspec_kw={"width_ratios": [1.25, 1]})
    ax = axes[0]
    steps = np.arange(iters) * N_ENV * T / 1000
    for (k, label), c in zip(kinds, COLORS):
        m = res[k].mean(axis=0)
        sm = np.convolve(m, np.ones(5) / 5, mode="valid")
        ax.plot(steps[4:], sm, color=c, lw=2, label=label)
    ax.set_xlabel("환경 스텝 (천)"); ax.set_ylabel("과제 성공률 (탐색 잡음 포함)")
    ax.set_title("보상만 바꾸고 PPO로 학습: 시드 5개 평균")
    ax.set_ylim(-0.03, 1.03); ax.grid(alpha=0.25); ax.legend(frameon=False, fontsize=8, loc="upper left")
    ax = axes[1]
    rng = np.random.default_rng(7)
    tt = np.arange(T + 1) * DT
    for (k, label), c in zip(kinds, COLORS):
        p = finals[k][0][3]
        ev = rollout(p[:3], np.log(0.05), 1, rng, 1.0, 1.0, reward=k)
        ax.plot(tt, ev.x[0], color=c, lw=2, label=label)
    ax.axhspan(-GOAL_R, GOAL_R, color="#999999", alpha=0.2, lw=0)
    ax.text(0.1, GOAL_R + 0.03, "목표 반경", fontsize=8, color="#666666")
    ax.set_xlabel("시간 [s]"); ax.set_ylabel("목표까지 위치 x")
    ax.set_title("학습된 정책(시드 0)의 궤적, x0 = 1")
    ax.grid(alpha=0.25)
    for a in axes:
        for s in a.spines.values():
            s.set_alpha(0.3)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, "rl-reward-shaping.png")); plt.close(fig)
    print(f"\n[실험 3] 보상 설계 비교 (PPO, 150회, 시드 5개; 평가는 σ=0.05, 200 에피소드, 목표 반경 {GOAL_R})")
    for k, label in kinds:
        f = finals[k]
        sr = np.array([x[0] for x in f]); dist = np.array([x[1] for x in f]); spd = np.array([x[2] for x in f])
        ws = np.array([x[3][:3] for x in f])
        print(f"  {label:30s} 성공률 평균 {sr.mean():.2f} (시드별 {np.array2string(sr, precision=2)})  "
              f"최종 |x| {dist.mean():.3f}  마지막1초 |v| {spd.mean():.3f}  "
              f"평균 이득 [kx, kv, b] = {np.array2string(ws.mean(axis=0), precision=2)}")
    return res, finals


if __name__ == "__main__":
    t0 = time.time()
    experiment_learning_curves()
    experiment_gradient_variance()
    experiment_reward_shaping()
    print(f"\n총 실행 시간 {time.time() - t0:.1f}s")
