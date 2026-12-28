"""처음 만나는 로보틱스 13장 실험: ADR 경계 갱신과 RMA식 외재 벡터 추정.

실제 하드웨어가 아니다. 1차원 카트(질량·점성 마찰·쿨롱 마찰·모터 이득·행동 지연·관측 잡음)를
numpy로 배치 시뮬레이션하고, 논문 두 편의 핵심 절차를 장난감 크기로 옮겨 본다.

실험 1 (ADR, OpenAI et al. 2019 Algorithm 1):
  - 모든 범위를 보정값(명목값) 한 점에서 시작한다.
  - 매 반복마다 CEM 한 세대로 정책을 갱신하고(Algorithm 2에 해당: 현재 분포에서 학습 데이터 생성),
    무작위로 고른 차원 하나를 하한 또는 상한에 고정한 '경계 샘플링' 평가를 한다.
  - 경계별 성공률이 t_H 이상이면 그 경계를 바깥으로, t_L 이하이면 안쪽으로 Δ만큼 옮긴다.
  - 기억 없는 PD 정책과, 참 물리 파라미터로 이득을 조정하는 특권 정책을 비교한다.

실험 2 (RMA, Kumar et al. 2021):
  - 1단계: 외재 벡터 z = (m/g, b/g)를 입력으로 받는 기반 정책을 CEM으로 학습한다(z는 시뮬레이터만 안다).
  - 2단계: 최근 0.5초 상태·행동 이력에서 z를 회귀하는 적응 모듈(작은 MLP)을 on-policy 데이터로 지도 학습한다.
  - 비교: Robust(DR PD), RMA w/o Adapt(z 고정), SysID(m, g, b를 따로 추정), RMA, Expert(참 z).

실행: python experiment.py  (numpy, matplotlib 필요. 시드 고정)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent
DT = 0.02            # 제어 주기 50 Hz
U_MAX = 30.0         # 최대 명령 힘 [N]
TOL = 0.05           # 성공 허용 오차 [m]
KEYS = ["mass", "gain", "visc", "coul", "delay", "noise"]
NOMINAL = dict(mass=1.0, gain=1.0, visc=0.5, coul=0.0, delay=0.0, noise=0.0)


# ---------------------------------------------------------------------------
# 시뮬레이터
# ---------------------------------------------------------------------------
def simulate(p: dict, policy, rng, T: int, targets: np.ndarray, switch: dict | None = None,
             record: bool = False):
    """n개 환경을 한 번에 적분한다.

    p: 키별 길이 n 배열. policy(t, x_obs, v_obs, hist, p_now) -> u_cmd.
    targets: (T,) 목표 위치. switch: {"t": 스텝, "p": 새 파라미터 일부} 중간 변경.
    반환: 오차 (T, n), 기록(dict) 또는 None.
    """
    n = p["mass"].shape[0]
    p = {k: v.copy() for k, v in p.items()}
    delay = np.rint(p["delay"]).astype(int)
    x = np.zeros(n)
    v = np.zeros(n)
    buf = np.zeros((16, n))
    idx = np.arange(n)
    errs = np.empty((T, n))
    hist = np.zeros((T, 3, n))  # 관측 위치, 관측 속도, 명령 힘 (정책이 실제로 볼 수 있는 값만)
    rec = {"x": np.empty((T, n)), "zhat": [], "ztrue": np.empty((T, 2, n))} if record else None
    for t in range(T):
        if switch is not None and t == switch["t"]:
            for k, val in switch["p"].items():
                p[k] = val.copy()
        x_obs = x + rng.normal(0.0, 1.0, n) * p["noise"]
        v_obs = v + rng.normal(0.0, 1.0, n) * p["noise"] / DT * 0.2
        u_cmd = np.clip(policy(t, x_obs, v_obs, hist, p, targets[t]), -U_MAX, U_MAX)
        hist[t, 0], hist[t, 1], hist[t, 2] = x_obs, v_obs, u_cmd
        buf = np.roll(buf, 1, axis=0)
        buf[0] = u_cmd
        u = buf[delay, idx] * p["gain"]
        moving = np.abs(v) > 1e-3
        fric = np.where(moving, -p["coul"] * np.sign(v), -np.clip(u, -p["coul"], p["coul"]))
        a = (u + fric - p["visc"] * v) / p["mass"]
        v = v + a * DT
        x = np.clip(x + v * DT, -5.0, 5.0)
        errs[t] = np.abs(x - targets[t])
        if record:
            rec["x"][t] = x
            rec["ztrue"][t] = np.stack([p["mass"] / p["gain"], p["visc"] / p["gain"]])
    return errs, rec


def pd_policy(kp, kd):
    def pol(t, x, v, hist, p, tgt):
        return kp * (tgt - x) - kd * v
    return pol


def scheduled_policy(Kp, Kd, zfun):
    """특권(이득 스케줄) 정책: u = z1·(Kp·e − Kd·v) + z2·v. z = (m/g, b/g).
    z가 정확하면 지연·쿨롱 마찰을 빼고 폐루프가 x'' = Kp·e − Kd·x' 로 질량과 무관해진다."""
    def pol(t, x, v, hist, p, tgt):
        z = zfun(t, hist, p)
        return z[0] * (Kp * (tgt - x) - Kd * v) + z[1] * v
    return pol


def true_z(t, hist, p):
    return np.stack([p["mass"] / p["gain"], p["visc"] / p["gain"]])


# ---------------------------------------------------------------------------
# 파라미터 샘플링
# ---------------------------------------------------------------------------
def sample_box(lo: dict, hi: dict, n: int, rng, log_keys=("mass",)):
    out = {}
    for k in KEYS:
        a, b = lo[k], hi[k]
        if k in log_keys and a > 0 and b > a:
            out[k] = np.exp(rng.uniform(np.log(a), np.log(b), n))
        else:
            out[k] = rng.uniform(a, b, n)
    return out


def tile(p: dict, reps: int):
    return {k: np.tile(v, reps) for k, v in p.items()}


# ---------------------------------------------------------------------------
# 실험 1: ADR
# ---------------------------------------------------------------------------
T1 = 200
TG1 = np.ones(T1)
ADR_DELTA = dict(mass=0.05, gain=0.02, visc=0.05, coul=0.03, delay=0.25, noise=0.001)
ADR_CLIP = dict(mass=(0.2, 6.0), gain=(0.3, 1.5), visc=(0.0, 3.0), coul=(0.0, 1.5),
                delay=(0.0, 12.0), noise=(0.0, 0.03))
FAKE_REAL = dict(mass=1.3, gain=0.85, visc=0.8, coul=0.3, delay=5.0, noise=0.005)
HEAVY_REAL = dict(mass=3.0, gain=0.8, visc=1.0, coul=0.4, delay=6.0, noise=0.005)


def success1(errs):
    return (errs[-int(1.0 / DT):] < TOL).all(axis=0)


def neighborhood(center: dict, n: int, rng):
    """실물도 한 점이 아니다: 중심값 ±15%, 지연 ±1스텝."""
    out = {}
    for k in KEYS:
        c = center[k]
        if k == "delay":
            out[k] = rng.integers(int(c) - 1, int(c) + 2, n).astype(float)
        else:
            out[k] = c * rng.uniform(0.85, 1.15, n)
    return out


def run_adr(kind: str, seed: int, iters: int = 400, pop: int = 24, n_env: int = 32,
            m_buf: int = 32, t_h: float = 0.8, t_l: float = 0.5, cost_mode: str = "succ"):
    rng = np.random.default_rng(seed)
    lo = dict(NOMINAL)
    hi = dict(NOMINAL)
    mu = np.array([np.log(5.0), np.log(2.0)]) if kind == "pd" else np.array([np.log(5.0), np.log(3.0)])
    sig = np.array([0.6, 0.6])
    n_elite = 6
    log = {"lo": [], "hi": [], "real": [], "heavy": [], "gains": [], "entropy": []}
    real_p = neighborhood(FAKE_REAL, 200, np.random.default_rng(1000))
    heavy_p = neighborhood(HEAVY_REAL, 200, np.random.default_rng(1001))

    def make(th):
        kp, kd = np.exp(th[..., 0]), np.exp(th[..., 1])
        if kind == "pd":
            return pd_policy(kp, kd)
        return scheduled_policy(kp, kd, true_z)

    for it in range(iters):
        # (1) 학습 데이터 생성 + 정책 갱신: 현재 분포 P_phi에서 환경을 뽑아 CEM 한 세대
        cands = mu + sig * rng.normal(size=(pop, 2))
        env = sample_box(lo, hi, n_env, rng)
        big = tile(env, pop)
        th = np.repeat(cands, n_env, axis=0)
        errs, _ = simulate(big, make(th), rng, T1, TG1)
        if cost_mode == "succ":   # ADR이 재는 성능(성공)과 같은 목표를 최적화한다
            per_env = (1.0 - success1(errs)) + 0.5 * errs.mean(axis=0)
        else:                      # 평균 오차만 최소화
            per_env = errs.mean(axis=0)
        c = per_env.reshape(pop, n_env).mean(axis=1)
        elite = cands[np.argsort(c)[:n_elite]]
        mu = 0.7 * mu + 0.3 * elite.mean(axis=0)
        sig = np.maximum(0.7 * sig + 0.3 * elite.std(axis=0), 0.05)

        # (2) ADR 경계 샘플링: 차원 i 하나를 경계에 고정하고 m_buf 에피소드로 성능을 잰다
        for _ in range(2):
            k = KEYS[rng.integers(len(KEYS))]
            side = "lo" if rng.uniform() < 0.5 else "hi"
            env = sample_box(lo, hi, m_buf, rng)
            env[k] = np.full(m_buf, (lo if side == "lo" else hi)[k])
            errs, _ = simulate(env, make(np.tile(mu, (m_buf, 1))), rng, T1, TG1)
            pbar = success1(errs).mean()
            d = ADR_DELTA[k]
            cl, ch = ADR_CLIP[k]
            if pbar >= t_h:      # 경계 확장: 하한은 내리고 상한은 올린다
                if side == "lo":
                    lo[k] = max(cl, lo[k] - d)
                else:
                    hi[k] = min(ch, hi[k] + d)
            elif pbar <= t_l:    # 경계 축소: 반대 방향, 단 lo <= hi 유지
                if side == "lo":
                    lo[k] = min(hi[k], lo[k] + d)
                else:
                    hi[k] = max(lo[k], hi[k] - d)

        if it % 10 == 0 or it == iters - 1:
            pol = make(np.tile(mu, (200, 1)))
            er, _ = simulate(real_p, pol, np.random.default_rng(7), T1, TG1)
            eh, _ = simulate(heavy_p, pol, np.random.default_rng(8), T1, TG1)
            log["real"].append((it, float(success1(er).mean())))
            log["heavy"].append((it, float(success1(eh).mean())))
        log["lo"].append(dict(lo))
        log["hi"].append(dict(hi))
        log["gains"].append([float(np.exp(mu[0])), float(np.exp(mu[1]))])
        widths = [(hi[k] - lo[k]) / (ADR_CLIP[k][1] - ADR_CLIP[k][0]) for k in KEYS]
        # ADR 엔트로피(차원당 nats). 폭이 0인 차원이 있으면 정의되지 않는다(-inf).
        log["entropy"].append(float(np.mean(np.log(widths))) if min(widths) > 0 else float("nan"))
    return log


# ---------------------------------------------------------------------------
# 실험 2: RMA
# ---------------------------------------------------------------------------
T2 = 300                      # 6초: 0~3초 목표 1 m, 3~6초 목표 0 m
SW = 150                      # 3초에 파라미터가 바뀐다 (탑재물 변화)
TG2 = np.concatenate([np.ones(SW), np.zeros(T2 - SW)])
K_HIST = 25                   # 0.5초 이력
Z_EVERY = 10                  # 적응 모듈은 10스텝(0.2초)마다 z를 갱신, 기반 정책은 매 스텝
TRAIN_LO = dict(mass=0.5, gain=0.7, visc=0.2, coul=0.0, delay=0.0, noise=0.0)
TRAIN_HI = dict(mass=3.0, gain=1.2, visc=1.5, coul=0.4, delay=4.0, noise=0.005)
TEST_LO = dict(mass=0.4, gain=0.6, visc=0.1, coul=0.0, delay=0.0, noise=0.0)
TEST_HI = dict(mass=4.0, gain=1.3, visc=2.0, coul=0.5, delay=5.0, noise=0.008)
DYN = ("mass", "gain", "visc")
Z_NOM = np.array([1.5, 0.6])  # 학습 범위 중심 근처의 고정 z (RMA w/o Adapt)


def success2(errs):
    s = int(1.0 / DT)
    return (errs[SW - s:SW] < TOL).all(axis=0) & (errs[-s:] < TOL).all(axis=0)


def with_switch(p, lo, hi, n, rng, prob):
    """3초에 확률 prob로 질량·모터 이득·점성 마찰을 다시 뽑는다."""
    new = sample_box(lo, hi, n, rng)
    mask = rng.uniform(size=n) < prob
    sw = {k: np.where(mask, new[k], p[k]) for k in DYN}
    return {"t": SW, "p": sw}


class MLP:
    """numpy 2층 MLP + Adam. 입력/출력 정규화 포함."""

    def __init__(self, n_in, n_out, rng, h=64):
        self.W1 = rng.normal(0, 1 / np.sqrt(n_in), (n_in, h))
        self.b1 = np.zeros(h)
        self.W2 = rng.normal(0, 1 / np.sqrt(h), (h, h))
        self.b2 = np.zeros(h)
        self.W3 = rng.normal(0, 1 / np.sqrt(h), (h, n_out)) * 0.1
        self.b3 = np.zeros(n_out)
        self.xm = np.zeros(n_in); self.xs = np.ones(n_in)
        self.ym = np.zeros(n_out); self.ys = np.ones(n_out)
        self.params = ["W1", "b1", "W2", "b2", "W3", "b3"]
        self.m = {k: 0 for k in self.params}; self.v = {k: 0 for k in self.params}; self.step = 0

    def forward(self, X):
        Xn = (X - self.xm) / self.xs
        h1 = np.tanh(Xn @ self.W1 + self.b1)
        h2 = np.tanh(h1 @ self.W2 + self.b2)
        return (h2 @ self.W3 + self.b3) * self.ys + self.ym, (Xn, h1, h2)

    def fit(self, X, Y, rng, steps=1500, bs=512, lr=1e-3):
        self.xm, self.xs = X.mean(0), X.std(0) + 1e-6
        self.ym, self.ys = Y.mean(0), Y.std(0) + 1e-6
        Yn = (Y - self.ym) / self.ys
        for _ in range(steps):
            i = rng.integers(0, len(X), bs)
            _, (Xn, h1, h2) = self.forward(X[i])
            out = h2 @ self.W3 + self.b3
            g = 2 * (out - Yn[i]) / bs
            grads = {"W3": h2.T @ g, "b3": g.sum(0)}
            g2 = (g @ self.W3.T) * (1 - h2 ** 2)
            grads["W2"], grads["b2"] = h1.T @ g2, g2.sum(0)
            g1 = (g2 @ self.W2.T) * (1 - h1 ** 2)
            grads["W1"], grads["b1"] = Xn.T @ g1, g1.sum(0)
            self.step += 1
            for k in self.params:
                self.m[k] = 0.9 * self.m[k] + 0.1 * grads[k]
                self.v[k] = 0.999 * self.v[k] + 0.001 * grads[k] ** 2
                mh = self.m[k] / (1 - 0.9 ** self.step)
                vh = self.v[k] / (1 - 0.999 ** self.step)
                setattr(self, k, getattr(self, k) - lr * mh / (np.sqrt(vh) + 1e-8))


def hist_features(hist, t):
    """t 직전 K_HIST 스텝의 (관측 위치, 관측 속도, 명령 힘)을 펼친다. 반환 (n, 3*K)."""
    w = hist[t - K_HIST:t]                     # (K, 3, n)
    return np.transpose(w, (2, 1, 0)).reshape(w.shape[2], -1)


def target_rma(p):
    return np.stack([np.log(p["mass"] / p["gain"]), p["visc"] / p["gain"]], axis=1)


def target_sysid(p):
    return np.stack([p["mass"], p["gain"], p["visc"]], axis=1)


def z_from(kind, net, X):
    y, _ = net.forward(X)
    if kind == "rma":
        z1, z2 = np.exp(np.clip(y[:, 0], np.log(0.1), np.log(20))), y[:, 1]
    else:  # sysid: 물리 파라미터를 따로 추정한 뒤 비율을 계산
        m = np.clip(y[:, 0], 0.05, 10); g = np.clip(y[:, 1], 0.2, 2.0); b = y[:, 2]
        z1, z2 = m / g, b / g
    return np.stack([z1, np.clip(z2, -1.0, 5.0)])


def estimator_zfun(kind, net, n, store=None):
    state = {"z": np.tile(Z_NOM[:, None], (1, n))}

    def zf(t, hist, p):
        if net is not None and t >= K_HIST and t % Z_EVERY == 0:
            state["z"] = z_from(kind, net, hist_features(hist, t))
        if store is not None:
            store.append(state["z"].copy())
        return state["z"]
    return zf


def cem_train(make_policy, lo, hi, rng, iters=40, pop=24, n_env=48, mu0=(np.log(5.0), np.log(3.0))):
    mu = np.array(mu0); sig = np.array([0.8, 0.8])
    for _ in range(iters):
        cands = mu + sig * rng.normal(size=(pop, 2))
        env = sample_box(lo, hi, n_env, rng)
        sw = with_switch(env, lo, hi, n_env, rng, 0.5)
        big = tile(env, pop)
        bsw = {"t": SW, "p": tile(sw["p"], pop)}
        th = np.repeat(cands, n_env, axis=0)
        errs, _ = simulate(big, make_policy(np.exp(th[:, 0]), np.exp(th[:, 1])), rng, T2, TG2, bsw)
        c = errs.mean(axis=0).reshape(pop, n_env).mean(axis=1)
        elite = cands[np.argsort(c)[:6]]
        mu = 0.6 * mu + 0.4 * elite.mean(axis=0)
        sig = np.maximum(0.6 * sig + 0.4 * elite.std(axis=0), 0.03)
    return np.exp(mu)


def collect_windows(kind, net, Kp, Kd, n, rng):
    env = sample_box(TRAIN_LO, TRAIN_HI, n, rng)
    sw = with_switch(env, TRAIN_LO, TRAIN_HI, n, rng, 0.5)
    captured = {}

    def zf_wrap(base):
        def zf(t, hist, p):
            captured["hist"] = hist
            return base(t, hist, p)
        return zf
    pol = scheduled_policy(Kp, Kd, zf_wrap(estimator_zfun(kind, net, n)))
    simulate(env, pol, rng, T2, TG2, sw)
    hist = captured["hist"]
    X, Y = [], []
    tgt = target_rma if kind == "rma" else target_sysid
    for t in range(K_HIST, T2, 5):
        # 3초 전환 직후 창은 바뀌기 전후 이력이 섞여 있다. 정답은 '현재' 파라미터로 둔다.
        p_now = env if t < SW else {**env, **sw["p"]}
        X.append(hist_features(hist, t)); Y.append(tgt(p_now))
    return np.concatenate(X), np.concatenate(Y)


def train_adapter(kind, Kp, Kd, rng, rounds=4, n=256):
    net, Xs, Ys = None, [], []
    for r in range(rounds):
        X, Y = collect_windows(kind, net, Kp, Kd, n, rng)
        Xs.append(X); Ys.append(Y)
        if net is None:
            net = MLP(X.shape[1], Y.shape[1], rng)
        net.fit(np.concatenate(Xs), np.concatenate(Ys), rng, steps=1500)
    return net, sum(len(x) for x in Xs)


def r2(y, yhat):
    return float(1 - ((y - yhat) ** 2).sum() / ((y - y.mean()) ** 2).sum())


def run_rma(seed=0, n_test=2000):
    rng = np.random.default_rng(seed)
    gains_pd = cem_train(lambda kp, kd: pd_policy(kp, kd), TRAIN_LO, TRAIN_HI, rng, mu0=(np.log(5.0), np.log(2.0)))
    gains_ex = cem_train(lambda kp, kd: scheduled_policy(kp, kd, true_z), TRAIN_LO, TRAIN_HI, rng)
    Kp, Kd = gains_ex
    net_rma, n_rma = train_adapter("rma", Kp, Kd, rng)
    net_sys, n_sys = train_adapter("sysid", Kp, Kd, rng)

    trng = np.random.default_rng(12345)
    env = sample_box(TEST_LO, TEST_HI, n_test, trng)
    sw = with_switch(env, TEST_LO, TEST_HI, n_test, trng, 1.0)
    methods = {
        "Robust (DR PD)": pd_policy(gains_pd[0], gains_pd[1]),
        "RMA w/o Adapt": scheduled_policy(Kp, Kd, estimator_zfun("rma", None, n_test)),
        "SysID": scheduled_policy(Kp, Kd, estimator_zfun("sysid", net_sys, n_test)),
        "RMA": scheduled_policy(Kp, Kd, estimator_zfun("rma", net_rma, n_test)),
        "Expert": scheduled_policy(Kp, Kd, true_z),
    }
    res = {}
    for name, pol in methods.items():
        errs, _ = simulate(env, pol, np.random.default_rng(99), T2, TG2, sw)
        res[name] = dict(err=float(errs.mean()), success=float(success2(errs).mean()))

    # 추정 품질: 테스트 분포에서 Expert로 굴린 이력에서 각 시점 창을 뽑아 비교
    captured = {}

    def zf(t, hist, p):
        captured["hist"] = hist
        return true_z(t, hist, p)
    simulate(env, scheduled_policy(Kp, Kd, zf), np.random.default_rng(5), T2, TG2, sw)
    hist = captured["hist"]
    est = {}
    for name, t in [("moving_t1.0s", 50), ("still_t2.8s", 140), ("moving_t4.0s", 200)]:
        p_now = env if t < SW else {**env, **sw["p"]}
        X = hist_features(hist, t)
        zr = z_from("rma", net_rma, X)
        ys, _ = net_sys.forward(X)
        z1_true = p_now["mass"] / p_now["gain"]
        est[name] = dict(
            r2_log_z1_rma=r2(np.log(z1_true), np.log(zr[0])),
            r2_mass_sysid=r2(p_now["mass"], ys[:, 0]),
            r2_gain_sysid=r2(p_now["gain"], ys[:, 1]),
            r2_log_z1_sysid=r2(np.log(z1_true), np.log(z_from("sysid", net_sys, X)[0])),
        )
        if name == "moving_t4.0s":
            scatter = dict(m_true=p_now["mass"][:400], m_hat=ys[:400, 0],
                           z_true=z1_true[:400], z_hat=zr[0][:400])

    # 한 에피소드 추적: 가벼운 카트(0.6 kg)가 3초에 3.0 kg가 된다
    one = {k: np.array([v]) for k, v in dict(mass=0.6, gain=1.0, visc=0.4, coul=0.2, delay=3.0, noise=0.003).items()}
    sw1 = {"t": SW, "p": {"mass": np.array([3.0]), "gain": np.array([0.9]), "visc": np.array([1.0])}}
    traces = {}
    for name in ["Robust (DR PD)", "RMA w/o Adapt", "RMA", "Expert"]:
        store = []
        if name == "Robust (DR PD)":
            pol = pd_policy(gains_pd[0], gains_pd[1])
        elif name == "Expert":
            pol = scheduled_policy(Kp, Kd, true_z)
        else:
            pol = scheduled_policy(Kp, Kd, estimator_zfun("rma", net_rma if name == "RMA" else None, 1, store))
        errs, rec = simulate(one, pol, np.random.default_rng(3), T2, TG2, sw1, record=True)
        traces[name] = dict(x=rec["x"][:, 0], err=float(errs.mean()),
                            zhat=np.array([s[0, 0] for s in store]) if store else None,
                            ztrue=rec["ztrue"][:, 0, 0])
    return dict(gains_pd=gains_pd.tolist(), gains_expert=gains_ex.tolist(), n_windows=[n_rma, n_sys],
                results=res, estimation=est), traces, scatter


# ---------------------------------------------------------------------------
# 그림
# ---------------------------------------------------------------------------
def plot_all(adr, rma_traces, scatter):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = "Apple SD Gothic Neo"
    plt.rcParams["axes.unicode_minus"] = False

    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6))
    ax = axes[0]
    names = {"mass": "질량", "gain": "모터 이득", "visc": "점성 마찰", "coul": "쿨롱 마찰", "delay": "행동 지연", "noise": "관측 잡음"}
    cols = {"mass": "#2a6fdb", "gain": "#7b61c9", "visc": "#2f9e44", "coul": "#a3a3a3", "delay": "#d6336c", "noise": "#e8a33d"}
    run = adr["pd_succ"]
    for k in KEYS:
        w = [(h[k] - l[k]) / (ADR_CLIP[k][1] - ADR_CLIP[k][0]) for l, h in zip(run["lo"], run["hi"])]
        ax.plot(w, color=cols[k], lw=2.4 if k == "delay" else 1.4, label=names[k])
    ax.set_title("차원별 범위 폭 (허용 구간 대비 비율)"); ax.set_xlabel("ADR 반복"); ax.set_ylabel("폭 / 허용 구간")
    ax.set_ylim(-0.02, 1.05); ax.grid(alpha=0.3); ax.legend(fontsize=8, loc="lower right")
    ax = axes[1]
    sty = {"pd_succ": ("#2a6fdb", "-", "PD · 성공 기반 목표"), "pd_err": ("#2a6fdb", ":", "PD · 평균 오차 목표"),
           "sched_succ": ("#e07a1f", "-", "특권 정책 · 성공 기반 목표")}
    ax.axhspan(4, 6, color="#d6336c", alpha=0.10, lw=0)
    ax.text(3, 5.75, "가짜 실물 A 주변 지연 4~6", fontsize=8, color="#a61e4d")
    for key, (c, ls, lab) in sty.items():
        ax.plot([h["delay"] for h in adr[key]["hi"]], color=c, ls=ls, lw=1.8, label=lab)
    ax.set_title("행동 지연 상한 φH (스텝, 1스텝 = 20 ms)"); ax.set_xlabel("ADR 반복"); ax.set_ylabel("스텝")
    ax.grid(alpha=0.3); ax.legend(fontsize=8, loc="lower right")
    ax = axes[2]
    for key in ["pd_succ", "pd_err"]:
        c, ls, lab = sty[key]
        r = np.array(adr[key]["real"]); h = np.array(adr[key]["heavy"])
        ax.plot(r[:, 0], r[:, 1], color="#2a6fdb", ls=ls, lw=1.8, label=f"{lab} · 실물 A")
        ax.plot(h[:, 0], h[:, 1], color="#868e96", ls=ls, lw=1.8, label=f"{lab} · 실물 B")
    ax.set_ylim(-0.03, 1.03); ax.set_title("가짜 실물 주변 200개 환경 성공률"); ax.set_xlabel("ADR 반복")
    ax.grid(alpha=0.3); ax.legend(fontsize=8, loc="center right")
    fig.tight_layout(); fig.savefig(OUT / "adr-range-growth.png", dpi=130); plt.close(fig)

    # RMA 추적
    t = np.arange(T2) * DT
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 6.4), sharex=True)
    a1.plot(t, TG2, color="k", lw=1, ls="--", label="목표")
    cols = {"Robust (DR PD)": "#2a6fdb", "RMA w/o Adapt": "#8a8a8a", "RMA": "#e07a1f", "Expert": "#2f9e44"}
    for name, tr in rma_traces.items():
        a1.plot(t, tr["x"], color=cols[name], lw=1.5, label=f"{name} (평균 오차 {tr['err']:.3f} m)")
    a1.axvline(SW * DT, color="k", lw=0.8, alpha=0.5)
    a1.text(SW * DT + 0.08, 0.5, "3초: 0.6 kg → 3.0 kg, 모터 이득 1.0 → 0.9", fontsize=9)
    a1.set_ylabel("위치 x [m]"); a1.legend(fontsize=8, loc="center right"); a1.grid(alpha=0.3)
    a1.set_title("탑재물이 바뀌는 한 에피소드")
    a2.plot(t, rma_traces["Expert"]["ztrue"], color="#2f9e44", lw=2, label="참 z1 = m/g")
    a2.step(t, rma_traces["RMA"]["zhat"], where="post", color="#e07a1f", lw=1.5, label="적응 모듈의 z1 추정 (0.2초마다 갱신)")
    a2.step(t, rma_traces["RMA w/o Adapt"]["zhat"], where="post", color="#8a8a8a", lw=1.2, label="고정 z1 (w/o Adapt)")
    a2.axvline(SW * DT, color="k", lw=0.8, alpha=0.5)
    a2.set_ylabel("z1"); a2.set_xlabel("시간 [s]"); a2.legend(fontsize=8); a2.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(OUT / "rma-adaptation-trace.png", dpi=130); plt.close(fig)

    # 식별 가능성 산점도
    fig, (b1, b2) = plt.subplots(1, 2, figsize=(10, 4.4))
    b1.scatter(scatter["m_true"], scatter["m_hat"], s=8, alpha=0.5, color="#2a6fdb")
    lim = [0.3, 4.2]; b1.plot(lim, lim, color="k", lw=0.8)
    b1.set_xlabel("참 질량 m [kg]"); b1.set_ylabel("SysID 추정 m"); b1.set_title("물리 파라미터 m을 직접 추정")
    b2.scatter(scatter["z_true"], scatter["z_hat"], s=8, alpha=0.5, color="#e07a1f")
    lim = [0.3, 7.0]; b2.plot(lim, lim, color="k", lw=0.8)
    b2.set_xlabel("참 z1 = m/g"); b2.set_ylabel("RMA 적응 모듈의 z1 추정"); b2.set_title("정책이 필요한 조합 m/g를 추정")
    for b in (b1, b2):
        b.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(OUT / "identifiability-scatter.png", dpi=130); plt.close(fig)


def main():
    adr = {}
    for key, kind, mode in [("pd_succ", "pd", "succ"), ("pd_err", "pd", "err"), ("sched_succ", "sched", "succ")]:
        adr[key] = run_adr(kind, seed=0, cost_mode=mode)
        lo, hi = adr[key]["lo"][-1], adr[key]["hi"][-1]
        print(f"[ADR:{key}] 최종 범위")
        for k in KEYS:
            print(f"   {k:6s} [{lo[k]:.3f}, {hi[k]:.3f}]")
        g = adr[key]["gains"][-1]
        print(f"   gains kp={g[0]:.2f} kd={g[1]:.2f}, 엔트로피(정규화 폭) {adr[key]['entropy'][-1]:.3f} npd")
        r = adr[key]["real"]; h = adr[key]["heavy"]
        print("   실물 A:", " ".join(f"{it}:{s:.2f}" for it, s in r[::4]), f"| 마지막 {r[-1][1]:.3f}")
        print("   실물 B:", " ".join(f"{it}:{s:.2f}" for it, s in h[::4]), f"| 마지막 {h[-1][1]:.3f}")
    print("[ADR 시드 비교] 최종 delay 상한, 마지막 100반복 실물 A 평균 성공률")
    seeds = {}
    for key, kind, mode in [("pd_succ", "pd", "succ"), ("pd_err", "pd", "err")]:
        seeds[key] = []
        for sd in [0, 1, 2]:
            lg = adr[key] if sd == 0 else run_adr(kind, seed=sd, cost_mode=mode)
            tail = [s for it, s in lg["real"] if it >= 300]
            seeds[key].append(dict(seed=sd, delay_hi=lg["hi"][-1]["delay"], real_a_tail=float(np.mean(tail)),
                                   heavy_tail=float(np.mean([s for it, s in lg["heavy"] if it >= 300]))))
            print(f"   {key} seed{sd}: delay_hi={lg['hi'][-1]['delay']:.2f}, A={np.mean(tail):.3f}, B={seeds[key][-1]['heavy_tail']:.3f}")
    rma, traces, scatter = run_rma()
    print("[RMA] PD 이득", rma["gains_pd"], "기반 정책 이득", rma["gains_expert"], "창 수", rma["n_windows"])
    for k, v in rma["results"].items():
        print(f"   {k:16s} 평균 오차 {v['err']:.4f} m, 성공률 {v['success']:.3f}")
    for k, v in rma["estimation"].items():
        print("   ", k, {a: round(b, 3) for a, b in v.items()})
    for k, v in traces.items():
        print(f"   trace {k}: 평균 오차 {v['err']:.4f}")
    plot_all(adr, traces, scatter)
    summary = {"adr": {k: dict(final_lo=v["lo"][-1], final_hi=v["hi"][-1], gains=v["gains"][-1],
                               entropy=v["entropy"][-1], real=v["real"], heavy=v["heavy"]) for k, v in adr.items()},
               "adr_seeds": seeds, "rma": rma}
    (OUT / "results.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
