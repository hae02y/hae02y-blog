"""처음 만나는 로보틱스 9장 실험: 구성공간, 그래프 탐색, 샘플링 기반 계획, CHOMP 방식 궤적 최적화.

실행: python experiment.py   (numpy, matplotlib 필요)
출력: 이 파일과 같은 폴더에 PNG 5장, 표준 출력에 본문 수치.
"""
from __future__ import annotations

import heapq
import math
import os
import time
import warnings

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False

warnings.filterwarnings("ignore", message="Mean of empty slice")
warnings.filterwarnings("ignore", message="All-NaN slice")

HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# 1. 2링크 팔의 구성공간
# ---------------------------------------------------------------------------
L1, L2 = 1.0, 0.8
# 작업공간 원형 장애물: (cx, cy, r)
OBSTACLES = [(1.1, 0.9, 0.25), (-0.6, 1.2, 0.3), (0.3, -1.3, 0.25)]
N_GRID = 180  # 관절 하나당 2도 간격


def arm_points(t1: float, t2: float, n: int = 12) -> np.ndarray:
    """두 링크 위에 균일하게 놓은 점들 (2n, 2)."""
    elbow = np.array([L1 * math.cos(t1), L1 * math.sin(t1)])
    tip = elbow + np.array([L2 * math.cos(t1 + t2), L2 * math.sin(t1 + t2)])
    s = np.linspace(0.0, 1.0, n)[:, None]
    return np.vstack([s * elbow, elbow + s * (tip - elbow)])


def in_collision(t1: float, t2: float) -> bool:
    pts = arm_points(t1, t2)
    for cx, cy, r in OBSTACLES:
        if np.any((pts[:, 0] - cx) ** 2 + (pts[:, 1] - cy) ** 2 <= r * r):
            return True
    return False


def build_cspace() -> tuple[np.ndarray, np.ndarray]:
    th = np.linspace(-math.pi, math.pi, N_GRID, endpoint=False)
    occ = np.zeros((N_GRID, N_GRID), dtype=bool)  # occ[i, j] = (theta1_i, theta2_j)
    for i, a in enumerate(th):
        for j, b in enumerate(th):
            occ[i, j] = in_collision(a, b)
    return th, occ


# ---------------------------------------------------------------------------
# 2. 격자 위 Dijkstra / A* (토러스: 각도는 -pi와 pi가 이어진다)
# ---------------------------------------------------------------------------
MOVES = [(di, dj) for di in (-1, 0, 1) for dj in (-1, 0, 1) if (di, dj) != (0, 0)]


def torus_dist(a: tuple[int, int], b: tuple[int, int], n: int) -> float:
    di = abs(a[0] - b[0]); di = min(di, n - di)
    dj = abs(a[1] - b[1]); dj = min(dj, n - dj)
    return math.hypot(di, dj)


def grid_search(occ: np.ndarray, start, goal, w: float = 1.0):
    """w=0이면 Dijkstra, w=1이면 A*, w>1이면 가중 A*. (비용, 경로, 확장 수, 확장 집합)"""
    n = occ.shape[0]
    g = {start: 0.0}
    parent = {start: None}
    closed = set()
    pq = [(w * torus_dist(start, goal, n), 0.0, start)]
    while pq:
        f, gc, u = heapq.heappop(pq)
        if u in closed:
            continue
        closed.add(u)
        if u == goal:
            path = [u]
            while parent[path[-1]] is not None:
                path.append(parent[path[-1]])
            return gc, path[::-1], len(closed), closed
        for di, dj in MOVES:
            v = ((u[0] + di) % n, (u[1] + dj) % n)
            if occ[v] or v in closed:
                continue
            ng = gc + math.hypot(di, dj)
            if ng < g.get(v, math.inf):
                g[v] = ng
                parent[v] = u
                heapq.heappush(pq, (ng + w * torus_dist(v, goal, n), ng, v))
    return math.inf, [], len(closed), closed


# ---------------------------------------------------------------------------
# 3. 2D 점 로봇 RRT / RRT*
# ---------------------------------------------------------------------------
WORLD = 10.0
RECTS = [(2.0, 0.0, 3.0, 6.5), (6.0, 3.5, 7.0, 10.0), (3.5, 8.0, 5.0, 9.0)]  # (x0, y0, x1, y1)
START = np.array([0.5, 0.5])
GOAL = np.array([9.5, 9.5])
GOAL_R = 0.4
ETA = 0.5  # steer 최대 거리


class Counter:
    calls = 0


def seg_hits_rect(p, q, rect) -> bool:
    """Liang-Barsky 클리핑으로 선분-AABB 교차를 정확히 판정."""
    x0, y0, x1, y1 = rect
    dx, dy = q[0] - p[0], q[1] - p[1]
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-dx, p[0] - x0), (dx, x1 - p[0]), (-dy, p[1] - y0), (dy, y1 - p[1])):
        if pk == 0.0:
            if qk < 0.0:
                return False
        else:
            t = qk / pk
            if pk < 0.0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
    return True


def collision_free(p, q, rects=RECTS) -> bool:
    Counter.calls += 1
    return not any(seg_hits_rect(p, q, r) for r in rects)


def point_free(p, rects=RECTS) -> bool:
    return not any(r[0] <= p[0] <= r[2] and r[1] <= p[1] <= r[3] for r in rects)


def free_area(rects=RECTS) -> float:
    return WORLD * WORLD - sum((r[2] - r[0]) * (r[3] - r[1]) for r in rects)


def steer(a, b):
    d = np.linalg.norm(b - a)
    return b.copy() if d <= ETA else a + (b - a) * (ETA / d)


def plan(n_iter: int, star: bool, seed: int, checkpoints, rects=RECTS, goal_bias=0.05):
    rng = np.random.default_rng(seed)
    nodes = np.zeros((n_iter + 1, 2)); nodes[0] = START
    parent = np.full(n_iter + 1, -1); cost = np.zeros(n_iter + 1)
    n = 1
    d = 2
    gamma_min = (2 * (1 + 1 / d)) ** (1 / d) * (free_area(rects) / math.pi) ** (1 / d)
    gamma = 1.1 * gamma_min
    goal_nodes: list[int] = []
    history = {}
    first_hit = None
    Counter.calls = 0
    for it in range(1, n_iter + 1):
        x_rand = GOAL.copy() if rng.random() < goal_bias else rng.uniform(0, WORLD, 2)
        dist = np.linalg.norm(nodes[:n] - x_rand, axis=1)
        i_near = int(np.argmin(dist))
        x_new = steer(nodes[i_near], x_rand)
        if point_free(x_new, rects) and collision_free(nodes[i_near], x_new, rects):
            best_parent, best_cost = i_near, cost[i_near] + np.linalg.norm(x_new - nodes[i_near])
            near_idx = np.array([], dtype=int)
            if star:
                r = min(gamma * math.sqrt(math.log(n + 1) / (n + 1)), ETA)
                dn = np.linalg.norm(nodes[:n] - x_new, axis=1)
                near_idx = np.nonzero(dn <= r)[0]
                for j in near_idx:  # 1) 가장 싼 부모 고르기
                    c = cost[j] + dn[j]
                    if c < best_cost and collision_free(nodes[j], x_new, rects):
                        best_parent, best_cost = int(j), c
            nodes[n] = x_new; parent[n] = best_parent; cost[n] = best_cost
            if star:
                for j in near_idx:  # 2) 재배선(rewire)
                    c = best_cost + np.linalg.norm(nodes[j] - x_new)
                    if c < cost[j] and collision_free(x_new, nodes[j], rects):
                        delta = cost[j] - c
                        parent[j] = n
                        # 자손 비용 갱신
                        stack = [int(j)]
                        cost[j] = c
                        while stack:
                            k = stack.pop()
                            ch = np.nonzero(parent[:n] == k)[0]
                            for m in ch:
                                if m != k:
                                    cost[m] -= delta
                                    stack.append(int(m))
            if np.linalg.norm(x_new - GOAL) <= GOAL_R:
                goal_nodes.append(n)
                if first_hit is None:
                    first_hit = it
            n += 1
        if it in checkpoints:
            best = min((cost[k] + np.linalg.norm(nodes[k] - GOAL) for k in goal_nodes), default=math.nan)
            history[it] = best
    best_k = min(goal_nodes, key=lambda k: cost[k] + np.linalg.norm(nodes[k] - GOAL)) if goal_nodes else None
    return dict(nodes=nodes[:n], parent=parent[:n], cost=cost[:n], history=history,
                best_k=best_k, first_hit=first_hit, calls=Counter.calls, gamma=gamma, gamma_min=gamma_min)


def extract_path(res) -> np.ndarray:
    k = res["best_k"]
    pts = [GOAL.copy()]
    while k != -1:
        pts.append(res["nodes"][k]); k = res["parent"][k]
    return np.array(pts[::-1])


def path_len(p: np.ndarray) -> float:
    return float(np.sum(np.linalg.norm(np.diff(p, axis=0), axis=1)))


def shortcut(path: np.ndarray, iters: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    p = [q.copy() for q in path]
    for _ in range(iters):
        if len(p) < 3:
            break
        i, j = sorted(rng.choice(len(p), 2, replace=False))
        if j - i < 2:
            continue
        if collision_free(p[i], p[j]):
            p = p[: i + 1] + p[j:]
    return np.array(p)


def visibility_optimum(rects=RECTS, eps=1e-6) -> float:
    """사각형 장애물에서 최단 경로는 꼭짓점을 잇는 가시성 그래프 위에 있다."""
    pts = [START, GOAL]
    for x0, y0, x1, y1 in rects:
        for x in (x0 - eps, x1 + eps):
            for y in (y0 - eps, y1 + eps):
                if 0 <= x <= WORLD and 0 <= y <= WORLD:
                    pts.append(np.array([x, y]))
    m = len(pts)
    dist = [math.inf] * m; dist[0] = 0.0
    pq = [(0.0, 0)]
    done = set()
    while pq:
        d, u = heapq.heappop(pq)
        if u in done:
            continue
        done.add(u)
        for v in range(m):
            if v not in done and not any(seg_hits_rect(pts[u], pts[v], r) for r in rects):
                nd = d + float(np.linalg.norm(pts[u] - pts[v]))
                if nd < dist[v]:
                    dist[v] = nd; heapq.heappush(pq, (nd, v))
    return dist[1]


def trapezoid_time(length: float, vmax: float, amax: float) -> tuple[float, bool]:
    """정지-정지 사다리꼴 속도 프로파일의 총 시간. (시간, 최고속도 도달 여부)"""
    d_acc = vmax * vmax / amax  # 가속+감속 구간 거리 합
    if length >= d_acc:
        return length / vmax + vmax / amax, True
    return 2 * math.sqrt(length / amax), False


def main() -> None:
    # ---------------- 1. C-space ----------------
    t0 = time.time()
    th, occ = build_cspace()
    print(f"[C-space] grid={N_GRID}x{N_GRID}, C-obstacle 비율={occ.mean():.3f}, 계산 {time.time()-t0:.1f}s")

    def idx(a_deg: float) -> int:
        return int(round((math.radians(a_deg) + math.pi) / (2 * math.pi) * N_GRID)) % N_GRID

    start = (idx(-30), idx(20))
    goal = (idx(160), idx(30))
    assert not occ[start] and not occ[goal]
    results = {}
    for name, w in (("Dijkstra", 0.0), ("A*", 1.0), ("가중 A* (w=3)", 3.0)):
        c, path, nexp, closed = grid_search(occ, start, goal, w)
        results[name] = (c, path, nexp, closed)
        print(f"[grid] {name:14s} cost={c*360/N_GRID:7.2f}deg  expansions={nexp}")

    # 그림 1: 작업공간 + C-space + A* 경로
    fig, axs = plt.subplots(1, 2, figsize=(11, 5.2))
    ax = axs[0]
    for cx, cy, r in OBSTACLES:
        ax.add_patch(plt.Circle((cx, cy), r, color="#444"))
    _, path, _, _ = results["A*"]
    for k in np.linspace(0, len(path) - 1, 7).astype(int):
        a, b = th[path[k][0]], th[path[k][1]]
        pts = arm_points(a, b, 2)
        col = "#1f6feb" if k not in (0, len(path) - 1) else ("#2da44e" if k == 0 else "#cf222e")
        ax.plot([0, pts[1, 0], pts[3, 0]], [0, pts[1, 1], pts[3, 1]], "-o", color=col, ms=3, lw=2,
                alpha=0.9 if k in (0, len(path) - 1) else 0.35)
    ax.set_aspect("equal"); ax.set_xlim(-2, 2); ax.set_ylim(-2, 2)
    ax.set_title("작업공간: 팔과 원형 장애물 (초록 시작, 빨강 목표)")
    ax.grid(alpha=0.2)
    ax = axs[1]
    deg = np.degrees(th)
    ax.imshow(occ.T, origin="lower", extent=[-180, 180, -180, 180], cmap="Greys", vmin=0, vmax=1.6)
    pp = np.array([[deg[i], deg[j]] for i, j in path])
    jumps = np.where(np.abs(np.diff(pp, axis=0)).max(axis=1) > 90)[0]
    for seg in np.split(pp, jumps + 1):
        ax.plot(seg[:, 0], seg[:, 1], color="#1f6feb", lw=2)
    ax.plot(*pp[0], "o", color="#2da44e", ms=8); ax.plot(*pp[-1], "o", color="#cf222e", ms=8)
    ax.set_xlabel("θ1 (도)"); ax.set_ylabel("θ2 (도)")
    ax.set_title("구성공간: 회색이 C-장애물, 파랑은 A* 경로")
    fig.tight_layout(); fig.savefig(os.path.join(HERE, "cspace-2link.png"), dpi=130); plt.close(fig)

    # 그림 2: 확장 노드 비교
    fig, axs = plt.subplots(1, 3, figsize=(13, 5.2))
    for ax, name in zip(axs, results):
        c, path, nexp, closed = results[name]
        img = np.zeros((N_GRID, N_GRID, 3)) + 1.0
        img[occ] = [0.35, 0.35, 0.35]
        for (i, j) in closed:
            img[i, j] = [0.62, 0.78, 1.0]
        for (i, j) in path:
            img[i, j] = [0.8, 0.13, 0.18]
        ax.imshow(np.transpose(img, (1, 0, 2)), origin="lower", extent=[-180, 180, -180, 180])
        ax.set_title(f"{name}\n확장 {nexp:,}개 · 비용 {c*360/N_GRID:.1f}도")
        ax.set_xlabel("θ1 (도)")
    axs[0].set_ylabel("θ2 (도)")
    fig.suptitle("같은 C-space 격자에서 확장한 노드(하늘색)와 경로(빨강)", y=0.99)
    fig.tight_layout(rect=(0, 0, 1, 0.95)); fig.savefig(os.path.join(HERE, "astar-vs-dijkstra.png"), dpi=130); plt.close(fig)

    # 차원의 저주: 관절당 50칸 격자의 셀 수
    print("[curse] cells(50 per joint):", {d: f"{50**d:.2e}" for d in (2, 3, 6, 7)})

    # ---------------- 3. RRT vs RRT* ----------------
    opt = visibility_optimum()
    print(f"[rrt] 가시성 그래프 최적 비용 c*={opt:.3f}")
    N_IT = 3000
    cps = set(range(100, N_IT + 1, 100))
    seeds = range(10)
    hist = {"RRT": [], "RRT*": []}
    calls = {"RRT": [], "RRT*": []}
    keep = {}
    for star, name in ((False, "RRT"), (True, "RRT*")):
        t0 = time.time()
        for s in seeds:
            res = plan(N_IT, star, s, cps)
            hist[name].append([res["history"][c] for c in sorted(cps)])
            calls[name].append(res["calls"])
            if s == 0:
                keep[name] = res
        H = np.array(hist[name])
        found = {c: int(np.isfinite(H[:, c // 100 - 1]).sum()) for c in (300, 500, 1000, 3000)}
        print(f"[rrt] {name:4s} 해를 찾은 시드 수 {found}")
        print(f"[rrt] {name:4s} 평균비용(찾은 시드만)@500={np.nanmean(H[:,4]):.3f} @1000={np.nanmean(H[:,9]):.3f} "
              f"@3000={np.nanmean(H[:,-1]):.3f} (min {np.nanmin(H[:,-1]):.3f}, max {np.nanmax(H[:,-1]):.3f}) "
              f"충돌검사 평균 {np.mean(calls[name]):.0f}회, {time.time()-t0:.1f}s")
    print(f"[rrt] gamma_min={keep['RRT*']['gamma_min']:.3f}, 사용 gamma={keep['RRT*']['gamma']:.3f}")

    fig, axs = plt.subplots(1, 2, figsize=(12, 4.8), gridspec_kw={"width_ratios": [1.3, 1]})
    ax = axs[0]
    xs = sorted(cps)
    for name, col in (("RRT", "#8c959f"), ("RRT*", "#1f6feb")):
        H = np.array(hist[name])
        ax.plot(xs, H.T, color=col, alpha=0.18, lw=1)
        ax.plot(xs, np.nanmean(H, axis=0), color=col, lw=2.5, label=f"{name} 평균 (해를 찾은 시드)")
    ax.axhline(opt, color="#cf222e", ls="--", lw=1.5, label=f"최적 비용 c* = {opt:.2f}")
    ax.set_xlabel("반복 횟수"); ax.set_ylabel("찾은 최단 경로 길이")
    ax.set_title("반복이 늘어도 RRT는 제자리, RRT*는 c*로 다가간다")
    ax.legend(); ax.grid(alpha=0.25)
    ax.set_ylim(opt - 0.5, None)
    ax = axs[1]
    for r in RECTS:
        ax.add_patch(plt.Rectangle((r[0], r[1]), r[2] - r[0], r[3] - r[1], color="#444"))
    for name, col in (("RRT", "#8c959f"), ("RRT*", "#1f6feb")):
        p = extract_path(keep[name])
        ax.plot(p[:, 0], p[:, 1], color=col, lw=2.2, label=f"{name}: {path_len(p):.2f}")
    res = keep["RRT*"]
    for k in range(1, len(res["nodes"])):
        a, b = res["nodes"][k], res["nodes"][res["parent"][k]]
        ax.plot([a[0], b[0]], [a[1], b[1]], color="#1f6feb", lw=0.3, alpha=0.25)
    ax.plot(*START, "o", color="#2da44e", ms=8); ax.plot(*GOAL, "o", color="#cf222e", ms=8)
    ax.set_xlim(0, WORLD); ax.set_ylim(0, WORLD); ax.set_aspect("equal")
    ax.set_title("시드 0, 3000회 후 경로 (옅은 선은 RRT* 트리)")
    ax.legend(loc="lower right", fontsize=9)
    fig.tight_layout(); fig.savefig(os.path.join(HERE, "rrt-vs-rrtstar.png"), dpi=130); plt.close(fig)

    # 숏컷 후처리
    p = extract_path(keep["RRT"])
    before = path_len(p)
    Counter.calls = 0
    sc = shortcut(p, 200, 0)
    print(f"[shortcut] RRT 경로 {before:.3f} ({len(p)}점) -> {path_len(sc):.3f} ({len(sc)}점), 충돌검사 {Counter.calls}회")
    for vmax, amax in ((1.0, 0.5), (1.0, 1.0)):
        # 꼭짓점마다 정지한다고 가정한 구간별 사다리꼴 시간 합
        segs = np.linalg.norm(np.diff(sc, axis=0), axis=1)
        tot = sum(trapezoid_time(L, vmax, amax)[0] for L in segs)
        whole = trapezoid_time(path_len(sc), vmax, amax)[0]
        print(f"[time] vmax={vmax}, amax={amax}: 꼭짓점 정지 {tot:.2f}s, 정지 없이 한 번에(곡률 무시) {whole:.2f}s")

    # ---------------- 4. 좁은 통로 ----------------
    print("[narrow] 벽 가운데 통로 폭별 RRT 첫 해 반복수 (시드 20개, 상한 4000)")
    widths = (1.0, 0.5, 0.2, 0.1, 0.05)
    for wdt in widths:
        lo, hi = 5.0 - wdt / 2, 5.0 + wdt / 2
        rects = [(4.5, 0.0, 5.5, lo), (4.5, hi, 5.5, WORLD)]
        hits = []
        for s in range(20):
            res = plan(4000, False, 100 + s, set(), rects=rects)
            hits.append(res["first_hit"] if res["first_hit"] is not None else math.inf)
        h = np.array(hits)
        ok = np.isfinite(h)
        med = np.median(h[ok]) if ok.any() else math.nan
        print(f"[narrow] width={wdt:4.2f}: 성공 {ok.sum()}/20, 성공 시 중앙값 {med:.0f}회")

    # 그림 4: 차원의 저주
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    dims = np.arange(1, 8)
    ax.semilogy(dims, 50.0 ** dims, "o-", color="#1f6feb", label="관절당 50칸 격자의 셀 수")
    ax.axhline(1e9, color="#cf222e", ls="--", lw=1.2, label="10억 개")
    ax.set_xlabel("구성공간 차원 (관절 수)"); ax.set_ylabel("셀 수 (로그 축)")
    ax.set_title("격자 해상도를 고정하면 셀 수는 차원에 지수로 는다")
    ax.legend(); ax.grid(alpha=0.25, which="both")
    fig.tight_layout(); fig.savefig(os.path.join(HERE, "curse-of-dimensionality.png"), dpi=130); plt.close(fig)

    # ---------------- 5. CHOMP ----------------
    print("[chomp] 웨이포인트 40개, eps=0.6, lambda=4.0, 400회 공변 경사 하강")
    straight = np.linspace(START, GOAL, 40)
    from_sc = resample(sc, 40)
    fig, ax = plt.subplots(figsize=(5.6, 5.6))
    for r in RECTS:
        ax.add_patch(plt.Rectangle((r[0], r[1]), r[2] - r[0], r[3] - r[1], color="#8b949e"))
    for name, init, col in (("직선 초기화", straight, "#cf222e"), ("숏컷 RRT 초기화", from_sc, "#1f6feb")):
        out, hist = chomp(init)
        ok = all(collision_free(out[i], out[i + 1]) for i in range(len(out) - 1))
        print(f"[chomp] {name}: 길이 {path_len(init):.3f} -> {path_len(out):.3f}, 최소 여유 {clearance(init):.3f} -> {clearance(out):.3f}, "
              f"장애물 비용 {hist[0]:.3f} -> {hist[-1]:.3f}, 충돌 없음={ok}")
        ax.plot(init[:, 0], init[:, 1], ls=":", color=col, lw=1.2)
        ax.plot(out[:, 0], out[:, 1], "-", color=col, lw=2.0, label=f"{name} → 최적화 ({'충돌 없음' if ok else '충돌'})")
    ax.plot(*START, "o", color="#2da44e", ms=8); ax.plot(*GOAL, "o", color="#cf222e", ms=8)
    ax.set_xlim(0, WORLD); ax.set_ylim(0, WORLD); ax.set_aspect("equal")
    ax.set_title("CHOMP 방식 궤적 최적화: 점선은 초기값, 실선은 결과")
    ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout(); fig.savefig(os.path.join(HERE, "chomp-local-minima.png"), dpi=130); plt.close(fig)


# ---------------- 5. 최적화 기반 궤적 계획 (CHOMP 방식) ----------------
def rect_sdf(pt, rect):
    """축 정렬 사각형까지의 부호 거리와 그 기울기. 안쪽이면 음수."""
    x0, y0, x1, y1 = rect
    c = np.array([(x0 + x1) / 2, (y0 + y1) / 2]); h = np.array([(x1 - x0) / 2, (y1 - y0) / 2])
    d = np.abs(pt - c) - h
    sgn = np.sign(pt - c); sgn[sgn == 0] = 1.0
    if np.all(d <= 0):                       # 안쪽: 가장 가까운 변 쪽으로
        k = int(np.argmax(d)); g = np.zeros(2); g[k] = sgn[k]
        return float(d[k]), g
    dpos = np.maximum(d, 0.0); n = np.linalg.norm(dpos)
    return float(n), sgn * dpos / n


def obstacle_cost(pt, eps):
    """CHOMP의 장애물 비용 c(d)와 기울기. 가장 가까운 사각형 기준."""
    d, g = min((rect_sdf(pt, r) for r in RECTS), key=lambda t: t[0])
    if d < 0:
        return -d + eps / 2, -g
    if d <= eps:
        return (d - eps) ** 2 / (2 * eps), (d - eps) / eps * g
    return 0.0, np.zeros(2)


def clearance(path) -> float:
    fine = np.vstack([np.linspace(path[i], path[i + 1], 20) for i in range(len(path) - 1)])
    return min(min(rect_sdf(q, r)[0] for r in RECTS) for q in fine)


def resample(path, n):
    seg = np.linalg.norm(np.diff(path, axis=0), axis=1)
    sc = np.concatenate([[0], np.cumsum(seg)])
    t = np.linspace(0, sc[-1], n)
    return np.column_stack([np.interp(t, sc, path[:, 0]), np.interp(t, sc, path[:, 1])])


def chomp(init, iters=400, eps=0.6, lam=4.0, eta=0.02):
    """공변 경사 하강: 내부 웨이포인트만 움직이고 양 끝은 고정."""
    xi = init[1:-1].copy(); n = len(xi)
    K = np.eye(n) * 2 - np.eye(n, k=1) - np.eye(n, k=-1)   # 유한 차분 A = K (경계 포함)
    Ainv = np.linalg.inv(K)
    bnd = np.zeros((n, 2)); bnd[0] = -init[0]; bnd[-1] = -init[-1]
    hist = []
    for _ in range(iters):
        g_smooth = K @ xi + bnd                             # 1/2 |D xi|^2 의 기울기
        g_obs = np.zeros_like(xi); c_tot = 0.0
        for i in range(n):
            c, g = obstacle_cost(xi[i], eps)
            g_obs[i] = g; c_tot += c
        xi = xi - eta * Ainv @ (g_smooth + lam * g_obs)     # 공변 갱신: A^-1 로 전처리
        hist.append(c_tot)
    return np.vstack([init[0], xi, init[-1]]), hist


if __name__ == "__main__":
    main()
