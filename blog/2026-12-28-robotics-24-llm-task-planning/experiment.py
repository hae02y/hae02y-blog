"""처음 만나는 로보틱스 24장 — 블록 세계에서 고전 계획기와 'LLM 같은' 점수기 비교.

실제 언어 모델 API는 호출하지 않는다. 'LLM 점수기'는 아래 scripted_llm_scores()에 정의한
규칙 기반 점수 함수이며, 언어 모델의 두 가지 성질만 흉내 낸다.
  1) 과제 절차에 대한 대략적인 지식: 최적 계획 비용에 가까운 점수를 준다.
  2) 전제조건을 따지지 않는 성급함: 목표 관계를 바로 만드는 행동(stack x y)을 실행 가능 여부와
     상관없이 높게 평가한다.
여기에 가우시안 잡음을 더해 '잡음 섞인 언어 점수'를 만든다.

실험
  1. 계획기 규모: BFS, A*(목표 개수 휴리스틱), 탐욕 최선 우선 탐색의 확장 노드 수·시간·계획 길이
  2. 언어 점수 잡음 σ에 따른 성공률: LLM 단독 / LLM + 성공 피드백 / LLM × 어포던스(SayCan식)
  3. 어포던스 오분류율에 따른 성공률: SayCan식 / SayCan식 + 성공 피드백
  4. LLM+P식 번역 오류: 초기 사실 하나가 빠진 PDDL 문제를 풀고 실제 상태에서 실행

실행: python experiment.py  (numpy, matplotlib, 시드 0)
"""
from __future__ import annotations

import heapq
import itertools
import time
from collections import deque

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np

plt.rcParams["font.family"] = "Apple SD Gothic Neo"
plt.rcParams["axes.unicode_minus"] = False
OUT = "."
SEED = 0

# ---------------------------------------------------------------------------
# STRIPS 블록 세계
# 상태: 사실(fact) 튜플의 frozenset
#   ("on", x, y), ("ontable", x), ("clear", x), ("holding", x), ("handempty",)
# ---------------------------------------------------------------------------


def make_actions(blocks):
    """접지된(grounded) STRIPS 연산자 목록: (이름, 전제조건, 추가, 삭제)."""
    acts = []
    for x in blocks:
        acts.append((("pickup", x),
                     frozenset({("clear", x), ("ontable", x), ("handempty",)}),
                     frozenset({("holding", x)}),
                     frozenset({("clear", x), ("ontable", x), ("handempty",)})))
        acts.append((("putdown", x),
                     frozenset({("holding", x)}),
                     frozenset({("ontable", x), ("clear", x), ("handempty",)}),
                     frozenset({("holding", x)})))
        for y in blocks:
            if x == y:
                continue
            acts.append((("unstack", x, y),
                         frozenset({("on", x, y), ("clear", x), ("handempty",)}),
                         frozenset({("holding", x), ("clear", y)}),
                         frozenset({("on", x, y), ("clear", x), ("handempty",)})))
            acts.append((("stack", x, y),
                         frozenset({("holding", x), ("clear", y)}),
                         frozenset({("on", x, y), ("clear", x), ("handempty",)}),
                         frozenset({("holding", x), ("clear", y)})))
    return acts


def applicable(state, act):
    return act[1] <= state


def apply(state, act):
    return (state - act[3]) | act[2]


def towers_to_state(towers):
    """towers: 아래에서 위로 쌓인 블록 리스트들의 리스트."""
    s = {("handempty",)}
    for t in towers:
        s.add(("ontable", t[0]))
        for lo, hi in zip(t, t[1:]):
            s.add(("on", hi, lo))
        s.add(("clear", t[-1]))
    return frozenset(s)


def towers_to_goal(towers):
    """목표는 on/ontable 관계만 지정한다(손 상태·clear는 지정하지 않음)."""
    g = set()
    for t in towers:
        g.add(("ontable", t[0]))
        for lo, hi in zip(t, t[1:]):
            g.add(("on", hi, lo))
    return frozenset(g)


def random_towers(blocks, rng):
    order = list(rng.permutation(blocks))
    towers, cur = [], []
    for b in order:
        if cur and rng.random() < 0.45:
            towers.append(cur)
            cur = []
        cur.append(b)
    towers.append(cur)
    return towers


def goal_count(state, goal):
    return len(goal - state)


# ---------------------------------------------------------------------------
# 탐색 계획기
# ---------------------------------------------------------------------------


def plan_search(s0, goal, acts, mode="bfs", max_expand=2_000_000):
    """mode: 'bfs' | 'astar' | 'gbfs'. 반환: (계획 또는 None, 확장 노드 수, 초)."""
    t0 = time.perf_counter()
    counter = itertools.count()
    if mode == "bfs":
        frontier = deque([s0])
    else:
        h0 = goal_count(s0, goal)
        frontier = [(h0, next(counter), s0)]
    parent = {s0: None}
    g = {s0: 0}
    closed = set()
    expanded = 0
    while frontier:
        if mode == "bfs":
            s = frontier.popleft()
        else:
            _, _, s = heapq.heappop(frontier)
            if s in closed:
                continue
        closed.add(s)
        if goal <= s:
            plan = []
            while parent[s] is not None:
                ps, a = parent[s]
                plan.append(a)
                s = ps
            return plan[::-1], expanded, time.perf_counter() - t0
        expanded += 1
        if expanded > max_expand:
            break
        for a in acts:
            if not applicable(s, a):
                continue
            n = apply(s, a)
            ng = g[s] + 1
            if mode == "bfs":
                if n not in parent:
                    parent[n] = (s, a[0])
                    g[n] = ng
                    frontier.append(n)
            else:
                if n in closed:
                    continue
                if n not in g or ng < g[n]:
                    g[n] = ng
                    parent[n] = (s, a[0])
                    h = goal_count(n, goal)
                    f = ng + h if mode == "astar" else h
                    heapq.heappush(frontier, (f, next(counter), n))
    return None, expanded, time.perf_counter() - t0


def all_distances_to_goal(blocks, goal, acts):
    """상태 공간 전체를 열거하고 목표까지의 최적 거리 h*를 역방향 BFS로 구한다."""
    start = towers_to_state([[b] for b in blocks])
    states = {start}
    q = deque([start])
    succ = {}
    while q:
        s = q.popleft()
        nxt = []
        for a in acts:
            if applicable(s, a):
                n = apply(s, a)
                nxt.append(n)
                if n not in states:
                    states.add(n)
                    q.append(n)
        succ[s] = nxt
    pred = {s: [] for s in states}
    for s, ns in succ.items():
        for n in ns:
            pred[n].append(s)
    dist = {}
    q = deque()
    for s in states:
        if goal <= s:
            dist[s] = 0
            q.append(s)
    while q:
        s = q.popleft()
        for p in pred[s]:
            if p not in dist:
                dist[p] = dist[s] + 1
                q.append(p)
    return dist


# ---------------------------------------------------------------------------
# 'LLM 같은' 점수기 (스크립트, 실제 언어 모델 아님)
# ---------------------------------------------------------------------------

BETA = 1.5  # 목표 관계를 바로 만드는 행동에 주는 '성급함' 보너스


def scripted_llm_scores(state, goal, acts, dist, sigma, rng):
    """각 기술(접지된 행동)에 대한 로그 점수. 전제조건은 보지 않는다.

    - 실행 가능한 행동: -(1 + h*(다음 상태))  → 절차 지식
    - 실행 불가능하지만 목표 관계 on(x,y)를 바로 만드는 stack x y:
      (실행 가능한 행동 중 최고 점수) + BETA  → 전제조건을 무시한 성급함
    - 그 밖의 실행 불가능한 행동: -(1 + h*(현재 상태))  → 중립
    - 모든 점수에 N(0, σ²) 잡음
    """
    h_now = dist[state]
    base = np.empty(len(acts))
    feas = np.zeros(len(acts), dtype=bool)
    for i, a in enumerate(acts):
        if applicable(state, a):
            feas[i] = True
            base[i] = -(1 + dist[apply(state, a)])
    best_feasible = base[feas].max()
    for i, a in enumerate(acts):
        if feas[i]:
            continue
        name = a[0]
        if name[0] == "stack" and ("on", name[1], name[2]) in goal and ("on", name[1], name[2]) not in state:
            base[i] = best_feasible + BETA
        else:
            base[i] = -(1 + h_now)
    return base + sigma * rng.standard_normal(len(acts)), feas


def softmax(x):
    z = x - x.max()
    e = np.exp(z)
    return e / e.sum()


def run_episode(s0, goal, acts, dist, method, sigma, rng, aff_fp=0.0, budget_extra=10):
    """method: 'llm' | 'llm_fb' | 'saycan' | 'saycan_fb'.
    반환: (성공 여부, 사용한 스텝 수, 실행 불가 행동 시도 횟수)."""
    s = s0
    budget = dist[s0] + budget_extra
    masked = set()  # 성공 피드백으로 '이 상태에서 실패했다'고 알게 된 행동 인덱스
    masked_state = s
    infeasible_tries = 0
    for t in range(budget):
        if goal <= s:
            return True, t, infeasible_tries
        if s != masked_state:
            masked, masked_state = set(), s
        logit, feas = scripted_llm_scores(s, goal, acts, dist, sigma, rng)
        p_llm = softmax(logit)
        if method.startswith("saycan"):
            # 어포던스(가치 함수) 추정: 실행 가능 0.9, 불가능 0.02, 단 불가능 행동은 aff_fp 확률로 0.8로 오분류
            aff = np.where(feas, 0.9, 0.02)
            wrong = (~feas) & (rng.random(len(acts)) < aff_fp)
            aff = np.where(wrong, 0.8, aff)
            score = p_llm * aff
        else:
            score = p_llm.copy()
        if method.endswith("fb") and masked:
            score[list(masked)] = 0.0
        i = int(np.argmax(score))
        if feas[i]:
            s = apply(s, acts[i])
        else:
            infeasible_tries += 1
            if method.endswith("fb"):
                masked.add(i)  # "Success: False" 피드백
    return goal <= s, budget, infeasible_tries


# ---------------------------------------------------------------------------
# 실험
# ---------------------------------------------------------------------------


def exp_planner_scaling(rng):
    rows = []
    for n in [3, 4, 5, 6, 7]:
        blocks = [chr(ord("a") + i) for i in range(n)]
        acts = make_actions(blocks)
        for _ in range(15):
            s0 = towers_to_state(random_towers(blocks, rng))
            goal = towers_to_goal(random_towers(blocks, rng))
            if goal <= s0:
                continue
            rec = {"n": n}
            for mode in ["bfs", "astar", "gbfs"]:
                plan, exp, sec = plan_search(s0, goal, acts, mode)
                rec[mode] = (len(plan), exp, sec)
            rows.append(rec)
    return rows


def exp_noise(rng, n_blocks=5, episodes=200):
    blocks = [chr(ord("a") + i) for i in range(n_blocks)]
    acts = make_actions(blocks)
    problems = []
    while len(problems) < episodes:
        s0 = towers_to_state(random_towers(blocks, rng))
        gt = random_towers(blocks, rng)
        goal = towers_to_goal(gt)
        if goal <= s0:
            continue
        problems.append((s0, goal, tuple(map(tuple, gt))))
    dist_cache = {}
    sigmas = [0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0]
    methods = ["llm", "llm_fb", "saycan"]
    res = {m: [] for m in methods}
    ratio = {m: [] for m in methods}
    infeas = {m: [] for m in methods}
    for sg in sigmas:
        for m in methods:
            succ, steps_ratio, tries = [], [], []
            for k, (s0, goal, key) in enumerate(problems):
                if key not in dist_cache:
                    dist_cache[key] = all_distances_to_goal(blocks, goal, acts)
                dist = dist_cache[key]
                ok, steps, nt = run_episode(s0, goal, acts, dist, m, sg, rng)
                succ.append(ok)
                tries.append(nt)
                if ok:
                    steps_ratio.append(steps / dist[s0])
            res[m].append(np.mean(succ))
            ratio[m].append(np.mean(steps_ratio) if steps_ratio else np.nan)
            infeas[m].append(np.mean(tries))
    return sigmas, res, ratio, infeas, problems, dist_cache, blocks, acts


def exp_affordance(rng, problems, dist_cache, blocks, acts, sigma=1.0):
    fps = [0.0, 0.05, 0.1, 0.2, 0.3, 0.5]
    out = {"saycan": [], "saycan_fb": []}
    for fp in fps:
        for m in out:
            succ = []
            for s0, goal, key in problems:
                ok, _, _ = run_episode(s0, goal, acts, dist_cache[key], m, sigma, rng, aff_fp=fp)
                succ.append(ok)
            out[m].append(np.mean(succ))
    return fps, out


def exp_llm_p(rng, problems, blocks, acts):
    """번역 오류: 초기 상태에서 사실 하나를 무작위로 빼고 계획한 뒤 실제 상태에서 실행."""
    counts = {"unsolvable": 0, "exec_fail": 0, "exec_ok_goal": 0, "exec_ok_nogoal": 0}
    by_pred = {}
    for s0, goal, _ in problems:
        facts = sorted(s0)
        drop = facts[rng.integers(len(facts))]
        s_wrong = s0 - {drop}
        plan, _, _ = plan_search(s_wrong, goal, acts, "bfs", max_expand=200_000)
        rec = by_pred.setdefault(drop[0], [0, 0])
        rec[0] += 1
        if plan is None:
            counts["unsolvable"] += 1
            rec[1] += 1
            continue
        s = s0
        name2act = {a[0]: a for a in acts}
        ok = True
        for nm in plan:
            a = name2act[nm]
            if not applicable(s, a):
                ok = False
                break
            s = apply(s, a)
        if not ok:
            counts["exec_fail"] += 1
        elif goal <= s:
            counts["exec_ok_goal"] += 1
        else:
            counts["exec_ok_nogoal"] += 1
    return counts, by_pred


def main():
    rng = np.random.default_rng(SEED)

    # 0. 작은 예: 3블록 문제의 계획
    blocks3 = ["a", "b", "c"]
    acts3 = make_actions(blocks3)
    s0 = towers_to_state([["a", "c"], ["b"]])  # c가 a 위
    goal = towers_to_goal([["c", "b", "a"]])  # a가 b 위, b가 c 위
    plan, exp, sec = plan_search(s0, goal, acts3, "bfs")
    print("[예시] 접지된 행동 수:", len(acts3))
    print("[예시] BFS 계획:", plan, "확장 노드", exp)

    # 1. 계획기 규모
    rows = exp_planner_scaling(rng)
    print("\n[실험1] 블록 수별 평균 (계획 길이 / 확장 노드 / ms)")
    summary = {}
    for n in sorted({r["n"] for r in rows}):
        rs = [r for r in rows if r["n"] == n]
        line = [f"n={n} ({len(rs)}문제)"]
        for mode in ["bfs", "astar", "gbfs"]:
            L = np.mean([r[mode][0] for r in rs])
            E = np.mean([r[mode][1] for r in rs])
            T = np.mean([r[mode][2] for r in rs]) * 1000
            summary[(n, mode)] = (L, E, T)
            line.append(f"{mode}: {L:.2f}/{E:.0f}/{T:.1f}")
        print("  " + " | ".join(line))
    worse = sum(r["gbfs"][0] > r["bfs"][0] for r in rows)
    astar_opt = sum(r["astar"][0] == r["bfs"][0] for r in rows)
    print(f"  A* 최적 길이 일치 {astar_opt}/{len(rows)}, GBFS가 최적보다 긴 경우 {worse}/{len(rows)}")

    # 2. 언어 점수 잡음
    sigmas, res, ratio, infeas, problems, dist_cache, blocks, acts = exp_noise(rng)
    opt = np.mean([dist_cache[k][s0] for s0, _, k in problems])
    print(f"\n[실험2] 5블록 200문제, 접지된 기술 {len(acts)}개, 평균 최적 계획 길이 {opt:.2f}")
    for m in res:
        print(f"  {m:7s} 성공률:", " ".join(f"{v:.3f}" for v in res[m]))
        print(f"  {m:7s} 스텝/최적:", " ".join(f"{v:.2f}" for v in ratio[m]))
        print(f"  {m:7s} 불가능 시도:", " ".join(f"{v:.2f}" for v in infeas[m]))

    # 3. 어포던스 오분류
    fps, aff = exp_affordance(rng, problems, dist_cache, blocks, acts)
    print("\n[실험3] σ=1.0, 어포던스 오분류율", fps)
    for m in aff:
        print(f"  {m:9s}:", " ".join(f"{v:.3f}" for v in aff[m]))

    # 4. LLM+P 번역 오류
    counts, by_pred = exp_llm_p(rng, problems, blocks, acts)
    print("\n[실험4] 초기 사실 하나 누락 (200문제):", counts)
    print("  빠진 술어별 (누락 횟수, 풀 수 없음):", by_pred)

    # ---------------- 그림 ----------------
    colors = {"bfs": "#1f5fbf", "astar": "#2a9d8f", "gbfs": "#9b2226"}
    labels = {"bfs": "BFS", "astar": "A* (목표 개수 h)", "gbfs": "탐욕 최선 우선"}
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for mode in ["bfs", "astar", "gbfs"]:
        L = [r[mode][0] for r in rows]
        T = [r[mode][2] * 1000 for r in rows]
        axes[0].scatter(L, T, s=18, alpha=0.7, color=colors[mode], label=labels[mode])
        ns = sorted({r["n"] for r in rows})
        axes[1].plot(ns, [summary[(n, mode)][1] for n in ns], marker="o", color=colors[mode], label=labels[mode])
    axes[0].set_yscale("log")
    axes[0].yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    axes[0].set_xlabel("찾은 계획 길이 (행동 수)")
    axes[0].set_ylabel("탐색 시간 (ms, 로그)")
    axes[0].set_title("계획 길이와 탐색 시간")
    axes[0].legend(frameon=False)
    axes[1].set_yscale("log")
    axes[1].yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    axes[1].set_xticks(ns)
    axes[1].set_xlabel("블록 수")
    axes[1].set_ylabel("평균 확장 노드 수 (로그)")
    axes[1].set_title("블록 수에 따른 탐색량")
    axes[1].legend(frameon=False)
    for ax in axes:
        ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(f"{OUT}/planner-scaling.png", dpi=150)
    plt.close(fig)

    mcol = {"llm": "#9b2226", "llm_fb": "#e9a03b", "saycan": "#1f5fbf"}
    mlab = {"llm": "LLM 점수만", "llm_fb": "LLM + 성공 피드백", "saycan": "LLM × 어포던스"}
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for m in res:
        axes[0].plot(sigmas, res[m], marker="o", color=mcol[m], label=mlab[m])
        axes[1].plot(sigmas, infeas[m], marker="o", color=mcol[m], label=mlab[m])
    axes[0].axhline(1.0, color="#555", lw=0.8, ls=":")
    axes[0].text(sigmas[-1], 0.97, "고전 계획기 (정확한 모델)", ha="right", va="top", fontsize=9, color="#555")
    axes[0].set_xlabel("언어 점수 잡음 σ")
    axes[0].set_ylabel("성공률 (200문제)")
    axes[0].set_ylim(-0.03, 1.05)
    axes[0].set_title("잡음 섞인 언어 점수와 성공률")
    axes[0].legend(frameon=False, loc="center right")
    axes[1].set_xlabel("언어 점수 잡음 σ")
    axes[1].set_ylabel("에피소드당 실행 불가 기술 시도 (회)")
    axes[1].set_title("불가능한 기술을 고른 횟수")
    axes[1].legend(frameon=False, loc="lower right")
    for ax in axes:
        ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(f"{OUT}/saycan-noise.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.2, 4.0))
    ax.plot(fps, aff["saycan"], marker="o", color="#1f5fbf", label="LLM × 어포던스")
    ax.plot(fps, aff["saycan_fb"], marker="s", color="#2a9d8f", label="LLM × 어포던스 + 성공 피드백")
    ax.set_xlabel("불가능한 기술을 가능하다고 오분류할 확률")
    ax.set_ylabel("성공률 (σ = 1.0, 200문제)")
    ax.set_ylim(-0.03, 1.05)
    ax.set_title("어포던스가 틀릴 때")
    ax.grid(alpha=0.3)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(f"{OUT}/affordance-error.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
