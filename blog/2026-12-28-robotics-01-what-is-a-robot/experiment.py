"""처음 만나는 로보틱스 1장 실험.

1. Grübler-Kutzbach 공식으로 여러 기구의 자유도를 계산한다.
2. 1자유도 관절을 PD로 제어하면서 제어 주기와 센서 지연을 바꿔 본다.
3. 지연이 매 주기 흔들리는 지터와 주기 누락이 추종 오차에 주는 영향을 본다.
4. 이 컴퓨터에서 Python 1 kHz 루프의 실제 주기 흔들림을 잰다 (실행 환경마다 다름).

실행: python experiment.py  (numpy, scipy, matplotlib 필요)
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.optimize import brentq

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

OUT = Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# 1. 자유도 계산기
# ---------------------------------------------------------------------------


@dataclass
class Mechanism:
    name: str
    m: int  # 평면 3, 공간 6
    n_links: int  # 바닥(ground) 포함 링크 수
    joint_freedoms: list[int]  # 관절마다 허용하는 자유도
    true_dof: int | None = None  # 실제 자유도가 공식과 다를 때만 기입


def gruebler(mech: Mechanism) -> int:
    j = len(mech.joint_freedoms)
    return mech.m * (mech.n_links - 1 - j) + sum(mech.joint_freedoms)


MECHANISMS = [
    Mechanism("평면 4절 링크", 3, 4, [1, 1, 1, 1]),
    Mechanism("슬라이더-크랭크", 3, 4, [1, 1, 1, 1]),
    Mechanism("평면 5절 링크", 3, 5, [1] * 5),
    Mechanism("평면 3링크 직렬 팔", 3, 4, [1, 1, 1]),
    Mechanism("6축 직렬 팔 (회전 6개)", 6, 7, [1] * 6),
    Mechanism("스튜어트 플랫폼 (6-UPS)", 6, 14, [2] * 6 + [1] * 6 + [3] * 6),
    # 평행사변형 4절 링크 가운데에 같은 길이 링크를 하나 더 건 경우: 공식은 0, 실제는 1
    Mechanism("평행사변형 + 중복 링크", 3, 5, [1] * 6, true_dof=1),
    # 공간 4절 링크를 회전 관절 4개로 만들면 공식은 음수지만 축이 평행하면 1
    Mechanism("평행 축 4R을 공간 공식으로", 6, 4, [1] * 4, true_dof=1),
]


def run_dof() -> None:
    print("== 1. Grübler-Kutzbach 자유도 ==")
    for mech in MECHANISMS:
        dof = gruebler(mech)
        note = "" if mech.true_dof is None else f"  (실제 {mech.true_dof}, 공식 실패)"
        print(
            f"{mech.name:28s} m={mech.m} N={mech.n_links:2d} "
            f"J={len(mech.joint_freedoms):2d} sum(f)={sum(mech.joint_freedoms):2d} -> {dof:3d}{note}"
        )


# ---------------------------------------------------------------------------
# 2. 1자유도 관절 + 디지털 PD 제어
# ---------------------------------------------------------------------------

J_INERTIA = 0.01  # kg m^2
B_VISC = 0.05  # N m s/rad
KP = 100.0
KD = 2.0
TAU_MAX = 20.0  # 토크 포화 N m
STEP = 0.2  # 계단 목표 rad
DT_PLANT = 1e-4  # 물리 적분 간격 (10 kHz)


def simulate(
    rate_hz: float,
    latency_s: float,
    t_end: float = 2.0,
    ref=lambda t: STEP,
    ref_dot=lambda t: 0.0,
    jitter_std_s: float = 0.0,
    miss_prob: float = 0.0,
    seed: int = 0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """연속 플랜트를 10 kHz로 적분하고, 제어기는 rate_hz로만 깨어난다.

    제어기는 latency_s만큼 지난 과거 상태(q, qdot)를 읽고, 계산한 토크를 다음
    주기까지 그대로 유지한다(영차 유지). jitter_std_s는 매 주기 지연에 더하는
    잡음, miss_prob는 이번 주기를 통째로 놓쳐 이전 토크를 유지할 확률이다.
    """
    rng = np.random.default_rng(seed)
    n = int(round(t_end / DT_PLANT))
    period_steps = int(round(1.0 / rate_hz / DT_PLANT))
    t = np.arange(n) * DT_PLANT
    q = np.zeros(n)
    qd = np.zeros(n)
    tau_log = np.zeros(n)
    tau = 0.0
    for k in range(n - 1):
        if k % period_steps == 0 and rng.random() >= miss_prob:
            lat = latency_s + (rng.normal(0.0, jitter_std_s) if jitter_std_s > 0 else 0.0)
            lat = max(lat, 0.0)
            idx = max(k - int(round(lat / DT_PLANT)), 0)
            e = ref(t[k]) - q[idx]
            tau = float(np.clip(KP * e + KD * (ref_dot(t[k]) - qd[idx]), -TAU_MAX, TAU_MAX))
        tau_log[k] = tau
        # 반암시적 오일러: 속도 먼저, 위치는 새 속도로
        qdd = (tau - B_VISC * qd[k]) / J_INERTIA
        qd[k + 1] = qd[k] + qdd * DT_PLANT
        q[k + 1] = q[k] + qd[k + 1] * DT_PLANT
    return t, q, tau_log


def tail_oscillation(q: np.ndarray, t: np.ndarray, target: float = STEP) -> float:
    """마지막 0.5초 동안 목표 대비 최대 편차. 안정이면 0에 가깝다."""
    mask = t > t[-1] - 0.5
    return float(np.max(np.abs(q[mask] - target)))


def overshoot(q: np.ndarray, target: float = STEP) -> float:
    return float(max(np.max(q) - target, 0.0) / target * 100)


def loop_tf(w: float) -> complex:
    s = 1j * w
    return (KP + KD * s) / (J_INERTIA * s**2 + B_VISC * s)


def analytic_margins() -> tuple[float, float, float]:
    """지연이 없을 때의 교차 주파수, 위상 여유, 지연 여유."""
    wc = brentq(lambda w: abs(loop_tf(w)) - 1.0, 1.0, 1e4)
    pm = np.pi + np.angle(loop_tf(wc))
    return wc, pm, pm / wc


def run_loop_rate() -> None:
    print("\n== 2. 제어 주기와 센서 지연 ==")
    wc, pm, dm = analytic_margins()
    print(
        f"연속 PD 루프: 교차 주파수 {wc:.1f} rad/s, 위상 여유 {np.degrees(pm):.1f} deg, "
        f"지연 여유 {dm * 1e3:.1f} ms"
    )

    # (a) 계단 응답
    cases = [
        (1000, 0.000, "1 kHz, 지연 0 ms"),
        (1000, 0.004, "1 kHz, 지연 4 ms"),
        (200, 0.000, "200 Hz, 지연 0 ms"),
        (100, 0.000, "100 Hz, 지연 0 ms"),
        (200, 0.005, "200 Hz, 지연 5 ms"),
    ]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    colors = ["#1f2937", "#6b7280", "#2563eb", "#93c5fd", "#dc2626"]
    for (rate, lat, label), c in zip(cases, colors):
        t, q, _ = simulate(rate, lat, t_end=1.0)
        print(
            f"{label:18s}: 오버슈트 {overshoot(q):6.1f} %, "
            f"마지막 0.5 s 최대 편차 {tail_oscillation(q, t):.4f} rad"
        )
        ax.plot(t, q, color=c, lw=1.6, label=label)
    ax.axhline(STEP, color="#9ca3af", lw=0.8, ls="--")
    ax.set_xlabel("시간 (s)")
    ax.set_ylabel("관절 각도 (rad)")
    ax.set_title("같은 PD 게인, 다른 제어 주기와 센서 지연에서의 계단 응답")
    ax.set_ylim(-0.1, 0.5)
    ax.legend(loc="upper right", fontsize=9, frameon=False)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "loop-rate-step-response.png", dpi=150)
    plt.close(fig)

    # (b) 임계 지연: 시뮬레이션 vs 해석 근사(지연 여유 - T/2)
    rates = [2000, 1000, 500, 250, 200, 150, 100]
    sim_crit = []
    pred_crit = []
    print("\n주기별 임계 센서 지연 (시뮬레이션 / 해석 근사 dm - T/2):")
    for r in rates:
        c = critical_latency_sim(r)
        p = dm - 0.5 / r
        sim_crit.append(c)
        pred_crit.append(p)
        print(f"  {r:5d} Hz: 시뮬 {c * 1e3:6.2f} ms, 근사 {p * 1e3:6.2f} ms")
    fig, ax = plt.subplots(figsize=(8, 4.2))
    periods_ms = [1000 / r for r in rates]
    ax.plot(periods_ms, np.array(sim_crit) * 1e3, "o-", color="#1f2937", label="시뮬레이션 임계 지연")
    ax.plot(periods_ms, np.array(pred_crit) * 1e3, "s--", color="#2563eb", label="근사: 지연 여유 - T/2")
    ax.set_xlabel("제어 주기 T (ms)")
    ax.set_ylabel("버틸 수 있는 센서 지연 (ms)")
    ax.set_title("제어 주기가 길어질수록 허용되는 센서 지연이 줄어든다")
    ax.grid(alpha=0.3)
    ax.legend(frameon=False)
    ax.set_ylim(bottom=0)
    fig.tight_layout()
    fig.savefig(OUT / "loop-critical-latency.png", dpi=150)
    plt.close(fig)


def critical_latency_sim(rate_hz: float) -> float:
    """꼬리 진동이 0.02 rad(목표의 10%)를 넘기 시작하는 센서 지연을 이분법으로 찾는다."""
    lo, hi = 0.0, 0.02
    for _ in range(14):
        mid = 0.5 * (lo + hi)
        t, q, _ = simulate(rate_hz, mid, t_end=3.0)
        if tail_oscillation(q, t) > 0.02:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


# ---------------------------------------------------------------------------
# 3. 지터와 주기 누락
# ---------------------------------------------------------------------------


def sine_ref(t: float) -> float:
    return 0.2 * np.sin(2 * np.pi * 2.0 * t)


def sine_ref_dot(t: float) -> float:
    return 0.2 * 2 * np.pi * 2.0 * np.cos(2 * np.pi * 2.0 * t)


def tracking_rms(rate: float, lat: float, jitter: float, miss: float, seeds: int = 10) -> float:
    vals = []
    for s in range(seeds):
        t, q, _ = simulate(
            rate, lat, t_end=2.0, ref=sine_ref, ref_dot=sine_ref_dot,
            jitter_std_s=jitter, miss_prob=miss, seed=s,
        )
        r = 0.2 * np.sin(2 * np.pi * 2.0 * t)
        mask = t > 0.5
        vals.append(np.sqrt(np.mean((q[mask] - r[mask]) ** 2)))
    return float(np.mean(vals))


def run_jitter() -> None:
    print("\n== 3. 지터와 주기 누락 (500 Hz, 2 Hz 사인 추종, 시드 10개 평균) ==")
    jitters_ms = [0, 0.5, 1, 1.5, 2, 3]
    misses = [0.0, 0.05, 0.1, 0.2, 0.3, 0.5]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.8), sharey=True)
    for lat, color in [(0.002, "#1f2937"), (0.004, "#dc2626")]:
        rms_j = [tracking_rms(500, lat, j / 1e3, 0.0) for j in jitters_ms]
        rms_m = [tracking_rms(500, lat, 0.0, p) for p in misses]
        for j, v in zip(jitters_ms, rms_j):
            print(f"  평균 지연 {lat * 1e3:.0f} ms, 지터 표준편차 {j} ms: RMS 오차 {v * 1e3:.2f} mrad")
        for p, v in zip(misses, rms_m):
            print(f"  평균 지연 {lat * 1e3:.0f} ms, 주기 누락 확률 {p:.2f}: RMS 오차 {v * 1e3:.2f} mrad")
        label = f"평균 지연 {lat * 1e3:.0f} ms"
        axes[0].plot(jitters_ms, np.array(rms_j) * 1e3, "o-", color=color, label=label)
        axes[1].plot(np.array(misses) * 100, np.array(rms_m) * 1e3, "o-", color=color, label=label)
    axes[0].set_xlabel("지연 지터 표준편차 (ms)")
    axes[0].set_ylabel("추종 RMS 오차 (mrad)")
    axes[0].set_title("지연이 매 주기 흔들릴 때")
    axes[1].set_xlabel("주기 누락 확률 (%)")
    axes[1].set_title("제어 주기를 놓칠 때")
    for ax in axes:
        ax.grid(alpha=0.3)
        ax.legend(frameon=False, fontsize=9)
    fig.suptitle("500 Hz 루프, 2 Hz 사인 추종 (진폭 0.2 rad), 시드 10개 평균")
    fig.tight_layout()
    fig.savefig(OUT / "loop-jitter.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 4. 실제 Python 루프 주기 측정 (결과는 실행 환경마다 다르다)
# ---------------------------------------------------------------------------


def measure_loop(mode: str, period: float = 1e-3, n: int = 2000) -> np.ndarray:
    stamps = np.empty(n)
    next_t = time.perf_counter()
    for i in range(n):
        if mode == "relative":
            time.sleep(period)  # 매번 '지금부터 1 ms' 쉰다: 오차가 누적된다
        elif mode == "absolute":
            next_t += period
            dt = next_t - time.perf_counter()
            if dt > 0:
                time.sleep(dt)  # 절대 마감 시각까지 쉰다: 드리프트가 없다
        elif mode == "busy":
            next_t += period
            while time.perf_counter() < next_t:  # CPU를 태우며 기다린다
                pass
        stamps[i] = time.perf_counter()
    return np.diff(stamps)


def run_timing() -> None:
    print("\n== 4. 이 컴퓨터의 1 kHz Python 루프 주기 (환경 의존) ==")
    labels = {"relative": "sleep(1 ms) 반복", "absolute": "절대 마감 시각 sleep", "busy": "바쁜 대기"}
    fig, ax = plt.subplots(figsize=(8, 4.0))
    colors = {"relative": "#dc2626", "absolute": "#2563eb", "busy": "#1f2937"}
    for mode in ["relative", "absolute", "busy"]:
        d = measure_loop(mode) * 1e3
        total = d.sum()
        print(
            f"  {labels[mode]:16s}: 평균 {d.mean():.3f} ms, p50 {np.percentile(d, 50):.3f}, "
            f"p99 {np.percentile(d, 99):.3f}, 최대 {d.max():.3f} ms, 2000주기 총 {total:.0f} ms"
        )
        ax.hist(np.clip(d, 0, 3), bins=120, range=(0, 3), histtype="step", lw=1.5, color=colors[mode], label=labels[mode])
    ax.set_yscale("log")
    ax.set_xlabel("실제 주기 (ms, 3 ms 이상은 3에 모음)")
    ax.set_ylabel("횟수 (로그)")
    ax.set_title("목표 1 ms 루프의 실제 주기 분포 (macOS, 일반 Python)")
    ax.legend(frameon=False)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "loop-timing-histogram.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    run_dof()
    run_loop_rate()
    run_jitter()
    run_timing()
