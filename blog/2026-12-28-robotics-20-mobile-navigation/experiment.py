"""처음 만나는 로보틱스 20장 실험: 차동 구동 로봇 내비게이션.

1) 정적 지도 -> 코스트맵(정적 층 + 인플레이션 층)
2) 코스트 인식 A* 전역 계획
3) DWA vs MPPI 지역 계획 비교 (세 시나리오)
4) 인플레이션 반경이 전역 경로에 주는 영향

실행: python experiment.py  (numpy, scipy, matplotlib)
"""
import heapq
import time
from dataclasses import dataclass, field

import numpy as np
from scipy.ndimage import distance_transform_edt
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

RES = 0.05                 # 격자 해상도 [m/cell]
W, H = 12.0, 8.0           # 지도 크기 [m]
NX, NY = int(W / RES), int(H / RES)
ROBOT_R = 0.22             # 로봇 반경(내접 반경) [m]
LETHAL, INSCRIBED = 254, 253
DT = 0.1                   # 제어 주기 [s]
V_MAX, W_MAX = 0.5, 1.5    # 속도 한계
A_V, A_W = 1.0, 3.0        # 가속도 한계
SENSOR_RANGE = 2.5         # 지도에 없는 장애물을 보는 거리 [m]


# ---------------------------------------------------------------- 지도와 코스트맵
def empty_grid():
    g = np.zeros((NY, NX), dtype=bool)
    g[0, :] = g[-1, :] = g[:, 0] = g[:, -1] = True
    return g


def add_box(g, x0, y0, x1, y1):
    i0, i1 = int(y0 / RES), int(np.ceil(y1 / RES))
    j0, j1 = int(x0 / RES), int(np.ceil(x1 / RES))
    g[max(i0, 0):min(i1, NY), max(j0, 0):min(j1, NX)] = True


def nav_map():
    """방 두 개와 복도. 가운데 벽에 통로 두 개가 있다."""
    g = empty_grid()
    add_box(g, 5.8, 0.0, 6.2, 2.6)      # 가운데 벽 (아래)
    add_box(g, 5.8, 3.8, 6.2, 5.6)      # 가운데 벽 (가운데)
    add_box(g, 5.8, 6.8, 6.2, 8.0)      # 가운데 벽 (위)
    add_box(g, 2.0, 1.2, 3.2, 2.2)      # 왼쪽 방 상자
    add_box(g, 2.4, 5.0, 3.4, 6.6)
    add_box(g, 8.4, 1.4, 9.6, 2.4)      # 오른쪽 방 상자
    add_box(g, 8.6, 4.8, 9.2, 6.4)
    return g


def door_map():
    """두꺼운 벽을 지나는 좁은 문(지름길)과 넓은 우회로."""
    g = empty_grid()
    add_box(g, 5.0, 0.0, 7.0, 3.55)     # 벽 아래쪽
    add_box(g, 5.0, 4.45, 7.0, 6.6)     # 벽 위쪽 -> 문 폭 0.9 m, 길이 2 m
    return g                            # y > 6.6 은 폭 1.4 m 우회로


def inflate(occ, inflation_radius, scaling=3.0):
    """Nav2 인플레이션 층과 같은 꼴의 비용: (253-1) * exp(-a (d - r))."""
    d = distance_transform_edt(~occ) * RES          # 가장 가까운 장애물까지 거리
    cost = np.zeros_like(d)
    band = (d > ROBOT_R) & (d <= inflation_radius)
    cost[band] = (INSCRIBED - 1) * np.exp(-scaling * (d[band] - ROBOT_R))
    cost[d <= ROBOT_R] = INSCRIBED
    cost[occ] = LETHAL
    return cost, d


def to_cell(x, y):
    return int(np.clip(y / RES, 0, NY - 1)), int(np.clip(x / RES, 0, NX - 1))


# ---------------------------------------------------------------- 전역 계획: 코스트 인식 A*
NEI = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
       (-1, -1, 2 ** .5), (-1, 1, 2 ** .5), (1, -1, 2 ** .5), (1, 1, 2 ** .5)]


def astar(cost, start, goal, cost_weight=3.0):
    """간선 비용 = 길이 * (1 + w * cost/252). 내접 이상 칸은 통과 불가."""
    si, sj = to_cell(*start)
    gi, gj = to_cell(*goal)
    free = cost < INSCRIBED
    g = np.full(cost.shape, np.inf)
    parent = {}
    g[si, sj] = 0.0
    pq = [(0.0, si, sj)]
    closed = np.zeros(cost.shape, bool)
    expanded = 0
    while pq:
        _, i, j = heapq.heappop(pq)
        if closed[i, j]:
            continue
        closed[i, j] = True
        expanded += 1
        if (i, j) == (gi, gj):
            break
        for di, dj, step in NEI:
            ni, nj = i + di, j + dj
            if not free[ni, nj] or closed[ni, nj]:
                continue
            c = step * RES * (1.0 + cost_weight * cost[ni, nj] / 252.0)
            ng = g[i, j] + c
            if ng < g[ni, nj]:
                g[ni, nj] = ng
                parent[(ni, nj)] = (i, j)
                h = np.hypot(ni - gi, nj - gj) * RES          # 허용적 휴리스틱
                heapq.heappush(pq, (ng + h, ni, nj))
    if (gi, gj) not in parent and (gi, gj) != (si, sj):
        return None, expanded
    path = [(gi, gj)]
    while path[-1] != (si, sj):
        path.append(parent[path[-1]])
    path = np.array(path[::-1], float)
    xy = np.c_[(path[:, 1] + 0.5) * RES, (path[:, 0] + 0.5) * RES]
    return xy, expanded


def path_length(xy):
    return float(np.sum(np.linalg.norm(np.diff(xy, axis=0), axis=1)))


# ---------------------------------------------------------------- 차동 구동 모델
def step_unicycle(x, y, th, v, w, dt=DT):
    """정확 적분(호 위를 이동). w가 0에 가까우면 직선."""
    small = np.abs(w) < 1e-6
    w_safe = np.where(small, 1.0, w)
    nx = np.where(small, x + v * np.cos(th) * dt,
                  x + v / w_safe * (np.sin(th + w * dt) - np.sin(th)))
    ny = np.where(small, y + v * np.sin(th) * dt,
                  y - v / w_safe * (np.cos(th + w * dt) - np.cos(th)))
    return nx, ny, th + w * dt


def lookup(field_, x, y):
    i = np.clip((y / RES).astype(int), 0, NY - 1)
    j = np.clip((x / RES).astype(int), 0, NX - 1)
    return field_[i, j]


@dataclass
class LocalCtx:
    cost: np.ndarray           # 지역 코스트맵 (0..254)
    path_dist: np.ndarray      # 전역 경로까지의 거리장 [m]
    path: np.ndarray           # 전역 경로 점열
    goal: np.ndarray


def lookahead_point(path, x, y, ahead=1.5):
    k = int(np.argmin(np.hypot(path[:, 0] - x, path[:, 1] - y)))
    seg = np.linalg.norm(np.diff(path[k:], axis=0), axis=1)
    acc = np.cumsum(seg)
    m = int(np.searchsorted(acc, ahead))
    return path[min(k + m + 1, len(path) - 1)]


# 두 지역 계획기가 공유하는 비용 가중치 (DWB/MPPI critic과 비슷한 구성)
W_PATH, W_GOAL, W_OBS, W_VEL = 2.0, 3.0, 1.5, 1.0


# ---------------------------------------------------------------- DWA
class DWA:
    name = "DWA"

    def __init__(self, nv=11, nw=21, sim_time=1.7):
        self.nv, self.nw, self.T = nv, nw, int(sim_time / DT)

    def reset(self):
        pass

    def __call__(self, s, v0, w0, ctx: LocalCtx):
        # 동적 창: 한 제어 주기 안에 도달 가능한 속도
        vs = np.linspace(max(0.0, v0 - A_V * DT), min(V_MAX, v0 + A_V * DT), self.nv)
        ws = np.linspace(max(-W_MAX, w0 - A_W * DT), min(W_MAX, w0 + A_W * DT), self.nw)
        V, Wg = np.meshgrid(vs, ws)
        V, Wg = V.ravel(), Wg.ravel()
        x = np.full(V.shape, s[0]); y = np.full(V.shape, s[1]); th = np.full(V.shape, s[2])
        worst = np.zeros(V.shape)
        for _ in range(self.T):                       # 상수 (v, w) 호를 앞으로 굴린다
            x, y, th = step_unicycle(x, y, th, V, Wg)
            worst = np.maximum(worst, lookup(ctx.cost, x, y))
        lp = lookahead_point(ctx.path, s[0], s[1])
        score = (W_PATH * lookup(ctx.path_dist, x, y)
                 + W_GOAL * np.hypot(x - lp[0], y - lp[1])
                 + W_OBS * worst / 252.0
                 - W_VEL * V / V_MAX)
        score[worst >= INSCRIBED] = np.inf            # 충돌 궤적 기각
        if not np.isfinite(score).any():
            return 0.0, 0.0, 0                         # 갈 곳이 없으면 정지
        k = int(np.argmin(score))
        return float(V[k]), float(Wg[k]), V.size


# ---------------------------------------------------------------- MPPI
class MPPI:
    name = "MPPI"

    def __init__(self, K=500, T=25, sigma=(0.25, 0.8), lam=0.3, gamma=0.015, seed=0):
        self.K, self.T, self.lam, self.gamma = K, T, lam, gamma
        self.sigma = np.array(sigma)
        self.rng = np.random.default_rng(seed)
        self.seed = seed
        self.reset()

    def reset(self):
        self.U = np.zeros((self.T, 2))

    def __call__(self, s, v0, w0, ctx: LocalCtx):
        K, T = self.K, self.T
        eps = self.rng.normal(size=(K, T, 2)) * self.sigma
        Vs = self.U[None] + eps
        # 속도·가속도 한계를 표본에 직접 투영 (Nav2 MPPI와 같은 방식의 제약 처리)
        v_prev = np.full(K, v0); w_prev = np.full(K, w0)
        x = np.full(K, s[0]); y = np.full(K, s[1]); th = np.full(K, s[2])
        S = np.zeros(K)
        lp = lookahead_point(ctx.path, s[0], s[1])
        self.roll = np.zeros((K, T, 2))
        for t in range(T):
            v = np.clip(Vs[:, t, 0], np.maximum(v_prev - A_V * DT, -0.1), np.minimum(v_prev + A_V * DT, V_MAX))
            w = np.clip(Vs[:, t, 1], np.maximum(w_prev - A_W * DT, -W_MAX), np.minimum(w_prev + A_W * DT, W_MAX))
            Vs[:, t, 0], Vs[:, t, 1] = v, w
            v_prev, w_prev = v, w
            x, y, th = step_unicycle(x, y, th, v, w)
            self.roll[:, t, 0], self.roll[:, t, 1] = x, y
            c = lookup(ctx.cost, x, y)
            S += (W_PATH * lookup(ctx.path_dist, x, y)
                  + W_OBS * c / 252.0
                  + 1e3 * (c >= INSCRIBED)                # 충돌은 큰 벌점 (미분 불필요)
                  - W_VEL * v / V_MAX) * (1.0 / T) * 10
        S += W_GOAL * np.hypot(x - lp[0], y - lp[1]) * 3
        eps = Vs - self.U[None]                          # 투영 후 실제 섭동
        # 정보 이론 MPC의 제어 비용 항 gamma * u^T Sigma^-1 eps (이론값은 gamma = lam, Nav2는 작은 값을 쓴다)
        S += self.gamma * np.sum(self.U[None] * eps / self.sigma ** 2, axis=(1, 2))
        beta = S.min()
        wts = np.exp(-(S - beta) / self.lam)
        wts /= wts.sum()
        self.wts = wts
        self.U = self.U + np.einsum("k,ktc->tc", wts, eps)
        u0 = self.U[0].copy()
        self.U = np.vstack([self.U[1:], self.U[-1:]])    # 웜 스타트: 한 칸 밀기
        self.ess = 1.0 / np.sum(wts ** 2)                # 유효 표본 수
        return float(np.clip(u0[0], -0.1, V_MAX)), float(np.clip(u0[1], -W_MAX, W_MAX)), K * T


# ---------------------------------------------------------------- 폐루프 시뮬레이션 + 아주 작은 행동 트리
@dataclass
class Result:
    planner: str
    scenario: str
    policy: str
    success: bool
    t_goal: float
    length: float
    min_clear: float
    recoveries: int
    n_plans: int
    ms_per_step: float
    w_jerk: float              # 각속도 변화율의 RMS [rad/s^2] (흔들림 지표)
    traj: np.ndarray = field(repr=False)
    replans: list = field(default_factory=list, repr=False)


def run_episode(planner, static_occ, hidden_occ, start, goal, scenario, policy="replan_1hz",
                t_max=90.0, inflation_radius=0.6):
    """policy
    - "plan_once": ComputePath 한 번 -> FollowPath. 막히면 복구 가지(재계획)로 간다.
    - "replan_1hz": RateController(1 Hz) 아래에서 ComputePath를 계속 다시 부른다 (Nav2 기본 트리와 같은 구조).
    두 정책 모두 진행 검사기가 실패를 내면 복구(본 장애물을 넣고 재계획)를 최대 3번 시도한다.
    """
    true_occ = static_occ | hidden_occ
    _, true_d = inflate(true_occ, inflation_radius)
    seen = np.zeros_like(static_occ)
    lcost, _ = inflate(static_occ, inflation_radius)
    path, _ = astar(lcost, start, goal)
    pd_field = path_distance_field(path)
    s = np.array([*start, 0.0]); v = w = 0.0
    traj, ws = [s.copy()], [0.0]
    planner.reset()
    jj, ii = np.meshgrid(np.arange(NX) * RES, np.arange(NY) * RES)
    min_clear = np.inf
    recoveries, t, last_plan_t, n_plans = 0, 0.0, 0.0, 1
    progress_anchor, progress_t = s[:2].copy(), 0.0
    comp, replans = [], [path]

    def replan():
        nonlocal path, pd_field, n_plans
        newp, _ = astar(lcost, tuple(s[:2]), goal)   # 전역 코스트맵 = 정적 지도 + 지금까지 본 장애물
        if newp is None:
            return False
        path, pd_field = newp, path_distance_field(newp)
        replans.append(newp)
        n_plans += 1
        return True

    def finish(ok):
        dw = np.diff(np.array(ws)) / DT
        return Result(planner.name, scenario, policy, ok, t, path_length(np.array(traj)[:, :2]),
                      min_clear, recoveries, n_plans, 1e3 * np.mean(comp),
                      float(np.sqrt(np.mean(dw ** 2))), np.array(traj), replans)

    while t < t_max:
        # 센서: 반경 안의 숨은 장애물을 코스트맵에 표시 (한 번 보면 유지)
        near = hidden_occ & ((jj - s[0]) ** 2 + (ii - s[1]) ** 2 <= SENSOR_RANGE ** 2)
        if (near & ~seen).any():
            seen |= near
            lcost, _ = inflate(static_occ | seen, inflation_radius)
        if policy == "replan_1hz" and t - last_plan_t >= 1.0:
            replan(); last_plan_t = t
        ctx = LocalCtx(lcost, pd_field, path, np.array(goal))
        t0 = time.perf_counter()
        v, w, _ = planner(s, v, w, ctx)
        comp.append(time.perf_counter() - t0)
        nx, ny, nth = step_unicycle(s[0], s[1], s[2], v, w)
        s = np.array([float(nx), float(ny), float(nth)])
        t += DT
        traj.append(s.copy()); ws.append(w)
        min_clear = min(min_clear, float(lookup(true_d, np.array([s[0]]), np.array([s[1]]))[0]) - ROBOT_R)
        if min_clear < 0:
            return finish(False)                          # 충돌
        if np.hypot(s[0] - goal[0], s[1] - goal[1]) < 0.25:
            return finish(True)
        # 진행 검사기: 5초 동안 0.3 m도 못 가면 FollowPath가 FAILURE를 돌려준다
        if np.hypot(*(s[:2] - progress_anchor)) > 0.3:
            progress_anchor, progress_t = s[:2].copy(), t
        elif t - progress_t > 5.0:
            recoveries += 1                               # 복구 가지 진입
            if recoveries > 3 or not replan():
                return finish(False)
            planner.reset()
            progress_anchor, progress_t = s[:2].copy(), t
    return finish(False)


def path_distance_field(path):
    mask = np.ones((NY, NX), bool)
    for x, y in path:
        i, j = to_cell(x, y)
        mask[i, j] = False
    return distance_transform_edt(mask) * RES


# ---------------------------------------------------------------- 실험 1: 인플레이션 반경
def experiment_inflation():
    occ = door_map()
    start, goal = (2.0, 4.0), (10.0, 4.0)
    radii = [0.25, 0.35, 0.45, 0.55, 0.65, 0.8, 1.0, 1.2]
    rows = []
    for r in radii:
        cost, d = inflate(occ, r)
        path, n_exp = astar(cost, start, goal)
        clear = lookup(d, path[:, 0], path[:, 1]) - ROBOT_R
        via_door = bool(np.any((path[:, 0] > 5.5) & (path[:, 0] < 6.5) & (path[:, 1] < 4.6)))
        c_door, c_detour = cost[to_cell(6.0, 4.0)], cost[to_cell(6.0, 7.3)]
        print(f"   cell cost at door center={c_door:.1f}, detour center={c_detour:.1f}")
        rows.append((r, path_length(path), float(clear.min()), float(np.mean(clear)), via_door, n_exp, path))
        print(f"inflation r={r:.2f}  len={path_length(path):6.2f} m  min_clear={clear.min():.3f} m  "
              f"mean_clear={np.mean(clear):.3f} m  door={via_door}  expanded={n_exp}")
    return occ, start, goal, rows


def plot_inflation(occ, start, goal, rows):
    fig = plt.figure(figsize=(14, 7.6))
    ax0 = fig.add_subplot(2, 3, 1)
    dd = np.linspace(0, 1.3, 400)
    for a in [1.0, 3.0, 10.0]:
        c = np.where(dd <= ROBOT_R, INSCRIBED, (INSCRIBED - 1) * np.exp(-a * (dd - ROBOT_R)))
        c[dd > 1.0] = 0
        ax0.plot(dd, c, label=f"cost_scaling_factor={a:g}")
    ax0.axvline(ROBOT_R, color="gray", ls=":", lw=1)
    ax0.text(0.0, 20, "내접 반경\n0.22 m", fontsize=9, color="gray")
    ax0.axvline(1.0, color="gray", ls="--", lw=1)
    ax0.text(1.03, 150, "inflation\n_radius\n= 1.0 m", fontsize=9, color="gray")
    ax0.set_xlabel("장애물까지 거리 d [m]"); ax0.set_ylabel("셀 비용 (0~254)")
    ax0.set_title("인플레이션 비용 곡선"); ax0.legend(fontsize=8)

    r = [x[0] for x in rows]
    ax1 = fig.add_subplot(2, 3, 2)
    ax1.plot(r, [x[1] for x in rows], "o-", color="#d62728")
    ax1.set_xlabel("inflation_radius [m]"); ax1.set_ylabel("전역 경로 길이 [m]")
    ax1.set_title("경로 길이: 문 → 우회로 → 다시 문")
    ax2 = fig.add_subplot(2, 3, 3)
    ax2.plot(r, [x[2] for x in rows], "s-", label="최소 여유 거리")
    ax2.plot(r, [x[3] for x in rows], "^-", label="평균 여유 거리")
    ax2.set_xlabel("inflation_radius [m]"); ax2.set_ylabel("장애물까지 여유 [m]")
    ax2.set_title("경로의 장애물 여유"); ax2.legend(fontsize=9)

    for k, idx in enumerate([1, 4, 6]):
        rr, L, mc, _, door, _, path = rows[idx]
        ax = fig.add_subplot(2, 3, 4 + k)
        cost, _ = inflate(occ, rr)
        ax.imshow(cost, origin="lower", extent=[0, W, 0, H], cmap="Greys", vmin=0, vmax=254)
        ax.plot(path[:, 0], path[:, 1], color="#d62728", lw=2)
        ax.plot(*start, "o", color="#1f77b4"); ax.plot(*goal, "*", color="#1f77b4", ms=12)
        ax.set_title(f"반경 {rr} m: {'좁은 문' if door else '우회로'}, {L:.2f} m", fontsize=11)
        ax.set_xlabel("x [m]")
    fig.tight_layout()
    fig.savefig("costmap-inflation.png", dpi=120)
    plt.close(fig)


# ---------------------------------------------------------------- 실험 2: DWA vs MPPI
def scenarios():
    static = nav_map()
    start, goal = (1.0, 3.2), (11.0, 3.2)
    none = np.zeros_like(static)
    box = np.zeros_like(static); add_box(box, 3.9, 2.7, 4.5, 3.7)            # 경로 위 미등록 상자
    block = np.zeros_like(static); add_box(block, 5.8, 2.6, 6.2, 3.8)        # 아래 통로를 막는 문
    return static, start, goal, {"S1 정적 지도": none, "S2 미등록 상자": box, "S3 막힌 통로": block}


def experiment_local(seeds=(0, 1, 2, 3, 4), policies=("plan_once", "replan_1hz")):
    static, start, goal, scen = scenarios()
    results = []
    for policy in policies:
        for name, hidden in scen.items():
            runs = [(DWA(), "-")] + [(MPPI(seed=sd), f"s{sd}") for sd in seeds]
            for pl, tag in runs:
                r = run_episode(pl, static, hidden, start, goal, name, policy=policy)
                results.append(r)
                print(f"{policy:10s} {name:8s} {r.planner:4s} {tag:2s} ok={r.success} t={r.t_goal:5.1f}s "
                      f"len={r.length:5.2f}m min_clear={r.min_clear:.3f}m rec={r.recoveries} "
                      f"plans={r.n_plans} jerk={r.w_jerk:.2f} {r.ms_per_step:.2f}ms/step")
    return static, start, goal, scen, results


def summarize(results):
    print("\nsummary (MPPI = mean ± std over 5 seeds)")
    table = {}
    for policy in dict.fromkeys(r.policy for r in results):
        for sc in dict.fromkeys(r.scenario for r in results):
            for pl in ["DWA", "MPPI"]:
                rs = [r for r in results if r.scenario == sc and r.planner == pl and r.policy == policy]
                ok = [r for r in rs if r.success]

                def ms(v):
                    return (float(np.mean(v)), float(np.std(v))) if v else (np.nan, np.nan)
                row = dict(n=len(rs), ok=len(ok), t=ms([r.t_goal for r in ok]),
                           clear=ms([r.min_clear for r in rs]), length=ms([r.length for r in ok]),
                           rec=ms([r.recoveries for r in rs]), comp=ms([r.ms_per_step for r in rs]),
                           jerk=ms([r.w_jerk for r in rs]))
                table[(policy, sc, pl)] = row
                print(f"{policy:10s} {sc:8s} {pl:5s} success {row['ok']}/{row['n']}  "
                      f"t={row['t'][0]:.1f}±{row['t'][1]:.1f}s  len={row['length'][0]:.2f}±{row['length'][1]:.2f}m  "
                      f"min_clear={row['clear'][0]:.3f}±{row['clear'][1]:.3f}m  rec={row['rec'][0]:.1f}  "
                      f"jerk={row['jerk'][0]:.2f}±{row['jerk'][1]:.2f}  comp={row['comp'][0]:.2f}ms")
    return table


def plot_local(static, start, goal, scen, results, table):
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.0))
    for ax, (name, hidden) in zip(axes, scen.items()):
        ax.imshow(static, origin="lower", extent=[0, W, 0, H], cmap="Greys", vmin=0, vmax=1.4)
        hid = np.ma.masked_where(~hidden, hidden)
        ax.imshow(hid, origin="lower", extent=[0, W, 0, H], cmap="autumn", vmin=0, vmax=1, alpha=0.9)
        dwa = next(r for r in results if r.scenario == name and r.planner == "DWA" and r.policy == "replan_1hz")
        mp = next(r for r in results if r.scenario == name and r.planner == "MPPI" and r.policy == "replan_1hz")
        ax.plot(dwa.replans[0][:, 0], dwa.replans[0][:, 1], color="gray", ls="--", lw=1, label="최초 전역 경로")
        ax.plot(dwa.traj[:, 0], dwa.traj[:, 1], color="#1f77b4", lw=2, label="DWA")
        ax.plot(mp.traj[:, 0], mp.traj[:, 1], color="#d62728", lw=2, label="MPPI (seed 0)")
        ax.plot(*start, "o", color="k"); ax.plot(*goal, "*", color="k", ms=12)
        ax.set_title(name); ax.set_xlim(0, W); ax.set_ylim(0, H)
    axes[0].legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    fig.savefig("dwa-vs-mppi-paths.png", dpi=130)
    plt.close(fig)

    scs = list(scen.keys())
    fig, axes = plt.subplots(1, 4, figsize=(17, 3.9))
    xb = np.arange(len(scs)); wbar = 0.2
    combos = [("plan_once", "DWA", "#9ecae1"), ("plan_once", "MPPI", "#fcbba1"),
              ("replan_1hz", "DWA", "#1f77b4"), ("replan_1hz", "MPPI", "#d62728")]
    labels = {"plan_once": "한 번 계획", "replan_1hz": "1 Hz 재계획"}
    for k, (po, pl, col) in enumerate(combos):
        for ax, key, lab in zip(axes, ["t", "clear", "jerk", "comp"],
                                ["목표 도달 시간 [s]", "최소 여유 거리 [m]", "각속도 변화율 RMS [rad/s²]",
                                 "지역 계획 1스텝 계산 [ms]"]):
            m = [table[(po, s_, pl)][key][0] for s_ in scs]
            e = [table[(po, s_, pl)][key][1] for s_ in scs]
            ax.bar(xb + (k - 1.5) * wbar, m, wbar, yerr=e, color=col, label=f"{pl} · {labels[po]}", capsize=2)
            ax.set_xticks(xb); ax.set_xticklabels(scs, fontsize=9); ax.set_title(lab, fontsize=11)
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig("dwa-vs-mppi-metrics.png", dpi=130)
    plt.close(fig)


def sampling_plot():
    """왼쪽: DWA의 동적 창과 상수 (v, w) 호. 오른쪽: MPPI 표본 궤적과 가중 평균."""
    static, start, goal, scen = scenarios()
    occ = static | scen["S2 미등록 상자"]
    cost, _ = inflate(occ, 0.6)
    path, _ = astar(inflate(static, 0.6)[0], start, goal)
    ctx = LocalCtx(cost, path_distance_field(path), path, np.array(goal))
    s = np.array([3.2, 3.2, 0.0]); v0, w0 = 0.4, 0.0
    dwa = DWA()
    vs = np.linspace(max(0.0, v0 - A_V * DT), min(V_MAX, v0 + A_V * DT), dwa.nv)
    ws = np.linspace(max(-W_MAX, w0 - A_W * DT), min(W_MAX, w0 + A_W * DT), dwa.nw)
    vbest, wbest, _ = dwa(s, v0, w0, ctx)
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.3), gridspec_kw=dict(width_ratios=[0.8, 1, 1]))
    ax[0].add_patch(plt.Rectangle((0, -W_MAX), V_MAX, 2 * W_MAX, fill=False, ls="--", color="gray"))
    ax[0].add_patch(plt.Rectangle((vs[0], ws[0]), vs[-1] - vs[0], ws[-1] - ws[0], alpha=0.25, color="#1f77b4"))
    VV, WW = np.meshgrid(vs, ws)
    ax[0].plot(VV.ravel(), WW.ravel(), ".", color="#1f77b4", ms=4)
    ax[0].plot(v0, w0, "kx", ms=9, label="현재 속도")
    ax[0].plot(vbest, wbest, "o", color="#d62728", label="선택")
    ax[0].set_xlabel("v [m/s]"); ax[0].set_ylabel("ω [rad/s]")
    ax[0].set_title("DWA 속도 공간: 한계(점선)와 동적 창", fontsize=11)
    ax[0].set_xlim(-0.05, 0.6); ax[0].set_ylim(-1.7, 1.7); ax[0].legend(fontsize=8, loc="lower left")
    ax[1].imshow(cost, origin="lower", extent=[0, W, 0, H], cmap="Greys", vmin=0, vmax=254)
    for v in vs[::2]:
        for w in ws[::2]:
            x, y, th = s
            xs, ys = [x], [y]
            for _ in range(dwa.T):
                x, y, th = step_unicycle(x, y, th, v, w)
                xs.append(float(x)); ys.append(float(y))
            bad = np.max(lookup(cost, np.array(xs), np.array(ys))) >= INSCRIBED
            ax[1].plot(xs, ys, color="#ff7f0e" if bad else "#1f77b4", lw=0.8, alpha=0.8)
    x, y, th = s; xs, ys = [x], [y]
    for _ in range(dwa.T):
        x, y, th = step_unicycle(x, y, th, vbest, wbest); xs.append(float(x)); ys.append(float(y))
    ax[1].plot(xs, ys, color="#d62728", lw=2.5)
    ax[1].plot(path[:, 0], path[:, 1], "k--", lw=1)
    ax[1].set_xlim(2.6, 5.6); ax[1].set_ylim(1.7, 4.7)
    ax[1].set_title("DWA 호 궤적 1.7 s: 주황=충돌 기각, 빨강=선택", fontsize=11)
    mp = MPPI(seed=0)
    for _ in range(15):                                   # 같은 상태에서 몇 번 반복해 웜 스타트 상태로 만든다
        mp(s, v0, w0, ctx)
    mp.U = np.vstack([mp.U[:1], mp.U[:-1]])             # 마지막 호출의 shift를 되돌려 표본과 맞춘다
    mp(s, v0, w0, ctx)
    ax[2].imshow(cost, origin="lower", extent=[0, W, 0, H], cmap="Greys", vmin=0, vmax=254)
    order = np.argsort(mp.wts)
    for k in order[::4]:
        ax[2].plot(mp.roll[k, :, 0], mp.roll[k, :, 1], color=plt.cm.viridis(min(1.0, mp.wts[k] / mp.wts.max())),
                   lw=0.6, alpha=0.6)
    mean_xy = np.einsum("k,ktc->tc", mp.wts, mp.roll)
    ax[2].plot(mean_xy[:, 0], mean_xy[:, 1], color="#d62728", lw=2.5)
    ax[2].plot(path[:, 0], path[:, 1], "k--", lw=1)
    ax[2].set_xlim(2.6, 5.6); ax[2].set_ylim(1.7, 4.7)
    ax[2].set_title(f"MPPI 표본 {mp.K}개 2.5 s (색=가중치), ESS={mp.ess:.0f}", fontsize=11)
    fig.tight_layout()
    fig.savefig("dwa-mppi-sampling.png", dpi=120)
    plt.close(fig)
    print(f"dwa window: v in [{vs[0]:.2f},{vs[-1]:.2f}], w in [{ws[0]:.2f},{ws[-1]:.2f}], "
          f"best=({vbest:.2f},{wbest:.2f}); mppi ESS={mp.ess:.1f}")


def mppi_noise_ablation(seeds=(0, 1, 2, 3, 4)):
    static, start, goal, scen = scenarios()
    print("\nMPPI noise ablation (replan_1hz, mean over seeds)")
    for kw in [dict(), dict(K=2000), dict(sigma=(0.2, 0.4)), dict(K=2000, sigma=(0.2, 0.4))]:
        for name in ["S1 정적 지도", "S2 미등록 상자"]:
            rs = [run_episode(MPPI(seed=sd, **kw), static, scen[name], start, goal, name) for sd in seeds]
            print(f"  K={kw.get('K', 500):4d} sigma={kw.get('sigma', (0.25, 0.8))} {name:8s} "
                  f"ok={sum(r.success for r in rs)}/{len(rs)} t={np.mean([r.t_goal for r in rs]):.1f}s "
                  f"jerk={np.mean([r.w_jerk for r in rs]):.2f} clear={np.mean([r.min_clear for r in rs]):.3f} "
                  f"comp={np.mean([r.ms_per_step for r in rs]):.2f}ms")


if __name__ == "__main__":
    occ, s, g, rows = experiment_inflation()
    plot_inflation(occ, s, g, rows)
    sampling_plot()
    static, start, goal, scen, results = experiment_local()
    table = summarize(results)
    plot_local(static, start, goal, scen, results, table)
    mppi_noise_ablation()
