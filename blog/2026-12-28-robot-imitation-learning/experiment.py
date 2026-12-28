"""모방 학습 장난감 실험: Behavior Cloning, DAgger, 멀티모달 시연.

실제 로봇이 아니라 2D 점 로봇 시뮬레이션이다. numpy와 matplotlib만 사용한다.

    python -m venv .venv && .venv/bin/pip install numpy matplotlib
    .venv/bin/python experiment.py            # 결과 출력 + PNG 3장 저장

실험 1. 트랙 추종: 스크립트 전문가(비선형 조향 제어기)의 시연으로 BC를 학습하고,
        시간에 따른 횡방향 오차와 DAgger 반복에 따른 개선을 측정한다.
실험 2. 장애물 회피: 전문가가 왼쪽/오른쪽으로 반씩 돌아간다.
        MSE 회귀 BC와 이산 방향 분류 정책의 충돌률을 비교한다.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
SEED = 0

# ---------------------------------------------------------------------------
# 실험 1. 트랙 추종
# ---------------------------------------------------------------------------
# 주의: 아래 파라미터(외란 크기, RBF 격자 크기)는 BC의 누적 오차가 눈에 보이도록 몇 가지 값을 시험해 고른 것이다.
# 외란이 작거나 RBF 폭이 넓으면 BC도 전문가와 거의 같게 트랙을 따라간다.

V = 1.0  # 전진 속도 (고정)
DT = 0.1  # 시뮬레이션 간격
OMEGA_MAX = 1.5  # 최대 회전 속도
OFF_TRACK = 1.0  # |횡방향 오차| > 1.0 이면 트랙 이탈로 센다
ACT_NOISE = 1.2  # 실행 시 조향 명령에 섞이는 외란의 표준편차 (모든 정책 동일)


def track_y(x: np.ndarray) -> np.ndarray:
    return 1.5 * np.sin(0.3 * x)


def track_slope(x: np.ndarray) -> np.ndarray:
    return 0.45 * np.cos(0.3 * x)


def track_curv(x: np.ndarray) -> np.ndarray:
    """중심선의 곡률. 정책에 전방 정보로 제공한다."""
    d1 = 0.45 * np.cos(0.3 * x)
    d2 = -0.135 * np.sin(0.3 * x)
    return d2 / (1.0 + d1**2) ** 1.5


def observe(state: np.ndarray) -> np.ndarray:
    """상태 (x, y, theta) -> 관측 (횡방향 오차 e, 방향 오차 psi, 곡률 kappa)."""
    x, y, th = state
    e = y - track_y(x)
    psi = th - np.arctan(track_slope(x))
    psi = (psi + np.pi) % (2 * np.pi) - np.pi
    return np.array([e, psi, track_curv(x)])


def expert_track(obs: np.ndarray) -> float:
    """스크립트 전문가: 곡률 피드포워드 + 포화되는 오차 보정."""
    e, psi, kappa = obs
    w = kappa * V - 1.2 * np.tanh(e / 0.4) - 2.0 * np.tanh(psi / 0.5)
    return float(np.clip(w, -OMEGA_MAX, OMEGA_MAX))


def step(state: np.ndarray, omega: float, rng: np.random.Generator, noise: float) -> np.ndarray:
    x, y, th = state
    omega = float(np.clip(omega + rng.normal(0.0, noise), -OMEGA_MAX, OMEGA_MAX))
    th = th + omega * DT
    return np.array([x + V * np.cos(th) * DT, y + V * np.sin(th) * DT, th])


def initial_state(rng: np.random.Generator) -> np.ndarray:
    x0 = rng.uniform(0.0, 20.0)
    return np.array([x0, track_y(x0) + rng.normal(0, 0.05), np.arctan(track_slope(x0))])


class RBFPolicy:
    """(e, psi) 격자 위 RBF 특징 + 곡률 선형항, ridge 최소제곱으로 학습하는 작은 정책.

    시연이 없는 영역의 RBF 가중치는 0 근처에 남는다. 즉 '본 적 없는 상태에서는 보정할 줄 모르는'
    함수 근사기의 성질을 눈으로 확인하기 쉽게 고른 모델이다.
    """

    def __init__(self, n: int = 15, ridge: float = 1e-2) -> None:
        self.ce = np.linspace(-2.0, 2.0, n)
        self.cp = np.linspace(-1.5, 1.5, n)
        self.se = self.ce[1] - self.ce[0]
        self.sp = self.cp[1] - self.cp[0]
        self.ridge = ridge
        self.w: np.ndarray | None = None

    def features(self, obs: np.ndarray) -> np.ndarray:
        obs = np.atleast_2d(obs)
        e, p, k = obs[:, :1], obs[:, 1:2], obs[:, 2:3]
        fe = np.exp(-0.5 * ((e - self.ce) / self.se) ** 2)  # (N, n)
        fp = np.exp(-0.5 * ((p - self.cp) / self.sp) ** 2)  # (N, n)
        rbf = (fe[:, :, None] * fp[:, None, :]).reshape(len(obs), -1)
        return np.hstack([rbf, k, np.ones_like(k)])

    def fit(self, obs: np.ndarray, act: np.ndarray) -> "RBFPolicy":
        f = self.features(obs)
        a = f.T @ f + self.ridge * np.eye(f.shape[1])
        self.w = np.linalg.solve(a, f.T @ act)
        assert np.isfinite(self.w).all()
        return self

    def __call__(self, obs: np.ndarray) -> float:
        assert self.w is not None
        return float(np.clip(self.features(obs) @ self.w, -OMEGA_MAX, OMEGA_MAX)[0])


def rollout(policy, rng: np.random.Generator, horizon: int, noise: float | None = None):
    """정책을 실행하고 (관측 목록, |e| 목록)을 돌려준다."""
    noise = ACT_NOISE if noise is None else noise
    s = initial_state(rng)
    obs_list, err = [], []
    for _ in range(horizon):
        o = observe(s)
        obs_list.append(o)
        err.append(abs(o[0]))
        s = step(s, policy(o), rng, noise)
    return np.array(obs_list), np.array(err)


def collect_expert(rng: np.random.Generator, episodes: int, horizon: int, noise: float):
    obs = np.vstack([rollout(expert_track, rng, horizon, noise)[0] for _ in range(episodes)])
    act = np.array([expert_track(o) for o in obs])
    return obs, act


def evaluate(policy, rng: np.random.Generator, episodes: int, horizon: int):
    errs = np.array([rollout(policy, rng, horizon)[1] for _ in range(episodes)])  # (E, T)
    return errs


@dataclass
class TrackResult:
    train_mse_on_expert_states: float
    mse_on_own_states: float
    more_demos_bc: dict
    horizon_table: list
    dagger_table: list
    err_curves: dict


def experiment_track() -> TrackResult:
    rng = np.random.default_rng(SEED)
    H_TRAIN = 200
    N_DEMO = 20  # 초기 시연 에피소드 수 (에피소드당 200스텝)
    N_DAGGER = 5  # DAgger 반복마다 학습 정책으로 굴리는 에피소드 수
    # 시연은 잡음이 작은 상태에서 수집한다 (전문가는 거의 중심선 위에서만 움직인다).
    demo_obs, demo_act = collect_expert(rng, N_DEMO, H_TRAIN, noise=0.02)
    bc = RBFPolicy().fit(demo_obs, demo_act)

    # 전문가 상태 분포에서의 지도학습 오차 (BC가 최소화한 바로 그 양)
    test_obs, test_act = collect_expert(rng, 10, H_TRAIN, noise=0.02)
    mse = float(np.mean([(bc(o) - a) ** 2 for o, a in zip(test_obs, test_act)]))
    # 같은 BC를 BC 자신이 방문한 상태에서 채점한다 (분포 이동의 크기)
    own_obs = np.vstack([rollout(bc, np.random.default_rng(SEED + 3), H_TRAIN)[0] for _ in range(10)])
    mse_own = float(np.mean([(bc(o) - expert_track(o)) ** 2 for o in own_obs]))

    # 호라이즌을 늘리며 '트랙 이탈 스텝 수'(누적 비용)를 비교
    horizons = [50, 100, 200, 400, 800]
    T_MAX = max(horizons)
    eval_rng = np.random.default_rng(SEED + 1)
    errs_expert = evaluate(expert_track, eval_rng, 50, T_MAX)
    eval_rng = np.random.default_rng(SEED + 1)
    errs_bc = evaluate(bc, eval_rng, 50, T_MAX)

    # DAgger: beta_i = I(i == 1). 첫 데이터는 전문가 시연, 이후는 학습 정책이 방문한 상태에 전문가 라벨을 붙인다.
    data_obs, data_act = demo_obs.copy(), demo_act.copy()
    policy = bc
    dagger_table = []
    dagger_policies = [bc]
    for it in range(1, 5):
        new_obs = np.vstack([rollout(policy, rng, H_TRAIN)[0] for _ in range(N_DAGGER)])
        new_act = np.array([expert_track(o) for o in new_obs])  # 전문가 재라벨링
        data_obs = np.vstack([data_obs, new_obs])
        data_act = np.concatenate([data_act, new_act])
        policy = RBFPolicy().fit(data_obs, data_act)
        dagger_policies.append(policy)

    for it, pol in enumerate(dagger_policies):
        ev = evaluate(pol, np.random.default_rng(SEED + 1), 50, H_TRAIN)
        n_labels = len(demo_obs) + it * N_DAGGER * H_TRAIN
        dagger_table.append(
            {
                "iteration": it,
                "expert_labels": n_labels,
                "mean_abs_e": round(float(ev.mean()), 3),
                "off_track_rate": round(float((ev > OFF_TRACK).mean()), 3),
            }
        )

    errs_dagger = evaluate(dagger_policies[-1], np.random.default_rng(SEED + 1), 50, T_MAX)

    ev_exp = evaluate(expert_track, np.random.default_rng(SEED + 1), 50, H_TRAIN)
    dagger_table.append(
        {"iteration": "expert", "mean_abs_e": round(float(ev_exp.mean()), 3),
         "off_track_rate": round(float((ev_exp > OFF_TRACK).mean()), 3)}
    )

    # 대조군: DAgger 최종과 같은 라벨 수만큼 '전문가 시연만' 더 모아 학습한 BC
    n_total = len(data_obs)
    more_obs, more_act = collect_expert(np.random.default_rng(SEED + 4), n_total // H_TRAIN, H_TRAIN, noise=0.02)
    bc_more = RBFPolicy().fit(more_obs, more_act)
    ev_more = evaluate(bc_more, np.random.default_rng(SEED + 1), 50, H_TRAIN)
    more_demos_bc = {
        "expert_labels": len(more_obs),
        "mean_abs_e": round(float(ev_more.mean()), 3),
        "off_track_rate": round(float((ev_more > OFF_TRACK).mean()), 3),
    }

    horizon_table = []
    for T in horizons:
        row = {"T": T}
        for name, errs in [("expert", errs_expert), ("bc", errs_bc), ("dagger", errs_dagger)]:
            row[name] = round(float((errs[:, :T] > OFF_TRACK).sum(axis=1).mean()), 1)
        horizon_table.append(row)

    return TrackResult(
        train_mse_on_expert_states=float(f"{mse:.2e}"),
        mse_on_own_states=float(f"{mse_own:.2e}"),
        more_demos_bc=more_demos_bc,
        horizon_table=horizon_table,
        dagger_table=dagger_table,
        err_curves={"expert": errs_expert, "bc": errs_bc, "dagger": errs_dagger},
    )


# ---------------------------------------------------------------------------
# 실험 2. 멀티모달 시연 (장애물 좌/우 회피)
# ---------------------------------------------------------------------------

OBST_C = np.array([5.0, 0.0])
OBST_R = 1.5
GOAL = np.array([10.0, 0.0])
SPEED2 = 0.25
N_BINS = 16


def expert_avoid(pos: np.ndarray, side: int) -> np.ndarray:
    """side=+1이면 위(왼쪽), -1이면 아래(오른쪽) 경유점을 거쳐 목표로 간다."""
    way = np.array([5.0, side * 2.6])
    target = way if pos[0] < 5.0 else GOAL
    d = target - pos
    return SPEED2 * d / (np.linalg.norm(d) + 1e-8)


def collect_avoid(rng: np.random.Generator, episodes: int):
    obs, act = [], []
    for _ in range(episodes):
        side = rng.choice([-1, 1])
        p = np.array([0.0, rng.normal(0, 0.1)])
        for _ in range(60):
            a = expert_avoid(p, side)
            obs.append(p.copy())
            act.append(a)
            p = p + a + rng.normal(0, 0.01, 2)
            if p[0] >= GOAL[0]:
                break
    return np.array(obs), np.array(act)


def rbf2(pos: np.ndarray) -> np.ndarray:
    pos = np.atleast_2d(pos)
    cx = np.linspace(-1, 11, 13)
    cy = np.linspace(-4, 4, 9)
    fx = np.exp(-0.5 * ((pos[:, :1] - cx) / 1.0) ** 2)
    fy = np.exp(-0.5 * ((pos[:, 1:2] - cy) / 1.0) ** 2)
    f = (fx[:, :, None] * fy[:, None, :]).reshape(len(pos), -1)
    return np.hstack([f, np.ones((len(pos), 1))])


class MSEPolicy:
    def fit(self, obs, act):
        f = rbf2(obs)
        self.w = np.linalg.solve(f.T @ f + 1e-3 * np.eye(f.shape[1]), f.T @ act)
        return self

    def __call__(self, pos, rng):
        a = (rbf2(pos) @ self.w)[0]
        n = np.linalg.norm(a)
        # 속도 크기가 전문가 속도(SPEED2)를 넘지 않게 자른다. 예측이 0에 가까우면 거의 멈춘다.
        return SPEED2 * a / max(n, SPEED2) if n > 0 else a


class BinPolicy:
    """진행 방향을 16개 구간으로 나눠 분류하는 softmax 정책 (numpy 경사하강)."""

    def fit(self, obs, act, epochs: int = 3000, lr: float = 0.5):
        ang = np.arctan2(act[:, 1], act[:, 0])
        y = np.floor((ang + np.pi) / (2 * np.pi) * N_BINS).astype(int) % N_BINS
        f = rbf2(obs)
        self.w = np.zeros((f.shape[1], N_BINS))
        onehot = np.eye(N_BINS)[y]
        for _ in range(epochs):
            z = f @ self.w
            z -= z.max(axis=1, keepdims=True)
            p = np.exp(z)
            p /= p.sum(axis=1, keepdims=True)
            self.w -= lr * (f.T @ (p - onehot) / len(f) + 1e-4 * self.w)
        assert np.isfinite(self.w).all()
        return self

    def probs(self, pos):
        z = (rbf2(pos) @ self.w)[0]
        p = np.exp(z - z.max())
        return p / p.sum()

    def __call__(self, pos, rng):
        b = rng.choice(N_BINS, p=self.probs(pos))
        ang = -np.pi + (b + 0.5) * 2 * np.pi / N_BINS
        return SPEED2 * np.array([np.cos(ang), np.sin(ang)])


def run_avoid(policy, rng, max_steps: int = 80):
    p = np.array([0.0, rng.normal(0, 0.1)])
    path = [p.copy()]
    for _ in range(max_steps):
        p = p + policy(p, rng)
        path.append(p.copy())
        if np.linalg.norm(p - OBST_C) < OBST_R:
            return np.array(path), "collision"
        if p[0] >= GOAL[0] - 0.3 and abs(p[1]) < 0.6:
            return np.array(path), "goal"
    return np.array(path), "timeout"


def experiment_avoid():
    rng = np.random.default_rng(SEED)
    obs, act = collect_avoid(rng, 100)
    mse = MSEPolicy().fit(obs, act)
    clf = BinPolicy().fit(obs, act)

    # 출발점 근처에서 정책이 내놓는 행동: 두 모드의 평균이 되는지 확인
    start = np.array([1.0, 0.0])
    mse_a = mse(start, rng)
    clf_p = clf.probs(start)
    top = np.argsort(clf_p)[::-1][:3]
    bin_deg = lambda b: round(float(np.degrees(-np.pi + (b + 0.5) * 2 * np.pi / N_BINS)), 1)

    results, paths = {}, {}
    for name, pol in [("mse", mse), ("bins", clf)]:
        r = np.random.default_rng(SEED + 2)
        outcomes, side_up, ps = [], 0, []
        for _ in range(200):
            path, out = run_avoid(pol, r)
            outcomes.append(out)
            if out == "goal" and path[:, 1].max() > 1.0:
                side_up += 1
            ps.append(path)
        n_goal = outcomes.count("goal")
        results[name] = {
            "collision": outcomes.count("collision"),
            "goal": n_goal,
            "timeout": outcomes.count("timeout"),
            "goal_via_upper": side_up,
            "goal_via_lower": n_goal - side_up,
        }
        paths[name] = ps
    probe = {
        "mse_action_at_(1,0)": [round(float(v), 3) for v in mse_a],
        "bins_top3_at_(1,0)": [{"deg": bin_deg(b), "p": round(float(clf_p[b]), 3)} for b in top],
    }
    return results, probe, paths, (obs, act)


# ---------------------------------------------------------------------------
# 그림
# ---------------------------------------------------------------------------

COL = {"expert": "#222222", "bc": "#d1495b", "dagger": "#2e86ab", "mse": "#d1495b", "bins": "#2e86ab"}


def plot_track(res: TrackResult, path: str) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 4.2), dpi=150)
    t = np.arange(res.err_curves["bc"].shape[1]) * DT
    for name, label in [("expert", "전문가"), ("bc", "BC"), ("dagger", "DAgger 4회 후")]:
        ax.plot(t, res.err_curves[name].mean(axis=0), color=COL[name], lw=1.8, label=label)
    ax.axhline(OFF_TRACK, color="#888888", ls="--", lw=1)
    ax.text(t[-1], OFF_TRACK + 0.05, "트랙 이탈 기준", ha="right", va="bottom", fontsize=9, color="#666666")
    ax.set_xlabel("시간 (초, 0.1초 간격 800스텝)")
    ax.set_ylabel("평균 |횡방향 오차|")
    ax.set_title("같은 시연으로 학습한 BC는 시간이 갈수록 트랙에서 멀어진다")
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def plot_dagger(res: TrackResult, path: str) -> None:
    fig, ax = plt.subplots(figsize=(7.5, 4.0), dpi=150)
    rows = [r for r in res.dagger_table if r["iteration"] != "expert"]
    its = [r["iteration"] for r in rows]
    rate = [r["off_track_rate"] * 100 for r in rows]
    ax.plot(its, rate, marker="o", color=COL["dagger"], lw=1.8, label="BC → DAgger")
    more = res.more_demos_bc
    ax.axhline(more["off_track_rate"] * 100, color=COL["bc"], ls="--", lw=1.2,
               label=f"전문가 시연만 {more['expert_labels']:,}개로 늘린 BC")
    ax.legend(frameon=False, fontsize=9)
    for r in rows:
        ax.annotate(f"{r['expert_labels']:,}", (r["iteration"], r["off_track_rate"] * 100),
                    textcoords="offset points", xytext=(0, 8), ha="center", fontsize=8, color="#555555")
    ax.set_xticks(its)
    ax.set_xticklabels(["BC"] + [str(i) for i in its[1:]])
    ax.set_xlabel("DAgger 반복 (점 위 숫자: 누적 전문가 라벨 수)")
    ax.set_ylabel("트랙 이탈 스텝 비율 (%)")
    ax.set_title("학습 정책이 방문한 상태에 라벨을 붙일수록 이탈이 줄어든다")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def plot_avoid(paths, demo, path: str) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.6), dpi=150, sharey=True)
    obs, act = demo
    titles = ["전문가 시연 (좌/우 반반)", "MSE 회귀 BC", "16방향 분류 정책"]
    for ax, title in zip(axes, titles):
        ax.add_patch(plt.Circle(OBST_C, OBST_R, color="#cccccc"))
        ax.plot(*GOAL, marker="*", color="#222222", ms=10)
        ax.set_xlim(-0.5, 10.8)
        ax.set_ylim(-4, 4)
        ax.set_aspect("equal")
        ax.set_title(title, fontsize=10)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].scatter(obs[:, 0], obs[:, 1], s=1, color="#222222", alpha=0.3)
    for ps, ax, c in [(paths["mse"], axes[1], COL["mse"]), (paths["bins"], axes[2], COL["bins"])]:
        for p in ps[:30]:
            ax.plot(p[:, 0], p[:, 1], color=c, lw=0.8, alpha=0.6)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def setup_font() -> None:
    from matplotlib import font_manager

    for name in ["AppleSDGothicNeo", "Apple SD Gothic Neo", "NanumGothic", "Noto Sans CJK KR"]:
        if any(name.replace(" ", "").lower() in f.name.replace(" ", "").lower() for f in font_manager.fontManager.ttflist):
            plt.rcParams["font.family"] = [f.name for f in font_manager.fontManager.ttflist
                                           if name.replace(" ", "").lower() in f.name.replace(" ", "").lower()][0]
            break
    plt.rcParams["axes.unicode_minus"] = False


def main() -> None:
    # numpy 2.0 + macOS Accelerate 조합에서 matmul이 값과 무관한 부동소수점 경고를 내는 경우가 있어 숨긴다.
    # 대신 학습된 가중치가 유한한지 assert로 확인한다.
    np.seterr(all="ignore")
    setup_font()
    track = experiment_track()
    avoid, probe, paths, demo = experiment_avoid()

    summary = {
        "track": {
            "bc_mse_on_expert_states": track.train_mse_on_expert_states,
            "bc_mse_on_own_states": track.mse_on_own_states,
            "bc_with_more_expert_demos_T200": track.more_demos_bc,
            "off_track_steps_by_horizon": track.horizon_table,
            "dagger": track.dagger_table,
        },
        "avoid": {"rollouts_per_policy": 200, "results": avoid, "probe": probe},
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    plot_track(track, os.path.join(OUT_DIR, "bc-compounding-error.png"))
    plot_dagger(track, os.path.join(OUT_DIR, "dagger-iterations.png"))
    plot_avoid(paths, demo, os.path.join(OUT_DIR, "multimodal-avoidance.png"))


if __name__ == "__main__":
    main()
