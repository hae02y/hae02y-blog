"""처음 만나는 로보틱스 18장 실험: 선형 역진자(LIPM), ZMP 예견 제어, 캡처 포인트.

실행: python experiment.py
의존성: numpy, scipy, matplotlib

1) 카트-테이블 모델 + ZMP 예견 제어(Kajita 2003 방식): 발자국 계획을 따라가는 CoM/ZMP 궤적
2) 예견 구간 길이에 따른 ZMP 추종 오차, 질량 중심 높이 모델 오차의 영향
3) 캡처 포인트 기반 밀기 회복: 밀기 세기 → 필요한 발 디딤 위치와 걸음 수 (시간 영역 시뮬레이션)
4) N걸음 캡처 가능 영역을 위상 평면(x, xdot)에 그려 걸음이 있을 때와 없을 때 비교
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.linalg as sla
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False
np.random.seed(0)

INK = "#1f2937"
ACCENT = "#2563eb"
ACCENT2 = "#dc2626"
GRAY = "#9ca3af"
LIGHT = "#e5e7eb"

G = 9.81
ZC = 0.8          # 질량 중심 높이 [m]
DT = 0.01         # 제어 주기 [s]


# ---------------------------------------------------------------------------
# 1. 카트-테이블 모델과 예견 제어 이득
# ---------------------------------------------------------------------------
def cart_table(dt: float = DT, zc: float = ZC):
    """상태 [x, xdot, xddot], 입력 jerk, 출력 ZMP p = x - zc/g * xddot."""
    A = np.array([[1, dt, dt**2 / 2], [0, 1, dt], [0, 0, 1]])
    B = np.array([[dt**3 / 6], [dt**2 / 2], [dt]])
    C = np.array([[1, 0, -zc / G]])
    return A, B, C


@dataclass
class PreviewGains:
    Gi: float
    Gx: np.ndarray
    Gp: np.ndarray   # Gp[j-1]: j스텝 앞 ZMP 목표에 곱하는 이득


def preview_gains(n_preview: int, Qe: float = 1.0, R: float = 1e-6) -> PreviewGains:
    """적분기를 덧붙인 증강 시스템에 대한 DARE를 풀고 예견 이득을 계산한다."""
    A, B, C = cart_table()
    # 증강 상태 [e_k(누적 ZMP 오차), dx_k]
    At = np.block([[np.eye(1), C @ A], [np.zeros((3, 1)), A]])
    Bt = np.vstack([C @ B, B])
    Qt = np.zeros((4, 4))
    Qt[0, 0] = Qe
    P = sla.solve_discrete_are(At, Bt, Qt, R * np.eye(1))
    S = R + (Bt.T @ P @ Bt).item()
    K = (Bt.T @ P @ At) / S
    Gi = K[0, 0]
    Gx = K[0, 1:]
    Ac = At - Bt @ K
    I1 = np.array([[1.0], [0], [0], [0]])
    X = -Ac.T @ P @ I1
    Gp = np.zeros(max(n_preview, 1))
    if n_preview > 0:
        Gp[0] = -Gi
        for j in range(1, n_preview):
            Gp[j] = (Bt.T @ X).item() / S
            X = Ac.T @ X
    return PreviewGains(Gi, Gx, Gp)


def zmp_reference(step_len=0.3, step_w=0.2, t_step=0.8, n_steps=6, t_init=1.0, t_end=2.0):
    """단일 지지만 있는 단순 발자국 계획. 발 중심에 ZMP 목표를 계단식으로 둔다."""
    feet = [(0.0, 0.0)]  # 처음은 두 발 가운데
    t_switch = [0.0]
    for i in range(n_steps):
        x = step_len * i
        y = step_w / 2 * (1 if i % 2 == 0 else -1)
        feet.append((x, y))
        t_switch.append(t_init + t_step * i)
    feet.append((step_len * (n_steps - 1), 0.0))  # 마지막에 두 발을 모으고 선다
    t_switch.append(t_init + t_step * n_steps)
    T = t_switch[-1] + t_end
    t = np.arange(0, T, DT)
    px = np.zeros_like(t)
    py = np.zeros_like(t)
    for (fx, fy), ts in zip(feet, t_switch):
        px[t >= ts - 1e-9] = fx
        py[t >= ts - 1e-9] = fy
    return t, px, py, feet, t_switch


def run_preview(pref: np.ndarray, n_preview: int, zc_true: float = ZC):
    """한 축(x 또는 y)에 대한 예견 제어 시뮬레이션. 계획 모델은 ZC, 실제 ZMP 계산은 zc_true."""
    A, B, C = cart_table()
    gains = preview_gains(n_preview)
    n = len(pref)
    pad = np.concatenate([pref, np.full(max(n_preview, 1), pref[-1])])
    x = np.zeros(3)
    esum = 0.0
    com = np.zeros(n)
    zmp_model = np.zeros(n)
    zmp_true = np.zeros(n)
    for k in range(n):
        p = (C @ x).item()
        com[k] = x[0]
        zmp_model[k] = p
        zmp_true[k] = x[0] - zc_true / G * x[2]
        esum += p - pref[k]
        u = -gains.Gi * esum - gains.Gx @ x
        if n_preview > 0:
            u -= gains.Gp[:n_preview] @ pad[k + 1:k + 1 + n_preview]
        x = A @ x + B[:, 0] * u
    return com, zmp_model, zmp_true


# ---------------------------------------------------------------------------
# 2. 캡처 포인트와 N걸음 캡처 가능성
# ---------------------------------------------------------------------------
OMEGA = np.sqrt(G / ZC)
R_FOOT = 0.10     # 발바닥 앞뒤 반길이: CoP를 움직일 수 있는 범위 [m]
L_MAX = 0.50      # 한 걸음 최대 보폭 [m]
T_SWING = 0.30    # 밀린 뒤 발이 땅에 닿을 때까지 걸리는 최소 시간 [s]


def capture_thresholds(n_max: int = 6) -> np.ndarray:
    """d_N: 캡처 포인트가 지지 발에서 d_N 이내면 N걸음 안에 멈출 수 있다."""
    d = [R_FOOT]
    e = np.exp(-OMEGA * T_SWING)
    for _ in range(n_max):
        d.append(R_FOOT + (L_MAX + d[-1] - R_FOOT) * e)
    return np.array(d)


def simulate_push(dv: float, max_steps: int = 4, k_dcm: float = 3.0, t_end: float = 4.0):
    """정지 상태에서 순간 속도 dv로 밀렸을 때의 회복 시뮬레이션 (시상면 1차원).

    - 캡처 포인트 xi = x + xdot/omega 가 발바닥 안에 들어오면 DCM 피드백으로 CoP를 놓고 멈춘다.
    - 들어오지 않으면 CoP를 발 앞끝에 두고 버티다가 T_SWING 뒤 발을 xi 위치(보폭 한계로 자름)에 디딘다.
    반환: (걸음 수 또는 -1(넘어짐), 발 디딤 위치 목록, 시간, CoM, 캡처 포인트)
    """
    dt = 0.001
    x, xd = 0.0, dv
    foot = 0.0
    steps = []
    t_since = 0.0
    swinging = False
    ts, xs, xis = [], [], []
    for i in range(int(t_end / dt)):
        xi = x + xd / OMEGA
        rel = xi - foot
        if not swinging and abs(rel) > R_FOOT + 1e-9:
            if len(steps) >= max_steps:
                return -1, steps, np.array(ts), np.array(xs), np.array(xis)
            swinging = True
            t_since = 0.0
        if swinging:
            p = foot + np.sign(rel) * R_FOOT          # 발 끝까지 CoP를 밀어 최대한 버틴다
            t_since += dt
            if t_since >= T_SWING:
                target = xi
                new_foot = foot + np.clip(target - foot, -L_MAX, L_MAX)
                foot = new_foot
                steps.append(foot)
                swinging = False
        else:
            p = xi + (k_dcm / OMEGA) * (xi - foot)     # xi_dot = -k (xi - foot)
            p = np.clip(p, foot - R_FOOT, foot + R_FOOT)
        xdd = OMEGA**2 * (x - p)
        xd += xdd * dt
        x += xd * dt
        ts.append(i * dt)
        xs.append(x)
        xis.append(xi)
        if abs(x - foot) > 1.5:
            return -1, steps, np.array(ts), np.array(xs), np.array(xis)
    ok = abs(x - foot) < 0.01 and abs(xd) < 0.01
    return (len(steps) if ok else -1), steps, np.array(ts), np.array(xs), np.array(xis)


# ---------------------------------------------------------------------------
# 3. 실행과 그림
# ---------------------------------------------------------------------------
def main() -> None:
    # --- 예견 제어 ---------------------------------------------------------
    t, pxr, pyr, feet, t_switch = zmp_reference()
    NP = int(1.6 / DT)
    gains = preview_gains(NP)
    print(f"[예견 이득] Gi={gains.Gi:.2f}, Gx={np.round(gains.Gx, 2)}")
    print(f"  Gp(1)={gains.Gp[0]:.2f}, Gp(0.5s)={gains.Gp[50]:.3f}, Gp(1.0s)={gains.Gp[100]:.4f}, Gp(1.6s)={gains.Gp[-1]:.5f}")
    cx, zx, _ = run_preview(pxr, NP)
    cy, zy, zy_true = run_preview(pyr, NP, zc_true=ZC * 1.1)
    _, _, zx_true = run_preview(pxr, NP, zc_true=ZC * 1.1)
    print(f"[1.6 s 예견] ZMP x RMS 오차={np.sqrt(np.mean((zx - pxr) ** 2)) * 1000:.1f} mm, "
          f"y RMS 오차={np.sqrt(np.mean((zy - pyr) ** 2)) * 1000:.1f} mm")
    print(f"  CoM y 진폭 max|y|={np.max(np.abs(cy)) * 1000:.1f} mm (발 y=±100 mm)")
    # 발 한가운데 단일 지지 구간에서의 실제 ZMP 이탈 (모델 높이 10% 오차)
    mask = np.zeros_like(t, dtype=bool)
    for i in range(1, len(t_switch) - 1):
        mask |= (t > t_switch[i] + 0.1) & (t < t_switch[i + 1] - 0.1)
    dev_model = np.max(np.abs(zy[mask] - pyr[mask])) * 1000
    dev_true = np.max(np.abs(zy_true[mask] - pyr[mask])) * 1000
    dev_true_full = np.max(np.abs(zy_true - pyr)) * 1000
    print(f"[높이 오차 +10%] 단일 지지 중앙부 max|ZMP_y - 목표|: 모델 {dev_model:.1f} mm, 실제 {dev_true:.1f} mm, 전체 구간 실제 {dev_true_full:.1f} mm")

    fig, axes = plt.subplots(3, 1, figsize=(9, 9.5), gridspec_kw={"height_ratios": [1, 1, 1.1]})
    ax = axes[0]
    ax.plot(t, pxr, color=GRAY, lw=1.2, ls="--", label="ZMP 목표")
    ax.plot(t, zx, color=ACCENT2, lw=1.4, label="ZMP (모델)")
    ax.plot(t, cx, color=ACCENT, lw=2.0, label="질량 중심")
    ax.set_ylabel("앞뒤 x [m]")
    ax.legend(loc="upper left", frameon=False)
    ax.set_title("ZMP 예견 제어: 예견 구간 1.6 s, 걸음 주기 0.8 s", loc="left", color=INK)
    ax = axes[1]
    ax.plot(t, pyr, color=GRAY, lw=1.2, ls="--", label="ZMP 목표")
    ax.plot(t, zy, color=ACCENT2, lw=1.4, label="ZMP (모델)")
    ax.plot(t, cy, color=ACCENT, lw=2.0, label="질량 중심")
    ax.set_ylabel("좌우 y [m]")
    ax.set_xlabel("시간 [s]")
    ax = axes[2]
    for fx, fy in feet[1:-1]:
        ax.add_patch(plt.Rectangle((fx - 0.1, fy - 0.05), 0.2, 0.1, fc=LIGHT, ec=GRAY))
    ax.plot(zx, zy, color=ACCENT2, lw=1.2, label="ZMP")
    ax.plot(cx, cy, color=ACCENT, lw=2.0, label="질량 중심")
    ax.set_aspect("equal")
    ax.set_xlabel("x [m]")
    ax.set_ylabel("y [m]")
    ax.set_title("위에서 본 궤적과 발자국 (회색 사각형: 발바닥 20 × 10 cm)", loc="left", color=INK)
    ax.legend(loc="upper left", frameon=False, ncol=2)
    for a in axes:
        a.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig("lipm-preview-tracking.png", dpi=150)
    plt.close(fig)

    # --- 예견 구간 길이 스윕 -----------------------------------------------
    horizons = [0.0, 0.1, 0.2, 0.4, 0.6, 0.8, 1.2, 1.6]
    rms, peak = [], []
    print("[예견 구간 스윕] 구간 s | ZMP y RMS mm | 최대 이탈 mm")
    for h in horizons:
        _, zy_h, _ = run_preview(pyr, int(round(h / DT)))
        r = np.sqrt(np.mean((zy_h - pyr) ** 2)) * 1000
        pk = np.max(np.abs(zy_h - pyr)[mask]) * 1000
        rms.append(r)
        peak.append(pk)
        print(f"  {h:4.1f} | {r:7.1f} | {pk:7.1f}")
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.plot(horizons, rms, "o-", color=ACCENT, lw=2, label="전체 RMS 오차")
    ax.plot(horizons, peak, "s--", color=ACCENT2, lw=1.5, label="단일 지지 중앙부 최대 이탈")
    ax.axhline(50, color=GRAY, lw=1, ls=":")
    ax.text(1.62, 52, "발바닥 반폭 50 mm", ha="right", color=GRAY, fontsize=9)
    ax.set_xlabel("예견 구간 [s]")
    ax.set_ylabel("좌우 ZMP 오차 [mm]")
    ax.set_title("앞을 얼마나 내다봐야 하나: 예견 구간과 ZMP 추종 오차", loc="left", color=INK)
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig("preview-horizon-sweep.png", dpi=150)
    plt.close(fig)

    # --- 캡처 포인트 밀기 회복 ---------------------------------------------
    d = capture_thresholds()
    print(f"[캡처] omega={OMEGA:.3f} 1/s, 시간 상수 1/omega={1 / OMEGA:.3f} s, exp(-omega*Ts)={np.exp(-OMEGA * T_SWING):.3f}")
    print("  N걸음 임계 캡처 포인트 d_N [m] / 밀기 속도 dv_N=omega*d_N [m/s]")
    for n, dn in enumerate(d[:5]):
        print(f"    N={n}: d={dn:.3f}, dv={OMEGA * dn:.3f}")
    d_inf = R_FOOT + (L_MAX * np.exp(-OMEGA * T_SWING)) / (1 - np.exp(-OMEGA * T_SWING))
    print(f"    N=inf: d={d_inf:.3f}, dv={OMEGA * d_inf:.3f}")

    dvs = np.round(np.arange(0.05, 2.01, 0.05), 3)
    outcome, first_step = [], []
    for dv in dvs:
        n, steps, *_ = simulate_push(dv)
        outcome.append(n)
        first_step.append(steps[0] if steps else np.nan)
    outcome = np.array(outcome)
    first_step = np.array(first_step)
    print("  시뮬레이션 결과 (dv: 걸음 수, -1=넘어짐)")
    print("   ", ", ".join(f"{dv:.2f}:{n}" for dv, n in zip(dvs, outcome)))
    for n in range(0, 4):
        sel = dvs[outcome == n]
        if len(sel):
            print(f"    {n}걸음으로 회복한 밀기 범위: {sel.min():.2f} ~ {sel.max():.2f} m/s")
    sel = dvs[outcome == -1]
    if len(sel):
        print(f"    넘어진 밀기 범위(최대 4걸음 허용): {sel.min():.2f} m/s 이상")

    # 해석식: 첫 착지 시점 캡처 포인트 xi(Ts) = r + (dv/omega - r) e^{omega Ts}
    dv_line = np.linspace(0.0, 2.0, 400)
    xi0 = dv_line / OMEGA
    xi_td = np.where(xi0 > R_FOOT, R_FOOT + (xi0 - R_FOOT) * np.exp(OMEGA * T_SWING), np.nan)

    fig, ax = plt.subplots(figsize=(8.6, 4.8))
    ax.plot(dv_line, xi_td, color=ACCENT, lw=2, label="첫 착지 순간의 캡처 포인트 (해석식)")
    colors = {1: ACCENT, 2: "#7c3aed", 3: "#0891b2", 4: "#65a30d", -1: ACCENT2}
    labels_done = set()
    for dv, n, fs in zip(dvs, outcome, first_step):
        if np.isnan(fs):
            continue
        lab = f"시뮬레이션: {n}걸음 회복" if n > 0 else "시뮬레이션: 넘어짐"
        ax.plot(dv, fs, "o", ms=5, color=colors.get(n, INK), label=None if lab in labels_done else lab)
        labels_done.add(lab)
    ax.axhline(L_MAX, color=GRAY, ls="--", lw=1)
    ax.text(0.02, L_MAX + 0.02, f"최대 보폭 {L_MAX:.1f} m", color=GRAY, fontsize=9)
    for n, c in [(0, GRAY), (1, ACCENT), (2, "#7c3aed")]:
        ax.axvline(OMEGA * d[n], color=c, lw=0.8, ls=":")
    ax.text(OMEGA * d[0], 1.05, " 발목만", color=INK, fontsize=9)
    ax.text(OMEGA * d[1], 1.05, " 1걸음 한계", color=INK, fontsize=9)
    ax.text(OMEGA * d[2], 0.95, " 2걸음 한계", color=INK, fontsize=9)
    ax.set_ylim(0, 1.15)
    ax.set_xlim(0, 2.0)
    ax.set_xlabel("밀린 직후 질량 중심 속도 Δv [m/s]")
    ax.set_ylabel("첫 발 디딤 위치 [m]")
    ax.set_title("밀기 세기와 첫 걸음 위치 (z=0.8 m, 발 반길이 0.1 m, 스윙 0.3 s)", loc="left", color=INK)
    ax.legend(frameon=False, loc="lower right", fontsize=9)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig("capture-push-recovery.png", dpi=150)
    plt.close(fig)

    # --- 위상 평면 캡처 영역 -----------------------------------------------
    fig, ax = plt.subplots(figsize=(8.6, 5.0))
    xg = np.linspace(-0.3, 0.3, 2)
    fills = [(d_inf, "#f3f4f6", "무한 걸음"), (d[2], "#dbeafe", "2걸음"), (d[1], "#bfdbfe", "1걸음"), (d[0], "#60a5fa", "걸음 없이")]
    for dn, c, lab in fills:
        ax.fill_between(xg, OMEGA * (-dn - xg), OMEGA * (dn - xg), color=c, label=f"{lab}: |ξ| ≤ {dn:.3f} m")
    ax.plot(xg, -OMEGA * xg, color=INK, lw=1, ls="--", label="안정 고유벡터 ξ = 0")
    ax.set_xlim(-0.3, 0.3)
    ax.set_ylim(-2.2, 2.2)
    ax.set_xlabel("발에 대한 질량 중심 위치 x [m]")
    ax.set_ylabel("질량 중심 속도 ẋ [m/s]")
    ax.set_title("N걸음 캡처 가능 영역: 걸음을 허용하면 띠가 넓어진다", loc="left", color=INK)
    ax.legend(frameon=False, loc="upper right", fontsize=9)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig("capture-region-phase.png", dpi=150)
    plt.close(fig)

    # 보폭·스윙 시간 민감도 (표용)
    print("[민감도] L_max, T_swing → 1걸음 / 무한 걸음 한계 dv [m/s]")
    for L in (0.3, 0.5, 0.7):
        for Ts in (0.2, 0.3, 0.4):
            e = np.exp(-OMEGA * Ts)
            d1 = R_FOOT + L * e
            dinf = R_FOOT + L * e / (1 - e)
            print(f"    L={L:.1f}, Ts={Ts:.1f}: dv1={OMEGA * d1:.2f}, dv_inf={OMEGA * dinf:.2f}")


if __name__ == "__main__":
    main()
