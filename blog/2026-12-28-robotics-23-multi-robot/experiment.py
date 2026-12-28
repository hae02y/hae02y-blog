"""처음 만나는 로보틱스 23장 — 여러 로봇이 함께 일하기 실험 코드.

실험 네 가지:
  1. 격자 MAPF: 우선순위 계획(prioritized planning) vs CBS (sum of costs, 실행 시간)
  2. ORCA: 원 위의 N개 에이전트가 반대편으로 건너가기 (궤적, 최소 거리)
  3. 작업 할당: 헝가리안(최적) vs 탐욕 vs 경매(Bertsekas auction)
  4. 합의(consensus): 그래프 라플라시안의 λ2와 수렴 속도

실행: python experiment.py  (numpy, scipy, matplotlib)
"""
from __future__ import annotations

import heapq
import itertools
import math
import time
from collections import deque
from dataclasses import dataclass, field

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
from scipy.optimize import linear_sum_assignment

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False


def log_fmt(ax):
    """로그 축 눈금을 1e-3 형식으로 (한글 글꼴에 수학 기호 마이너스가 없어서)."""
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda y, _: f"1e{int(round(np.log10(y)))}" if y > 0 else "0"))

# ---------------------------------------------------------------------------
# 1. 격자 MAPF
# ---------------------------------------------------------------------------
MOVES = [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)]  # 대기 + 4방향


def neighbors(grid, cell):
    r, c = cell
    for dr, dc in MOVES:
        nr, nc = r + dr, c + dc
        if 0 <= nr < grid.shape[0] and 0 <= nc < grid.shape[1] and not grid[nr, nc]:
            yield (nr, nc)


def bfs_dist(grid, goal):
    """목표에서 모든 칸까지 최단 거리: 저수준 A*의 완벽한 공간 휴리스틱."""
    dist = {goal: 0}
    q = deque([goal])
    while q:
        u = q.popleft()
        for v in neighbors(grid, u):
            if v != u and v not in dist:
                dist[v] = dist[u] + 1
                q.append(v)
    return dist


@dataclass
class Constraints:
    vertex: set = field(default_factory=set)          # (cell, t): t 시각에 cell 금지
    edge: set = field(default_factory=set)            # (u, v, t): t-1→t에 u→v 이동 금지
    permanent: dict = field(default_factory=dict)     # cell -> t0: t>=t0 이면 금지 (PP 전용)

    def blocked(self, u, v, t):
        if (v, t) in self.vertex or (u, v, t) in self.edge:
            return True
        t0 = self.permanent.get(v)
        return t0 is not None and t >= t0

    def last_time_on(self, cell):
        ts = [t for (c, t) in self.vertex if c == cell]
        return max(ts) if ts else -1


def space_time_astar(grid, start, goal, h, cons: Constraints, max_t):
    """시공간 A*. 목표에 도착한 뒤 영원히 머물 수 있어야 해를 인정한다."""
    if goal in cons.permanent:
        return None
    last = cons.last_time_on(goal)
    open_ = [(h[start], 0, start, 0)]
    parent = {(start, 0): None}
    tie = itertools.count()
    while open_:
        f, _, cell, t = heapq.heappop(open_)
        if cell == goal and t > last:
            path = []
            node = (cell, t)
            while node is not None:
                path.append(node[0])
                node = parent[node]
            return path[::-1]
        if t >= max_t:
            continue
        for nxt in neighbors(grid, cell):
            if cons.blocked(cell, nxt, t + 1):
                continue
            key = (nxt, t + 1)
            if key in parent:
                continue
            parent[key] = (cell, t)
            heapq.heappush(open_, (t + 1 + h[nxt], next(tie), nxt, t + 1))
    return None


def pos(path, t):
    return path[t] if t < len(path) else path[-1]


def first_conflict(paths):
    T = max(len(p) for p in paths)
    for t in range(T):
        for i, j in itertools.combinations(range(len(paths)), 2):
            if pos(paths[i], t) == pos(paths[j], t):
                return ("vertex", i, j, pos(paths[i], t), t)
            if t > 0 and pos(paths[i], t) == pos(paths[j], t - 1) and pos(paths[j], t) == pos(paths[i], t - 1):
                return ("edge", i, j, (pos(paths[i], t - 1), pos(paths[i], t)), t)
    return None


def soc(paths, goals):
    """sum of costs: 각 에이전트가 목표에 마지막으로 도착한 시각의 합."""
    total = 0
    for p, g in zip(paths, goals):
        k = len(p) - 1
        while k > 0 and p[k - 1] == g:
            k -= 1
        total += k
    return total


def cbs(grid, starts, goals, max_nodes=20000, time_limit=10.0):
    n = len(starts)
    hs = [bfs_dist(grid, g) for g in goals]
    max_t = grid.size * 2
    root_cons = [Constraints() for _ in range(n)]
    paths = [space_time_astar(grid, s, g, h, c, max_t) for s, g, h, c in zip(starts, goals, hs, root_cons)]
    if any(p is None for p in paths):
        return None, 0
    tie = itertools.count()
    open_ = [(soc(paths, goals), next(tie), root_cons, paths)]
    expanded = 0
    t0 = time.perf_counter()
    while open_:
        cost, _, cons, paths = heapq.heappop(open_)
        expanded += 1
        if expanded > max_nodes or time.perf_counter() - t0 > time_limit:
            return None, expanded
        conf = first_conflict(paths)
        if conf is None:
            return paths, expanded
        kind, i, j, where, t = conf
        for agent in (i, j):
            new_cons = [Constraints(set(c.vertex), set(c.edge)) for c in cons]
            if kind == "vertex":
                new_cons[agent].vertex.add((where, t))
            else:
                u, v = where
                if agent == i:
                    new_cons[agent].edge.add((u, v, t))
                else:
                    new_cons[agent].edge.add((v, u, t))
            new_path = space_time_astar(grid, starts[agent], goals[agent], hs[agent], new_cons[agent], max_t)
            if new_path is None:
                continue
            new_paths = list(paths)
            new_paths[agent] = new_path
            heapq.heappush(open_, (soc(new_paths, goals), next(tie), new_cons, new_paths))
    return None, expanded


def prioritized(grid, starts, goals, order=None):
    n = len(starts)
    order = list(range(n)) if order is None else order
    hs = [bfs_dist(grid, g) for g in goals]
    max_t = grid.size * 2
    reserved = Constraints()
    paths = [None] * n
    for a in order:
        # 아직 계획 안 된(낮은 우선순위) 에이전트는 무시한다.
        p = space_time_astar(grid, starts[a], goals[a], hs[a], reserved, max_t)
        if p is None:
            return None
        paths[a] = p
        for t, cell in enumerate(p):
            reserved.vertex.add((cell, t))
            if t > 0:
                reserved.edge.add((cell, p[t - 1], t))  # 맞바꾸기(swap) 금지
        reserved.permanent[p[-1]] = len(p)  # 도착 이후 목표 칸 점유
    return paths


def random_instance(rng, size, density, k):
    while True:
        grid = rng.random((size, size)) < density
        free = [tuple(x) for x in np.argwhere(~grid)]
        if len(free) < 2 * k:
            continue
        idx = rng.choice(len(free), 2 * k, replace=False)
        starts = [free[i] for i in idx[:k]]
        goals = [free[i] for i in idx[k:]]
        if all(g in bfs_dist(grid, s) for s, g in zip(starts, goals)):
            return grid, starts, goals


def corridor_instance():
    """우선순위 계획이 실패하는 손 예제: 폭 1 복도와 옆 주머니 하나.

    a0(우선)은 복도 왼쪽에서 오른쪽 끝으로, a1은 오른쪽 끝에서 왼쪽 끝으로 간다.
    a0이 먼저 최단 경로를 예약하면 a1은 주머니로 비켜야 한다. 순서를 바꿔도 같은 구조다.
    주머니 입구가 a0의 목표 칸이면 PP는 실패하고 CBS는 대기를 포함한 해를 찾는다.
    """
    g = np.ones((3, 5), dtype=bool)
    g[1, :] = False       # 복도 (1,0)~(1,4)
    g[0, 3] = False       # 주머니 (0,3)
    starts = [(1, 0), (1, 4)]
    goals = [(1, 3), (1, 1)]
    return g, starts, goals


def run_mapf(rng):
    print("\n=== 1. 격자 MAPF: 우선순위 계획 vs CBS ===")
    g, s, gl = corridor_instance()
    pp = prioritized(g, s, gl)
    pp_rev = prioritized(g, s, gl, order=[1, 0])
    cb, nodes = cbs(g, s, gl)
    print(f"[복도 예제] PP(0→1) 성공={pp is not None}, PP(1→0) 성공={pp_rev is not None}, "
          f"CBS SOC={soc(cb, gl) if cb else None}, CT 노드 {nodes}")
    if cb:
        for a, p in enumerate(cb):
            print(f"  CBS a{a}: {p}")
    if pp_rev:
        print(f"  PP(1→0) SOC={soc(pp_rev, gl)}")

    ks = [2, 4, 6, 8, 10]
    trials = 30
    size, density = 8, 0.2
    stats = {}
    for k in ks:
        pp_ok = cbs_ok = 0
        ratios, t_pp, t_cbs, ct_nodes = [], [], [], []
        for _ in range(trials):
            grid, starts, goals = random_instance(rng, size, density, k)
            t0 = time.perf_counter()
            p1 = prioritized(grid, starts, goals)
            t_pp.append(time.perf_counter() - t0)
            t0 = time.perf_counter()
            p2, nodes = cbs(grid, starts, goals, max_nodes=2000, time_limit=float("inf"))  # 노드 상한만 두어 결과를 결정적으로
            t_cbs.append(time.perf_counter() - t0)
            if p1 is not None:
                assert first_conflict(p1) is None
                pp_ok += 1
            if p2 is not None:
                assert first_conflict(p2) is None
                cbs_ok += 1
                ct_nodes.append(nodes)
            if p1 is not None and p2 is not None:
                ratios.append(soc(p1, goals) / soc(p2, goals))
        stats[k] = dict(pp_ok=pp_ok, cbs_ok=cbs_ok, ratio=np.mean(ratios), ratio_max=np.max(ratios),
                        subopt=np.mean(np.array(ratios) > 1.0 + 1e-9),
                        t_pp=np.median(t_pp), t_cbs=np.median(t_cbs), t_cbs_max=np.max(t_cbs),
                        ct_med=np.median(ct_nodes), ct_max=np.max(ct_nodes))
        s_ = stats[k]
        print(f"k={k:2d}: PP 성공 {pp_ok}/{trials}, CBS 성공 {cbs_ok}/{trials}, "
              f"SOC 비율(PP/CBS) 평균 {s_['ratio']:.4f} 최대 {s_['ratio_max']:.3f}, PP가 더 비싼 비율 {s_['subopt']:.2f}, "
              f"시간 중앙값 PP {s_['t_pp']*1e3:.1f}ms / CBS {s_['t_cbs']*1e3:.1f}ms (CBS 최대 {s_['t_cbs_max']:.2f}s), "
              f"CT 노드 중앙값 {s_['ct_med']:.0f} 최대 {s_['ct_max']}")

    fig, ax = plt.subplots(1, 2, figsize=(11, 4.2))
    ax[0].plot(ks, [stats[k]["ratio"] for k in ks], "o-", color="#2563eb", label="평균")
    ax[0].plot(ks, [stats[k]["ratio_max"] for k in ks], "s--", color="#94a3b8", label="최대")
    ax[0].axhline(1.0, color="k", lw=0.8)
    ax[0].set_xlabel("에이전트 수 k")
    ax[0].set_ylabel("SOC 비율 (우선순위 계획 / CBS)")
    ax[0].set_title("우선순위 계획의 비용 손실 (8×8, 장애물 20%)")
    ax[0].legend()
    ax[0].grid(alpha=0.3)
    ax[1].semilogy(ks, [stats[k]["t_pp"] * 1e3 for k in ks], "o-", color="#2563eb", label="우선순위 계획 (중앙값)")
    ax[1].semilogy(ks, [stats[k]["t_cbs"] * 1e3 for k in ks], "o-", color="#dc2626", label="CBS (중앙값)")
    ax[1].semilogy(ks, [stats[k]["t_cbs_max"] * 1e3 for k in ks], "s--", color="#fca5a5", label="CBS (최대)")
    ax[1].set_xlabel("에이전트 수 k")
    ax[1].set_ylabel("실행 시간 (ms, 로그)")
    ax[1].set_title("실행 시간: CBS는 충돌 수에 따라 폭증한다")
    ax[1].legend()
    ax[1].grid(alpha=0.3, which="both")
    log_fmt(ax[1])
    fig.tight_layout()
    fig.savefig("mapf-pp-vs-cbs.png", dpi=150)
    plt.close(fig)
    return stats


# ---------------------------------------------------------------------------
# 2. ORCA (RVO2 라이브러리의 2D 선형 계획 구조를 따라 단순화)
# ---------------------------------------------------------------------------
EPS = 1e-9


def det(a, b):
    return a[0] * b[1] - a[1] * b[0]


@dataclass
class Line:
    point: np.ndarray
    direction: np.ndarray  # 허용 반평면은 direction의 왼쪽


def lp1(lines, i, radius, opt, direction_opt):
    L = lines[i]
    dot = L.point @ L.direction
    disc = dot * dot + radius * radius - L.point @ L.point
    if disc < 0:
        return None
    sq = math.sqrt(disc)
    t_left, t_right = -dot - sq, -dot + sq
    for j in range(i):
        denom = det(L.direction, lines[j].direction)
        numer = det(lines[j].direction, L.point - lines[j].point)
        if abs(denom) <= EPS:
            if numer < 0:
                return None
            continue
        t = numer / denom
        if denom >= 0:
            t_right = min(t_right, t)
        else:
            t_left = max(t_left, t)
        if t_left > t_right:
            return None
    if direction_opt:
        t = t_right if opt @ L.direction > 0 else t_left
    else:
        t = float(np.clip(L.direction @ (opt - L.point), t_left, t_right))
    return L.point + t * L.direction


def lp2(lines, radius, opt, direction_opt=False):
    if direction_opt:
        result = opt * radius
    elif opt @ opt > radius * radius:
        result = opt / np.linalg.norm(opt) * radius
    else:
        result = opt.copy()
    for i, L in enumerate(lines):
        if det(L.direction, L.point - result) > 0:
            r = lp1(lines, i, radius, opt, direction_opt)
            if r is None:
                return i, result
            result = r
    return len(lines), result


def lp3(lines, begin, radius, result):
    distance = 0.0
    for i in range(begin, len(lines)):
        if det(lines[i].direction, lines[i].point - result) > distance:
            proj = []
            for j in range(i):
                d = det(lines[i].direction, lines[j].direction)
                if abs(d) <= EPS:
                    if lines[i].direction @ lines[j].direction > 0:
                        continue
                    pt = 0.5 * (lines[i].point + lines[j].point)
                else:
                    pt = lines[i].point + (det(lines[j].direction, lines[i].point - lines[j].point) / d) * lines[i].direction
                dr = lines[j].direction - lines[i].direction
                proj.append(Line(pt, dr / np.linalg.norm(dr)))
            opt = np.array([-lines[i].direction[1], lines[i].direction[0]])
            fail, r = lp2(proj, radius, opt, True)
            if fail >= len(proj):
                result = r
            distance = det(lines[i].direction, lines[i].point - result)
    return result


def orca_lines(i, P, V, radius, tau, dt):
    lines = []
    inv_tau = 1.0 / tau
    for j in range(len(P)):
        if j == i:
            continue
        rel_pos = P[j] - P[i]
        rel_vel = V[i] - V[j]
        dist_sq = rel_pos @ rel_pos
        R = 2 * radius
        R_sq = R * R
        if dist_sq > R_sq:
            w = rel_vel - inv_tau * rel_pos          # 잘린 원뿔의 원 중심에서 상대 속도까지
            w_len_sq = w @ w
            dot1 = w @ rel_pos
            if dot1 < 0 and dot1 * dot1 > R_sq * w_len_sq:
                w_len = math.sqrt(w_len_sq)
                unit_w = w / w_len
                direction = np.array([unit_w[1], -unit_w[0]])
                u = (R * inv_tau - w_len) * unit_w   # 앞쪽 원(cut-off circle)으로 투영
            else:
                leg = math.sqrt(dist_sq - R_sq)
                if det(rel_pos, w) > 0:              # 왼쪽 다리
                    direction = np.array([rel_pos[0] * leg - rel_pos[1] * R,
                                          rel_pos[0] * R + rel_pos[1] * leg]) / dist_sq
                else:                                 # 오른쪽 다리
                    direction = -np.array([rel_pos[0] * leg + rel_pos[1] * R,
                                           -rel_pos[0] * R + rel_pos[1] * leg]) / dist_sq
                u = (rel_vel @ direction) * direction - rel_vel
        else:  # 이미 겹친 경우: 한 스텝 안에 벗어나도록
            inv_dt = 1.0 / dt
            w = rel_vel - inv_dt * rel_pos
            w_len = np.linalg.norm(w)
            unit_w = w / w_len
            direction = np.array([unit_w[1], -unit_w[0]])
            u = (R * inv_dt - w_len) * unit_w
        lines.append(Line(V[i] + 0.5 * u, direction))  # 책임을 절반씩 나눈다
    return lines


def simulate_circle(n, use_orca, rng, R=8.0, radius=0.4, vmax=1.0, tau=3.0, dt=0.1, steps=400, noise=1e-4):
    ang = 2 * np.pi * np.arange(n) / n
    P = np.stack([R * np.cos(ang), R * np.sin(ang)], 1)
    G = -P.copy()
    V = np.zeros_like(P)
    traj = [P.copy()]
    min_d = []
    fallback = [0]
    for _ in range(steps):
        pref = G - P
        dist = np.linalg.norm(pref, axis=1, keepdims=True)
        pref = np.where(dist > 1.0, pref / np.maximum(dist, EPS) * vmax, pref * vmax)
        # 완전 대칭을 깨는 작은 섭동 (RVO2 예제와 같은 관행)
        ang_p = rng.uniform(0, 2 * np.pi, n)
        pref = pref + noise * np.stack([np.cos(ang_p), np.sin(ang_p)], 1)
        newV = np.zeros_like(V)
        for i in range(n):
            if use_orca:
                lines = orca_lines(i, P, V, radius, tau, dt)
                fail, v = lp2(lines, vmax, pref[i])
                if fail < len(lines):
                    fallback[0] += 1   # 반평면 교집합이 비었다: 가장 덜 위반하는 속도
                    v = lp3(lines, fail, vmax, v)
                newV[i] = v
            else:
                newV[i] = pref[i]
        V = newV
        P = P + V * dt
        traj.append(P.copy())
        D = np.linalg.norm(P[:, None] - P[None], axis=2) + np.eye(n) * 1e9
        min_d.append(D.min())
    arrive = np.linalg.norm(P - G, axis=1)
    simulate_circle.fallback = fallback[0]
    return np.array(traj), np.array(min_d), arrive


def run_orca(rng):
    print("\n=== 2. ORCA: 원 위의 에이전트 맞은편으로 건너가기 ===")
    radius, steps, dt = 0.4, 600, 0.1
    results = {}
    cases = [("none", False, 0.05), ("orca_tiny", True, 1e-4), ("orca", True, 0.05)]
    names = {"none": "회피 없음", "orca_tiny": "ORCA, 섭동 1e-4", "orca": "ORCA, 섭동 0.05"}
    for n in [8, 16, 24]:
        for key, use, noise in cases:
            traj, md, arrive = simulate_circle(n, use, rng, radius=radius, steps=steps, noise=noise)
            G = -traj[0]
            done = np.where(np.all(np.linalg.norm(traj - G[None], axis=2) < 0.1, axis=1))[0]
            t_done = done[0] * dt if len(done) else float("nan")
            results[(n, key)] = (traj, md)
            pen = max(0.0, 2 * radius - md.min())
            print(f"N={n:2d} {names[key]:>14s}: 최소 중심 거리 {md.min():.3f} (2r={2*radius}, 최대 침투 {pen:.3f}), "
                  f"겹친 스텝 {(md < 2*radius - 1e-6).sum()}, LP 불가능(3D LP 대체) {simulate_circle.fallback}회, 전원 도착 {t_done:.1f}s, 마지막 시각 목표까지 최대 거리 {arrive.max():.2f}")
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.8))
    cmap = plt.get_cmap("viridis")
    for k, (key, title) in enumerate([("orca_tiny", "섭동 1e-4: 가운데서 멈춘다"), ("orca", "섭동 0.05: 비켜 가며 건넌다")]):
        traj, _ = results[(16, key)]
        for i in range(traj.shape[1]):
            col = cmap(i / traj.shape[1])
            ax[k].plot(traj[:, i, 0], traj[:, i, 1], color=col, lw=1.1)
            ax[k].add_patch(plt.Circle(traj[0, i], radius, color=col, alpha=0.35))
            ax[k].add_patch(plt.Circle(traj[-1, i], radius, fill=False, color=col, lw=1.0))
        ax[k].set_aspect("equal")
        ax[k].set_xlim(-9.5, 9.5)
        ax[k].set_ylim(-9.5, 9.5)
        ax[k].set_title(f"ORCA N=16, {title}")
        ax[k].set_xlabel("x (m)")
        ax[k].set_ylabel("y (m)")
    t = np.arange(1, steps + 1) * dt
    for n, c in [(8, "#2563eb"), (16, "#16a34a"), (24, "#9333ea")]:
        ax[2].plot(t, results[(n, "orca")][1], color=c, label=f"ORCA N={n}")
    ax[2].plot(t, results[(16, "none")][1], color="#dc2626", ls="--", label="회피 없음 N=16")
    ax[2].axhline(2 * radius, color="k", lw=0.8, ls=":", label="충돌 경계 2r=0.8")
    ax[2].set_ylim(0, 3)
    ax[2].set_xlabel("시간 (s)")
    ax[2].set_ylabel("가장 가까운 두 에이전트의 중심 거리 (m)")
    ax[2].set_title("최소 거리 (섭동 0.05)")
    ax[2].legend(fontsize=8)
    ax[2].grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig("orca-circle.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 3. 작업 할당: 헝가리안 vs 탐욕 vs 경매
# ---------------------------------------------------------------------------
def greedy_assign(C):
    n = C.shape[0]
    order = np.dstack(np.unravel_index(np.argsort(C, axis=None), C.shape))[0]
    used_r, used_t = set(), set()
    total = 0.0
    for r, t in order:
        if r in used_r or t in used_t:
            continue
        used_r.add(r)
        used_t.add(t)
        total += C[r, t]
        if len(used_r) == n:
            break
    return total


def auction_assign(C, eps):
    """Bertsekas 전진 경매. 이득 a_ij = -C_ij를 최대화. 결과는 최적에서 n·eps 이내."""
    n = C.shape[0]
    A = -C
    prices = np.zeros(n)
    owner = -np.ones(n, dtype=int)   # 작업 -> 로봇
    assigned = -np.ones(n, dtype=int)  # 로봇 -> 작업
    rounds = 0
    free = deque(range(n))
    while free:
        i = free.popleft()
        rounds += 1
        vals = A[i] - prices
        j = int(np.argmax(vals))
        best = vals[j]
        vals[j] = -np.inf
        second = vals.max() if n > 1 else best
        prices[j] += best - second + eps   # 입찰 증분
        if owner[j] >= 0:
            assigned[owner[j]] = -1
            free.append(owner[j])
        owner[j] = i
        assigned[i] = j
    return C[np.arange(n), assigned].sum(), rounds


def run_assignment(rng):
    print("\n=== 3. 작업 할당: 헝가리안 vs 탐욕 vs 경매 ===")
    ns = [5, 10, 20, 50, 100]
    trials = 200
    rows = []
    for n in ns:
        g_ratio, a_ratio, a_rounds = [], [], []
        for _ in range(trials):
            robots = rng.random((n, 2))
            tasks = rng.random((n, 2))
            C = np.linalg.norm(robots[:, None] - tasks[None], axis=2)
            r, c = linear_sum_assignment(C)
            opt = C[r, c].sum()
            g_ratio.append(greedy_assign(C) / opt)
            eps = 1e-3
            a_cost, rounds = auction_assign(C, eps)
            assert a_cost <= opt + n * eps + 1e-9
            a_ratio.append(a_cost / opt)
            a_rounds.append(rounds)
        g_ratio = np.array(g_ratio)
        rows.append((n, g_ratio.mean(), np.percentile(g_ratio, 95), g_ratio.max(), np.mean(a_ratio), np.mean(a_rounds)))
        print(f"n={n:3d}: 탐욕/최적 평균 {g_ratio.mean():.4f}, 95% {np.percentile(g_ratio, 95):.4f}, 최대 {g_ratio.max():.4f} | "
              f"경매(eps=1e-3)/최적 평균 {np.mean(a_ratio):.5f}, 평균 입찰 횟수 {np.mean(a_rounds):.0f}")

    # 탐욕이 최악으로 가는 손 예제
    C = np.array([[1.0, 2.0], [2.0, 100.0]])
    r, c = linear_sum_assignment(C)
    print(f"[손 예제] 비용 {C.tolist()}: 탐욕 {greedy_assign(C):.0f}, 최적 {C[r, c].sum():.0f}")

    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    ax.plot([r_[0] for r_ in rows], [r_[1] for r_ in rows], "o-", color="#2563eb", label="탐욕 평균")
    ax.plot([r_[0] for r_ in rows], [r_[2] for r_ in rows], "s--", color="#94a3b8", label="탐욕 95% 분위")
    ax.plot([r_[0] for r_ in rows], [r_[4] for r_ in rows], "^-", color="#16a34a", label="경매 ε=0.001 평균")
    ax.axhline(1.0, color="k", lw=0.8)
    ax.set_xscale("log")
    ax.set_xlabel("로봇 수 = 작업 수 n (로그)")
    ax.set_ylabel("총 이동 거리 / 헝가리안 최적")
    ax.set_title("작업 할당 비용 비교 (단위 정사각형, 200회)")
    ax.legend()
    ax.grid(alpha=0.3, which="both")
    fig.tight_layout()
    fig.savefig("assignment-cost.png", dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------------
# 4. 합의와 그래프 라플라시안
# ---------------------------------------------------------------------------
def laplacian(adj):
    return np.diag(adj.sum(1)) - adj


def run_consensus(rng):
    print("\n=== 4. 합의: λ2와 수렴 속도 ===")
    n = 12
    ring = np.zeros((n, n))
    for i in range(n):
        ring[i, (i + 1) % n] = ring[(i + 1) % n, i] = 1
    ring2 = ring.copy()
    for i in range(n):
        ring2[i, (i + 2) % n] = ring2[(i + 2) % n, i] = 1
    full = np.ones((n, n)) - np.eye(n)
    path = np.zeros((n, n))
    for i in range(n - 1):
        path[i, i + 1] = path[i + 1, i] = 1
    graphs = {"경로 그래프": path, "링": ring, "링+2홉": ring2, "완전 그래프": full}
    x0 = rng.normal(0, 1, n)
    fig, ax = plt.subplots(figsize=(6.4, 4.0))
    for (name, A), c in zip(graphs.items(), ["#dc2626", "#f59e0b", "#2563eb", "#16a34a"]):
        L = laplacian(A)
        lam = np.sort(np.linalg.eigvalsh(L))
        eps = 1.0 / lam[-1]   # 안정 조건 eps < 2/λmax 안쪽
        x = x0.copy()
        err = []
        k_hit = None
        for k in range(600):
            err.append(np.linalg.norm(x - x0.mean()))
            if k_hit is None and err[-1] < 1e-3 * err[0]:
                k_hit = k
            x = x - eps * L @ x
        rate = max(abs(1 - eps * lam[1]), abs(1 - eps * lam[-1]))
        print(f"{name}: λ2={lam[1]:.4f}, λmax={lam[-1]:.4f}, ε=1/λmax, 이론 수렴비 {rate:.4f}, "
              f"오차 1/1000 도달 반복 {k_hit}, 평균 보존 {np.isclose(x.mean(), x0.mean())}")
        ax.semilogy(err, color=c, label=f"{name} (λ2={lam[1]:.2f})")
    ax.set_xlabel("반복 k")
    ax.set_ylabel("합의 오차 ‖x - 평균‖ (로그)")
    ax.set_title("통신 그래프가 촘촘할수록 빨리 합의한다 (n=12)")
    ax.set_ylim(1e-14, 10)
    log_fmt(ax)
    ax.legend()
    ax.grid(alpha=0.3, which="both")
    fig.tight_layout()
    fig.savefig("consensus-laplacian.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    rng = np.random.default_rng(23)
    run_mapf(rng)
    run_orca(np.random.default_rng(7))
    run_assignment(np.random.default_rng(11))
    run_consensus(np.random.default_rng(5))
