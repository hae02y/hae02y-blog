"""처음 만나는 로보틱스 17장 실험: 접촉이 많은 조작의 세 장면.

실제 하드웨어가 아니다. numpy로 만든 장난감 모델 세 개다.

실험 1 (페그 인 홀, 2D):
  - 회전 없는 사각 페그(폭 d)가 45도 모따기가 있는 구멍(폭 D)에 들어간다.
  - 손목은 x, z 방향 임피던스 제어(6장)로 목표점을 따라간다. 접촉은 벌점(penalty) 스프링과
    정규화된 쿨롱 마찰로 계산한다.
  - 비교: 강성 제어, 순응(compliant) 제어, 순응 제어 + 접촉 후 좌우 탐색.
  - 실패 조건: 접촉력이 F_MAX를 넘으면(재밍·과부하로 보고 정지), 또는 시간 안에 못 들어가면.
  - 모따기 위에서 미끄러지는 데 필요한 힘의 해석식과 강성 스윕 결과를 비교한다.

실험 2 (광도 입체법, GelSight식):
  - 합성 높이맵(구 압입 + 작은 돌기)을 세 방향 조명의 램버트 반사로 렌더링한다.
  - 픽셀마다 3x3 선형 방정식으로 법선을 풀고, 기울기를 포아송 방정식(DST)으로 적분한다.
  - 잡음 크기와 조명 고도각에 따른 오차, 그림자 영역의 오차를 본다.

실험 3 (미끄러짐 감지):
  - 반무한 탄성체(포아송비 0) 위 헤르츠 접촉에 접선 하중이 늘어날 때의
    Cattaneo-Mindlin 해로 표면 변위(마커 변위)를 만든다. 고착 반경 c/a = (1 - Q/(mu P))^(1/3).
  - 감지기: (a) F/T 기반 Q/P 임계값(명목 마찰계수 가정), (b) 마커 변위 엔트로피(GelSight 식 5),
    (c) 주변부/중심부 변위 비.
  - 마찰계수가 미지일 때 각 감지기가 어느 하중 비율에서 경보를 내는지 비교한다.

실행: python experiment.py  (numpy, scipy, matplotlib 필요. 시드 고정)
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.fft import dstn, idstn

OUT = Path(__file__).resolve().parent
plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False
RESULTS: dict = {}

# ---------------------------------------------------------------------------
# 실험 1: 2D 페그 인 홀
# ---------------------------------------------------------------------------
PEG_D = 10.0e-3        # 페그 폭 [m]
HOLE_D = 10.4e-3       # 구멍 폭 [m]  -> 틈새 0.4 mm, 한쪽 0.2 mm
CHAMFER = 1.5e-3       # 45도 모따기 폭 [m]
MASS = 0.3             # 손목+페그 유효 질량 [kg]
K_ENV = 2.0e5          # 접촉 벌점 강성 [N/m]
C_ENV = 2 * np.sqrt(K_ENV * MASS) * 0.3
F_MAX = 40.0           # 허용 접촉력 [N]
DT = 2.0e-4
T_END = 6.0
V_DOWN = 10e-3         # 하강 속도 [m/s]
Z0 = 3e-3              # 시작 높이 [m]
Z_GOAL = -12e-3        # 최종 목표 깊이 [m]
Z_SUCCESS = -10e-3     # 이 깊이를 지나면 성공

CONTROLLERS = {
    "stiff": dict(kx=2.0e4, kz=2.0e4, search=False, label="강성 제어 (2×10⁴ N/m)"),
    "compliant": dict(kx=200.0, kz=800.0, search=False, label="순응 제어 (x 200 N/m)"),
    "search": dict(kx=200.0, kz=800.0, search=True, label="순응 제어 + 탐색"),
}


def surface_h(u: np.ndarray) -> np.ndarray:
    """구멍 중심이 0인 표면 높이. 구멍 안은 -inf."""
    a = HOLE_D / 2
    b = a + CHAMFER
    au = np.abs(u)
    h = np.zeros_like(u)
    ch = (au >= a) & (au < b)
    h[ch] = -(b - au[ch])
    h[au < a] = -np.inf
    return h


def corner_force(u, z, vx, vz, mu):
    """페그 바닥 모서리 하나(x=u, 높이 z)의 접촉력 (fx, fz)와 법선력 크기."""
    a = HOLE_D / 2
    b = a + CHAMFER
    h = surface_h(u)
    pen_v = h - z                                   # 수직 침투
    au = np.abs(u)
    on_ch = (au >= a) & (au < b)
    sgn = np.sign(u)
    # 법선: 평면 (0,1), 모따기 (-sgn,1)/sqrt2
    nx = np.where(on_ch, -sgn / np.sqrt(2), 0.0)
    nz = np.where(on_ch, 1 / np.sqrt(2), 1.0)
    pen_n = np.where(on_ch, pen_v / np.sqrt(2), pen_v)
    # 모따기 아래로 내려간 모서리는 모따기가 아니라 구멍 벽과 닿는다 (wall_force가 처리)
    active = np.isfinite(pen_n) & (pen_n > 0) & ~(on_ch & (z < -CHAMFER))
    pen_n = np.where(active, pen_n, 0.0)
    vn = vx * nx + vz * nz
    fn = np.where(active, np.maximum(K_ENV * pen_n - C_ENV * vn, 0.0), 0.0)
    tx, tz = nz, -nx                                # 접선
    vt = vx * tx + vz * tz
    ft = -mu * fn * np.tanh(vt / 1e-3)
    return fn * nx + ft * tx, fn * nz + ft * tz, fn


def wall_force(edge_x, side, z, vx, vz, mu):
    """페그 옆면과 구멍 벽 (z < -CHAMFER 일 때). side=+1 오른쪽 벽, -1 왼쪽 벽."""
    a = HOLE_D / 2
    pen = side * edge_x - a
    active = (z < -CHAMFER) & (pen > 0)
    pen = np.where(active, pen, 0.0)
    vn = -side * vx
    fn = np.where(active, np.maximum(K_ENV * pen - C_ENV * vn, 0.0), 0.0)
    fz = -mu * fn * np.tanh(vz / 1e-3)
    return -side * fn, fz, fn


def run_peg(ctrl: dict, e0: np.ndarray, mu: np.ndarray, record: int | None = None):
    """n개 시도를 한 번에 적분. e0: 목표점의 수평 오차(구멍 중심 기준)."""
    n = e0.size
    kx, kz = ctrl["kx"], ctrl["kz"]
    dx, dz = 2 * np.sqrt(kx * MASS), 2 * np.sqrt(kz * MASS)
    x = e0.copy()
    z = np.full(n, Z0)
    vx = np.zeros(n)
    vz = np.zeros(n)
    xd = e0.copy()
    status = np.zeros(n, dtype=int)   # 0 진행, 1 성공, 2 과부하, 3 시간 초과
    peak = np.zeros(n)
    stuck_t = np.zeros(n)
    searching = np.zeros(n, dtype=bool)
    found = np.zeros(n, dtype=bool)
    s_t = np.zeros(n)
    t_done = np.full(n, np.nan)
    trace = []
    steps = int(T_END / DT)
    for k in range(steps):
        t = k * DT
        zd = np.maximum(Z0 - V_DOWN * t, Z_GOAL)
        if ctrl["search"]:
            # 탐색 중에는 0.8 N 정도로만 누르며 좌우로 넓혀 간다 (마찰로 인한 지연을 줄이기 위해)
            zd = np.where(searching & ~found, -1e-3, zd)
            s_t = np.where(searching & ~found, s_t + DT, s_t)
            amp = 1.5e-3 * s_t
            xd = np.where(searching & ~found, e0 + amp * np.sin(2 * np.pi * 1.0 * s_t), xd)
        fx = np.zeros(n)
        fz = np.zeros(n)
        fn_tot = np.zeros(n)
        for edge in (x - PEG_D / 2, x + PEG_D / 2):
            cx, cz, cn = corner_force(edge, z, vx, vz, mu)
            fx += cx; fz += cz; fn_tot += cn
        for edge, side in ((x + PEG_D / 2, 1), (x - PEG_D / 2, -1)):
            wx, wz, wn = wall_force(edge, side, z, vx, vz, mu)
            fx += wx; fz += wz; fn_tot += wn
        ux = kx * (xd - x) - dx * vx
        uz = kz * (zd - z) - dz * vz
        alive = status == 0
        ax = (ux + fx) / MASS
        az = (uz + fz) / MASS
        vx = np.where(alive, vx + ax * DT, vx)
        vz = np.where(alive, vz + az * DT, vz)
        x = np.where(alive, x + vx * DT, x)
        z = np.where(alive, z + vz * DT, z)
        peak = np.where(alive, np.maximum(peak, fn_tot), peak)
        # 접촉 판정과 탐색 시작 (손목 F/T가 측정하는 수직 접촉력 사용)
        if ctrl["search"]:
            on_top = (fz > 3.0) & (z > -0.5e-3) & alive
            stuck_t = np.where(on_top, stuck_t + DT, 0.0)
            searching |= stuck_t > 0.1
            newly = searching & ~found & (z < -0.5e-3)  # 표면보다 0.5 mm 아래로 떨어지면 구멍을 찾은 것
            xd = np.where(newly, x, xd)
            found |= newly
        over = alive & (fn_tot > F_MAX)
        status[over] = 2
        succ = alive & (z < Z_SUCCESS)
        status[succ] = 1
        t_done[succ | over] = t
        if record is not None and k % 25 == 0 and (alive[record] or succ[record] or over[record]):
            trace.append((t, x[record].copy(), z[record].copy(), fn_tot[record].copy()))
    status[status == 0] = 3
    return status, peak, t_done, trace


def chamfer_kx_limit(delta, mu):
    """모따기에서 수평으로 delta만큼 밀려나려면 필요한 수직력 <= F_MAX 조건의 kx 상한."""
    return F_MAX * (1 - mu) / ((1 + mu) * delta)


def experiment_peg():
    rng = np.random.default_rng(17)
    errs = np.arange(0.0, 6.01e-3, 0.25e-3)
    trials = 40
    E = np.repeat(errs, trials)
    sign = rng.choice([-1.0, 1.0], E.size)
    jitter = rng.normal(0.0, 0.15e-3, E.size)
    e0 = sign * np.abs(E + jitter)
    mu = rng.uniform(0.2, 0.6, E.size)
    res = {}
    for name, ctrl in CONTROLLERS.items():
        status, peak, tdone, _ = run_peg(ctrl, e0, mu)
        st = status.reshape(errs.size, trials)
        res[name] = dict(
            success=(st == 1).mean(axis=1).tolist(),
            overload=(st == 2).mean(axis=1).tolist(),
            timeout=(st == 3).mean(axis=1).tolist(),
            peak_median=np.median(peak.reshape(errs.size, trials), axis=1).tolist(),
            t_median_success=[float(np.nanmedian(np.where(r == 1, t, np.nan))) if (r == 1).any() else None
                              for r, t in zip(st, tdone.reshape(errs.size, trials))],
        )
        print(f"[peg] {name:10s} success by error(mm):",
              " ".join(f"{e*1e3:.2f}:{s:.2f}" for e, s in zip(errs, res[name]["success"])))
    # 강성 스윕: 오차 1.0 mm 고정
    kxs = np.array([100, 300, 1000, 3000, 6000, 1e4, 1.5e4, 2e4, 3e4, 5e4])
    sweep = []
    rng2 = np.random.default_rng(171)
    for kx in kxs:
        n = 60
        e = rng2.choice([-1, 1], n) * 1.0e-3
        m = rng2.uniform(0.2, 0.6, n)
        st, _, _, _ = run_peg(dict(kx=float(kx), kz=float(kx) if kx > 800 else 800.0, search=False), e, m)
        sweep.append(float((st == 1).mean()))
    # 해석식: delta = 1.0 - 0.2 = 0.8 mm, mu 분포 평균 위 성공 확률
    delta = 1.0e-3 - (HOLE_D - PEG_D) / 2
    mus = np.linspace(0.2, 0.6, 2001)
    pred = [float((chamfer_kx_limit(delta, mus) >= kx).mean()) for kx in kxs]
    print("[peg] kx sweep at e=1.0mm:", dict(zip(kxs.tolist(), sweep)))
    print("[peg] analytic success prob:", dict(zip(kxs.tolist(), pred)))
    print(f"[peg] kx limit at delta=0.8mm: mu=0.2 -> {chamfer_kx_limit(delta, 0.2):.0f}, "
          f"mu=0.6 -> {chamfer_kx_limit(delta, 0.6):.0f} N/m")
    RESULTS["peg"] = dict(errors_mm=(errs * 1e3).tolist(), **res, kx_sweep=kxs.tolist(),
                          kx_success=sweep, kx_pred=pred,
                          kx_limit_mu02=chamfer_kx_limit(delta, 0.2),
                          kx_limit_mu06=chamfer_kx_limit(delta, 0.6))

    # 한 시도의 궤적 (e = 1.0 mm, mu = 0.4)
    traces = {}
    for name, ctrl in CONTROLLERS.items():
        st, pk, td, tr = run_peg(ctrl, np.array([1.0e-3]), np.array([0.4]), record=0)
        traces[name] = (st[0], tr)
        print(f"[peg] trace e=1.0mm mu=0.4 {name}: status={st[0]} peak={pk[0]:.1f}N t={td[0]:.3f}")
    traces_far = {}
    for name in ("compliant", "search"):
        st, pk, td, tr = run_peg(CONTROLLERS[name], np.array([3.0e-3]), np.array([0.4]), record=0)
        traces_far[name] = (st[0], tr)
        print(f"[peg] trace e=3.0mm mu=0.4 {name}: status={st[0]} peak={pk[0]:.1f}N t={td[0]:.3f}")

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    ax = axes[0]
    colors = {"stiff": "#c0392b", "compliant": "#2471a3", "search": "#1e8449"}
    for name, ctrl in CONTROLLERS.items():
        ax.plot(errs * 1e3, res[name]["success"], "o-", ms=3.5, color=colors[name], label=ctrl["label"])
    ax.axvline((HOLE_D - PEG_D) / 2 * 1e3, color="gray", ls=":", lw=1)
    ax.axvline(((HOLE_D - PEG_D) / 2 + CHAMFER) * 1e3, color="gray", ls="--", lw=1)
    ax.text(0.22, 0.05, "틈새", fontsize=9, color="gray")
    ax.text(1.75, 0.05, "모따기 끝", fontsize=9, color="gray")
    ax.set_xlabel("수평 위치 오차 [mm]")
    ax.set_ylabel("삽입 성공률")
    ax.set_title("위치 오차에 따른 성공률 (시도 40회/점)")
    ax.set_ylim(-0.03, 1.03)
    ax.legend(fontsize=9, loc="center right")
    ax.grid(alpha=0.3)
    ax = axes[1]
    ax.semilogx(kxs, sweep, "o-", color="#2471a3", label="시뮬레이션 (60회/점)")
    ax.semilogx(kxs, pred, "--", color="#7f8c8d", label="해석식 $K_x \\leq F_{max}(1-\\mu)/((1+\\mu)\\Delta)$")
    ax.set_xlabel("수평 강성 $K_x$ [N/m]")
    ax.set_ylabel("삽입 성공률")
    ax.set_title("오차 1.0 mm에서 수평 강성의 영향")
    ax.set_ylim(-0.03, 1.03)
    ax.legend(fontsize=9)
    ax.grid(alpha=0.3, which="both")
    fig.tight_layout()
    fig.savefig(OUT / "peg-success-vs-error.png", dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.0))
    names = {"stiff": "강성", "compliant": "순응", "search": "순응+탐색"}
    stat_name = {1: "성공", 2: "과부하", 3: "시간 초과"}
    for name, (st, tr) in traces.items():
        t = np.array([r[0] for r in tr]); xs = np.array([r[1] for r in tr]); zs = np.array([r[2] for r in tr])
        f = np.array([r[3] for r in tr])
        axes[0].plot(xs * 1e3, zs * 1e3, color=colors[name], label=f"{names[name]} e=1.0 mm ({stat_name[int(st)]})")
        axes[1].plot(t, f, color=colors[name], label=f"{names[name]} e=1.0 mm")
    for name, (st, tr) in traces_far.items():
        t = np.array([r[0] for r in tr]); xs = np.array([r[1] for r in tr]); zs = np.array([r[2] for r in tr])
        f = np.array([r[3] for r in tr])
        axes[0].plot(xs * 1e3, zs * 1e3, color=colors[name], ls="--", lw=1,
                     label=f"{names[name]} e=3.0 mm ({stat_name[int(st)]})")
        axes[1].plot(t, f, color=colors[name], ls="--", lw=1, label=f"{names[name]} e=3.0 mm")
    # 구멍 단면 (페그 중심 좌표계에서 보이도록 모서리 궤적 대신 중심 궤적 + 허용 영역)
    a = HOLE_D / 2 * 1e3; b = a + CHAMFER * 1e3; w = CHAMFER * 1e3
    cx = (HOLE_D - PEG_D) / 2 * 1e3
    axes[0].fill_between([-cx, cx], [-12, -12], [-w, -w], color="#d5f5e3", alpha=0.6)
    axes[0].plot([-cx - w, -cx, -cx], [0, -w, -12], color="k", lw=0.8)
    axes[0].plot([cx + w, cx, cx], [0, -w, -12], color="k", lw=0.8)
    axes[0].set_xlabel("페그 중심 x [mm]")
    axes[0].set_ylabel("페그 바닥 z [mm]")
    axes[0].set_title("페그 중심 궤적 (선: 중심이 갈 수 있는 경계)")
    axes[0].legend(fontsize=7.5, loc="lower left")
    axes[0].set_xlim(-6.5, 6.5)
    axes[0].grid(alpha=0.3)
    axes[1].axhline(F_MAX, color="k", ls=":", lw=1)
    axes[1].text(0.05, F_MAX + 1, "허용 접촉력 40 N", fontsize=9)
    axes[1].set_xlabel("시간 [s]")
    axes[1].set_ylabel("접촉 법선력 합 [N]")
    axes[1].set_title("접촉력")
    axes[1].set_ylim(0, 48)
    axes[1].legend(fontsize=8, loc="upper right")
    axes[1].grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "peg-trajectories.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 실험 2: 광도 입체법
# ---------------------------------------------------------------------------
N_PIX = 160
PIX = 0.1e-3  # 0.1 mm / 픽셀 -> 16 mm 시야


def make_height():
    y, x = np.mgrid[0:N_PIX, 0:N_PIX]
    x = (x - N_PIX / 2 + 0.5) * PIX
    y = (y - N_PIX / 2 + 0.5) * PIX
    R = 4.0e-3          # 구 반지름
    depth = 1.0e-3      # 압입 깊이
    r2 = (x + 2.5e-3) ** 2 + (y + 1.0e-3) ** 2
    cap = np.sqrt(np.maximum(R ** 2 - r2, 0)) - (R - depth)
    f = np.maximum(cap, 0)
    # 작은 원통 돌기 세 개 (나사 머리 같은 형상, 가장자리는 부드럽게)
    for (cx, cy, rr, hh) in [(3.0e-3, 2.5e-3, 1.2e-3, 0.3e-3), (3.5e-3, -3.0e-3, 0.8e-3, 0.25e-3),
                             (-3.0e-3, 4.0e-3, 0.6e-3, 0.2e-3)]:
        d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2)
        f += hh / (1 + np.exp((d - rr) / 0.12e-3))
    return f


def gradients(f):
    fy, fx = np.gradient(f, PIX)
    return fx, fy


def lights(elev_deg):
    el = np.deg2rad(elev_deg)
    az = np.deg2rad([0, 120, 240])
    return np.stack([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.full(3, np.sin(el))], axis=1)


def render(fx, fy, L, rng, sigma):
    n = np.stack([-fx, -fy, np.ones_like(fx)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    I = np.einsum("hwc,kc->hwk", n, L)
    shadow = I < 0
    I = np.maximum(I, 0) + rng.normal(0, sigma, I.shape)
    return I, shadow.any(axis=-1)


def solve_normals(I, L):
    Linv = np.linalg.inv(L)
    g = np.einsum("ck,hwk->hwc", Linv, I)   # rho * n
    nz = np.where(np.abs(g[..., 2]) < 1e-6, 1e-6, g[..., 2])
    p = -g[..., 0] / nz
    q = -g[..., 1] / nz
    return p, q, g / np.linalg.norm(g, axis=-1, keepdims=True)


def poisson_integrate(p, q):
    """del^2 f = dp/dx + dq/dy, 경계 f = 0 (DST-I)."""
    py = np.gradient(p, PIX, axis=1)
    qy = np.gradient(q, PIX, axis=0)
    rhs = py + qy
    inner = rhs[1:-1, 1:-1]
    m, n = inner.shape
    S = dstn(inner, type=1)
    i = np.arange(1, m + 1)[:, None]
    j = np.arange(1, n + 1)[None, :]
    denom = (2 * np.cos(np.pi * i / (m + 1)) - 2) + (2 * np.cos(np.pi * j / (n + 1)) - 2)
    F = S / denom * PIX ** 2
    f = np.zeros_like(p)
    f[1:-1, 1:-1] = idstn(F, type=1)
    return f


def ang_err(nhat, fx, fy):
    n = np.stack([-fx, -fy, np.ones_like(fx)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    c = np.clip((n * nhat).sum(-1), -1, 1)
    return np.degrees(np.arccos(c))


def experiment_photometric():
    rng = np.random.default_rng(1700)
    f = make_height()
    fx, fy = gradients(f)
    max_slope = np.degrees(np.arctan(np.hypot(fx, fy).max()))
    print(f"[ps] height max {f.max()*1e3:.3f} mm, max slope {max_slope:.1f} deg")
    rows = []
    for elev in (30, 45, 60):
        L = lights(elev)
        for sigma in (0.0, 0.005, 0.01, 0.02, 0.05):
            I, shadow = render(fx, fy, L, rng, sigma)
            p, q, nhat = solve_normals(I, L)
            frec = poisson_integrate(p, q)
            rmse = float(np.sqrt(np.mean((frec - f) ** 2)))
            ae = ang_err(nhat, fx, fy)
            rows.append(dict(elev=elev, sigma=sigma, rmse_um=rmse * 1e6,
                             ang_mean=float(ae.mean()), ang_shadow=float(ae[shadow].mean()) if shadow.any() else None,
                             ang_lit=float(ae[~shadow].mean()), shadow_frac=float(shadow.mean()),
                             peak_err_um=float((frec.max() - f.max()) * 1e6)))
            print(f"[ps] elev={elev} sigma={sigma:.3f} RMSE={rmse*1e6:6.1f} um "
                  f"ang(mean)={ae.mean():5.2f} deg lit={ae[~shadow].mean():5.2f} "
                  f"shadow={(ae[shadow].mean() if shadow.any() else float('nan')):5.2f} "
                  f"shadow_frac={shadow.mean()*100:.2f}%")
    RESULTS["photometric"] = dict(max_slope_deg=float(max_slope), height_max_mm=float(f.max() * 1e3), rows=rows)

    # 그림: elev 30, sigma 0.01
    L = lights(30)
    I, shadow = render(fx, fy, L, np.random.default_rng(1701), 0.01)
    p, q, nhat = solve_normals(I, L)
    frec = poisson_integrate(p, q)
    fig, axes = plt.subplots(1, 4, figsize=(14, 3.7))
    ext = [-8, 8, -8, 8]
    im = axes[0].imshow(f * 1e3, cmap="viridis", extent=ext, origin="lower")
    axes[0].set_title("참 높이맵 [mm]")
    fig.colorbar(im, ax=axes[0], fraction=0.046)
    axes[1].imshow(np.clip(I / I.max(), 0, 1), extent=ext, origin="lower")
    axes[1].set_title("세 방향 조명 RGB 영상 (고도 30°)")
    im = axes[2].imshow(frec * 1e3, cmap="viridis", extent=ext, origin="lower")
    axes[2].set_title("법선 → 포아송 적분 복원 [mm]")
    fig.colorbar(im, ax=axes[2], fraction=0.046)
    im = axes[3].imshow((frec - f) * 1e3, cmap="RdBu_r", extent=ext, origin="lower", vmin=-0.08, vmax=0.08)
    axes[3].contour(np.linspace(-8, 8, N_PIX), np.linspace(-8, 8, N_PIX), shadow.astype(float), levels=[0.5],
                    colors="k", linewidths=0.6)
    axes[3].set_title("복원 오차 [mm] (검은 선: 그림자)")
    fig.colorbar(im, ax=axes[3], fraction=0.046)
    for a in axes:
        a.set_xlabel("x [mm]")
    axes[0].set_ylabel("y [mm]")
    fig.tight_layout()
    fig.savefig(OUT / "photometric-stereo.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 실험 3: 미끄러짐 감지
# ---------------------------------------------------------------------------
A_C = 4.0e-3        # 접촉 반경 [m]
MARKER = 1.1e-3     # 마커 간격 [m]
NOISE = 0.01e-3     # 마커 추적 잡음 [m]
FPS = 60.0
RATE = 0.5          # Q/P 증가율 [1/s]
MU_NOM = 0.5        # F/T 감지기가 가정하는 명목 마찰계수


def h_disp(r, a):
    """포아송비 0 반무한체에서 헤르츠형 분포 하중의 표면 변위 형상 함수 (a^2 단위)."""
    out = np.empty_like(r)
    inside = r <= a
    out[inside] = 2 * a ** 2 - r[inside] ** 2
    ro = r[~inside]
    out[~inside] = (2 / np.pi) * ((2 * a ** 2 - ro ** 2) * np.arcsin(a / ro) + a * np.sqrt(ro ** 2 - a ** 2))
    return out


def marker_disp(r, s, mu):
    """하중 비율 s = Q/(mu P)에서의 접선 변위 [m]. 최대(전체 미끄러짐) 중심 변위 = 0.4 mm * mu."""
    s = min(s, 1.0)
    c = A_C * (1 - s) ** (1 / 3)
    scale = 0.4e-3 * mu / (2 * A_C ** 2)
    hc = h_disp(r, c) if c > 1e-9 else np.zeros_like(r)
    return scale * (h_disp(r, A_C) - hc)


def marker_grid():
    g = np.arange(-10e-3, 10e-3 + 1e-9, MARKER)
    X, Y = np.meshgrid(g, g)
    return np.hypot(X, Y).ravel()


def entropy(u):
    bins = np.arange(0, 0.6e-3, 0.02e-3)
    hist, _ = np.histogram(u, bins=bins)
    p = hist / max(hist.sum(), 1)
    p = p[p > 0]
    return float(-(p * np.log(p)).sum())


def trial_signals(mu, rng):
    r = marker_grid()
    in_c = r < A_C
    t_slip = mu / RATE
    t = np.arange(0, t_slip + 0.5, 1 / FPS)
    qp, ent, ratio, s_arr = [], [], [], []
    for tk in t:
        s = min(RATE * tk / mu, 1.0)
        u = marker_disp(r, s, mu)
        ux = u + rng.normal(0, NOISE, r.size)
        uy = rng.normal(0, NOISE, r.size)
        mag = np.hypot(ux, uy)[in_c]
        rc = r[in_c]
        center = mag[rc < 0.4 * A_C].mean()
        peri = mag[rc > 0.7 * A_C].mean()
        qp.append(min(RATE * tk, mu * 1.0) + rng.normal(0, 0.005))
        ent.append(entropy(mag))
        ratio.append(peri / center if center > 0.05e-3 else 1.0)
        s_arr.append(s)
    return t, np.array(qp), np.array(ent), np.array(ratio), np.array(s_arr), t_slip


def first_alarm(t, sig, thr, above=True):
    idx = np.where(sig > thr)[0] if above else np.where(sig < thr)[0]
    return t[idx[0]] if idx.size else np.nan


def experiment_slip():
    rng = np.random.default_rng(1717)
    # 보정: 낮은 하중(s < 0.3) 구간에서 신호 분포로 임계값을 정한다 (mu는 0.3~1.0 무작위)
    cal_ent, cal_ratio = [], []
    for _ in range(30):
        mu = rng.uniform(0.3, 1.0)
        t, qp, ent, ratio, s, ts = trial_signals(mu, rng)
        cal_ent.append(ent[s < 0.3]); cal_ratio.append(ratio[s < 0.3])
    cal_ent = np.concatenate(cal_ent); cal_ratio = np.concatenate(cal_ratio)
    thr_ent = float(np.quantile(cal_ent, 0.995)) + 0.05
    thr_ratio = float(np.quantile(cal_ratio, 0.005)) - 0.02
    thr_qp = 0.8 * MU_NOM
    print(f"[slip] thresholds: entropy>{thr_ent:.3f}, ratio<{thr_ratio:.3f}, Q/P>{thr_qp:.2f}")

    # 반지름별 변위 프로파일
    rr = np.linspace(0, 8e-3, 400)
    prof = {s: marker_disp(rr, s, 0.5) for s in (0.2, 0.5, 0.8, 0.95, 1.0)}
    ratio_curve = []
    s_grid = np.linspace(0, 1, 101)
    rg = marker_grid(); inc = rg < A_C; rc = rg[inc]
    for s in s_grid:
        u = marker_disp(rg, s, 0.5)[inc]
        ratio_curve.append(u[rc > 0.7 * A_C].mean() / max(u[rc < 0.4 * A_C].mean(), 1e-12) if s > 0 else 1.0)
    ratio_curve = np.array(ratio_curve)
    print("[slip] noise-free ratio at s=0.5,0.8,0.9,1.0:",
          [round(float(np.interp(v, s_grid, ratio_curve)), 3) for v in (0.5, 0.8, 0.9, 1.0)])

    # 평가
    mus = rng.uniform(0.3, 1.0, 200)
    out = {"qp": [], "ent": [], "ratio": []}
    example = None
    for i, mu in enumerate(mus):
        t, qp, ent, ratio, s, ts = trial_signals(mu, rng)
        for key, sig, thr, above in (("qp", qp, thr_qp, True), ("ent", ent, thr_ent, True),
                                     ("ratio", ratio, thr_ratio, False)):
            ta = first_alarm(t, sig, thr, above)
            s_alarm = min(RATE * ta / mu, 1.0) if np.isfinite(ta) else np.nan
            out[key].append((mu, s_alarm, ts - ta if np.isfinite(ta) else np.nan))
        if example is None and 0.6 < mu < 0.7:
            example = (mu, t, qp, ent, ratio, ts)
    summary = {}
    for key, arr in out.items():
        a = np.array(arr)
        s_al = a[:, 1]
        late = np.mean(~np.isfinite(s_al) | (s_al >= 1.0))
        early = np.mean(s_al < 0.5)
        summary[key] = dict(s_median=float(np.nanmedian(s_al)), s_p10=float(np.nanquantile(s_al, 0.1)),
                            s_p90=float(np.nanquantile(s_al, 0.9)), late_or_miss=float(late),
                            too_early=float(early),
                            lead_median_ms=float(np.nanmedian(a[:, 2]) * 1e3))
        print(f"[slip] {key:5s} alarm load ratio s: median {summary[key]['s_median']:.2f} "
              f"(p10 {summary[key]['s_p10']:.2f}, p90 {summary[key]['s_p90']:.2f}); "
              f"late/miss {late*100:.1f}%, s<0.5 {early*100:.1f}%, lead median {summary[key]['lead_median_ms']:.0f} ms")
    RESULTS["slip"] = dict(thr_ent=thr_ent, thr_ratio=thr_ratio, thr_qp=thr_qp, summary=summary,
                           ratio_noise_free={str(v): float(np.interp(v, s_grid, ratio_curve)) for v in (0.5, 0.8, 0.9, 1.0)})

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
    ax = axes[0]
    for s, u in prof.items():
        ax.plot(rr * 1e3, u * 1e3, label=f"Q/(μP) = {s:.2f}")
    ax.axvline(A_C * 1e3, color="gray", ls=":", lw=1)
    ax.text(A_C * 1e3 + 0.1, 0.02, "접촉 경계 a", fontsize=9, color="gray")
    ax.set_xlabel("접촉 중심에서 거리 r [mm]")
    ax.set_ylabel("마커 접선 변위 [mm]")
    ax.set_title("하중이 커질수록 바깥부터 뒤처진다 (μ=0.5)")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    ax = axes[1]
    mu, t, qp, ent, ratio, ts = example
    ax.plot(t, qp, color="#7f8c8d", label="Q/P (F/T)")
    ax.plot(t, ratio, color="#2471a3", label="주변/중심 변위 비")
    ax2 = ax.twinx()
    ax2.plot(t, ent, color="#ca6f1e", label="변위 엔트로피")
    ax2.set_ylabel("엔트로피 [nat]", color="#ca6f1e")
    ax.axvline(ts, color="k", lw=1.2)
    ax.text(ts + 0.02, 0.05, "전체 미끄러짐", fontsize=9)
    ax.axhline(thr_qp, color="#7f8c8d", ls=":", lw=1)
    ax.axhline(thr_ratio, color="#2471a3", ls=":", lw=1)
    ax2.axhline(thr_ent, color="#ca6f1e", ls=":", lw=1)
    ax.set_xlabel("시간 [s]")
    ax.set_title(f"한 시도의 신호 (참 μ={mu:.2f}, 점선=경보 임계값)")
    l1, lab1 = ax.get_legend_handles_labels(); l2, lab2 = ax2.get_legend_handles_labels()
    ax.legend(l1 + l2, lab1 + lab2, fontsize=8, loc="center left")
    ax.grid(alpha=0.3)
    ax = axes[2]
    names = {"qp": ("F/T 임계값 (μ=0.5 가정)", "#7f8c8d"), "ent": ("마커 엔트로피", "#ca6f1e"),
             "ratio": ("주변/중심 변위 비", "#2471a3")}
    for key, (lab, col) in names.items():
        a = np.array(out[key])
        sv = np.where(np.isfinite(a[:, 1]), a[:, 1], 1.05)
        ax.scatter(a[:, 0], sv, s=9, color=col, label=lab, alpha=0.8)
    ax.axhline(1.0, color="k", lw=1)
    ax.text(0.31, 1.01, "여기 이상 = 미끄러진 뒤 경보", fontsize=8)
    ax.set_xlabel("참 마찰계수 μ")
    ax.set_ylabel("경보 시점의 하중 비율 Q/(μP)")
    ax.set_title("μ를 모를 때 언제 경보가 울리나 (200회)")
    ax.set_ylim(0, 1.1)
    ax.legend(fontsize=8, loc="lower right")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "slip-detection.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    experiment_peg()
    experiment_photometric()
    experiment_slip()
    (OUT / "results.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=1))
