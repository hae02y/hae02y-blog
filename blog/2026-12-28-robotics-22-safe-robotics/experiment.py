"""처음 만나는 로보틱스 22장 실험: 안전한 로봇.

1) 2D 단일 적분기와 유니사이클이 원형 장애물을 돌아 목표로 가는 CBF-QP 안전 필터
2) class-K 이득 alpha가 보수성(최소 여유 거리, 도착 시간)에 미치는 영향
3) 이중 적분기의 해밀턴-야코비 도달 가능성을 격자 가치 반복으로 계산하고,
   지수 CBF(ECBF)가 입력 한계 아래에서 놓치는 영역을 비교

실행: python experiment.py  (numpy, matplotlib 필요)
"""
import time

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False
np.random.seed(0)

OUT = "."
GOAL = np.array([4.0, 0.0])
C_OBS = np.array([2.0, 0.15])
R_OBS = 0.8
DT = 0.01
T_END = 15.0


# ---------------------------------------------------------------------------
# 1. CBF-QP 안전 필터 (제약이 하나라 KKT 닫힌 해를 쓴다)
# ---------------------------------------------------------------------------
def cbf_qp_single(u_nom, a, b, W=None):
    """min (u-u_nom)^T W (u-u_nom)  s.t.  a.u + b >= 0  의 닫힌 해(KKT).
    W를 주지 않으면 단위 행렬. 활성 여부도 돌려준다."""
    slack = a @ u_nom + b
    if slack >= 0.0:
        return u_nom, False
    Winv_a = a if W is None else np.linalg.solve(W, a)
    return u_nom - slack / (a @ Winv_a) * Winv_a, True


def nominal_si(x, k=1.0, vmax=1.0):
    u = -k * (x - GOAL)
    n = np.linalg.norm(u)
    return u if n <= vmax else u * vmax / n


def sim_single_integrator(alpha, use_filter=True, c=C_OBS, x0=(0.0, 0.0)):
    x = np.array(x0, float)
    xs, hs, active = [x.copy()], [], 0
    t_arrive = None
    steps = int(T_END / DT)
    for k in range(steps):
        h = (x - c) @ (x - c) - R_OBS**2
        hs.append(h)
        u = nominal_si(x)
        if use_filter:
            a = 2.0 * (x - c)
            u, act = cbf_qp_single(u, a, alpha * h)
            active += act
        x = x + DT * u
        xs.append(x.copy())
        if t_arrive is None and np.linalg.norm(x - GOAL) < 0.05:
            t_arrive = (k + 1) * DT
    xs = np.array(xs)
    hs.append((x - c) @ (x - c) - R_OBS**2)
    return xs, np.array(hs), t_arrive, active


def sim_unicycle(alpha, ell=0.2, use_filter=True, weight="p"):
    """앞쪽 점 p = (x + l cos th, y + l sin th)에 CBF를 건다.
    p의 속도는 p_dot = M(th) [v, w] 이므로 입력이 바로 나타난다(상대 차수 1)."""
    s = np.array([0.0, 0.0, 0.0])
    r_eff = R_OBS + ell
    ps, hs_center, hs_p = [], [], []
    t_arrive = None
    for k in range(int(T_END / DT)):
        th = s[2]
        p = s[:2] + ell * np.array([np.cos(th), np.sin(th)])
        M = np.array([[np.cos(th), -ell * np.sin(th)], [np.sin(th), ell * np.cos(th)]])
        pd = -1.0 * (p - GOAL)
        n = np.linalg.norm(pd)
        if n > 1.0:
            pd = pd / n
        u = np.linalg.solve(M, pd)
        h = (p - C_OBS) @ (p - C_OBS) - r_eff**2
        if use_filter:
            a = 2.0 * (p - C_OBS) @ M
            # weight="u": (v, w)를 같은 무게로 바꾼다. weight="p": 앞쪽 점 속도 공간에서 최소 변경
            W = None if weight == "u" else M.T @ M
            u, _ = cbf_qp_single(u, a, alpha * h, W)
        v, w = u
        s = s + DT * np.array([v * np.cos(th), v * np.sin(th), w])
        ps.append(s[:2].copy())
        hs_p.append(h)
        d = np.linalg.norm(s[:2] - C_OBS)
        hs_center.append(d**2 - R_OBS**2)
        if t_arrive is None and np.linalg.norm(p - GOAL) < 0.05:
            t_arrive = (k + 1) * DT
    return np.array(ps), np.array(hs_center), t_arrive


def experiment_cbf():
    print("== 실험 1: CBF-QP 안전 필터 ==")
    alpha = 1.0
    xs_nf, hs_nf, _, _ = sim_single_integrator(alpha, use_filter=False)
    xs_f, hs_f, ta_f, act = sim_single_integrator(alpha, use_filter=True)
    ps_u, hs_u, ta_u = sim_unicycle(alpha)
    ps_uw, hs_uw, ta_uw = sim_unicycle(alpha, weight="u")
    xs_dead, hs_dead, ta_dead, _ = sim_single_integrator(alpha, c=np.array([2.0, 0.0]))
    print(f"필터 없음: 최소 h = {hs_nf.min():.3f} (음수면 장애물 안으로 들어감)")
    print(f"단일 적분기 + CBF(alpha=1): 최소 h = {hs_f.min():.4f}, "
          f"도착 시간 = {ta_f:.2f} s, 필터가 개입한 스텝 = {act}/{len(hs_f)-1}")
    print(f"유니사이클 + CBF(alpha=1, l=0.2, W=M^T M): 몸체 중심 최소 h = {hs_u.min():.4f}, 도착 시간 = {ta_u:.2f} s")
    print(f"유니사이클 + CBF(W=I, v와 w 같은 무게): 최종 위치 = ({ps_uw[-1,0]:.3f}, {ps_uw[-1,1]:.3f}), 도착 = {ta_uw}")
    print(f"장애물이 정확히 직선 위(오프셋 0): 최종 위치 = ({xs_dead[-1,0]:.3f}, {xs_dead[-1,1]:.3f}), "
          f"도착 = {ta_dead}, 목표까지 거리 = {np.linalg.norm(xs_dead[-1]-GOAL):.3f}")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    ax = axes[0]
    th = np.linspace(0, 2 * np.pi, 200)
    ax.fill(C_OBS[0] + R_OBS * np.cos(th), C_OBS[1] + R_OBS * np.sin(th), color="0.85", label="장애물")
    ax.plot(xs_nf[:, 0], xs_nf[:, 1], "--", color="0.4", label="필터 없음")
    ax.plot(xs_f[:, 0], xs_f[:, 1], color="#1f77b4", lw=2, label="단일 적분기 + CBF")
    ax.plot(ps_u[:, 0], ps_u[:, 1], color="#d62728", lw=2, label="유니사이클 + CBF")
    ax.plot(ps_uw[:, 0], ps_uw[:, 1], color="#ff7f0e", lw=3, label="유니사이클, W=I (멈춤)")
    ax.plot(xs_dead[:, 0], xs_dead[:, 1], ":", color="#2ca02c", lw=2.5, label="장애물이 직선 위 (멈춤)")
    ax.plot(*GOAL, "k*", ms=12)
    ax.plot(0, 0, "ko")
    ax.set_aspect("equal")
    ax.set_xlabel("x [m]")
    ax.set_ylabel("y [m]")
    ax.set_title("궤적 (alpha = 1)")
    ax.set_ylim(-1.0, 1.6)
    ax.legend(loc="upper left", fontsize=8, ncol=2)
    ax = axes[1]
    t = np.arange(len(hs_nf)) * DT
    ax.plot(t, hs_nf, "--", color="0.4", label="필터 없음")
    ax.plot(t, hs_f, color="#1f77b4", lw=2, label="단일 적분기 + CBF")
    ax.plot(np.arange(len(hs_u)) * DT, hs_u, color="#d62728", lw=2, label="유니사이클 + CBF (몸체 중심)")
    ax.axhline(0, color="k", lw=0.8)
    ax.set_xlim(0, 8)
    ax.set_xlabel("시간 [s]")
    ax.set_ylabel("h(x) = |x - c|² - r²")
    ax.set_title("장벽 함수 값: 0 아래로 내려가면 충돌")
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(f"{OUT}/cbf-trajectory-barrier.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 2. alpha 스윕
# ---------------------------------------------------------------------------
def experiment_alpha():
    print("\n== 실험 2: class-K 이득 alpha 스윕 (단일 적분기, dt=0.01) ==")
    alphas = [0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 20.0]
    rows = []
    trajs = {}
    for a in alphas:
        xs, hs, ta, act = sim_single_integrator(a)
        clearance = np.min(np.linalg.norm(xs - C_OBS, axis=1)) - R_OBS
        length = np.sum(np.linalg.norm(np.diff(xs, axis=0), axis=1))
        rows.append((a, hs.min(), clearance, ta, length, act))
        trajs[a] = xs
        tas = f"{ta:.2f}" if ta is not None else "  미도착"
        print(f"alpha={a:5.2f}: 최소 h={hs.min():.4f}, 최소 여유 거리={clearance:.3f} m, "
              f"도착={tas} s, 경로 길이={length:.3f} m, 개입 스텝={act}")
    # 이산화 효과: 큰 alpha에 큰 dt
    print("이산화 효과 (alpha*dt가 커질 때, 최소 h):")
    global DT
    dt_save = DT
    for dt in [0.01, 0.1, 0.3]:
        DT = dt
        for a in [1.0, 5.0]:
            xs, hs, ta, _ = sim_single_integrator(a)
            print(f"  dt={dt:4.2f}, alpha={a:4.1f} (alpha*dt={a*dt:4.2f}): 최소 h={hs.min():.4f}")
    DT = dt_save

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    ax = axes[0]
    th = np.linspace(0, 2 * np.pi, 200)
    ax.fill(C_OBS[0] + R_OBS * np.cos(th), C_OBS[1] + R_OBS * np.sin(th), color="0.85")
    cmap = plt.get_cmap("viridis")
    for i, a in enumerate(alphas):
        xs = trajs[a]
        ax.plot(xs[:, 0], xs[:, 1], color=cmap(i / (len(alphas) - 1)), lw=1.8, label=f"alpha={a:g}")
    ax.plot(*GOAL, "k*", ms=12)
    ax.set_aspect("equal")
    ax.set_xlabel("x [m]")
    ax.set_ylabel("y [m]")
    ax.set_title("alpha가 작을수록 멀리서부터 피한다")
    ax.legend(fontsize=8, loc="lower left", ncol=2)
    ax = axes[1]
    al = np.array([r[0] for r in rows])
    cl = np.array([r[2] for r in rows])
    ta = np.array([r[3] if r[3] is not None else np.nan for r in rows])
    ax.semilogx(al, cl, "o-", color="#1f77b4", label="최소 여유 거리 [m]")
    ax.set_xlabel("alpha (로그 축)")
    ax.set_ylabel("최소 여유 거리 [m]", color="#1f77b4")
    ax2 = ax.twinx()
    ax2.semilogx(al, ta, "s--", color="#d62728", label="도착 시간 [s]")
    ax2.set_ylabel("도착 시간 [s]", color="#d62728")
    for axx in (ax, ax2):
        axx.set_xticks(al)
        axx.set_xticklabels([f"{a:g}" for a in al])
        axx.minorticks_off()
    ax.set_title("보수성과 성능의 교환")
    fig.tight_layout()
    fig.savefig(f"{OUT}/cbf-alpha-sweep.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 3. HJ 도달 가능성: 이중 적분기, 벽 |p| <= 1, |u| <= 1
# ---------------------------------------------------------------------------
P_LIM, V_LIM, U_MAX = 1.0, 2.0, 1.0


def bilinear(V, pg, vg, P, Vq):
    """격자 V(p, v)를 (P, Vq)에서 쌍선형 보간. 격자 밖은 가장자리 값으로 고정."""
    dp, dv = pg[1] - pg[0], vg[1] - vg[0]
    fi = np.clip((P - pg[0]) / dp, 0, len(pg) - 1 - 1e-9)
    fj = np.clip((Vq - vg[0]) / dv, 0, len(vg) - 1 - 1e-9)
    i0, j0 = np.floor(fi).astype(int), np.floor(fj).astype(int)
    ti, tj = fi - i0, fj - j0
    return ((1 - ti) * (1 - tj) * V[i0, j0] + ti * (1 - tj) * V[i0 + 1, j0]
            + (1 - ti) * tj * V[i0, j0 + 1] + ti * tj * V[i0 + 1, j0 + 1])


def hj_value_iteration(n_p=121, n_v=101, dt=0.05, max_iter=2000, tol=1e-6, snap_steps=()):
    pg = np.linspace(-1.5, 1.5, n_p)
    vg = np.linspace(-V_LIM, V_LIM, n_v)
    P, Vv = np.meshgrid(pg, vg, indexing="ij")
    l = P_LIM - np.abs(P)  # 안전 여유: 양수면 벽 안
    V = l.copy()
    us = np.linspace(-U_MAX, U_MAX, 5)
    snaps = {}
    it = 0
    for it in range(1, max_iter + 1):
        best = np.full_like(V, -np.inf)
        for u in us:
            Pn = P + dt * Vv + 0.5 * dt**2 * u
            Vn = Vv + dt * u
            best = np.maximum(best, bilinear(V, pg, vg, Pn, Vn))
        Vnew = np.minimum(l, best)
        diff = np.max(np.abs(Vnew - V))
        V = Vnew
        if it in snap_steps:
            snaps[it] = V.copy()
        if diff < tol:
            break
    return pg, vg, V, it, snaps


def experiment_hj():
    print("\n== 실험 3: HJ 도달 가능성 (이중 적분기, |p|<=1, |u|<=1) ==")
    t0 = time.perf_counter()
    pg, vg, V, iters, snaps = hj_value_iteration(snap_steps=(10, 20, 40))
    t_el = time.perf_counter() - t0
    P, Vv = np.meshgrid(pg, vg, indexing="ij")
    analytic = (P + np.maximum(Vv, 0) ** 2 / (2 * U_MAX) <= P_LIM) & (P - np.maximum(-Vv, 0) ** 2 / (2 * U_MAX) >= -P_LIM)
    numeric = V > 0
    inter = np.sum(analytic & numeric)
    union = np.sum(analytic | numeric)
    cell = (pg[1] - pg[0]) * (vg[1] - vg[0])
    print(f"격자 121x101, dt=0.05, 입력 5개: {iters}회 반복에 수렴, {t_el:.2f} s")
    print(f"안전 집합 넓이: 수치 {numeric.sum()*cell:.3f}, 해석 {analytic.sum()*cell:.3f}, IoU = {inter/union:.4f}")
    lin_area = np.sum((np.abs(P) <= P_LIM)) * cell
    print(f"벽 안쪽 전체(|p|<=1) 넓이 = {lin_area:.3f}  -> 그중 실제로 구할 수 있는 비율 {numeric.sum()*cell/lin_area:.3f}")
    for k, Vs in snaps.items():
        print(f"  {k}스텝({k*0.05:.1f} s) 시야의 안전 집합 넓이: {(Vs>0).sum()*cell:.3f}")

    # 해상도에 따른 한 스윕 비용 (같은 2D에서 측정)
    print("해상도별 1회 스윕 시간 (2D, 입력 5개):")
    for n in [51, 101, 201, 401]:
        pg2 = np.linspace(-1.5, 1.5, n)
        vg2 = np.linspace(-2, 2, n)
        P2, V2 = np.meshgrid(pg2, vg2, indexing="ij")
        Vt = P_LIM - np.abs(P2)
        t1 = time.perf_counter()
        for _ in range(5):
            best = np.full_like(Vt, -np.inf)
            for u in np.linspace(-1, 1, 5):
                best = np.maximum(best, bilinear(Vt, pg2, vg2, P2 + 0.05 * V2, V2 + 0.05 * u))
        dt_s = (time.perf_counter() - t1) / 5
        print(f"  {n}x{n} = {n*n:7d}점: {dt_s*1e3:8.2f} ms")
    print("차원별 격자 점 수 (축당 101점, 계산값):")
    for d in [2, 3, 4, 6, 10]:
        print(f"  {d}차원: {101.0**d:.3e} 점, float64 한 장 {101.0**d*8/1e9:.3e} GB")

    # ECBF와 비교: h = 1 - p (오른쪽 벽), h'' + k1 h' + k0 h >= 0, k0=l1*l2, k1=l1+l2
    l1 = l2 = 2.0
    k0, k1 = l1 * l2, l1 + l2
    ecbf_set = (P <= P_LIM) & (-Vv + l1 * (P_LIM - P) >= 0)
    true_right = (P + np.maximum(Vv, 0) ** 2 / (2 * U_MAX) <= P_LIM)
    bad = ecbf_set & ~true_right & (P >= -1.5)
    print(f"ECBF(l1=l2=2)가 안전하다고 보는 집합 중 실제로는 벽을 피할 수 없는 영역 넓이: {bad.sum()*cell:.3f}")

    def sim_ecbf(p0, v0, T=4.0, dt=0.001):
        p, v = p0, v0
        maxp, infeas = p, 0
        for _ in range(int(T / dt)):
            u_nom = 1.0  # 오른쪽으로 계속 미는 공칭 제어
            u_ub = k0 * (P_LIM - p) - k1 * v  # u <= u_ub
            u = min(u_nom, u_ub)
            if u < -U_MAX:
                infeas += 1
            u = np.clip(u, -U_MAX, U_MAX)
            v += dt * u
            p += dt * v
            maxp = max(maxp, p)
        return maxp, infeas

    for (p0, v0) in [(0.0, 0.5), (0.0, 1.0), (0.0, 1.4), (-0.5, 1.8)]:
        maxp, inf = sim_ecbf(p0, v0)
        hj_ok = bilinear(V, pg, vg, np.array(p0), np.array(v0)) > 0
        print(f"  ECBF 시작 (p={p0:+.1f}, v={v0:.1f}): 최대 p = {maxp:.3f}, 입력 한계로 QP 불가능 스텝 = {inf}, "
              f"HJ 판정 = {'안전' if hj_ok else '이미 실패 확정'}")

    # HJ 기반 최소 개입 필터: V가 작으면 HJ 최적 입력으로 전환
    def hj_filter_sim(p0, v0, eps=0.05, T=6.0, dt=0.05):
        p, v = p0, v0
        traj = [(p, v)]
        n_switch = 0
        for _ in range(int(T / dt)):
            u = 1.0  # 위험한 공칭 제어: 계속 오른쪽으로 가속
            val = bilinear(V, pg, vg, np.array(p), np.array(v))
            if val < eps:
                cands = np.linspace(-U_MAX, U_MAX, 21)
                vals = [bilinear(V, pg, vg, np.array(p + dt * v + 0.5 * dt**2 * c), np.array(v + dt * c)) for c in cands]
                u = cands[int(np.argmax(vals))]
                n_switch += 1
            v_new = v + dt * u
            p = p + dt * v + 0.5 * dt**2 * u
            v = v_new
            traj.append((p, v))
        return np.array(traj), n_switch

    traj, nsw = hj_filter_sim(-1.0, 0.0)
    print(f"HJ 필터(eps=0.05): 최대 p = {traj[:,0].max():.3f}, 개입 스텝 = {nsw}/{len(traj)-1}")

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    ax = axes[0]
    cs = ax.contourf(pg, vg, V.T, levels=np.linspace(-0.5, 1.0, 16), cmap="RdBu", extend="both")
    fig.colorbar(cs, ax=ax, label="V(p, v)")
    ax.contour(pg, vg, V.T, levels=[0], colors="k", linewidths=2)
    vv = np.linspace(0, 2, 100)
    ax.plot(P_LIM - vv**2 / 2, vv, "y--", lw=2, label="해석해 경계 p = 1 - v²/2")
    ax.plot(-P_LIM + vv**2 / 2, -vv, "y--", lw=2)
    ax.plot(traj[:, 0], traj[:, 1], "m-", lw=1.5, label="HJ 필터 궤적")
    ax.set_xlabel("위치 p [m]")
    ax.set_ylabel("속도 v [m/s]")
    ax.set_title("HJ 가치 함수와 안전 집합 경계 (검은 선)")
    ax.legend(fontsize=8, loc="lower left")
    ax = axes[1]
    ax.contourf(pg, vg, (ecbf_set & (P >= -1.0)).T, levels=[0.5, 1.5], colors=["#c6dbef"])
    ax.contourf(pg, vg, bad.T, levels=[0.5, 1.5], colors=["#fb6a4a"])
    ax.contour(pg, vg, true_right.T.astype(float), levels=[0.5], colors="k", linewidths=2)
    ax.plot([], [], color="#c6dbef", lw=8, label="ECBF 안전 집합 (선형 경계)")
    ax.plot([], [], color="#fb6a4a", lw=8, label="ECBF는 안전, 실제로는 충돌 확정")
    ax.plot([], [], color="k", lw=2, label="오른쪽 벽의 실제 경계 (해석해)")
    ax.set_xlim(-1.0, 1.2)
    ax.set_xlabel("위치 p [m]")
    ax.set_ylabel("속도 v [m/s]")
    ax.set_title("입력 한계 |u| <= 1 아래 ECBF(l1=l2=2)의 빈틈")
    ax.legend(fontsize=8, loc="lower left")
    fig.tight_layout()
    fig.savefig(f"{OUT}/hj-reachability.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    experiment_cbf()
    experiment_alpha()
    experiment_hj()
