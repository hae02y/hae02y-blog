---
slug: robotics-12-imitation-learning-papers
title: "모방 학습 논문 정독 - Ross 2010, DAgger, ACT, Diffusion Policy 원문을 식으로 읽기"
description: "Behavior Cloning의 T²ε 경계, DAgger의 no-regret 환원, ACT의 CVAE 목적함수와 시간 앙상블, Diffusion Policy의 디노이징 목적함수와 receding horizon 실행을 원문 발췌와 함께 따라간다. 시간 앙상블 가중치와 디노이징 단계 수를 장난감 실험으로 확인한다."
authors: [haeyoung]
tags: [Robotics, Imitation Learning, DAgger, ACT, Diffusion Policy, Paper Reading, Python]
---

**처음 만나는 로보틱스 · 12장**

앞서 [로봇 모방 학습 정리](/blog/robot-imitation-learning/)에서 Behavior Cloning이 왜 무너지는지, DAgger·ACT·Diffusion Policy가 그 문제를 어떻게 다루는지 장난감 실험으로 개요를 잡았다. 그런데 원문을 다시 펼치면 개요에서 한 줄로 넘긴 곳에 중요한 가정이 들어 있다. `T²ε`의 증명은 무엇을 가정하는지, DAgger의 선형 경계에 붙은 `u`는 어디서 나오는지, ACT의 시간 앙상블은 어느 쪽 예측을 더 믿는지, Diffusion Policy의 손실이 MSE인데 왜 평균으로 끌려가지 않는지 같은 질문이다.

이번 장에서는 네 편의 원문에서 문제 설정, 핵심 식과 알고리즘, 실험 설정, 저자가 밝힌 한계를 차례로 읽고, 짧은 발췌에 번역을 붙인 뒤 [6장 제어](/blog/robotics-06-control/)와 [11장 강화학습](/blog/robotics-11-reinforcement-learning/)의 개념과 연결한다. 실험은 개요 글과 겹치지 않게 골랐다. 경계를 정확히 계산할 수 있는 2상태 체인, ACT 시간 앙상블의 `m` 스윕, 정확한 score를 아는 이봉 분포에서의 디노이징 단계 수 스윕이다.

## 이 장의 핵심 논문

| 논문 | 연도 | 무엇을 바꿨나 | 먼저 읽을 절 | 링크 |
| --- | --- | --- | --- | --- |
| Ross & Bagnell, Efficient Reductions for Imitation Learning | 2010 (AISTATS) | 지도학습식 모방의 비용이 `T²ε`까지 커진다는 것을 정리로 만들고, 정책을 천천히 바꾸는 Forward Training·SMILe 제안 | 2.1절, 정리 2.1, 3절 | [PMLR](https://proceedings.mlr.press/v9/ross10a.html) |
| Ross, Gordon, Bagnell, A Reduction of Imitation Learning and Structured Prediction to No-Regret Online Learning | 2011 (AISTATS) | 데이터를 누적하는 DAgger와, 모방 학습을 no-regret 온라인 학습으로 환원하는 분석 | 2.2절의 정리 2.2, 3절, 4.2절 | [arXiv:1011.0686](https://arxiv.org/abs/1011.0686) |
| Zhao, Kumar, Levine, Finn, Learning Fine-Grained Bimanual Manipulation with Low-Cost Hardware | 2023 (RSS) | 행동 청킹, 시간 앙상블, CVAE로 학습하는 ACT와 ALOHA 하드웨어 | IV장 A·B절, Algorithm 1·2, 부록 F | [arXiv:2304.13705](https://arxiv.org/abs/2304.13705) |
| Chi et al., Diffusion Policy: Visuomotor Policy Learning via Action Diffusion | 2023 (RSS), 확장판 IJRR | 행동 시퀀스를 관측 조건부 디노이징으로 생성, receding horizon 실행 | 2절의 식 (1)~(5), 3.4절, 4절, 5.3절, Limitations | [arXiv:2303.04137](https://arxiv.org/abs/2303.04137) |
| 배경: Ho, Jain, Abbeel, Denoising Diffusion Probabilistic Models | 2020 | 노이즈 예측 목적함수 `L_simple` | 3.2절, 식 (12)·(14) | [arXiv:2006.11239](https://arxiv.org/abs/2006.11239) |
| 배경: Pomerleau, ALVINN | 1989 (NeurIPS 1988 권) | 사람 운전을 따라 하는 신경망. 복구 행동이 데이터에 없다는 문제를 처음 짚음 | 전체 | [NeurIPS](https://papers.nips.cc/paper_files/paper/1988/hash/812b4ba287f5ee0bc9d43bbf5bbe87fb-Abstract.html) |

네 논문 모두 arXiv 기본 라이선스나 학회 저작권 아래 있어, 캡처는 인용 목적으로 한두 문장 분량의 본문만 잘랐고 그림·표는 캡처하지 않았다. 그림이 필요한 곳은 "논문 Figure N 참고"로 가리키고 mermaid와 직접 그린 차트로 대신했다. 번역은 모두 필자가 했다. 네 논문의 관계는 다음과 같다.

```mermaid
flowchart LR
    A["ALVINN 1989<br/>복구 행동이 데이터에 없음"] --> B["Ross & Bagnell 2010<br/>T²ε 경계, 천천히 바꾸기"]
    B --> C["DAgger 2011<br/>데이터 누적 = no-regret 학습"]
    B --> D["ACT 2023<br/>유효 호라이즌을 k분의 1로"]
    D --> E["Diffusion Policy 2023<br/>행동 분포 전체를 생성"]
    C -.->|"전문가 질의가 비싸면"| D
```

위쪽 줄기는 데이터 분포를 고치고, 아래쪽 줄기는 정책 출력의 단위와 표현력을 바꾼다. 이번에는 각 화살표에 실린 식을 본다.

## Ross & Bagnell 2010: 오차 누적을 정리로 만들기

### 문제 설정과 기호

2010년 논문의 서론은 ALVINN 이야기로 시작한다. Pomerleau가 이미 "스스로 운전할 때 네트워크는 가끔 도로 중앙에서 벗어날 수 있으므로 다시 중앙으로 돌아오도록 조향할 준비가 되어 있어야 한다"고 썼는데, 좋은 운전자는 그런 복구 행동을 거의 보여 주지 않는다는 지적이다. 논문은 이 직관을 기호로 옮긴다.

| 기호 | 의미 |
| --- | --- |
| $$\pi^*$$ | 결정적인 전문가 정책 |
| $$T$$ | 과제 길이 |
| $$C(s,a) \in [0,1]$$ | 즉시 비용 |
| $$e(s,a) = I(a \ne \pi^*(s))$$ | 전문가와 다른 행동을 했는지의 0-1 손실 |
| $$d_\pi^i$$ | 정책 $$\pi$$를 처음부터 따랐을 때 $$i$$번째 스텝의 상태 분포 |
| $$d_\pi = \frac{1}{T}\sum_{i=1}^T d_\pi^i$$ | $$T$$스텝 동안의 평균 방문 분포 |
| $$J(\pi) = T\,\mathbb{E}_{s\sim d_\pi}[C_\pi(s)]$$ | $$T$$스텝 기대 비용 |

지도학습식 모방은 전문가 분포 $$d_{\pi^*}$$에서 0-1 손실을 최소화한다. 그 결과 얻은 $$\hat\pi$$가 전문가 분포에서 실수할 확률이 $$\epsilon$$이라고 할 때, 논문은 다음 정리를 제시한다.

![Ross & Bagnell 2010 정리 2.1과 직관 설명 발췌](./paper-ross.png)

<small>원문: Ross & Bagnell, "Efficient Reductions for Imitation Learning", AISTATS 2010 (PMLR v9), 2.1절. 라이선스: 학회 논문, 인용 목적 발췌.</small>

> 번역: "정리 2.1. $$\hat\pi$$가 $$\mathbb{E}_{s\sim d_{\pi^*}}[e_{\hat\pi}(s)] \le \epsilon$$을 만족한다고 하자. 그러면 $$J(\hat\pi) \le J(\pi^*) + T^2\epsilon$$이다. (증명은 보충 자료) 직관적으로 이것이 $$T$$에 대해 제곱으로 자라는 이유는, $$\hat\pi$$가 실수하는 순간 $$\pi^*$$가 방문하지 않은 새로운 상태로 들어갈 수 있고, 그때부터 매 스텝 최대 비용 1을 계속 치를 수 있기 때문이다."

여기서 눈여겨볼 단어는 "could"와 "always incur maximal cost"다. 정리는 최악의 경우를 말한다. 실수 뒤의 상태가 영원히 복구 불가능하다고 가정하면 비용이 제곱으로 자란다는 것이지, 모든 시스템에서 그렇다는 뜻은 아니다. 논문은 바로 뒤에 이 경계가 빡빡하다고 덧붙인다. 그런 동역학과 비용과 정책을 쉽게 만들 수 있고, 그 예에서 기대 비용이 $$(1-\epsilon T)J(\pi^*) + T^2\epsilon$$이 된다는 것이다.

### 증명의 뼈대

보충 자료의 증명을 따라가면 핵심은 "아직 한 번도 실수하지 않았을 확률"을 추적하는 것이다. $$\epsilon_t$$를 전문가의 $$t$$번째 스텝 분포에서 실수할 확률이라 하고, $$\frac{1}{T}\sum_t \epsilon_t = \epsilon$$이라 두자. $$p_t$$는 $$\hat\pi$$가 처음 $$t$$스텝 동안 한 번도 전문가와 다르게 행동하지 않을 확률이다.

1. 실수가 없었다면 지금까지의 궤적은 전문가 궤적과 같다. 따라서 "실수 없음" 사건 위의 상태 분포는 $$d_{\pi^*}^t$$의 일부(부분 측도)다.
2. 그 부분에서 $$t$$번째 스텝에 처음 실수할 확률은 $$\epsilon_t$$를 넘지 않는다. 그래서 $$1 - p_t \le \sum_{i=1}^t \epsilon_i$$다.
3. 이미 실수한 경우에는 비용을 최대 1로 막는다. 실수하지 않은 경우의 비용은 전문가 비용으로 막는다.

이를 합치면 다음과 같다.

$$
J(\hat\pi) \le \sum_{t=1}^T \Big[ \mathbb{E}_{d_{\pi^*}^t}[C_{\pi^*}] + (1 - p_{t-1}) + \epsilon_t \Big] \le J(\pi^*) + \sum_{t=1}^T \sum_{i=1}^{t} \epsilon_i \le J(\pi^*) + T \cdot T\epsilon
$$

마지막 부등식에서 $$\sum_{i\le t}\epsilon_i \le T\epsilon$$을 $$T$$번 더했다. 제곱의 출처가 이중합이라는 점이 보인다. 바깥 합은 "몇 번째 스텝의 비용인가", 안쪽 합은 "그 전에 실수가 일어났을 확률"이다. 실수 뒤에 비용이 1로 고정된다는 가정이 안쪽 합을 그대로 살려 둔다.

### Forward Training과 SMILe: 정책을 천천히 바꾸기

해법은 학습 정책이 실제로 방문할 분포에서 학습하는 것인데, 그 분포가 정책에 달려 있는 닭과 달걀 구조다. 논문은 Conservative Policy Iteration에서 아이디어를 가져와 정책을 조금씩 바꾼다. Forward Training은 스텝마다 다른 정책을 두고 $$i$$번째 반복에서 $$i$$번째 스텝 정책만 학습한다. $$T$$번 반복해야 끝나 긴 과제에는 쓰기 어렵다. SMILe는 $$\pi^{n+1} = (1-\alpha)\pi^n + \alpha\hat\pi^{n+1}$$으로 새 정책을 작은 확률 $$\alpha$$로만 섞는다. 정리 4.1은 $$\alpha = O(1/T^2)$$ 수준, $$N = O(T^2(\ln T)^{3/2})$$에서 $$J(\tilde\pi^N) \le J(\pi^*) + O(T(\tilde A_1 + \tilde\epsilon) + 1)$$을 준다. $$\tilde A_1$$은 한 스텝만 바꿨을 때 늘어나는 비용(policy disadvantage)의 평균이고, 저자들은 초기 실수가 복구 불가능하면 이것이 여전히 $$O(T^2\tilde\epsilon)$$일 수 있다고 인정한다.

### 실험과 저자가 밝힌 한계

실험은 두 게임이다. Super Tux Kart에서는 사람의 조이스틱 조향을 15Hz로 기록해 15개 클래스로 이산화했다. 기존 방식은 45바퀴 분량의 데이터가 있어야 그럴듯한 성능이 나왔고, $$\alpha = 0.1$$인 SMILe는 5번 반복(15바퀴) 뒤 비슷한 수준에 도달했다. 저자들은 "감당할 수 있는 가장 작은 $$\alpha$$"를 권한다. Mario Bros.에서는 게임 내부 상태를 보는 계획기가 전문가였고, SMILe가 어려운 난이도에서 더 잘했지만 저자들 스스로 "여전히 꽤 자주 구멍에 빠진다"고 적었다.

결론은 분석이 마르코프 상태를 가정하지 않아, 전문가 행동과 비용을 예측하는 데 충분한 통계량이면 관측 이력의 함수로도 확장된다고 쓴다. 뒤집어 말하면 카메라 한 장이 물체 속도를 담지 못하는 식으로 그 조건이 깨지면 분석의 전제도 깨진다.

## DAgger: 모방 학습을 no-regret 온라인 학습으로

### 정리 2.2: u가 어디서 오는가

DAgger 논문은 먼저 2010년 결과를 조금 더 일반적인 형태로 다시 쓴다. 정책이 자기 분포에서 $$\epsilon$$의 대리 손실을 갖고, 한 스텝만 다른 행동을 한 뒤 전문가가 이어받았을 때 늘어나는 비용이 $$u$$ 이하라면 $$J(\pi) \le J(\pi^*) + uT\epsilon$$이라는 정리 2.2다. 증명은 한 줄짜리 망원(telescoping) 합이다. $$\pi_{1:t}$$를 처음 $$t$$스텝은 $$\pi$$, 이후는 $$\pi^*$$를 따르는 정책이라 하면 다음이 성립한다.

$$
J(\pi) = J(\pi^*) + \sum_{t=1}^{T} \mathbb{E}_{s\sim d_\pi^t}\Big[ Q^{\pi^*}_{T-t+1}(s,\pi) - Q^{\pi^*}_{T-t+1}(s,\pi^*) \Big] \le J(\pi^*) + u \sum_{t=1}^T \mathbb{E}_{s\sim d_\pi^t}[\ell(s,\pi)]
$$

이 식은 [11장](/blog/robotics-11-reinforcement-learning/)의 성능 차이 보조정리(performance difference lemma)와 같은 구조다. 두 정책의 가치 차이를 "내 정책이 방문한 상태에서, 전문가의 Q 함수로 잰 어드밴티지"의 합으로 쪼갠다. 차이는 기대값이 어느 분포에서 계산되느냐다. BC의 $$\epsilon$$은 $$d_{\pi^*}$$에서 잰 값이고, 정리 2.2의 $$\epsilon$$은 $$d_\pi$$, 즉 학습 정책 자신의 분포에서 잰 값이다. DAgger의 목표는 결국 이 자기 분포의 손실을 작게 만드는 것이다.

$$u$$는 전문가의 복구 능력이다. 논문 각주는 전문가 정책이 만드는 마르코프 체인이 빠르게 섞이면(지수적 감쇠율 $$\delta$$의 $$\alpha$$-mixing) $$u = O\big(1/(1-e^{-\delta})\big)$$라고 적는다. [6장](/blog/robotics-06-control/)의 말로 바꾸면, 전문가가 외란 뒤 평형 궤적으로 지수적으로 돌아오는 안정한 제어기일수록 $$u$$가 작다. 리아푸노프 함수가 매 스텝 일정 비율로 줄어드는 제어기는 한 번의 잘못된 행동이 남기는 비용의 꼬리가 기하급수로 사라진다. 모방 학습의 이론적 성능이 전문가 제어기의 안정성 여유에 직접 묶여 있는 셈이다.

### 알고리즘과 핵심 정리

알고리즘 3.1은 개요 글에서 옮겼다. $$\pi_i = \beta_i\pi^* + (1-\beta_i)\hat\pi_i$$로 궤적을 모으고, 방문 상태에 전문가 라벨을 붙여 누적한 뒤 전체 데이터로 다음 정책을 학습한다. 논문은 이것을 지금까지 본 모든 손실에서 사후 최선의 정책을 고르는 Follow-The-Leader 온라인 학습으로 해석하고, 그 해석에서 정리 3.2를 얻는다.

![DAgger 논문 정리 3.2 발췌](./paper-dagger-thm.png)

<small>원문: Ross, Gordon, Bagnell, "A Reduction of Imitation Learning and Structured Prediction to No-Regret Online Learning", arXiv:1011.0686 (AISTATS 2011), 3절. 라이선스: arXiv 기본 라이선스(인용 목적 발췌).</small>

> 번역: "임의의 과제 비용 함수 $$C$$에 대해, $$\ell$$이 $$\pi^*$$에 대한 0-1 손실의 상한이라면 이 결과를 정리 2.2와 결합해 다음을 얻는다. 정리 3.2. DAgger에서 $$N$$이 $$\tilde O(uT)$$이면 $$J(\hat\pi) \le J(\pi^*) + uT\epsilon_N + O(1)$$을 만족하는 정책 $$\hat\pi \in \hat\pi_{1:N}$$이 존재한다."

$$\epsilon_N = \min_{\pi\in\Pi}\frac{1}{N}\sum_{i=1}^N \mathbb{E}_{s\sim d_{\pi_i}}[\ell(s,\pi)]$$는 지금까지 방문한 분포들의 평균에서 정책 클래스 안 최선의 손실이다. 그 혼합 분포에서도 전문가를 잘 따라 할 수 있을 만큼 클래스가 풍부하면 비용이 $$T$$에 선형으로 자란다.

### 4.2절의 증명 흐름

정리 3.2로 가는 길은 세 단계로 정리된다.

1. 온라인 학습의 regret. $$i$$번째 반복의 손실을 $$\ell_i(\pi) = \mathbb{E}_{s\sim d_{\pi_i}}[\ell(s,\pi)]$$로 정의한다. no-regret 알고리즘은 $$\frac{1}{N}\sum_i \ell_i(\hat\pi_i) - \min_\pi \frac{1}{N}\sum_i \ell_i(\pi) \le \gamma_N$$, $$\gamma_N \to 0$$을 보장한다. 손실이 강볼록이면 FTL의 $$\gamma_N$$은 $$\tilde O(1/N)$$이다.
2. 혼합 정책과 학습 정책의 분포 차이. 보조정리 4.1은 $$\lVert d_{\pi_i} - d_{\hat\pi_i}\rVert_1 \le 2T\beta_i$$다. $$\pi_i$$가 $$T$$스텝 내내 $$\hat\pi_i$$만 실행할 확률이 $$(1-\beta_i)^T \ge 1 - T\beta_i$$이기 때문이다.
3. 합치기. 정리 4.1은 $$\mathbb{E}_{s\sim d_{\hat\pi}}[\ell(s,\hat\pi)] \le \epsilon_N + \gamma_N + \frac{2\ell_{\max}}{N}\big[n_\beta + T\sum_{i=n_\beta+1}^N \beta_i\big]$$를 준다. $$n_\beta$$는 $$\beta_n > 1/T$$인 마지막 반복이다. $$\beta_i = (1-\alpha)^{i-1}$$이면 대괄호 항이 $$\frac{1}{N\alpha}[\log T + 1]$$ 이하가 되어, $$N = \tilde O(T)$$에서 $$O(1/T)$$로 작아진다.

여기에 $$T$$를 곱하고 정리 2.2의 $$u$$를 붙이면 정리 3.2가 된다. 유한 표본에서는 Azuma-Hoeffding 부등식으로 $$\ell_{\max}\sqrt{2\log(1/\delta)/(mN)}$$ 항이 더해진다(정리 4.2). 반복마다 궤적 $$m$$개를 모은다는 설정이다.

### 저자가 밝힌 가정의 대가

DAgger의 분석은 2010년 논문보다 강한 가정을 쓴다. 저자들이 직접 그 점을 적었다.

![DAgger 논문의 가정에 대한 언급 발췌](./paper-dagger-assume.png)

<small>원문: Ross, Gordon, Bagnell, arXiv:1011.0686, 4.2절. 라이선스: arXiv 기본 라이선스(인용 목적 발췌).</small>

> 번역: "이것은 분류만을 요구하는 (Beygelzimer et al., 2005; Ross and Bagnell, 2010; Daumé III et al., 2009)의 일반적인 오차·regret 환원만큼 강하지 않다는 점에 유의하라. 우리는 no-regret 방법 또는 강볼록 대리 손실 함수를 요구하며, 이는 (흔하긴 하지만) 더 강한 가정이다."

실무에서 이 문장은 무겁다. 신경망을 SGD로 학습하는 것은 강볼록 손실의 FTL이 아니다. 신경망 정책에 DAgger를 쓸 때 정리 3.2는 방향이 맞다는 근거이지 성능 보증서가 아니다.

실험 결과는 $$\beta_i = I(i=1)$$인 가장 단순한 형태가 자주 가장 좋았다고 보고한다. 6절의 미래 연구는 구조 예측의 더 정교한 디코딩, 역최적제어 기반 학습기, cost-to-go 추정을 쓰는 강화학습 쪽 확장이다. 사람 전문가에게 반복 질의하는 비용은 저자들의 한계 목록에 없다. 그것은 개요 글에서 정리한 실무상의 비용이다.

### 실험 1: 복구 가능성이 차수를 바꾼다

두 정리의 차이를 보려고 가장 단순한 체인을 만들었다. 상태는 전문가 분포 안(on)과 벗어남(off) 둘이다. on에서는 매 스텝 확률 $$\epsilon = 0.01$$로 실수하고, 실수한 스텝과 off에 머무는 스텝은 비용 1이다. BC 체인은 off가 흡수 상태이고, 복구 체인은 off에서 3스텝 뒤 on으로 돌아온다(실수 한 번의 총비용 4, 즉 $$u = 4$$). 상태 분포를 정확히 전파하는 동적 계획법으로 기대 비용을 계산했다.

| `T` | BC 체인 비용 | 상한 `T²ε` | 복구 체인 비용 | 상한 `uTε` |
| --- | --- | --- | --- | --- |
| 10 | 0.534 | 1 | 0.332 | 0.4 |
| 50 | 10.896 | 25 | 1.886 | 2 |
| 100 | 37.237 | 100 | 3.828 | 4 |
| 200 | 114.264 | 400 | 7.711 | 8 |
| 1000 | 901.004 | 10000 | 38.779 | 40 |

![로그-로그 축에서 BC 체인은 기울기 2에 가깝게 자라다 최대 비용 T에 막히고, 복구 체인은 uTε 선을 거의 그대로 따른다](./compounding-bound.png)

*점선은 각 정리의 상한, 회색 점선은 비용이 가질 수 있는 최댓값 `T`.*

`Tε`가 1보다 훨씬 작으면 BC 체인 비용은 $$\sum_{t=1}^T (1-(1-\epsilon)^t) \approx \epsilon T(T+1)/2$$로 상한의 약 절반이다(`T = 50`에서 0.436배). `Tε`가 1에 가까워지면 거의 확실히 한 번은 실수하므로 비용이 최대치 `T`에 붙는다. `T = 1000`의 901은 상한 10000보다 한참 작지만 최대 비용의 90%다. 상한이 느슨해 보이는 구간은 이미 망가질 만큼 망가진 구간이다.

복구 체인은 `T = 1000`에서 38.8로 상한 40에 거의 붙는다. 같은 $$\epsilon$$인데 두 체인의 비용이 23배 차이 난다. 분류 정확도는 같고, 다른 것은 실수 뒤에 돌아올 수 있느냐뿐이다.

## ACT: 청킹, 시간 앙상블, CVAE를 원문으로 읽기

### 문제 설정: 50Hz에서의 오차 누적

ACT 논문 IV장은 "주된 도전은 오차 누적"이라고 인정한 뒤, 데이터 분포를 고치는 대신 고주파로 수집한 긴 궤적의 유효 호라이즌을 줄이는 쪽을 택한다. 정책 $$\pi_\theta(a_{t:t+k}\mid s_t)$$가 $$k$$스텝마다 한 번만 결정하면 정리 2.1의 $$T$$ 자리에 $$T/k$$가 들어가는 셈이다. 대신 청크 안에서는 개루프라 그 안의 오차는 따로 생긴다.

관측은 480×640 카메라 4대와 두 팔의 관절 위치(14차원), 행동은 14차원 절대 목표 관절 위치다. 이 목표를 [6장](/blog/robotics-06-control/)의 독립 관절 위치 제어기가 아래층에서 따라간다. 논문은 관절 변화량을 행동으로 쓰면 성능이 떨어졌다고 적는다.

### Algorithm 1: CVAE 목적함수

![ACT 논문 Algorithm 1의 손실 정의 발췌](./paper-act-alg1.png)

<small>원문: Zhao, Kumar, Levine, Finn, "Learning Fine-Grained Bimanual Manipulation with Low-Cost Hardware", arXiv:2304.13705, Algorithm 1의 9~11행. 라이선스: arXiv 기본 라이선스(인용 목적 발췌).</small>

> 번역: "9: $$\mathcal{L}_{reconst} = MSE(\hat a_{t:t+k}, a_{t:t+k})$$ 10: $$\mathcal{L}_{reg} = D_{KL}(q_\phi(z\mid a_{t:t+k}, \bar o_t)\,\Vert\,\mathcal{N}(0,I))$$ 11: ADAM으로 $$\theta, \phi$$를 갱신하고 $$\mathcal{L} = \mathcal{L}_{reconst} + \beta\mathcal{L}_{reg}$$"

이 세 줄은 조건부 VAE의 증거 하한(ELBO)에서 나온다. 잠재 변수 $$z$$의 적분이 어려우니 인코더 $$q_\phi$$를 두고 다음 하한을 최대화한다.

$$
\log \pi_\theta(a_{t:t+k}\mid o_t) \ge \mathbb{E}_{z\sim q_\phi(z\mid a_{t:t+k},\bar o_t)}\big[\log \pi_\theta(a_{t:t+k}\mid o_t, z)\big] - D_{KL}\big(q_\phi(z\mid a_{t:t+k},\bar o_t)\,\Vert\,p(z)\big)
$$

첫 항은 복원 항이다. 디코더 출력을 등방 가우시안으로 두면 MSE, 라플라스로 두면 L1이 된다. 둘째 항은 $$z$$ 분포를 관측과 무관한 사전 분포 $$\mathcal{N}(0,I)$$에 묶는다. 인코더가 대각 가우시안을 내므로 KL은 닫힌 형태다.

$$
D_{KL} = \frac{1}{2}\sum_{j=1}^{d_z}\big(\mu_j^2 + \sigma_j^2 - 1 - \log\sigma_j^2\big)
$$

$$\beta$$는 β-VAE의 가중치다. 본문 말대로 $$\beta$$가 클수록 $$z$$로 전달되는 정보가 줄고, 디코더는 관측만으로 평균적인 청크를 내는 회귀에 가까워진다.

정독하면 작은 불일치가 보인다. Algorithm 1의 9행은 MSE인데 IV장 C절 본문은 "더 흔한 L2 대신 L1 손실을 쓴다"고 적었다. [공식 구현](https://github.com/tonyzhaozh/act)의 `policy.py`는 `F.l1_loss`를 쓰고 전체 손실은 `l1 + kl * kl_weight`이며, README 예시는 `--kl_weight 10 --chunk_size 100`이다. 구현 기준으로는 L1이다.

테스트 때는 인코더를 버리고 $$z = 0$$으로 둔다. 부록은 그래서 "정책의 출력은 항상 결정적"이라고 쓴다. CVAE는 실행 중에 모드를 뽑는 장치가 아니라, 학습 때 시연의 차이를 $$z$$에 몰아넣어 디코더가 일관된 청크를 내게 하는 장치다. 같은 관측에서 시연이 완전히 두 갈래로 나뉠 때 $$z=0$$ 디코딩이 한쪽을 일관되게 고른다는 보장은 없고, 논문은 이 경우를 따로 실험하지 않았다.

### Algorithm 2와 시간 앙상블 가중치

![ACT 논문 시간 앙상블 가중치 정의 발췌](./paper-act-te.png)

<small>원문: Zhao et al., arXiv:2304.13705, IV장 A절. 라이선스: arXiv 기본 라이선스(인용 목적 발췌).</small>

> 번역: "우리의 시간 앙상블은 이 예측들을 지수 가중 방식 $$w_i = \exp(-m * i)$$로 가중 평균한다. 여기서 $$w_0$$은 가장 오래된 행동의 가중치다. 새 관측을 반영하는 속도는 $$m$$이 결정하며, $$m$$이 작을수록 더 빨리 반영한다."

처음 읽으면 직관과 반대다. 인덱스 0이 가장 오래된 예측이고 $$m > 0$$이면 $$w_i$$가 줄어드므로 가장 오래된 예측이 가장 큰 가중치를 받는다. $$m = 0$$이면 균등 평균이고, 커질수록 오래된 쪽으로 기운다. 공식 코드도 같다. `all_time_actions`의 행이 질의 시점 순서이고 `exp_weights = np.exp(-k * np.arange(...))`에서 `k = 0.01`로 고정되어 있다.

`k = 100`, `m = 0.01`이면 가장 새 예측의 가중치는 가장 오래된 것의 $$e^{-0.99} \approx 0.372$$배이고, 유효 표본 수 $$(\sum w_i)^2/\sum w_i^2$$는 100개 중 92.4개다. 거의 균등 평균이다.

시점 $$t$$에 대한 나이 $$j$$의 예측을 $$\hat a^{(j)} = a^\star_t + b_j + \eta_j$$로 두자. $$b_j$$는 예측 뒤 세상이 바뀌어 생긴 편향(나이가 많을수록 큼), $$\eta_j$$는 분산 $$\sigma^2$$인 질의별 독립 모델 오차다.

$$
\mathbb{E}\big[(a_t - a^\star_t)^2\big] = \underbrace{\Big(\frac{\sum_j w_j b_j}{\sum_j w_j}\Big)^2}_{\text{낡은 예측의 편향}} + \underbrace{\sigma^2\frac{\sum_j w_j^2}{(\sum_j w_j)^2}}_{\text{모델 오차의 분산}}
$$

균등 평균은 분산을 $$\sigma^2/k$$까지 줄이지만 평균 나이만큼의 편향이 남고, 새 예측에 몰아주면 반대가 된다. 논문 VI장 A절의 해석과도 맞물린다. 시간 앙상블은 BC-ConvMLP에 4%, ACT에 3.3% 이득을 줬지만 비모수 방법인 VINN에서는 성능이 떨어졌고, 저자들은 "주로 모델링 오차를 평탄화해 모수적 방법에 이득을 준다"고 가설을 세운다. 데이터셋의 실제 행동을 꺼내 오는 VINN은 $$\sigma^2$$이 작은 경우다.

### 실험 2: m을 바꾸며 편향과 분산 보기

1차원 목표물을 따라가는 장난감으로 확인했다. 목표물 속도에 매 스텝 잡음이 섞이고, 정책은 질의 시점의 위치·속도로 다음 20스텝 목표 위치를 등속 외삽한 뒤 질의마다 독립인 모델 오차(표준편차 0.08)를 더한다. 로봇은 $$x_{t+1} = x_t + 0.6(a_t - x_t)$$로 명령을 따라간다. 느린 목표물(속도 잡음 0.002)과 빠른 목표물(0.02)에서 30개 에피소드씩 평균했다. 비교 대상은 매 스텝 새 청크의 첫 행동만 실행하는 방식과, 20스텝마다 질의해 개루프로 실행하는 순수 청킹이다.

| 실행 방식 | 느린 목표물 RMSE | 느린 목표물 흔들림 | 빠른 목표물 RMSE | 빠른 목표물 흔들림 |
| --- | --- | --- | --- | --- |
| 매 스텝 첫 행동만 | 0.0527 | 0.1954 | 0.0855 | 0.2007 |
| 청크 20스텝 개루프 | 0.0741 | 0.1949 | 0.5243 | 0.3627 |
| 앙상블 `m = -0.2` | 0.0228 | 0.0631 | 0.1540 | 0.0640 |
| 앙상블 `m = 0.01` | 0.0404 | 0.0442 | 0.3834 | 0.0504 |
| 앙상블 `m = 1.0` | 0.1004 | 0.1393 | 0.9308 | 0.3486 |

흔들림은 명령의 2차 차분 RMS이고, 버퍼가 차는 처음 20스텝은 제외했다.

![m에 따른 추적 오차와 흔들림. 느린 목표물에서는 m이 0 근처일 때 두 지표 모두 매 스텝 방식보다 좋고, 빠른 목표물에서는 m이 양수로 갈수록 추적 오차가 크게 늘어난다](./act-ensemble-m.png)

*위 줄은 느린 목표물, 아래 줄은 빠른 목표물. 가로축 m의 음수 구간은 논문 범위 밖으로, 새 예측에 가중치를 더 주는 경우다.*

느린 목표물에서는 ACT가 가정하는 상황이 나온다. `m = 0.01`의 앙상블은 매 스텝 방식보다 RMSE가 0.0527에서 0.0404로, 흔들림은 0.1954에서 0.0442로 줄었다. 낡은 예측의 편향이 작아 20개 평균의 분산 감소가 이긴다. 순수 개루프 청킹은 20스텝마다 새 관측이 갑자기 반영돼 흔들림이 크다. 논문이 "jerky robot motion"이라 부른 현상이다.

빠른 목표물에서는 뒤집힌다. `m = 0.01`의 RMSE 0.3834는 매 스텝 방식 0.0855의 4.5배다. 등속 외삽이 20스텝을 버티지 못해 편향이 커졌고, 균등에 가까운 가중치가 그것을 그대로 섞었다. `m`을 음수로 돌리면 RMSE가 0.154까지 내려오지만 흔들림이 다시 커진다.

![빠른 목표물 구간의 명령 시계열. 개루프 청킹은 20스텝마다 계단처럼 튀고, 매 스텝 방식은 잔떨림이 있으며, 앙상블은 매끄럽지만 목표물보다 늦다](./act-ensemble-trace.png)

*세로 회색선은 개루프 방식의 질의 시점이다. 160~175스텝 근처에서 앙상블 명령이 목표물보다 위에 남아 있는 구간이 낡은 예측의 편향이다.*

ACT의 설계가 틀렸다는 뜻은 아니다. 50Hz에서 100스텝은 2초이고, 정밀 조작에서 2초 사이에 세계가 예측을 무효로 만들 만큼 바뀌는 일은 드물다. 하지만 컨베이어 위 물체처럼 세계가 청크 길이보다 빨리 변하면 공식 코드의 `m = 0.01`을 그대로 쓰기는 위험할 수 있다. 실제 로봇에서의 최적 `m`은 확인하지 않았다.

### 실험 설정과 저자가 밝힌 한계

실험은 MuJoCo 시뮬레이션 2개 과제와 실제 과제 6개, 과제당 시연 50개다. 모델은 약 8천만 파라미터이고, RTX 2080 Ti 한 장에서 학습 약 5시간, 추론 약 0.01초라고 적혀 있다. 청크 크기와 CVAE 절제 수치는 개요 글에서 다뤘다.

한계는 VII장과 부록 F에 있다. 하드웨어 쪽으로는 여러 손가락이 필요한 과제(누르면서 돌리는 약병), 큰 힘이 필요한 과제(밀봉된 병뚜껑), 손톱이 필요한 과제(테이프 끝 들기)를 든다. 학습 쪽으로는 실패한 두 과제를 모두 보고한다.

![ACT 논문 부록 F의 사탕 포장 벗기기 실패 원인 발췌](./paper-act-limit.png)

<small>원문: Zhao et al., arXiv:2304.13705, 부록 F "Policy Learning Limitations". 라이선스: arXiv 기본 라이선스(인용 목적 발췌).</small>

> 번역: "우리는 이 실패를 인식의 어려움과 데이터 부족 탓으로 본다."

사탕 포장 벗기기에서 정책은 10번 중 10번 집고 8번 양 끝을 당겼지만 포장을 벗긴 것은 0번이었다. 이음매가 사탕 둘레 어디에나 생길 수 있어 사람도 구분하기 어렵고, 정책은 이음매가 없는 곳을 계속 벗기려 했다. 지퍼백 열기에서는 집기 뒤의 공중 조작 3단계를 어려워했다. 저자들은 사전학습, 더 많은 데이터, 더 나은 인식을 해법 후보로 든다. 한계 목록에 오차 누적이 없다는 점이 흥미롭다. 청킹 뒤 병목이 인식과 데이터로 옮겨 갔다고 읽을 수 있다.

## Diffusion Policy: 디노이징 목적함수와 receding horizon

### DDPM 배경: 노이즈를 맞히는 회귀

Diffusion Policy 2절은 DDPM 요약으로 시작한다. 정방향 과정은 누적 계수 $$\bar\alpha_k = \prod_{s\le k}(1-\beta_s)$$로 한 번에 쓸 수 있다.

$$
q(x^k \mid x^0) = \mathcal{N}\big(\sqrt{\bar\alpha_k}\,x^0,\ (1-\bar\alpha_k) I\big), \qquad x^k = \sqrt{\bar\alpha_k}\,x^0 + \sqrt{1-\bar\alpha_k}\,\varepsilon
$$

Ho et al.은 가중치를 버린 $$L_{simple} = \mathbb{E}\lVert \varepsilon - \varepsilon_\theta(\sqrt{\bar\alpha_k}x^0 + \sqrt{1-\bar\alpha_k}\varepsilon, k)\rVert^2$$(식 14)이 표본 품질에 더 좋았다고 보고한다. MSE 회귀의 최적해는 조건부 평균이다.

$$
\varepsilon^\star(x^k, k) = \mathbb{E}[\varepsilon \mid x^k] = -\sqrt{1-\bar\alpha_k}\;\nabla_{x^k}\log q_k(x^k)
$$

두 번째 등호는 Tweedie 공식이다. 노이즈 예측기는 노이즈 섞인 분포의 score를 배우고, $$x^0$$ 쪽으로 쓰면 $$\hat x^0(x^k) = \mathbb{E}[x^0\mid x^k]$$다.

여기서 개요 글의 질문, "손실이 MSE인데 왜 평균으로 끌려가지 않는가"에 답이 나온다. 끌려간다. 다만 대상이 노이즈 수준별 $$\mathbb{E}[x^0\mid x^k]$$다. $$k$$가 크면 $$x^k$$가 거의 순수 노이즈라 전체 평균에 가깝고, $$k$$가 작아질수록 $$x^k$$가 어느 모드 근처인지 정보를 담아 조건부 평균이 그 모드로 쏠린다. 샘플링은 이 조건부 평균을 이어 붙여 한 모드로 좁혀 가는 과정이고, BC 회귀는 그 사다리의 맨 위 한 칸만 쓰는 경우다.

### 식 (4)·(5): 관측 조건부로 바꾸기

![Diffusion Policy 논문 식 (4)와 (5) 발췌](./paper-dp-eq.png)

<small>원문: Chi et al., "Diffusion Policy: Visuomotor Policy Learning via Action Diffusion", arXiv:2303.04137, 2.3절. 라이선스: arXiv 기본 라이선스(인용 목적 발췌).</small>

> 번역: "조건부 분포 $$p(\mathbf{A}_t\mid\mathbf{O}_t)$$를 담기 위해 식 1을 다음과 같이 수정한다. $$\mathbf{A}_t^{k-1} = \alpha(\mathbf{A}_t^k - \gamma\varepsilon_\theta(\mathbf{O}_t, \mathbf{A}_t^k, k) + \mathcal{N}(0,\sigma^2 I))$$ (4). 학습 손실은 식 3에서 다음과 같이 수정된다. $$\mathcal{L} = MSE(\varepsilon^k, \varepsilon_\theta(\mathbf{O}_t, \mathbf{A}_t^0 + \varepsilon^k, k))$$ (5)."

출력이 행동 시퀀스 $$\mathbf{A}_t$$로 바뀌었고, 노이즈 예측기가 관측 $$\mathbf{O}_t$$를 조건으로 받는다. 결합 분포를 모델링한 Diffuser와 달리 조건부 분포만 모델링해 미래 상태 추론 비용을 없앴고, 관측 특징이 디노이징 출력에 없으니 비전 인코더는 한 번만 돌면 된다.

표기 두 가지를 짚어 둔다. 식 (5)의 $$\mathbf{A}_t^0 + \varepsilon^k$$는 정확히는 $$\sqrt{\bar\alpha_k}\mathbf{A}_t^0 + \sqrt{1-\bar\alpha_k}\varepsilon$$이다. 논문은 "반복 $$k$$에 맞는 분산"이라고 말로만 적었고, 구현은 `diffusers` 스케줄러의 `add_noise`를 쓴다. 또 식 (1)~(2)의 노이즈 섞인 경사 하강 $$x' = x - \gamma\nabla E(x)$$는 직관을 위한 해석이고, 실제 계수는 노이즈 스케줄(논문은 iDDPM의 제곱 코사인 스케줄)이 정한다.

### Receding horizon 실행

2.3절은 실행 구조를 정의한다. 최근 $$T_o$$스텝 관측으로 $$T_p$$스텝 행동을 예측하고 그중 $$T_a$$스텝을 재계획 없이 실행하며, 이전 예측으로 다음 추론을 웜스타트할 수 있다. 관측 호라이즌은 2(부록 절제), 실행 호라이즌은 8(5.3절)이 대부분 과제에서 좋았다.

```mermaid
flowchart LR
    O["최근 To=2 스텝 관측"] --> ENC["비전 인코더<br/>한 번만 실행"]
    ENC --> LOOP["K번 디노이징<br/>εθ(O, A^k, k)"]
    N["A^K ~ N(0, I)<br/>Tp × 행동 차원"] --> LOOP
    LOOP --> SEQ["A^0: Tp 스텝 시퀀스"]
    SEQ --> EXE["앞의 Ta=8 스텝만 실행"]
    EXE -->|"새 관측"| O
    SEQ -.->|"웜스타트"| N
```

[10장 MPC](/blog/robotics-10-optimal-control-mpc/)와 구조가 같다. 차이는 MPC가 모델과 비용으로 시퀀스를 최적화하고 Diffusion Policy는 시연 분포에서 샘플링한다는 점이다. ACT는 매 스텝 질의해 겹치는 예측을 평균하고, Diffusion Policy는 $$T_a$$스텝마다 질의하고 평균하지 않는다. 평균은 분산을 줄이지만, 위로 피하는 시퀀스와 아래로 피하는 시퀀스를 평균하면 장애물로 간다. 샘플링 정책이 "한 번 뽑은 시퀀스를 지킨다"를 택한 이유다.

### 실험 3: 디노이징 단계 수와 행동 품질

신경망 학습 오차와 분리해서 보려고 정답 score를 아는 장난감을 만들었다. 행동 $$(v_x, v_y)$$가 $$(1, \pm 0.8)$$을 중심으로 표준편차 0.1인 가우시안 두 개에 반씩 분포하고(장애물을 위나 아래로 회피), $$\lvert v_y\rvert < 0.3$$이면 실패로 센다. MSE 회귀의 답 $$(1, 0)$$은 항상 실패다. 가우시안 혼합의 노이즈 섞인 분포도 가우시안 혼합이라 $$\mathbb{E}[x^0\mid x^k]$$가 닫힌 형태이고, 이것이 완벽하게 학습된 노이즈 예측기다.

```python
def x0_hat(x, ab):                     # 정확한 E[x0 | x_k], ab = alpha_bar_k
    sa, var = np.sqrt(ab), ab * SIG0**2 + (1 - ab)
    logw = np.stack([-((x - sa * mu) ** 2).sum(1) / (2 * var) for mu in MU], 1)
    w = softmax(logw)                  # 어느 모드에서 왔을 확률
    post = np.stack([mu + SIG0**2 * sa / var * (x - sa * mu) for mu in MU], 1)
    return (w[:, :, None] * post).sum(1)
```

학습은 코사인 스케줄 100단계, 추론은 1~100단계로 바꾸고, DDIM 일반식에서 $$\eta = 1$$(DDPM식)과 $$\eta = 0$$(DDIM)을 비교했다. 조건마다 4,000개를 뽑았다.

| 추론 단계 | DDPM식 실패 비율 | DDIM 실패 비율 | DDPM식 위쪽 모드 비율 | DDPM식 모드 내 표준편차 |
| --- | --- | --- | --- | --- |
| 1 | 100% | 100% | 0.494 | – |
| 3 | 20.10% | 16.18% | 0.500 | 0.1514 |
| 5 | 5.40% | 4.42% | 0.491 | 0.0999 |
| 10 | 0.22% | 0.45% | 0.500 | 0.0642 |
| 100 | 0% | 0.03% | 0.497 | 0.0879 |

![왼쪽은 추론 단계 수에 따른 실패 비율로, 1단계에서 100%이던 비율이 10단계에서 1% 아래로 떨어진다. 오른쪽 산점도는 1단계에서 모든 표본이 평균 한 점에 모이고, 3단계에서는 위아래로 늘어진 막대, 10단계 이상에서는 두 덩어리로 갈라지는 모습](./diffusion-steps.png)

*회색 띠가 실패 구간 `|vy| < 0.3`. 노이즈 예측기는 정확한 값이므로, 여기서 보이는 오차는 모두 단계 수를 줄인 이산화 오차다.*

1단계 샘플링은 정확히 MSE 회귀다. 순수 노이즈에서 한 번에 $$\mathbb{E}[x^0\mid x^K]$$로 건너뛰는데 $$x^K$$에 정보가 거의 없어 전체 평균 $$(1, 0)$$이 나온다. 단계를 늘리면 실패 비율이 3단계 약 20%(DDIM 16%), 5단계 약 5%, 10단계 1% 미만으로 떨어진다. 3단계 산점도에서 $$v_y$$는 퍼졌지만 두 덩어리로 갈라지지 못하고 막대처럼 이어져 있다. 위쪽 모드 비율은 늘 0.5 근처였다. 단계 수가 정하는 것은 모드 균형이 아니라 각 표본이 모드 하나에 안착하느냐다.

하지만 실패가 사라진 뒤에도 분포가 정확해지지는 않는다. 참값 0.1인 모드 내 표준편차가 10단계 0.064, 100단계 0.088이고, 스크립트는 학습·추론 모두 1,000단계로 바꾼 경우도 계산하는데 이때 0.099까지 회복된다. 적은 단계는 모드를 금방 고르지만 모드 안의 다양성을 줄인다. 로봇에게는 안전한 방향일 수 있지만, 여러 잡는 위치가 모두 정답인 과제라면 알고 있어야 할 성질이다.

논문이 실제 로봇에서 학습 100단계, 추론 10단계 DDIM을 쓴 것과 같은 방향이다. 다만 실제 정책에서는 신경망 근사 오차가 이 이산화 오차 위에 더해지고, 행동 시퀀스의 차원도 훨씬 크다.

### 저자가 밝힌 한계

![Diffusion Policy 논문 Limitations 절의 추론 비용 언급 발췌](./paper-dp-limit.png)

<small>원문: Chi et al., arXiv:2303.04137, "Limitations and Future Work". 라이선스: arXiv 기본 라이선스(인용 목적 발췌).</small>

> 번역: "둘째, Diffusion Policy는 LSTM-GMM 같은 더 단순한 방법보다 계산 비용과 추론 지연이 크다. 우리의 행동 시퀀스 예측 방식이 이 문제를 일부 완화하지만, 높은 주기의 제어가 필요한 과제에는 충분하지 않을 수 있다."

첫째 한계는 BC에서 물려받은 것으로, 시연이 부족하면 성능이 떨어진다는 점이다. 저자들은 차선·부정적 데이터를 쓸 수 있는 강화학습 같은 패러다임으로의 확장을 제안한다. 둘째 한계의 해법으로는 노이즈 스케줄, 추론 솔버, consistency model 같은 가속 기법을 든다. 실험 3은 이 방향이 왜 필요한지 보여 준다. 학습이 완벽해도 2~3단계로 줄이면 실패 행동이 수십 퍼센트 생긴다.

논문 3.4절은 RTX 3080에서 10단계 DDIM으로 0.1초 추론 지연을, 5.3절은 시뮬레이션한 지연 4스텝까지 최고 성능 유지를 보고한다. 실무에서는 이를 "$$T_a$$스텝을 실행하는 동안 다음 추론이 끝나야 한다", 즉 $$T_a \Delta t$$가 추론 시간보다 길어야 한다는 예산 조건으로 바꿔 읽으면 된다.

## 세 논문을 가로질러 보기

정독한 내용을 한 표에 모으면 각 방법이 무엇을 가정하고 무엇을 대가로 치르는지가 보인다.

| 항목 | BC (정리 2.1) | DAgger (정리 3.2) | ACT | Diffusion Policy |
| --- | --- | --- | --- | --- |
| 핵심 식 | $$J \le J^* + T^2\epsilon$$ | $$J \le J^* + uT\epsilon_N + O(1)$$ | $$\mathcal{L}_{reconst} + \beta D_{KL}$$, $$w_i = e^{-mi}$$ | $$MSE(\varepsilon^k, \varepsilon_\theta(\mathbf{O}_t, \mathbf{A}_t^k, k))$$ |
| $$\epsilon$$을 재는 분포 | 전문가 분포 | 학습 정책들이 방문한 분포 | 전문가 분포 (청크 단위) | 전문가 분포 (노이즈 수준별) |
| 오차 누적에 대한 대응 | 없음 | 방문 상태에 라벨 | 유효 호라이즌을 $$k$$분의 1로 | 실행 호라이즌 $$T_a$$와 재계획 |
| 멀티모달 | 평균 | 기반 학습기에 따름 | 학습 때 $$z$$로 흡수, 테스트 $$z=0$$ | 샘플링으로 모드 선택 |
| 저자가 밝힌 한계 | 경계가 빡빡함 | no-regret 또는 강볼록 손실 가정 | 인식·데이터 부족, 고난도 공중 조작 | 데이터 부족, 추론 비용 |
| 장난감 실험의 교훈 | 복구 불가면 비용이 `T`에 붙음 | 복구 가능하면 `uTε`를 거의 정확히 따름 | `m`은 편향-분산 절충, 세계 변화 속도에 의존 | 1단계 = MSE 회귀, 10단계 근처에서 모드 안착 |

이 표를 보면 개요 글의 "무엇을 언제 쓸까"에 이유가 붙는다. DAgger는 $$\epsilon$$을 재는 분포를 고치고, 그 대가가 전문가 질의다. ACT와 Diffusion Policy는 분포를 고치지 않고, 결정 횟수를 줄이거나 결정 하나가 분포 전체를 표현하게 만든다. 그래서 전문가 분포 밖으로 밀려났을 때 복구 데이터가 없다는 BC의 한계를 여전히 공유한다. Diffusion Policy 저자들이 첫째 한계로 BC에서 물려받은 한계를 적은 것도 그 때문이다.

## 실험 재현하기

스크립트 하나로 세 실험과 차트 네 장이 나온다. 시드는 고정했다. Python 3.14, numpy, matplotlib 환경에서 수 초 안에 끝난다. [experiment.py](https://github.com/hae02y/hae02y-blog/blob/main/blog/2026-12-28-robotics-12-imitation-learning-papers/experiment.py)

```sh
python3 -m venv il-venv
il-venv/bin/pip install numpy matplotlib
il-venv/bin/python experiment.py
```

장난감은 모두 단순화했다. 오차 누적은 두 상태 체인, 시간 앙상블은 1차원 등속 외삽, 확산 정책은 2차원 가우시안 혼합이다. 특히 실험 2에서 모델 오차를 질의마다 독립으로 둔 것은 앙상블에 유리한 가정이다. 실제 신경망은 비슷한 관측에서 비슷하게 틀려, 평균으로 줄어드는 분산이 더 작을 수 있다. 이 장에서는 ACT와 Diffusion Policy를 학습하지 않았고, 논문 수치는 모두 원문에서 확인한 값이다.

## 정리

- Ross & Bagnell 2010의 `T²ε`는 이중합에서 나온다. "몇 번째 스텝인가"와 "그 전에 실수했을 확률"을 곱해 더하고, 실수 뒤 비용을 1로 고정하는 최악 가정이 제곱을 만든다.
- DAgger의 정리 3.2는 정리 2.2의 망원 합(11장의 성능 차이 보조정리와 같은 구조)과 no-regret 온라인 학습을 합친 결과다. `u`는 전문가의 복구 능력이고, 6장의 안정한 제어기일수록 작다. 대가로 강볼록 손실이나 no-regret 학습기라는 더 강한 가정이 필요하다고 저자들이 직접 밝혔다.
- 2상태 체인에서 같은 `ε = 0.01`이라도 `T = 1000`일 때 복구 불가 체인은 901, 3스텝 복구 체인은 38.8의 비용을 냈다.
- ACT의 목적함수는 CVAE의 ELBO이고, 알고리즘 상자는 MSE로, 본문과 공식 코드는 L1로 적혀 있다. 시간 앙상블 가중치 `w_i = exp(-m i)`는 오래된 예측에 더 큰 가중치를 주며, 공식 코드의 `m = 0.01`, `k = 100`은 거의 균등 평균이다.
- 시간 앙상블은 편향-분산 절충이다. 장난감에서 목표물이 느리게 변하면 흔들림을 4분의 1 이하로 줄이면서 추적 오차도 줄였고, 빠르게 변하면 추적 오차가 매 스텝 방식의 4.5배가 됐다.
- Diffusion Policy의 노이즈 예측 MSE는 노이즈 수준별 조건부 평균을 배운다. 정확한 score에서도 1단계 샘플링은 MSE 회귀와 같아 100% 실패했고, 10단계에서 실패 비율이 1% 아래로 내려갔다. 대신 적은 단계는 모드 안의 다양성을 줄였다.

시간 앙상블을 그냥 평활화로 읽고 넘기기 쉽지만, 원문의 `w_0` 한 줄과 공식 코드를 대조하면 오래된 예측 쪽으로 기운 가중치라는 것이 분명해진다. 논문을 정독할 때는 인덱스 방향 하나까지 손으로 확인하는 습관이 필요하다.

## 연습문제

### 기초

1. 2상태 BC 체인의 기대 비용 $$\sum_{t=1}^T\big(1-(1-\epsilon)^t\big)$$이 $$T\epsilon \ll 1$$에서 $$\epsilon T(T+1)/2$$에 가까워짐을 보여라. `ε = 0.01`, `T = 50`에서 두 값(10.90과 12.75)이 왜 약 15% 차이 나는지 2차 항으로 설명하라.
2. ACT에서 `k = 100`, `m = 0.01`일 때 가장 새로운 예측과 가장 오래된 예측의 가중치 비, 그리고 유효 표본 수 $$(\sum w_i)^2/\sum w_i^2$$를 계산하라. (답: 약 0.372, 약 92.4) `m = -0.2`, `k = 20`이면 어떻게 되는가?
3. Diffusion Policy가 10단계 DDIM, $$T_a = 8$$로 동작할 때 실행되는 행동 하나당 노이즈 예측 네트워크 호출 수와 비전 인코더 호출 수를 각각 구하라. ACT(`k = 100`, 매 스텝 질의)와 비교하라.

### 대학원 수준

4. DAgger 보조정리 4.1 $$\lVert d_{\pi_i} - d_{\hat\pi_i}\rVert_1 \le 2T\beta_i$$를 증명하라. 힌트: $$\pi_i$$의 궤적을 "$$T$$스텝 동안 전문가를 한 번도 고르지 않음"과 그 여사건으로 나누고, $$(1-\beta)^T \ge 1-\beta T$$를 써라. 이어서 $$\beta_i = (1-\alpha)^{i-1}$$일 때 $$\frac{1}{N}\big[n_\beta + T\sum_{i>n_\beta}\beta_i\big] \le \frac{1}{N\alpha}(\log T + 1)$$을 보여라.
5. 시간 앙상블의 편향-분산 식에서 편향이 나이에 선형 $$b_j = c\cdot(\text{age}_j)$$이고 모델 오차가 독립 분산 $$\sigma^2$$일 때, $$w_j \propto e^{\lambda\,\text{age}_j}$$ 꼴 가중치 중 평균제곱오차를 최소화하는 $$\lambda$$가 $$c/\sigma$$에 어떻게 의존하는지 수치적으로 구하라. 실험 2의 두 영역(느린·빠른 목표물)이 이 비의 어느 쪽에 해당하는지 논하라. 질의 간 모델 오차에 상관계수 $$\rho$$가 있으면 결론이 어떻게 바뀌는가?
6. 정확한 노이즈 예측기 $$\varepsilon^\star$$를 쓰는 1단계 DDIM이 $$\mathbb{E}[x^0]$$를 반환함을 보이고, 이것이 MSE Behavior Cloning의 최적해와 같음을 보여라. 단계 수 $$K \to \infty$$에서 $$\eta = 0$$ DDIM이 확률 흐름 ODE로 수렴한다는 사실을 이용해, 실험 3에서 100단계 DDPM식 샘플러의 모드 내 표준편차(0.088)가 참값 0.1보다 작은 이유를 이산화 오차로 설명하라.
7. ACT의 CVAE에서 사전 분포를 $$\mathcal{N}(0,I)$$ 대신 관측 조건부 $$p_\psi(z\mid o_t)$$로 바꾸면 ELBO의 KL 항이 어떻게 달라지는가? 테스트 때 $$z$$를 사전 분포의 평균으로 두는 전략이 시연이 두 갈래로 나뉘는 과제에서 왜 위험할 수 있는지, 또 $$z$$를 샘플링하면 시간 앙상블과 어떤 충돌이 생기는지 논하라.

## 더 읽을거리

읽는 순서는 다음을 추천한다.

1. [Ross & Bagnell 2010](https://proceedings.mlr.press/v9/ross10a.html). 2절과 정리 2.1, 보충 자료의 증명.
2. [Ross, Gordon, Bagnell 2011, DAgger](https://arxiv.org/abs/1011.0686). 정리 2.2와 4.2절.
3. Kakade & Langford, "Approximately Optimal Approximate Reinforcement Learning", ICML 2002. Ross & Bagnell이 아이디어를 가져온 Conservative Policy Iteration 논문으로, 성능 차이 보조정리가 여기서 나온다.
4. [Ho, Jain, Abbeel 2020, DDPM](https://arxiv.org/abs/2006.11239). 3.2절과 식 (12)~(14). Diffusion Policy 2절 전에 읽는다.
5. [Zhao et al. 2023, ACT](https://arxiv.org/abs/2304.13705)와 [공식 코드](https://github.com/tonyzhaozh/act). IV장, Algorithm 1·2, 부록 F를 읽고 `imitate_episodes.py`, `policy.py`와 대조한다.
6. [Chi et al. 2023, Diffusion Policy](https://arxiv.org/abs/2303.04137)와 [공식 코드](https://github.com/real-stanford/diffusion_policy). 2~4절, 5.3절, Limitations.
7. 배경으로 [Pomerleau, ALVINN](https://papers.nips.cc/paper_files/paper/1988/hash/812b4ba287f5ee0bc9d43bbf5bbe87fb-Abstract.html).

다음 장에서는 시뮬레이션에서 학습한 정책을 실제 로봇으로 옮기는 논문들을 정독한다. [13장 Sim-to-Real 논문 정독](/blog/robotics-13-sim-to-real-papers/)
