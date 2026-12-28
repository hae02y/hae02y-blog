"""처음 만나는 로보틱스 12장 - 모방 학습 논문 정독 보조 실험.

세 가지 장난감 실험으로 논문의 식을 숫자로 확인한다.
1. Ross & Bagnell 2010 / DAgger: 복구 불가능한 상태가 있는 2상태 마르코프 체인에서
   기대 비용이 T^2 eps 쪽으로 자라는지, 복구가 가능하면 u T eps 쪽으로 자라는지.
2. ACT 시간 앙상블: w_i = exp(-m i) 의 m 값에 따라 추적 오차와 흔들림이 어떻게 바뀌는지.
3. Diffusion Policy: 정확한 score를 아는 이봉(bimodal) 행동 분포에서
   디노이징 단계 수가 행동 품질(장애물 구간에 떨어지는 비율)에 미치는 영향.

numpy, matplotlib만 쓴다. 시드는 고정했다. 실행: python experiment.py
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["axes.spines.top"] = False
plt.rcParams["axes.spines.right"] = False

OUT = Path(__file__).resolve().parent
BLUE, ORANGE, AQUA, GRAY, VIOLET = "#257de0", "#f47230", "#00b894", "#8a8a8a", "#6a4ce2"
RESULTS: dict = {}


# ---------------------------------------------------------------------------
# 1. 오차 누적: 2상태 체인 (on = 전문가 분포 안, off = 벗어난 상태)
# ---------------------------------------------------------------------------
def expected_cost(T: int, eps: float, recover_steps: int | None) -> float:
    """매 스텝 on 상태에서 확률 eps로 실수하면 off로 간다. 실수한 스텝과 off에 머무는 스텝은 비용 1.

    recover_steps=None 이면 off는 흡수 상태(BC: 복구 행동을 배운 적 없음).
    정수 r 이면 off에서 r스텝 뒤 on으로 돌아온다(DAgger처럼 복구 라벨을 받은 경우, u≈r+1).
    상태 분포를 정확히 전파하는 동적 계획법으로 계산한다.
    """
    if recover_steps is None:
        p_on, cost = 1.0, 0.0
        for _ in range(T):
            cost += 1.0 - p_on * (1 - eps)   # 이번 스텝에 off이거나 이번에 실수
            p_on *= 1 - eps
        return cost
    # 상태: on, off_1..off_r (off_j = 복구까지 j스텝 남음)
    r = recover_steps
    dist = np.zeros(r + 1)
    dist[0] = 1.0
    cost = 0.0
    for _ in range(T):
        new = np.zeros_like(dist)
        cost += dist[0] * eps + dist[1:].sum()
        new[0] += dist[0] * (1 - eps)
        if r == 0:
            new[0] += dist[0] * eps
        else:
            new[r] += dist[0] * eps
            new[0] += dist[1]
            new[1:r] += dist[2:]
        dist = new
    return cost


def exp_compounding() -> None:
    eps, r = 0.01, 3
    Ts = np.array([5, 10, 20, 50, 100, 200, 500, 1000])
    bc = np.array([expected_cost(int(T), eps, None) for T in Ts])
    dg = np.array([expected_cost(int(T), eps, r) for T in Ts])
    u = r + 1
    RESULTS["compounding"] = {
        "eps": eps,
        "recover_steps": r,
        "T": Ts.tolist(),
        "bc_cost": np.round(bc, 3).tolist(),
        "recoverable_cost": np.round(dg, 3).tolist(),
        "T2eps": (Ts**2 * eps).tolist(),
        "uTeps": (u * Ts * eps).tolist(),
        "bc_over_T2eps_T50": round(float(bc[3] / (50**2 * eps)), 3),
    }

    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    ax.loglog(Ts, Ts**2 * eps, ls="--", color=ORANGE, lw=1.5, label="상한 T²ε (정리 2.1)")
    ax.loglog(Ts, bc, color=ORANGE, lw=2, marker="o", ms=6, label="복구 불가 체인 (BC)")
    ax.loglog(Ts, u * Ts * eps, ls="--", color=BLUE, lw=1.5, label=f"상한 uTε, u={u} (정리 2.2)")
    ax.loglog(Ts, dg, color=BLUE, lw=2, marker="s", ms=6, label=f"{r}스텝 안에 복구 (DAgger 가정)")
    ax.loglog(Ts, Ts, color=GRAY, lw=1, ls=":", label="최대 비용 T")
    ax.set_xticks(Ts)
    ax.set_xticklabels([str(t) for t in Ts])
    ax.set_yticks([0.1, 1, 10, 100, 1000, 10000])
    ax.set_yticklabels(["0.1", "1", "10", "100", "1000", "10000"])
    ax.minorticks_off()
    ax.set_xlabel("과제 길이 T (스텝)")
    ax.set_ylabel("전문가 대비 추가 기대 비용")
    ax.set_title("ε = 0.01일 때 비용이 T에 따라 자라는 모양", loc="left", fontsize=12)
    ax.grid(True, which="major", color="#e6e6e6", lw=0.8)
    ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(OUT / "compounding-bound.png", dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2. ACT 시간 앙상블
# ---------------------------------------------------------------------------
T_EP, K_CHUNK, GAIN = 400, 20, 0.6
SIG_MODEL = 0.08          # 질의마다 독립인 모델 오차 (청크의 각 원소)
ACC_FAST, ACC_SLOW = 0.02, 0.002   # 목표물 속도에 섞이는 잡음 (클수록 예측이 빨리 낡는다)


def make_target(rng: np.random.Generator, acc: float) -> np.ndarray:
    v, p = 0.0, 0.0
    ps = []
    for _ in range(T_EP + K_CHUNK + 1):
        v = 0.98 * v + acc * rng.standard_normal()
        p += v
        ps.append(p)
    return np.array(ps)


def policy_chunk(p: np.ndarray, t: int, rng: np.random.Generator) -> np.ndarray:
    """시점 t의 관측(목표물 위치·속도)으로 다음 K_CHUNK개의 목표 위치를 예측한다.

    등속 외삽 + 질의마다 독립인 모델 오차. 실제 정책의 오차 구조를 단순화한 가정이다.
    """
    vel = p[t] - p[t - 1] if t > 0 else 0.0
    i = np.arange(1, K_CHUNK + 1)
    return p[t] + vel * i + SIG_MODEL * rng.standard_normal(K_CHUNK)


def run_episode(mode: str, m: float, seed: int, acc: float, k_exec: int = K_CHUNK) -> dict:
    rng_t = np.random.default_rng(seed)
    rng_m = np.random.default_rng(seed + 10_000)
    p = make_target(rng_t, acc)
    x = p[0]
    buffer: dict[int, list[np.ndarray]] = {}
    xs, acts = [], []
    current = None
    for t in range(T_EP):
        if mode == "ensemble":
            chunk = policy_chunk(p, t, rng_m)
            for i in range(K_CHUNK):
                buffer.setdefault(t + i, []).append(chunk[i])
            preds = np.array(buffer.pop(t))            # 오래된 예측이 앞
            w = np.exp(-m * np.arange(len(preds)))     # w_0 = 가장 오래된 예측
            a = float((w * preds).sum() / w.sum())
        elif mode == "open_chunk":                     # k_exec 스텝마다 질의, 그 사이 개루프
            if t % k_exec == 0:
                current = policy_chunk(p, t, rng_m)
            a = float(current[t % k_exec])
        else:                                          # 매 스텝 새 청크의 첫 행동만 실행
            a = float(policy_chunk(p, t, rng_m)[0])
        x = x + GAIN * (a - x)                         # 위치 제어기의 1차 지연
        xs.append(x)
        acts.append(a)
    xs, acts = np.array(xs), np.array(acts)
    err = xs - p[1 : T_EP + 1]
    jerk = np.diff(acts, n=2)
    return {"rmse": float(np.sqrt(np.mean(err[20:] ** 2))),
            "jerk": float(np.sqrt(np.mean(jerk[20:] ** 2))),
            "x": xs, "a": acts, "p": p[1 : T_EP + 1]}


def exp_ensemble() -> None:
    seeds = range(30)
    ms = [-0.5, -0.2, -0.1, -0.05, 0.0, 0.01, 0.05, 0.1, 0.2, 0.5, 1.0]
    regimes = [("slow", ACC_SLOW, "느리게 변하는 목표물"), ("fast", ACC_FAST, "빠르게 변하는 목표물")]

    def avg(mode: str, acc: float, m: float = 0.0, k_exec: int = K_CHUNK) -> tuple[float, float]:
        rs = [run_episode(mode, m, s, acc, k_exec) for s in seeds]
        return (float(np.mean([r["rmse"] for r in rs])), float(np.mean([r["jerk"] for r in rs])))

    RESULTS["ensemble"] = {"k": K_CHUNK, "episodes": len(list(seeds)), "model_noise_std": SIG_MODEL}
    fig, axes = plt.subplots(2, 2, figsize=(10.5, 7.4))
    xs = np.arange(len(ms))
    for row, (key, acc, title) in enumerate(regimes):
        ens = {m: avg("ensemble", acc, m) for m in ms}
        single = avg("single", acc)
        open20 = avg("open_chunk", acc, k_exec=20)
        RESULTS["ensemble"][key] = {
            "acc_std": acc,
            "m": {str(m): {"rmse": round(v[0], 4), "jerk": round(v[1], 4)} for m, v in ens.items()},
            "single_step_replan": {"rmse": round(single[0], 4), "jerk": round(single[1], 4)},
            "open_chunk_k20": {"rmse": round(open20[0], 4), "jerk": round(open20[1], 4)},
        }
        for col, name in [(0, "추적 오차 RMSE"), (1, "명령 2차 차분 RMS (흔들림)")]:
            ax = axes[row, col]
            ax.plot(xs, [ens[m][col] for m in ms], color=BLUE, lw=2, marker="o", ms=7, label="시간 앙상블 (k=20)")
            ax.axhline(single[col], color=ORANGE, ls="--", lw=1.5, label="매 스텝 첫 행동만 실행")
            ax.axhline(open20[col], color=VIOLET, ls=":", lw=1.8, label="청크 20스텝 개루프")
            ax.axvline(ms.index(0.01), color=GRAY, lw=0.8)
            ax.set_ylim(bottom=0)
            ax.text(ms.index(0.01) + 0.12, ax.get_ylim()[1] * 0.96, "공식 코드 m=0.01", color="#555555",
                    fontsize=9, va="top")
            ax.set_xticks(xs)
            ax.set_xticklabels([str(m) for m in ms], fontsize=9)
            ax.set_title(f"{title} · {name}", loc="left", fontsize=11)
            ax.grid(True, axis="y", color="#e6e6e6", lw=0.8)
            if row == 1:
                ax.set_xlabel("m  (음수: 새 예측에 가중, 양수: 오래된 예측에 가중)")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, frameon=False, fontsize=10, ncol=3, loc="lower center")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(OUT / "act-ensemble-m.png", dpi=160)
    plt.close(fig)

    # 시계열 예시 (빠른 목표물)
    s, acc = 3, ACC_FAST
    r_single = run_episode("single", 0.0, s, acc)
    r_open = run_episode("open_chunk", 0.0, s, acc, 20)
    r_ens = run_episode("ensemble", 0.01, s, acc)
    t0, t1 = 100, 220
    tt = np.arange(t0, t1)
    fig, ax = plt.subplots(figsize=(10, 4.0))
    ax.plot(tt, r_ens["p"][t0:t1], color="#191919", lw=1.2, label="목표물 위치")
    ax.plot(tt, r_single["a"][t0:t1], color=ORANGE, lw=1.0, alpha=0.9, label="매 스텝 첫 행동")
    ax.plot(tt, r_open["a"][t0:t1], color=VIOLET, lw=1.5, label="청크 20스텝 개루프")
    ax.plot(tt, r_ens["a"][t0:t1], color=BLUE, lw=2.0, label="시간 앙상블 m=0.01")
    for b in range(t0, t1, 20):
        ax.axvline(b, color="#eeeeee", lw=0.8, zorder=0)
    ax.set_xlabel("스텝 (세로 회색선: 개루프 방식의 질의 시점)")
    ax.set_ylabel("목표 위치 명령")
    ax.set_title("빠르게 변하는 목표물에서 세 실행 방식의 명령", loc="left", fontsize=12)
    ax.legend(frameon=False, fontsize=9, ncol=4, loc="upper left")
    fig.tight_layout()
    fig.savefig(OUT / "act-ensemble-trace.png", dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 3. Diffusion Policy: 디노이징 단계 수 vs 행동 품질 (정확한 score 사용)
# ---------------------------------------------------------------------------
MU = np.array([[1.0, 0.8], [1.0, -0.8]])   # 위로 회피 / 아래로 회피 (vx, vy)
SIG0 = 0.1
VALID_VY = 0.3                             # |vy| < 0.3 이면 장애물 쪽 = 실패 행동
K_TRAIN = 100


def cosine_alpha_bar(K: int, s: float = 0.008) -> np.ndarray:
    """iDDPM 제곱 코사인 스케줄. 반환: alpha_bar[0..K], alpha_bar[0] = 1."""
    f = lambda t: np.cos((t / K + s) / (1 + s) * np.pi / 2) ** 2
    ab = f(np.arange(K + 1)) / f(0)
    betas = np.clip(1 - ab[1:] / ab[:-1], 0, 0.999)
    return np.concatenate([[1.0], np.cumprod(1 - betas)])


AB = cosine_alpha_bar(K_TRAIN)


def x0_hat(x: np.ndarray, ab: float) -> np.ndarray:
    """정확한 E[x0 | x_k] (Tweedie). 학습이 완벽한 노이즈 예측기와 같다."""
    sa = np.sqrt(ab)
    var = ab * SIG0**2 + (1 - ab)
    logw = np.stack([-((x - sa * mu) ** 2).sum(1) / (2 * var) for mu in MU], 1)
    logw -= logw.max(1, keepdims=True)
    w = np.exp(logw)
    w /= w.sum(1, keepdims=True)
    gain = SIG0**2 * sa / var
    post = np.stack([mu + gain * (x - sa * mu) for mu in MU], 1)   # (n, 2, d)
    return (w[:, :, None] * post).sum(1)


def sample(n: int, steps: int, eta: float, rng: np.random.Generator) -> np.ndarray:
    """DDIM 일반식. eta=1 은 DDPM식 확률적 샘플링, eta=0 은 결정적 DDIM."""
    ts = np.unique(np.linspace(0, K_TRAIN, steps + 1).round().astype(int))[::-1]
    x = rng.standard_normal((n, 2))
    for t, s in zip(ts[:-1], ts[1:]):
        at, as_ = AB[t], AB[s]
        x0 = x0_hat(x, at)
        eps = (x - np.sqrt(at) * x0) / np.sqrt(1 - at)
        sig = eta * np.sqrt((1 - as_) / (1 - at)) * np.sqrt(max(1 - at / as_, 0.0)) if s > 0 else 0.0
        x = np.sqrt(as_) * x0 + np.sqrt(max(1 - as_ - sig**2, 0.0)) * eps + sig * rng.standard_normal(x.shape)
    return x


def exp_diffusion() -> None:
    rng = np.random.default_rng(0)
    steps_list = [1, 2, 3, 5, 10, 20, 50, 100]
    n = 4000
    res = {}
    snaps = {}
    for eta, name in [(1.0, "ddpm"), (0.0, "ddim")]:
        res[name] = {}
        for S in steps_list:
            a = sample(n, S, eta, rng)
            invalid = float(np.mean(np.abs(a[:, 1]) < VALID_VY))
            upper = float(np.mean(a[:, 1] > 0))
            near = a[np.abs(np.abs(a[:, 1]) - 0.8) < 0.5]
            spread = float(np.std(np.abs(near[:, 1]))) if len(near) else float("nan")
            res[name][S] = {"invalid_rate": round(invalid, 4), "upper_rate": round(upper, 3),
                            "vy_std_in_mode": round(spread, 4)}
            if name == "ddpm" and S in (1, 3, 10, 100):
                snaps[S] = a[:600]
    # 학습·추론 모두 1,000단계일 때 모드 내 표준편차가 참값 0.1로 돌아오는지 확인 (이산화 오차 점검)
    global AB
    ab100 = AB
    AB = cosine_alpha_bar(1000)
    k_saved = globals()["K_TRAIN"]
    globals()["K_TRAIN"] = 1000
    a = sample(n, 1000, 1.0, rng)
    near = a[np.abs(np.abs(a[:, 1]) - 0.8) < 0.5]
    std_1000 = round(float(np.std(np.abs(near[:, 1]))), 4)
    AB, globals()["K_TRAIN"] = ab100, k_saved
    RESULTS["diffusion_k1000_ddpm_vy_std_in_mode"] = std_1000
    RESULTS["diffusion"] = {"n_samples": n, "true_vy_std": SIG0, "K_train": K_TRAIN,
                            "results": {k: {str(s): v for s, v in d.items()} for k, d in res.items()},
                            "mse_regression_action": MU.mean(0).tolist()}

    fig = plt.figure(figsize=(11, 4.4))
    gs = fig.add_gridspec(2, 4, width_ratios=[2.2, 1, 1, 0.01], wspace=0.35, hspace=0.45)
    ax = fig.add_subplot(gs[:, 0])
    ax.semilogx(steps_list, [res["ddpm"][S]["invalid_rate"] * 100 for S in steps_list], color=BLUE, lw=2,
                marker="o", ms=7, label="DDPM식 (η=1, 확률적)")
    ax.semilogx(steps_list, [res["ddim"][S]["invalid_rate"] * 100 for S in steps_list], color=ORANGE, lw=2,
                marker="s", ms=7, label="DDIM (η=0, 결정적)")
    ax.set_xticks(steps_list)
    ax.set_xticklabels([str(s) for s in steps_list])
    ax.minorticks_off()
    ax.set_xlabel("추론 디노이징 단계 수 (학습 100단계)")
    ax.set_ylabel("장애물 구간 |vy| < 0.3 에 떨어진 비율 (%)")
    ax.set_title("단계 수와 실패 행동 비율", loc="left", fontsize=12)
    ax.grid(True, axis="y", color="#e6e6e6", lw=0.8)
    ax.legend(frameon=False, fontsize=9)
    for j, S in enumerate((1, 3, 10, 100)):
        a2 = fig.add_subplot(gs[j // 2, 1 + j % 2])
        a2.axhspan(-VALID_VY, VALID_VY, color="#f2f2f2", zorder=0)
        a2.scatter(snaps[S][:, 0], snaps[S][:, 1], s=4, color=BLUE, alpha=0.5, lw=0)
        a2.set_xlim(0.3, 1.7)
        a2.set_ylim(-1.3, 1.3)
        a2.set_title(f"DDPM {S}단계", fontsize=10, loc="left")
        a2.tick_params(labelsize=8)
        if j % 2 == 0:
            a2.set_ylabel("vy", fontsize=9)
        if j // 2 == 1:
            a2.set_xlabel("vx", fontsize=9)
    fig.savefig(OUT / "diffusion-steps.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    exp_compounding()
    exp_ensemble()
    exp_diffusion()
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1))
