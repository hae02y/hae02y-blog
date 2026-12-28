"""Sim-to-Real 장난감 실험: 1차원 카트 위치 제어.

실제 하드웨어가 아니다. 같은 파이썬 시뮬레이터 안에서
"훈련용 시뮬레이터"와 파라미터·지연이 다른 "가짜 실물"을 만들어 비교한다.

정책: PD 제어기 u = kp * (target - x_obs) - kd * v_obs, |u| <= U_MAX
탐색: 교차 엔트로피 방법(CEM)으로 (log kp, log kd)를 찾는다.
비교: 무작위화 없음 / 적당한 무작위화 / 과도한 무작위화

실행: python experiment.py  (numpy, matplotlib 필요)
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

DT = 0.02          # 제어 주기 50 Hz
T_STEPS = 200      # 4초 에피소드
TARGET = 1.0       # 목표 위치 [m]
U_MAX = 20.0       # 모터가 낼 수 있는 최대 힘 [N]
SUCCESS_TOL = 0.05 # 마지막 1초 동안 목표에서 5 cm 안에 머물면 성공


@dataclass
class Params:
    """배치 차원을 가진 물리 파라미터. 모든 배열의 길이는 환경 수 N이다."""
    mass: np.ndarray        # 카트 질량 [kg]
    viscous: np.ndarray     # 점성 마찰 계수 [N·s/m]
    coulomb: np.ndarray     # 쿨롱 마찰 [N]
    motor_gain: np.ndarray  # 명령 대비 실제 힘 비율
    delay: np.ndarray       # 행동 지연 [제어 스텝, 정수]
    obs_noise: np.ndarray   # 위치 관측 잡음 표준편차 [m]


NOMINAL = dict(mass=1.0, viscous=0.5, coulomb=0.0, motor_gain=1.0, delay=0, obs_noise=0.0)
# "가짜 실물": 더 무겁고, 마찰이 크고, 모터가 약하고, 100 ms 지연과 센서 잡음이 있다.
REAL = dict(mass=1.3, viscous=0.8, coulomb=0.3, motor_gain=0.85, delay=5, obs_noise=0.005)

# 무작위화 범위. (low, high). delay는 정수 범위 [low, high].
RANDOMIZATION = {
    "no_dr": None,
    "moderate_dr": dict(mass=(0.7, 1.6), viscous=(0.3, 1.2), coulomb=(0.0, 0.5),
                        motor_gain=(0.75, 1.1), delay=(0, 6), obs_noise=(0.0, 0.01)),
    "excessive_dr": dict(mass=(0.3, 5.0), viscous=(0.0, 4.0), coulomb=(0.0, 2.0),
                         motor_gain=(0.3, 1.5), delay=(0, 15), obs_noise=(0.0, 0.03)),
}
LABELS = {"no_dr": "무작위화 없음", "moderate_dr": "적당한 무작위화", "excessive_dr": "과도한 무작위화"}


def fixed_params(values: dict, n: int) -> Params:
    return Params(**{k: np.full(n, v, dtype=int if k == "delay" else float) for k, v in values.items()})


def sample_params(ranges: dict | None, n: int, rng: np.random.Generator) -> Params:
    if ranges is None:
        return fixed_params(NOMINAL, n)
    out = {}
    for k, (lo, hi) in ranges.items():
        if k == "delay":
            out[k] = rng.integers(lo, hi + 1, size=n)
        elif k in ("mass", "viscous") and lo > 0:
            out[k] = np.exp(rng.uniform(np.log(lo), np.log(hi), size=n))  # 비율 파라미터는 로그 균등
        else:
            out[k] = rng.uniform(lo, hi, size=n)
    return Params(**out)


def rollout(kp: float, kd: float, p: Params, rng: np.random.Generator, record: bool = False):
    """N개 환경을 한 번에 시뮬레이션한다. 반환: (오차 궤적 |x-target|, 위치 궤적 또는 None)."""
    n = p.mass.shape[0]
    x = np.zeros(n)
    v = np.zeros(n)
    max_delay = int(p.delay.max())
    # 지연 버퍼: 정책이 낸 명령이 delay 스텝 뒤에 모터에 도달한다.
    buf = np.zeros((max_delay + 1, n))
    errs = np.empty((T_STEPS, n))
    xs = np.empty((T_STEPS, n)) if record else None
    idx = np.arange(n)
    for t in range(T_STEPS):
        x_obs = x + rng.normal(0.0, 1.0, n) * p.obs_noise
        v_obs = v + rng.normal(0.0, 1.0, n) * p.obs_noise / DT * 0.2
        u_cmd = np.clip(kp * (TARGET - x_obs) - kd * v_obs, -U_MAX, U_MAX)
        buf = np.roll(buf, 1, axis=0)
        buf[0] = u_cmd
        u = buf[p.delay, idx] * p.motor_gain      # delay 스텝 전에 낸 명령이 지금 모터에 도달
        # 쿨롱 마찰: 움직이는 방향 반대. 거의 정지 상태면 정지 마찰로 처리한다.
        moving = np.abs(v) > 1e-3
        fric = np.where(moving, -p.coulomb * np.sign(v),
                        -np.clip(u, -p.coulomb, p.coulomb))
        a = (u + fric - p.viscous * v) / p.mass
        v = v + a * DT        # 반암시적 오일러
        x = x + v * DT
        x = np.clip(x, -5.0, 5.0)   # 레일 끝. 발산을 유한 값으로 묶는다.
        errs[t] = np.abs(x - TARGET)
        if record:
            xs[t] = x
    return errs, xs


def cost(errs: np.ndarray) -> np.ndarray:
    """환경별 비용 = 평균 절대 오차. 낮을수록 좋다."""
    return errs.mean(axis=0)


def success(errs: np.ndarray) -> np.ndarray:
    last_sec = int(1.0 / DT)
    return (errs[-last_sec:] < SUCCESS_TOL).all(axis=0)


def cem(ranges: dict | None, seed: int, iters: int = 30, pop: int = 40, n_env: int = 48, elite_frac: float = 0.2):
    """CEM으로 PD 이득을 찾는다. 같은 세대의 후보는 같은 환경 표본에서 비교한다."""
    rng = np.random.default_rng(seed)
    mu = np.array([np.log(5.0), np.log(2.0)])
    sigma = np.array([1.0, 1.0])
    n_elite = int(pop * elite_frac)
    history = []
    for _ in range(iters):
        env = sample_params(ranges, n_env, rng)
        cand = mu + sigma * rng.standard_normal((pop, 2))
        cand = np.clip(cand, np.log(0.05), np.log(200.0))
        scores = np.empty(pop)
        for i, (lkp, lkd) in enumerate(cand):
            noise_rng = np.random.default_rng(rng.integers(1 << 31))
            errs, _ = rollout(np.exp(lkp), np.exp(lkd), env, noise_rng)
            scores[i] = cost(errs).mean()
        elite = cand[np.argsort(scores)[:n_elite]]
        mu = elite.mean(axis=0)
        sigma = elite.std(axis=0) + 0.02
        history.append(float(np.sort(scores)[:n_elite].mean()))
    return float(np.exp(mu[0])), float(np.exp(mu[1])), history


def evaluate(kp: float, kd: float, p: Params, seed: int) -> dict:
    errs, _ = rollout(kp, kd, p, np.random.default_rng(seed))
    c = cost(errs)
    return dict(mean_abs_err=float(c.mean()), success_rate=float(success(errs).mean()))


def real_neighborhood(n: int, rng: np.random.Generator) -> Params:
    """'실물'도 하나의 값이 아니다. 실물 주변 ±15% 변동과 지연 4~6스텝."""
    def jit(v):
        return v * rng.uniform(0.85, 1.15, n)
    return Params(mass=jit(REAL["mass"]), viscous=jit(REAL["viscous"]), coulomb=jit(REAL["coulomb"]),
                  motor_gain=jit(REAL["motor_gain"]), delay=rng.integers(4, 7, n),
                  obs_noise=np.full(n, REAL["obs_noise"]))


def settle_time(xs: np.ndarray) -> float | None:
    """목표 ±5 cm 안에 들어와 끝까지 머무는 첫 시각[s]."""
    inside = np.abs(xs - TARGET) < SUCCESS_TOL
    for t in range(len(xs)):
        if inside[t:].all():
            return round(t * DT, 2)
    return None


def main() -> None:
    here = Path(__file__).resolve().parent
    seeds = [0, 1, 2]
    results: dict = {}
    for name, ranges in RANDOMIZATION.items():
        per_seed = []
        for s in seeds:
            kp, kd, hist = cem(ranges, seed=100 + s)
            nominal = evaluate(kp, kd, fixed_params(NOMINAL, 1), seed=7)
            real = evaluate(kp, kd, fixed_params(REAL, 200), seed=8)
            neigh = evaluate(kp, kd, real_neighborhood(500, np.random.default_rng(9)), seed=10)
            per_seed.append(dict(seed=s, kp=kp, kd=kd, nominal=nominal, real=real, real_neighborhood=neigh,
                                 train_curve=hist))
        results[name] = per_seed

    # 요약 표
    print(f"{'설정':<16}{'seed':>5}{'kp':>8}{'kd':>7}{'명목 오차':>10}{'실물 오차':>10}{'실물 성공':>10}{'주변 성공':>10}")
    for name, rows in results.items():
        for r in rows:
            print(f"{name:<16}{r['seed']:>5}{r['kp']:>8.2f}{r['kd']:>7.2f}"
                  f"{r['nominal']['mean_abs_err']:>10.3f}{r['real']['mean_abs_err']:>10.3f}"
                  f"{r['real']['success_rate']:>10.2f}{r['real_neighborhood']['success_rate']:>10.2f}")

    # 대표 정책(seed 0)의 정착 시간
    settle = {}
    for name, rows in results.items():
        kp, kd = rows[0]["kp"], rows[0]["kd"]
        _, xs_nom = rollout(kp, kd, fixed_params(NOMINAL, 1), np.random.default_rng(7), record=True)
        _, xs_real = rollout(kp, kd, fixed_params(REAL, 1), np.random.default_rng(8), record=True)
        settle[name] = dict(nominal=settle_time(xs_nom[:, 0]), real=settle_time(xs_real[:, 0]))
        print(f"정착 시간 {name}: 명목 {settle[name]['nominal']} s / 실물 {settle[name]['real']} s")
    results["_settle_seed0"] = settle

    # 무작위화 폭 스윕: moderate 범위를 명목값 중심으로 scale배 넓힌다.
    sweep = []
    for scale in [0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0]:
        ranges = None if scale == 0 else scaled_ranges(scale)
        kp, kd, _ = cem(ranges, seed=200)
        sweep.append(dict(scale=scale, kp=kp, kd=kd,
                          nominal=evaluate(kp, kd, fixed_params(NOMINAL, 1), seed=7)["mean_abs_err"],
                          real=evaluate(kp, kd, real_neighborhood(500, np.random.default_rng(9)), seed=10)))
        r = sweep[-1]
        print(f"scale {scale:>3}: kp {kp:6.2f} kd {kd:5.2f} 명목 오차 {r['nominal']:.3f} "
              f"실물 주변 오차 {r['real']['mean_abs_err']:.3f} 성공 {r['real']['success_rate']:.2f}")
    results["_sweep"] = sweep

    (here / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
    plot(results, here)


def scaled_ranges(scale: float) -> dict:
    """moderate 범위의 명목값 기준 폭을 scale배로 늘린다(하한은 물리적으로 가능한 값으로 자른다)."""
    base = RANDOMIZATION["moderate_dr"]
    out = {}
    for k, (lo, hi) in base.items():
        c = NOMINAL[k]
        nlo, nhi = c - (c - lo) * scale, c + (hi - c) * scale
        floor = {"mass": 0.2, "viscous": 0.0, "coulomb": 0.0, "motor_gain": 0.2, "delay": 0, "obs_noise": 0.0}[k]
        nlo = max(nlo, floor)
        if k == "delay":
            out[k] = (int(round(nlo)), int(round(nhi)))
        elif k in ("mass", "viscous") and nlo > 0:
            out[k] = (nlo, nhi)
        else:
            out[k] = (nlo, nhi)
    # viscous 하한이 0이 되면 로그 균등 대신 균등 샘플링된다(sample_params 규칙).
    return out


def plot(results: dict, here: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    for fam in ["AppleGothic", "Apple SD Gothic Neo", "NanumGothic", "Noto Sans CJK KR"]:
        if any(fam == f.name for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = fam
            break
    plt.rcParams.update({"axes.unicode_minus": False, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": "#999999", "axes.labelcolor": "#191919", "text.color": "#191919",
                         "xtick.color": "#666666", "ytick.color": "#666666", "font.size": 12})
    colors = {"no_dr": "#257de0", "moderate_dr": "#f47230", "excessive_dr": "#00b894"}
    t = np.arange(T_STEPS) * DT

    # 1) 궤적: 명목 시뮬레이터 vs 가짜 실물
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for ax, (title, vals, seed) in zip(axes, [("훈련용 명목 시뮬레이터", NOMINAL, 7),
                                               ("가짜 실물 (무겁고 · 마찰↑ · 100 ms 지연)", REAL, 8)]):
        ax.axhspan(TARGET - SUCCESS_TOL, TARGET + SUCCESS_TOL, color="#eeeeee", zorder=0)
        for name in ["no_dr", "moderate_dr", "excessive_dr"]:
            kp, kd = results[name][0]["kp"], results[name][0]["kd"]
            _, xs = rollout(kp, kd, fixed_params(vals, 1), np.random.default_rng(seed), record=True)
            ax.plot(t, xs[:, 0], color=colors[name], lw=2, label=LABELS[name])
        ax.set_title(title, fontsize=13)
        ax.set_xlabel("시간 [s]")
        ax.grid(alpha=0.25)
    axes[0].set_ylabel("카트 위치 [m]")
    axes[0].set_ylim(-0.1, 2.0)
    axes[1].legend(frameon=False, loc="upper right")
    fig.tight_layout()
    fig.savefig(here / "trajectories.png", dpi=150)
    plt.close(fig)

    # 2) 세 설정의 명목 오차 vs 실물 주변 성공률 (seed 평균, 점은 개별 seed)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.0))
    names = ["no_dr", "moderate_dr", "excessive_dr"]
    for i, name in enumerate(names):
        rows = results[name]
        nom = [r["nominal"]["mean_abs_err"] for r in rows]
        suc = [r["real_neighborhood"]["success_rate"] for r in rows]
        axes[0].bar(i, np.mean(nom), color=colors[name], width=0.6)
        axes[0].scatter([i] * len(nom), nom, color="#191919", s=12, zorder=3)
        axes[1].bar(i, np.mean(suc), color=colors[name], width=0.6)
        axes[1].scatter([i] * len(suc), suc, color="#191919", s=12, zorder=3)
        axes[0].text(i, max(nom) + 0.003, f"{np.mean(nom):.3f}", ha="center", va="bottom", fontsize=11)
        axes[1].text(i, max(suc) + 0.03, f"{np.mean(suc):.3f}", ha="center", va="bottom", fontsize=11)
    for ax in axes:
        ax.set_xticks(range(3), [LABELS[n] for n in names])
        ax.grid(axis="y", alpha=0.25)
    axes[0].set_title("명목 시뮬레이터 평균 오차 (낮을수록 좋음)", fontsize=13)
    axes[0].set_ylim(0, 0.125)
    axes[0].set_ylabel("평균 |x - 목표| [m]")
    axes[1].set_title("실물 주변 500개 환경 성공률", fontsize=13)
    axes[1].set_ylim(0, 1.15)
    fig.tight_layout()
    fig.savefig(here / "tradeoff-bars.png", dpi=150)
    plt.close(fig)

    # 3) 무작위화 폭 스윕
    sweep = results["_sweep"]
    sc = [s["scale"] for s in sweep]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.0))
    axes[0].plot(sc, [s["nominal"] for s in sweep], marker="o", color="#257de0", lw=2, label="명목 시뮬레이터")
    axes[0].plot(sc, [s["real"]["mean_abs_err"] for s in sweep], marker="o", color="#f47230", lw=2,
                 label="실물 주변 환경")
    axes[0].set_xlabel("무작위화 폭 (적당한 범위 = 1)")
    axes[0].set_ylabel("평균 |x - 목표| [m]")
    axes[0].set_title("평균 오차", fontsize=13)
    axes[0].legend(frameon=False)
    axes[1].plot(sc, [s["real"]["success_rate"] for s in sweep], marker="o", color="#f47230", lw=2)
    axes[1].set_xlabel("무작위화 폭 (적당한 범위 = 1)")
    axes[1].set_title("실물 주변 환경 성공률", fontsize=13)
    axes[1].set_ylim(0, 1.05)
    for ax in axes:
        ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(here / "randomization-sweep.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
