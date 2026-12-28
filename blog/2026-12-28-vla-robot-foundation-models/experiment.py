"""VLA 행동 표현 장난감 실험 (로봇 실험이 아님).

1) 연속 7-DoF 행동을 차원별 N개 구간(bin)으로 이산화했다가 복원하고 오차를 잰다.
   - 구간 범위: min-max vs 학습 데이터 1~99 분위수(OpenVLA 방식)
2) 추론 지연이 있을 때 한 스텝씩 예측하는 정책과 청크로 예측하는 정책의
   추종 오차와 반응 지연을 비교한다.

실행: python experiment.py  (numpy, matplotlib 필요)
"""
from __future__ import annotations

import os

import numpy as np

SEED = 0
HZ = 50                 # 제어 주기 50 Hz (dt = 20 ms)
DT = 1.0 / HZ
OUT_DIR = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------------------
# 1. 합성 행동 데이터: 6차원 엔드이펙터 델타 + 1차원 그리퍼
# ---------------------------------------------------------------------------
def make_episode(rng: np.random.Generator, steps: int = 250) -> tuple[np.ndarray, np.ndarray]:
    """부드러운 궤적의 스텝별 변화량(델타)을 행동으로 쓴다. 0.5% 스텝에 이상치 스파이크."""
    t = np.arange(steps + 1) * DT
    pos = np.zeros((steps + 1, 6))
    for d in range(6):
        for _ in range(3):
            amp = rng.uniform(0.02, 0.10)
            freq = rng.uniform(0.1, 1.0)
            phase = rng.uniform(0, 2 * np.pi)
            pos[:, d] += amp * np.sin(2 * np.pi * freq * t + phase)
    delta = np.diff(pos, axis=0)                       # (steps, 6)
    outlier = rng.random(steps) < 0.005
    delta[outlier] *= rng.uniform(5, 10, size=(outlier.sum(), 1))
    close_at = rng.integers(steps // 4, steps // 2)
    open_at = rng.integers(3 * steps // 4, steps)
    grip = np.zeros((steps, 1))
    grip[close_at:open_at] = 1.0
    return np.concatenate([delta, grip], axis=1), outlier


def discretize(x: np.ndarray, lo: np.ndarray, hi: np.ndarray, bins: int) -> np.ndarray:
    """[lo, hi]를 균등 분할해 정수 토큰(0..bins-1)으로 바꾼다. 범위 밖은 잘린다."""
    u = (np.clip(x, lo, hi) - lo) / (hi - lo)
    return np.minimum((u * bins).astype(int), bins - 1)


def undiscretize(tok: np.ndarray, lo: np.ndarray, hi: np.ndarray, bins: int) -> np.ndarray:
    """토큰을 구간 중앙값으로 되돌린다."""
    return lo + (tok + 0.5) / bins * (hi - lo)


def experiment_bins(rng: np.random.Generator) -> dict:
    eps = [make_episode(rng) for _ in range(200)]
    train = np.concatenate([e[0] for e in eps[:150]])
    test_eps = eps[150:]
    test = np.concatenate([e[0] for e in test_eps])
    test_out = np.concatenate([e[1] for e in test_eps])
    cont = slice(0, 6)
    std = train[:, cont].std(axis=0)

    bounds = {
        "min-max": (train[:, cont].min(axis=0), train[:, cont].max(axis=0)),
        "1~99 분위수": (np.quantile(train[:, cont], 0.01, axis=0), np.quantile(train[:, cont], 0.99, axis=0)),
    }
    bin_list = [8, 16, 32, 64, 128, 256, 512, 1024]
    result: dict = {"bins": bin_list, "rmse": {}, "outlier_err": {}, "drift": {}}
    for name, (lo, hi) in bounds.items():
        rmse_list, out_list = [], []
        for b in bin_list:
            rec = undiscretize(discretize(test[:, cont], lo, hi, b), lo, hi, b)
            err = (rec - test[:, cont]) / std            # 표준편차 단위 오차
            rmse_list.append(float(np.sqrt(np.mean(err[~test_out] ** 2))))
            out_list.append(float(np.mean(np.abs(err[test_out]))))
        result["rmse"][name] = rmse_list
        result["outlier_err"][name] = out_list
        # 256 bin에서 델타를 누적했을 때 에피소드 끝 위치 오차(개루프 적분, 이상치 포함)
        drifts = []
        for a, _ in test_eps:
            rec = undiscretize(discretize(a[:, cont], lo, hi, 256), lo, hi, 256)
            drifts.append(np.abs(np.cumsum(rec - a[:, cont], axis=0)[-1]).mean())
        result["drift"][name] = float(np.mean(drifts))
    result["range_ratio"] = float(np.mean(
        (bounds["min-max"][1] - bounds["min-max"][0]) / (bounds["1~99 분위수"][1] - bounds["1~99 분위수"][0])
    ))
    result["mean_abs_pos"] = float(np.mean([np.abs(np.cumsum(a[:, cont], axis=0)).mean() for a, _ in test_eps]))
    # 그리퍼(0/1)는 2개 구간만 있어도 무손실
    g = test[:, 6:]
    g_rec = undiscretize(discretize(g, np.zeros(1), np.ones(1), 256), np.zeros(1), np.ones(1), 256)
    result["gripper_max_err"] = float(np.abs(np.round(g_rec) - g).max())
    return result


# ---------------------------------------------------------------------------
# 2. 단일 스텝 vs 청크: 추론 지연이 있는 50 Hz 제어 루프
# ---------------------------------------------------------------------------
def target_fn(rng: np.random.Generator, steps: int) -> tuple[np.ndarray, np.ndarray, int]:
    """목표 위치 = 부드러운 성분 + 임의 시점의 계단형 이동(물체를 옮긴 상황)."""
    t = np.arange(steps) * DT
    smooth = np.zeros(steps)
    for _ in range(3):
        smooth += rng.uniform(0.05, 0.15) * np.sin(2 * np.pi * rng.uniform(0.2, 1.5) * t + rng.uniform(0, 6.3))
    jump_at = int(rng.integers(2 * HZ, 4 * HZ))
    jump = np.zeros(steps)
    jump[jump_at:] = 0.2
    return smooth, jump, jump_at


NOISE_0 = 0.01      # 모든 예측 행동에 붙는 독립 오차
NOISE_WALK = 0.003  # 먼 미래를 예측할수록 쌓이는 오차(틱당 랜덤워크 표준편차)


def prediction_noise(seed: int, t0: int, length: int) -> np.ndarray:
    """관측 시점 t0에서 만든 예측의 오차. 멀리 내다볼수록 커진다고 가정한다."""
    r = np.random.default_rng((seed, t0))
    return r.normal(0, NOISE_0, length) + np.cumsum(r.normal(0, NOISE_WALK, length))


def run_policy(smooth: np.ndarray, jump: np.ndarray, latency: int, mode: str,
               horizon: int = 50, execute: int = 25, seed: int = 0) -> tuple[np.ndarray, list[int]]:
    """정책은 관측 시점의 목표를 알고 부드러운 성분을 미래까지 외삽하지만(오차 포함),
    아직 일어나지 않은 계단 이동은 모른다. 관측 후 latency 틱 뒤에 행동이 도착한다.
    반환: 50 Hz 명령 배열, 새 결과로 교체된 틱 목록."""
    steps = len(smooth)
    cmd = np.full(steps, np.nan)
    switches: list[int] = []
    if mode == "step":
        # 관측 t0 → t0+latency에 '현재 목표' 1개 도착 → 다음 결과가 올 때까지 유지
        t0 = 0
        while t0 < steps:
            ready = t0 + latency
            value = smooth[t0] + jump[t0] + prediction_noise(seed, t0, 1)[0]
            cmd[ready:ready + latency] = value
            switches.append(ready)
            t0 = ready                               # 결과가 오면 곧바로 다음 추론
    else:
        # 관측 t0 → t0+latency에 H개 행동 청크 도착. 실행 중 다음 추론을 미리 시작해
        # execute 틱마다 새 청크로 교체한다(지난 시점의 행동은 건너뜀).
        if latency + execute > horizon:
            raise ValueError("지연 + 실행 길이가 청크 길이를 넘으면 명령이 비는 구간이 생긴다")
        t0 = 0
        while t0 < steps:
            seg = smooth[t0:t0 + horizon]
            chunk = seg + jump[t0] + prediction_noise(seed, t0, len(seg))
            ready = t0 + latency
            switches.append(ready)
            for k in range(execute):
                idx = ready + k
                if idx < steps and latency + k < len(chunk):
                    cmd[idx] = chunk[latency + k]
            t0 += execute
    return cmd, switches


def experiment_chunk(rng: np.random.Generator, latency_ms: int = 160, n: int = 300) -> dict:
    latency = latency_ms // int(DT * 1000)
    steps = 6 * HZ
    configs = [("한 스텝씩", "step", None)] + [(f"청크 H=50, {e}개 실행", "chunk", e) for e in (8, 10, 25, 40)]
    if latency > 8:
        raise ValueError("지연이 8틱보다 길면 execute=8 청크 사이에 빈 구간이 생긴다")
    out = {}
    for label, mode, e in configs:
        rmse, react, calls, seam = [], [], [], []
        for ep in range(n):
            s, j, jt = target_fn(rng, steps)
            no_jump = np.zeros_like(j)
            if mode == "step":
                c, sw = run_policy(s, j, latency, "step", seed=ep)
                c0, _ = run_policy(s, no_jump, latency, "step", seed=ep)
                calls.append(HZ / latency)
            else:
                c, sw = run_policy(s, j, latency, "chunk", 50, e, seed=ep)
                c0, _ = run_policy(s, no_jump, latency, "chunk", 50, e, seed=ep)
                calls.append(HZ / e)
            truth = s + j
            ok = ~np.isnan(c)
            ok[:2 * latency + 50] = False            # 시작 구간 제외
            mask = ok.copy()
            mask[jt:jt + 60] = False                 # 계단 직후 1.2초는 반응 지연으로 따로 측정
            rmse.append(np.sqrt(np.mean((c[mask] - truth[mask]) ** 2)))
            # 같은 에피소드를 계단 없이 돌린 명령과 비교해, 이동이 명령에 반영된 첫 시점을 찾는다
            reached = np.where(np.nan_to_num(c[jt:] - c0[jt:]) > 0.18)[0]   # 이동량 0.2의 90%
            react.append(reached[0] * DT * 1000 if len(reached) else np.nan)
            # 교체 시점의 명령 점프 크기(계단 이동 구간 제외)
            sw_ok = [t for t in sw if 0 < t < steps and ok[t] and ok[t - 1] and mask[t]]
            seam.append(np.mean([abs(c[t] - c[t - 1]) for t in sw_ok]))
        out[label] = {
            "seam": float(np.mean(seam)),
            "rmse": float(np.mean(rmse)),
            "react_mean_ms": float(np.nanmean(react)),
            "react_max_ms": float(np.nanmax(react)),
            "calls_per_s": float(np.mean(calls)),
        }
    return out


# ---------------------------------------------------------------------------
# 그래프
# ---------------------------------------------------------------------------
def plot(bins_res: dict, chunk_res: dict, latency_ms: int) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    for f in ("/System/Library/Fonts/AppleSDGothicNeo.ttc",):
        if os.path.exists(f):
            font_manager.fontManager.addfont(f)
            plt.rcParams["font.family"] = font_manager.FontProperties(fname=f).get_name()
    plt.rcParams.update({"axes.unicode_minus": False, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.edgecolor": "#999999",
                         "axes.labelcolor": "#191919", "xtick.color": "#666666",
                         "ytick.color": "#666666", "font.size": 12})
    blue, orange, ink, sub = "#257de0", "#f47230", "#191919", "#666666"

    # 그림 1: bin 수 vs 복원 오차
    fig, ax = plt.subplots(figsize=(8, 4.8), dpi=150)
    b = bins_res["bins"]
    for name, color in (("min-max", orange), ("1~99 분위수", blue)):
        ax.plot(b, bins_res["rmse"][name], color=color, lw=2, marker="o", ms=6)
        ax.annotate(name, (b[-1], bins_res["rmse"][name][-1]), xytext=(8, 0),
                    textcoords="offset points", va="center", color=ink)
    ax.set_xscale("log", base=2)
    ax.set_yscale("log")
    ax.set_xticks(b)
    ax.set_xticklabels([str(x) for x in b])
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
    ax.yaxis.set_major_locator(FixedLocator([0.01, 0.03, 0.1, 0.3, 1.0]))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax.axvline(256, color="#bbbbbb", lw=1, ls="--")
    ax.text(256, ax.get_ylim()[1], " RT-1·RT-2·OpenVLA: 256", va="top", color=sub, fontsize=10)
    ax.set_xlabel("차원별 구간(bin) 수")
    ax.set_ylabel("복원 RMSE (표준편차 단위)")
    ax.set_title("이산화 구간 수와 복원 오차 · 합성 데이터, 이상치 제외 스텝", loc="left", color=ink, fontsize=13)
    ax.grid(True, which="major", color="#eeeeee")
    ax.set_xlim(6, 2400)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT_DIR, "bins-rmse.png"))
    plt.close(fig)

    # 그림 2: 청크 실행 길이 vs 반응 지연 / 추종 오차 (두 개의 패널, 축은 각자 하나)
    labels = list(chunk_res.keys())
    short = ["한 스텝씩"] + ["청크 · " + l.split(", ")[1].replace("개 실행", "스텝 실행") for l in labels[1:]]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.4), dpi=150)
    colors = [orange] + [blue] * (len(labels) - 1)
    for ax, key, title, fmt in (
        (axes[0], "rmse", "평상시 추종 RMSE (낮을수록 좋음)", "{:.3f}"),
        (axes[1], "react_mean_ms", "물체 이동 후 반응 지연 평균 (ms)", "{:.0f}"),
    ):
        vals = [chunk_res[l][key] for l in labels]
        y = np.arange(len(labels))[::-1]
        ax.barh(y, vals, color=colors, height=0.6)
        for yi, v in zip(y, vals):
            ax.text(v, yi, " " + fmt.format(v), va="center", color=ink, fontsize=11)
        ax.set_yticks(y)
        ax.set_yticklabels(short)
        ax.set_title(title, loc="left", color=ink, fontsize=12)
        ax.set_xlim(0, max(vals) * 1.25)
        ax.grid(True, axis="x", color="#eeeeee")
        ax.set_axisbelow(True)
    fig.suptitle(f"추론 지연 {latency_ms} ms, 50 Hz 제어 · 장난감 시뮬레이션", x=0.01, ha="left", color=ink, fontsize=13)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT_DIR, "chunk-tradeoff.png"))
    plt.close(fig)


def main() -> None:
    rng = np.random.default_rng(SEED)
    bins_res = experiment_bins(rng)
    print("== 1. 이산화 복원 오차 (표준편차 단위, 이상치 제외 스텝 RMSE) ==")
    print("bins      " + "  ".join(f"{b:>7d}" for b in bins_res["bins"]))
    for name in bins_res["rmse"]:
        print(f"{name:<9s} " + "  ".join(f"{v:7.4f}" for v in bins_res["rmse"][name]))
    print("-- 이상치 스텝 평균 절대 오차 --")
    for name in bins_res["outlier_err"]:
        print(f"{name:<9s} " + "  ".join(f"{v:7.4f}" for v in bins_res["outlier_err"][name]))
    print(f"min-max 범위 / 분위수 범위 평균 배율: {bins_res['range_ratio']:.2f}")
    print(f"256 bin, 델타 누적 끝점 오차: " + ", ".join(f"{k}={v:.5f}" for k, v in bins_res["drift"].items()))
    print(f"(참고) 위치 절댓값 평균: {bins_res['mean_abs_pos']:.4f}")
    print(f"그리퍼 최대 오차(반올림 후): {bins_res['gripper_max_err']:.1f}")

    latency_ms = 160
    chunk_res = experiment_chunk(rng, latency_ms)
    print(f"\n== 2. 단일 스텝 vs 청크 (지연 {latency_ms} ms, 50 Hz, 300 에피소드) ==")
    for label, r in chunk_res.items():
        print(f"{label:<22s} RMSE={r['rmse']:.4f}  교체 시 점프={r['seam']:.4f}  반응 평균={r['react_mean_ms']:.0f}ms "
              f"최대={r['react_max_ms']:.0f}ms  모델 호출={r['calls_per_s']:.2f}/s")
    plot(bins_res, chunk_res, latency_ms)
    print("\n그래프 저장: bins-rmse.png, chunk-tradeoff.png")


if __name__ == "__main__":
    main()
