---
slug: robotics-02-rigid-body-transforms
title: "공간을 숫자로 다루기 — 좌표계, 회전, 쿼터니언, SE(3)와 리 군 입문"
description: "로봇이 공간을 계산하는 기본 언어인 좌표계와 강체 변환을 정리한다. 회전행렬, 오일러각과 짐벌락, 축-각과 로드리게스 공식, 쿼터니언 규약 함정, 동차변환 SE(3), 그리고 최적화와 추정에 필요한 리 군·리 대수의 exp/log, adjoint, 섭동까지 Python 실험과 논문 원문 발췌로 따라간다."
authors: [haeyoung]
tags: [Robotics, Rigid Body Transforms, Quaternion, Lie Group, SO3, SE3, Python]
---

**처음 만나는 로보틱스 · 2장**

[1장](/blog/robotics-01-what-is-a-robot/)에서 로봇을 감지·판단·행동의 루프로 봤다. 그 루프의 어느 단계에서든 같은 종류의 질문이 끝없이 나온다. 손목 카메라가 본 컵은 로봇 베이스 기준으로 어디에 있는가. 바퀴가 0.1초 동안 돈 양을 지도 위 위치로 바꾸면 얼마인가. IMU가 잰 각속도를 적분하면 지금 로봇은 어느 쪽을 보고 있는가. 모두 "어떤 좌표계에서 잰 숫자를 다른 좌표계의 숫자로 바꾸는" 문제다.

이 장에서는 그 문제를 다루는 언어를 처음부터 쌓는다. 좌표계와 표기법에서 시작해 회전행렬, 오일러각, 축-각, 쿼터니언, 동차변환 `SE(3)`를 차례로 보고, 마지막에는 추정·최적화 논문에서 매번 나오는 리 군·리 대수(exp/log, hat/vee, adjoint, 섭동)까지 올라간다. 짐벌락, 보간, 각속도 적분, 회전 추정은 numpy로 수치를 확인한다. 실험 코드는 [experiment.py](https://github.com/hae02y/hae02y-blog/blob/main/blog/2026-12-28-robotics-02-rigid-body-transforms/experiment.py) 한 파일이다.

## 좌표계부터 정한다

### 같은 점, 다른 숫자

공간의 한 점은 하나지만, 그 점을 적는 숫자는 기준을 어디에 두느냐에 따라 달라진다. 로봇 하나에도 기준은 여러 개다. 지도 원점에 붙은 `world`, 로봇 몸체 중심의 `base`, 팔 끝의 `ee`(엔드이펙터), 카메라 렌즈 중심의 `cam`이 대표적이다. 각 좌표계는 원점 하나와 서로 직교하는 단위 축 세 개로 정의된다.

```mermaid
flowchart TD
    W["world<br/>지도 원점"] --> B["base<br/>로봇 몸체"]
    B --> S["shoulder<br/>팔 첫 관절"]
    S --> E["ee<br/>엔드이펙터"]
    E --> C["cam<br/>손목 카메라"]
    B --> L["lidar<br/>라이다"]
```

ROS를 쓰면 이 나무 구조를 `tf2`가 관리한다. 각 간선에는 "부모에서 자식으로 가는 변환" 하나가 붙고, 임의의 두 좌표계 사이 변환은 나무를 따라 간선을 곱해서 얻는다. 지도 기반 이동 로봇의 기본 좌표계 이름과 관계는 [REP 105](https://www.ros.org/reps/rep-0105.html)가, 축 방향(x 앞, y 왼쪽, z 위)과 단위는 [REP 103](https://www.ros.org/reps/rep-0103.html)이 정한다.

### 이름 규칙 하나로 버그 절반을 막는다

변환 행렬 이름은 `T_a_b`처럼 두 좌표계를 붙여 쓴다. 이 글은 다음 규칙을 따른다.

- `T_a_b`는 b 좌표계에서 적은 점을 a 좌표계 숫자로 바꾼다: $$p_a = T_{ab}\,p_b$$
- 같은 행렬은 "a에서 본 b의 자세"로도 읽힌다. 회전 부분의 열은 a 좌표로 적은 b의 축이고, 병진 부분은 a에서 본 b의 원점이다.
- 합성할 때는 안쪽 글자가 서로 지워져야 한다: $$T_{ac} = T_{ab}\,T_{bc}$$
- 역변환은 글자 순서를 뒤집는다: $$T_{ba} = T_{ab}^{-1}$$

```python
p_world = T_world_base @ T_base_cam @ p_cam   # base, cam이 차례로 지워진다
T_cam_world = inv(T_world_cam)                # 이름이 곧 검산이다
```

코드 리뷰에서 `T_base_cam @ T_world_base`처럼 안쪽 글자가 맞지 않는 줄이 보이면 수식을 따져 보기 전에 틀린 것이다. 반대 방향(`T_a_b`가 a를 b로 보내는)을 쓰는 코드베이스도 있으니, 프로젝트 README에 방향을 한 줄 적어 두는 것이 가장 싼 예방책이다.

## 회전행렬과 SO(3)

### 회전행렬이 만족해야 하는 것

b 좌표계의 세 축을 a 좌표로 적어 열로 세우면 3×3 행렬 $$R_{ab}$$가 된다. 세 축은 서로 직교하는 단위 벡터이므로 다음이 성립한다.

$$
R^\top R = I, \qquad \det R = +1
$$

첫 조건에서 바로 $$R^{-1} = R^\top$$이 나온다. 역행렬을 구할 때 `inv`를 부를 필요가 없고, 전치만 하면 된다. 행렬식은 첫 조건만으로는 ±1까지만 정해진다. −1인 경우는 한 축을 뒤집는 반사이고, 오른손 좌표계를 왼손 좌표계로 바꿔 버린다. 그래서 회전은 행렬식이 +1인 것만 모은다. 이 집합을 특수 직교군 `SO(3)`라 부른다.

$$
SO(3) = \{\, R \in \mathbb{R}^{3\times 3} \mid R^\top R = I,\ \det R = 1 \,\}
$$

군(group)이라 부르는 이유는 곱해도 회전이고(닫힘), 결합법칙이 성립하고, 항등행렬과 역(전치)이 있기 때문이다. 하지만 교환법칙은 성립하지 않는다. z축 90도 후 x축 90도와 그 반대 순서는 결과가 다르다.

### 9개 숫자, 3개 자유도

회전행렬은 숫자 9개를 쓰지만 자유도는 3이다. $$R^\top R = I$$가 대칭 행렬 등식이라 독립 제약이 6개다. 9개를 그대로 쓰면 제약을 계속 지켜야 하고, 3개로 줄이면 어딘가에 특이점이 생긴다. 회전 전체를 특이점 없이 덮는 3개 매개변수 표현은 존재하지 않는다는 위상수학 결과가 있고, 짐벌락은 그 결과가 드러난 모습이다.

### 능동 회전과 수동 회전

같은 행렬을 능동(active) 해석으로 "벡터를 돌린다"고 읽을 수도, 수동(passive) 해석으로 "점은 그대로 두고 좌표계만 바꿔 다시 적는다"고 읽을 수도 있다. $$p_a = R_{ab}\,p_b$$는 수동 해석이고, 로봇 소프트웨어의 변환은 대부분 이쪽이다. 그래픽스 코드에서 "회전을 적용한다"는 말은 종종 능동 해석이라, 두 세계의 코드를 섞을 때 전치 하나가 빠진다.

## 오일러각과 짐벌락

### 세 번 돌려서 만든다

회전을 사람이 읽기 좋게 쓰는 가장 흔한 방법은 세 축에 대한 연속 회전이다. 항공과 이동 로봇에서는 yaw(z) → pitch(y) → roll(x) 순서가 흔하고, 실험 코드의 `euler_zyx`도 이 정의를 쓴다.

$$
R(\psi, \theta, \phi) = R_z(\psi)\, R_y(\theta)\, R_x(\phi)
$$

![기체의 앞뒤 축을 중심으로 돌면 롤, 좌우 축은 피치, 위아래 축은 요다.](./aircraft-axes.webp)

*그림 출처 · [Flight dynamics with text ortho](https://commons.wikimedia.org/wiki/File:Flight_dynamics_with_text_ortho.svg) · Aashmango4793 · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) · 흰 배경 및 WebP 변환*

문제는 "오일러각"이라는 말이 하나의 정의가 아니라는 점이다. 축 순서만 해도 ZYX, ZYZ, XYZ 등 12가지가 있고, 각 회전을 고정된 세계 축에 대해 하는지(외재적, extrinsic) 매번 돌아간 몸체 축에 대해 하는지(내재적, intrinsic)에 따라 또 갈린다. 외재적 XYZ와 내재적 ZYX가 같은 행렬을 만드는 것처럼 이름이 다른데 같은 것도 있다. SciPy의 `Rotation.from_euler`는 대문자 축 이름(`"ZYX"`)을 내재적, 소문자(`"zyx"`)를 외재적으로 해석한다. 각도 세 개를 주고받는 인터페이스라면 순서와 내재·외재 여부를 반드시 함께 적어야 한다.

### 각속도와의 관계에서 특이점이 보인다

오일러각이 시간에 따라 변할 때 몸체 각속도 $$\omega$$는 각도 변화율의 선형 결합이다. ZYX 정의를 미분해 정리하면 다음과 같다.

$$
\omega_{\text{body}} =
\begin{bmatrix}
-\sin\theta & 0 & 1 \\
\cos\theta\sin\phi & \cos\phi & 0 \\
\cos\theta\cos\phi & -\sin\phi & 0
\end{bmatrix}
\begin{bmatrix} \dot\psi \\ \dot\theta \\ \dot\phi \end{bmatrix}
= E(\theta, \phi)\,\dot{e}
$$

세 번째 열로 행렬식을 전개하면 $$\det E = -\cos\theta$$다. pitch가 ±90도가 되는 순간 이 행렬은 역행렬을 잃는다. 각속도에서 각도 변화율을 되돌려 구할 수 없고, 어떤 방향의 각속도는 아무리 큰 각도 변화율로도 만들 수 없다. 물리적으로 로봇이 못 도는 방향이 생기는 것이 아니라, 숫자 세 개로 회전을 적는 방식이 그 지점에서 접혀 버리는 것이다.

실험 코드는 이 행렬을 해석식 대신 수치로 만든다. 각 오일러각을 조금씩 흔들어 $$R^\top \partial R / \partial e_i$$를 구하고 vee 연산(뒤에서 정의한다)으로 3차원 벡터를 꺼낸다. 실험 출력에서 위 해석식과의 차이는 3.52e-11이고, 행렬식도 $$-\cos\theta$$와 소수 여섯째 자리까지 같다.

```python
def euler_rate_jacobian(e, h=1e-6):
    R = euler_zyx(*e)
    J = np.zeros((3, 3))
    for i in range(3):
        d = np.zeros(3); d[i] = h
        dR = (euler_zyx(*(e + d)) - euler_zyx(*(e - d))) / (2 * h)
        J[:, i] = vee(R.T @ dR)        # 열 i: e_i가 움직일 때의 몸체 각속도
    return J
```

yaw 0.3 rad, roll −0.2 rad로 고정하고 pitch만 바꾸며 최소 특잇값을 재면 다음과 같다.

| pitch | 최소 특잇값 | 수치 rank |
| --- | --- | --- |
| 0도 | 1.000 | 3 |
| 45도 | 0.541 | 3 |
| 80도 | 0.123 | 3 |
| 89도 | 1.23e-2 | 3 |
| 89.9도 | 1.23e-3 | 3 |
| 90도 | 3.8e-17 | 2 |

![pitch 각도에 따른 오일러각 자코비안 최소 특잇값. 90도에서 0이 된다](./gimbal-lock-singular-value.png)

rank가 정확히 2로 떨어지는 것은 90도 한 점이지만, 문제는 그 전부터 시작된다. 89.9도에서 최소 특잇값이 1e-3이면, 그 방향으로 작은 각속도를 내려 해도 각도 변화율은 1000배로 커진다. 같은 실험에서 pitch가 정확히 90도일 때 (yaw, roll) = (30도, 10도)와 (50도, 30도)는 회전 차이가 1.26e-16 rad, 즉 같은 회전이었다. yaw와 roll의 차이만 의미가 있고 각각의 값은 정해지지 않는다.

![Blanco-Claraco 기술 보고서의 짐벌락 설명 발췌](./paper-blanco-gimbal-lock.png)

<small>원문: J. L. Blanco-Claraco, "A tutorial on SE(3) transformation parameterizations and on-manifold optimization", arXiv:2103.15980, §1.2.1.1. 라이선스: CC BY-NC-SA 4.0(arXiv 표기 기준). 인용 목적 발췌, 번역은 필자.</small>

> 번역: "yaw-pitch-roll 회전 표현의 중요한 단점 하나는 두 개의 퇴화 경우가 존재한다는 것으로, 구체적으로는 pitch(χ)가 ±90°에 가까워질 때다. 이 경우 roll의 변화가 yaw의 변화가 된다는 것을 쉽게 알 수 있다."

"degenerate cases"는 퇴화 경우, "approaches"는 "가까워질 때"다. "가까워질 때"라는 표현이 위 표와 맞물린다. 정확히 90도는 한 점이라 밟을 일이 드물지만, 그 근처의 나쁜 조건수만으로도 추정기와 제어기가 흔들린다.

하지만 오일러각을 버리지는 않는다. 설정 파일의 센서 장착 각도, 로그 시각화처럼 사람이 만지는 경계면에서는 여전히 가장 읽기 좋다. 다만 적분·보간·최적화·필터 상태 같은 계산 내부에는 넣지 않는다.

## 축-각과 로드리게스 공식

### 어떤 회전이든 한 축에 대한 한 번의 회전이다

오일러의 회전 정리에 따르면 3차원의 모든 회전은 어떤 단위 축 $$u$$를 중심으로 각 $$\theta$$만큼 한 번 돌린 것으로 쓸 수 있다. 축과 각을 곱한 벡터 $$\phi = \theta u$$를 회전 벡터(rotation vector)라 부른다. 숫자 3개이고, 방향이 축, 길이가 각이다.

벡터 $$v$$를 축 $$u$$로 $$\theta$$만큼 돌린 결과를 직접 유도해 보자. $$v$$를 축에 평행한 성분 $$v_\parallel = u(u^\top v)$$와 수직 성분 $$v_\perp = v - v_\parallel$$로 나눈다. 평행 성분은 돌려도 그대로다. 수직 성분은 축에 수직인 평면에서 돌고, 그 평면의 두 번째 기준 방향은 $$u \times v$$다. 따라서

$$
v' = v_\parallel + \cos\theta\, v_\perp + \sin\theta\,(u \times v)
= \cos\theta\, v + \sin\theta\,(u\times v) + (1-\cos\theta)\,u(u^\top v)
$$

외적을 행렬로 쓰기 위해 반대칭 행렬 $$[u]_\times$$를 정의한다. $$[u]_\times v = u \times v$$이고, 단위 벡터에 대해 $$[u]_\times^2 = u u^\top - I$$가 성립한다. 이를 대입하면 로드리게스 공식이 나온다.

$$
R = I + \sin\theta\,[u]_\times + (1-\cos\theta)\,[u]_\times^2
$$

```python
def so3_exp(w):
    th = np.linalg.norm(w)
    K = hat(w)
    if th < 1e-8:                            # 작은 각: 테일러 전개로 0 나누기 회피
        return np.eye(3) + K + 0.5 * K @ K
    a = np.sin(th) / th
    b = (1.0 - np.cos(th)) / th**2
    return np.eye(3) + a * K + b * K @ K
```

함수 이름이 `so3_exp`인 데는 이유가 있다. 행렬 지수 $$\exp([\phi]_\times) = \sum_k [\phi]_\times^k / k!$$를 전개하면 $$[u]_\times^3 = -[u]_\times$$ 덕분에 홀수 차수는 $$\sin\theta$$의 급수로, 짝수 차수는 $$1-\cos\theta$$의 급수로 묶이고, 정확히 로드리게스 공식이 된다. 실험에서 임의의 회전 벡터에 대해 이 함수와 `scipy.linalg.expm`의 차이는 4.44e-16이었다. 이 연결이 뒤의 리 군 절의 출발점이다.

### 거꾸로 가는 log와 그 함정

회전행렬에서 축과 각을 되찾는 것이 log다. 대각합에서 $$\operatorname{tr} R = 1 + 2\cos\theta$$이므로

$$
\theta = \arccos\frac{\operatorname{tr}R - 1}{2}, \qquad
[u]_\times = \frac{R - R^\top}{2\sin\theta}
$$

임의의 회전 벡터(길이 1.759 rad)로 `so3_log(so3_exp(w))` 왕복 오차는 4.44e-16이었다. 하지만 이 식에는 두 군데 함정이 있다. $$\theta \to 0$$이면 분모가 0이 되므로 테일러 전개로 바꿔야 한다. $$\theta \to \pi$$이면 $$R - R^\top$$이 0이 되어 축 정보가 사라지므로 $$R$$의 대칭 부분 $$(R + I)/2 = uu^\top$$에서 축을 꺼내야 한다. 실험 코드의 `so3_log`는 π 근처를 처리하지 않는다. 라이브러리를 고를 때는 이 두 분기가 있는지 확인한다.

축-각 표현은 3개 숫자라 최소이고, 각속도 적분과 잘 맞는다. 하지만 $$\theta = 2\pi$$에서 다시 항등회전이 되므로 회전 벡터와 회전은 일대일이 아니고, $$\|\phi\| = \pi$$ 근처에서 같은 회전이 $$\phi$$와 $$-\phi$$ 두 벡터로 적힌다. 3개 매개변수의 숙명이 여기서는 이런 모양으로 나타난다.

## 단위 쿼터니언

### 4개 숫자로 특이점을 피한다

쿼터니언은 실수부 하나와 허수부 세 개로 된 수 $$q = w + xi + yj + zk$$다. 길이가 1인 단위 쿼터니언은 축 $$u$$, 각 $$\theta$$의 회전과 다음처럼 대응한다.

$$
q = \left(\cos\tfrac{\theta}{2},\ u \sin\tfrac{\theta}{2}\right)
$$

벡터 $$v$$를 돌릴 때는 순허수 쿼터니언 $$(0, v)$$로 보고 $$q \otimes (0, v) \otimes q^*$$를 계산한다. 반각이 나오는 이유가 여기 있다. $$q$$가 양쪽에서 한 번씩 작용하므로 각이 두 번 더해진다. 그 결과 $$q$$와 $$-q$$는 같은 회전을 만든다. 단위 쿼터니언 전체(4차원 공간의 단위 구, $$S^3$$)가 `SO(3)`를 두 겹으로 덮는 이중 덮개(double cover) 관계다. 실험에서 $$q$$와 $$-q$$의 회전 차이는 정확히 0이었다.

제약은 $$\|q\| = 1$$ 하나뿐이고 접히는 특이점도 없다. 합성도 쿼터니언 곱 하나(곱셈 16번)로 회전행렬 곱(27번)보다 싸다. 그래서 IMU 자세 추정, 시뮬레이터 상태, 로봇 메시지 대부분이 쿼터니언을 쓴다.

### Hamilton과 JPL, 같은 숫자 다른 뜻

쿼터니언을 쓰는 순간 마주치는 함정이 규약이다. Solà의 쿼터니언 운동학 노트는 이 문제를 따로 절을 두어 정리한다.

![Solà 쿼터니언 운동학 노트의 규약 호환성 경고 발췌](./paper-sola-quat-conventions.png)

<small>원문: J. Solà, "Quaternion kinematics for the error-state Kalman filter", arXiv:1711.02508, §3.1. 라이선스: CC BY-NC-SA 4.0(arXiv 표기 기준). 인용 목적 발췌, 번역은 필자.</small>

> 번역: "이러한 차이는 회전, 합성 등에 대한 각각의 공식에 명백하지 않은 방식으로 영향을 준다. 따라서 공식들은 서로 호환되지 않으며, 우리는 맨 처음부터 분명한 선택을 해야 한다."

"these differences"가 가리키는 것은 바로 앞에서 저자가 나열한 네 가지 이분 선택이다. 같은 노트의 표 2를 옮기면 다음과 같다.

| 항목 | Hamilton | JPL |
| --- | --- | --- |
| 성분 순서 | $$(q_w, q_v)$$ 실수부 먼저 | $$(q_v, q_w)$$ 실수부 나중 |
| 대수 | $$ij = k$$ | $$ij = -k$$ |
| 손잡이 | 오른손 | 왼손 |
| 해석 | 수동 | 수동 |
| 기본 방향 | 국소 → 전역 ($$q_{GL}$$) | 전역 → 국소 ($$q_{LG}$$) |

노트에 따르면 JPL은 주로 항공우주에서, Hamilton은 로보틱스 등 다른 공학 분야에서 더 흔하고, 저자는 Eigen, ROS, Ceres와 맞는다는 이유로 Hamilton을 택한다. 같은 절은 시각-관성 오도메트리(VIO)에서 많이 인용되는 Trawny와 Roumeliotis의 문서와 그 계열 논문이 JPL을 쓴다고 밝힌다. VIO 논문을 읽고 Eigen으로 구현할 때 이 함정이 가장 먼저 나온다.

![Solà 쿼터니언 운동학 노트의 성분 순서 설명 발췌](./paper-sola-quat-hamilton.png)

<small>원문: J. Solà, "Quaternion kinematics for the error-state Kalman filter", arXiv:1711.02508, §3.1.1. 라이선스: CC BY-NC-SA 4.0(arXiv 표기 기준). 인용 목적 발췌, 번역은 필자.</small>

> 번역: "가장 근본적인 차이는 아니지만, Hamilton 쿼터니언과 JPL 쿼터니언 사이에서 가장 눈에 띄는 차이는 성분의 순서로, 스칼라 부분이 첫 번째(Hamilton) 또는 마지막(JPL) 위치에 온다. 이런 변화의 의미는 꽤 분명하며 해석에 큰 어려움이 되지 않을 것이다. 실제로 쿼터니언의 실수 성분을 끝에 두는 일부 작업(예: C++ 라이브러리 Eigen)도 나머지 세 측면이 유지되는 한 여전히 Hamilton 규약을 쓰는 것으로 간주된다."

이 문단이 중요한 이유는 "실수부가 끝에 있으면 JPL"이라는 흔한 오해를 정면으로 깨기 때문이다. 성분 순서는 저장 형식의 문제이고, 규약을 정하는 것은 곱셈 대수와 방향이다. 실무 라이브러리도 저장 순서가 제각각이다.

| 라이브러리·형식 | 저장·입력 순서 | 확인할 문서 |
| --- | --- | --- |
| Eigen `Quaterniond` | 생성자는 w, x, y, z, `coeffs()` 저장은 x, y, z, w | [Eigen Quaternion](https://eigen.tuxfamily.org/dox/classEigen_1_1Quaternion.html) |
| ROS `geometry_msgs/Quaternion` | 필드 x, y, z, w | [REP 103](https://www.ros.org/reps/rep-0103.html) |
| SciPy `Rotation` | 기본 x, y, z, w, `scalar_first=True`면 w 먼저 | [SciPy Rotation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.spatial.transform.Rotation.html) |
| MuJoCo | w, x, y, z | [MuJoCo 모델링 문서](https://mujoco.readthedocs.io/en/stable/modeling.html) |

실험은 z축 90도 회전을 Hamilton 순서 $$(w, x, y, z) = (0.707, 0, 0, 0.707)$$로 만든 뒤 SciPy에 그대로 넘겨 본다.

```python
q_wxyz = np.array([np.cos(np.pi/4), 0, 0, np.sin(np.pi/4)])
Rotation.from_quat(q_wxyz, scalar_first=True)   # z축 90도
Rotation.from_quat(q_wxyz)                      # 기본값은 x,y,z,w로 해석
```

결과는 다음과 같다.

```text
올바른 해석: 회전각 90.0도, 축 [0. 0. 1.]
순서 착오  : 회전각 90.0도, 축 [1. 0. 0.]
qa⊗qb 와 qb⊗qa 의 회전 차이 = 120.0도
q와 -q의 회전 차이 = 0.00e+00 rad
Hamilton 구현 vs scipy 행렬 차이 = 2.22e-16
```

순서를 잘못 읽어도 각도는 90도 그대로이고 축만 z에서 x로 바뀐다. 에러도 경고도 없으니 회전 크기만 보는 테스트는 통과한다. 곱셈 순서를 뒤집으면(yaw 90도와 roll 90도) 결과가 120도 차이 난다. 알려진 회전 하나(예: z축 90도)를 경계면마다 통과시켜 축까지 비교하는 테스트가 가장 확실하다.

### 보간은 구면 위에서 한다

두 자세 사이를 부드럽게 잇는 것은 애니메이션뿐 아니라 궤적 생성, 센서 시간 보정, 키프레임 사이 자세 추정에서 늘 필요하다. 쿼터니언에서는 단위 구 위의 대원을 따라가는 slerp를 쓴다.

$$
\operatorname{slerp}(q_0, q_1; t) = \frac{\sin((1-t)\Omega)}{\sin\Omega}\, q_0 + \frac{\sin(t\Omega)}{\sin\Omega}\, q_1,
\qquad \cos\Omega = q_0 \cdot q_1
$$

```python
def slerp(q0, q1, t):
    d = float(np.dot(q0, q1))
    if d < 0.0:              # 이중 덮개: -q1이 더 가까우면 그쪽으로 간다
        q1, d = -q1, -d
    if d > 0.9995:           # 거의 같으면 선형 보간 후 정규화
        q = q0 + t * (q1 - q0)
        return q / np.linalg.norm(q)
    om = np.arccos(d)
    return (np.sin((1 - t) * om) * q0 + np.sin(t * om) * q1) / np.sin(om)
```

부호 확인 두 줄이 빠지면 slerp는 짧은 길 대신 반대편으로 360도에서 모자란 만큼 돌아간다. 이중 덮개가 실제 버그로 나타나는 가장 흔한 자리다.

실험은 오일러각 (yaw, pitch, roll) = (0, 10, 0)도에서 (170, 85, 170)도까지 두 방법으로 보간하고, 인접한 두 자세 사이 각도로 회전 속도를 잰다.

```text
두 자세 사이 측지 거리 = 84.93도
오일러 선형 보간 경로 길이 = 146.72도, 각속도 최소/최대 = 76.5/230.9 도/단위시간
slerp 경로 길이 = 84.93도, 각속도 최소/최대 = 84.9/84.9 도/단위시간
```

![오일러각 선형 보간과 slerp의 회전 속도 비교](./interpolation-angular-speed.png)

숫자로 보면 yaw와 roll이 각각 170도씩 바뀌니 크게 도는 것 같지만, 끝 자세의 pitch가 85도라 yaw와 roll의 효과가 서로 거의 상쇄된다. 실제 두 자세의 차이는 84.93도다. slerp는 그 최단 경로를 일정한 속도로 간다. 오일러각 선형 보간은 경로가 146.72도로 약 1.7배 길고, 속도가 230.9에서 76.5까지 세 배 가까이 변한다. 손목이 이 궤적을 따르면 처음에 불필요하게 빨리 휘두르다 끝에서 느려진다. 각도 공간의 직선은 회전 공간의 직선이 아니다.

## 동차변환과 SE(3)

### 회전과 병진을 한 행렬에

강체의 자세는 회전 $$R$$과 위치 $$p$$의 쌍이다. $$p_a = R_{ab}\,p_b + t_{ab}$$를 행렬 곱 하나로 쓰기 위해 4×4 동차변환을 만든다.

$$
T_{ab} = \begin{bmatrix} R_{ab} & t_{ab} \\ 0 & 1 \end{bmatrix},
\qquad
\begin{bmatrix} p_a \\ 1 \end{bmatrix} = T_{ab} \begin{bmatrix} p_b \\ 1 \end{bmatrix}
$$

이런 행렬 전체가 특수 유클리드 군 `SE(3)`이다. 자유도는 회전 3과 병진 3을 더한 6이다. 점은 마지막 성분을 1로, 방향 벡터(속도, 법선 등)는 0으로 둔다. 0을 두면 병진이 곱해지지 않아 방향만 돌아간다. 법선 벡터에 1을 붙여 변환하면 방향이 병진만큼 틀어지는 버그가 생긴다.

역변환은 블록 구조에서 닫힌 형태로 나온다.

$$
T_{ab}^{-1} = T_{ba} = \begin{bmatrix} R_{ab}^\top & -R_{ab}^\top t_{ab} \\ 0 & 1 \end{bmatrix}
$$

```python
def se3_inv(T):
    R, p = T[:3, :3], T[:3, 3]
    return se3(R.T, -R.T @ p)
```

### 카메라 점을 지도로 옮기기

실험은 로봇 베이스가 지도 원점에서 (2, 1, 0) m, yaw 30도에 있고, 카메라가 베이스 기준 (0.3, 0, 0.5) m에 pitch 20도로 달린 상황을 만든다. 카메라 좌표계의 z축 방향으로 1.5 m 떨어진 점을 지도 좌표로 옮긴다.

```python
T_world_base = se3(euler_zyx(np.deg2rad(30), 0, 0), np.array([2.0, 1.0, 0.0]))
T_base_cam   = se3(euler_zyx(0, np.deg2rad(20), 0), np.array([0.3, 0.0, 0.5]))
p_cam = np.array([0.0, 0.0, 1.5, 1.0])
T_world_cam = T_world_base @ T_base_cam
p_world = T_world_cam @ p_cam
```

```text
p_world = [2.7041 1.4065 1.9095]
역변환 왕복 오차 = 0.00e+00
합성 순서를 뒤집으면 점 위치 차이 = 0.7958 m
np.linalg.inv와 닫힌 역변환 차이 = 2.22e-16
```

합성 순서를 뒤집으면 0.8 m 가까이 틀리는데, 행렬 모양과 값의 범위는 전혀 이상해 보이지 않는다. 이름 규칙이 필요한 이유다.

### 카메라 좌표계는 축 방향부터 다르다

위 예제에는 일부러 단순하게 둔 점이 하나 있다. `cam`을 베이스와 같은 축 규약(x 앞, y 왼쪽, z 위)으로 붙였기 때문에, $$p_{cam} = (0, 0, 1.5)$$는 렌즈 앞이 아니라 카메라 위쪽으로 비스듬히 1.5 m 떨어진 점이다. 실제 영상 처리 결과는 다른 규약을 쓴다. 이미지 좌표와 맞추기 위해 광축을 z(앞), 이미지 오른쪽을 x, 이미지 아래쪽을 y로 두는 광학 좌표계(optical frame)다. REP 103은 이 차이를 이름으로 구분하라고 권한다. 몸체 규약의 `camera_link`와 광학 규약의 `camera_optical_frame`을 따로 두고, 그 사이에 고정 회전 하나를 둔다.

광학 좌표계의 세 축을 `camera_link` 좌표로 적어 열로 세우면 된다. 광학 x(오른쪽)는 $$(0, -1, 0)$$, 광학 y(아래)는 $$(0, 0, -1)$$, 광학 z(앞)는 $$(1, 0, 0)$$이다.

$$
R_{\text{link,optical}} =
\begin{bmatrix} 0 & 0 & 1 \\ -1 & 0 & 0 \\ 0 & -1 & 0 \end{bmatrix}
$$

이 행렬은 URDF에서 흔히 보는 `rpy="-1.5708 0 -1.5708"`과 같다. 실험 코드의 `euler_zyx(-π/2, 0, -π/2)`로 만든 행렬과 비교하면 차이가 0이고 행렬식은 1이다. 물체 검출기가 준 3D 점을 지도에 올릴 때 이 회전 하나를 빼먹으면, 물체가 로봇 앞이 아니라 옆이나 바닥 아래에 찍힌다. 합성 순서 버그와 마찬가지로 행렬 모양은 멀쩡하다.

그리고 `T_base_cam` 자체는 대개 설계 도면만으로 정확히 알 수 없다. 카메라를 손목이나 몸통에 단 위치와 방향은 보정으로 추정하는데, 로봇 팔에 단 카메라라면 $$AX = XB$$ 꼴의 손-눈 보정(hand-eye calibration) 문제가 된다. 카메라 내부 파라미터, 외부 파라미터, 손-눈 보정은 [15장 카메라와 3D 인식](/blog/robotics-15-camera-3d-perception/)에서 이 장의 `SE(3)` 표기를 그대로 써서 다룬다.

### 자주 나는 사고 정리

| 증상 | 원인 | 점검 방법 |
| --- | --- | --- |
| 점이 이상하게 회전된 채 놓인다 | 합성 순서가 뒤집힘 | 이름의 안쪽 글자가 지워지는지 본다 |
| 로봇이 한 축으로만 엉뚱하게 돈다 | 쿼터니언 성분 순서 착오 | z축 90도 테스트 회전을 경계면마다 통과시킨다 |
| 회전은 맞는데 방향이 반대 | `T_a_b`와 `T_b_a` 혼동, 능동·수동 혼동 | 원점 점 하나를 변환해 위치를 눈으로 확인 |
| 법선·속도 벡터가 틀어진다 | 방향 벡터에 동차 성분 1을 붙임 | 방향은 회전 부분만 곱한다 |
| 오래 돌리면 변환이 찌그러진다 | 회전 부분 직교성 붕괴 | $$\Vert R^\top R - I\Vert$$를 주기적으로 검사하고 재직교화 |
| 시간이 조금씩 어긋난다 | 다른 시각의 변환을 합성 | `tf2` 조회 시 타임스탬프를 명시 |

마지막 줄은 이 장의 수학 바깥이다. 움직이는 로봇에서 `T_world_base`는 시간의 함수라, 영상이 찍힌 시각과 다른 시각의 자세를 섞으면 공식이 완벽해도 결과가 틀린다.

## 리 군과 리 대수 — 휘어진 공간에서 계산하기

지금까지 본 표현은 각자 약점이 있었다. 오일러각은 접히고, 회전행렬과 쿼터니언은 제약을 지켜야 한다. 그런데 칼만 필터 갱신, 가우스-뉴턴, 경사 하강은 모두 $$x \leftarrow x + \delta$$로 돌아간다. 회전에는 이 덧셈이 없다. 두 회전행렬을 더하면 회전행렬이 아니다.

```mermaid
flowchart LR
    X["현재 자세 X<br/>군 위의 점"] -->|"Log"| T["접공간 벡터 τ<br/>평평한 R^m"]
    T -->|"선형대수<br/>가우스-뉴턴, 칼만 갱신"| D["보정량 δ"]
    D -->|"Exp, 합성"| Y["새 자세 X ⊕ δ<br/>다시 군 위"]
```

리 이론은 이 문제를 다음처럼 푼다. 회전 전체는 휘어진 공간(다양체)이지만, 한 점 근처는 평평한 벡터 공간(접공간)처럼 보인다. 보정량은 접공간에서 3개 숫자로 계산하고, exp로 군 위에 다시 올린다. 3개 숫자로 계산하니 최소이고, 매번 현재 점 근처의 작은 양만 다루니 특이점에 닿지 않는다.

### 접공간은 반대칭 행렬이다

접공간이 어떻게 생겼는지는 제약식을 미분하면 나온다. Solà, Deray, Atchuthan의 마이크로 리 이론 논문은 `SO(3)` 예제를 이렇게 시작한다.

![마이크로 리 이론 논문의 SO(3) 접공간 유도 발췌](./paper-microlie-so3-tangent.png)

<small>원문: J. Solà, J. Deray, D. Atchuthan, "A micro Lie theory for state estimation in robotics", arXiv:1812.01537, Example 3. 라이선스: CC BY-NC-SA 4.0(arXiv 표기 기준). 인용 목적 발췌, 번역은 필자.</small>

> 번역: "3×3 회전행렬 R로 이루어진 회전 군 SO(3)에서는 직교 조건 RᵀR = I가 성립한다. 접공간은 이 제약을 시간에 대해 미분하여 찾을 수 있는데, 즉 RᵀṘ + ṘᵀR = 0이며, 이를 RᵀṘ = −(RᵀṘ)ᵀ로 정리한다. 이 식은 RᵀṘ가 반대칭 행렬임을 드러낸다"

"tangent space"는 접공간, "skew-symmetric matrix"는 반대칭 행렬이다. 반대칭 3×3 행렬은 대각이 0이고 위아래가 부호만 반대이므로 독립 숫자가 3개다. 그 3개를 모은 것이 각속도 $$\omega$$이고, 위에서 쓴 $$[\omega]_\times$$가 바로 그 행렬이다.

$$
R^\top \dot R = [\omega]_\times
\quad\Longleftrightarrow\quad
\dot R = R\,[\omega]_\times
$$

$$R = I$$에서의 접공간을 리 대수 $$\mathfrak{so}(3)$$라 부른다. 리 대수의 원소(행렬)와 $$\mathbb{R}^3$$의 벡터를 오가는 두 선형 사상에 이름이 붙어 있다. 벡터를 행렬로 올리는 것이 hat $$(\cdot)^\wedge$$, 행렬에서 벡터를 꺼내는 것이 vee $$(\cdot)^\vee$$다. `SO(3)`에서는 hat이 곧 $$[\cdot]_\times$$다.

앞의 오일러각 자코비안 코드에서 `vee(R.T @ dR)`라고 쓴 이유가 이제 설명된다. 오일러각 하나를 움직일 때의 $$R^\top \partial R$$은 반대칭 행렬이고, 그 vee가 그 방향으로의 몸체 각속도다.

### exp와 log, 그리고 adjoint

$$\dot R = R[\omega]_\times$$에서 $$\omega$$가 상수이면 해는 $$R(t) = R(0)\exp([\omega]_\times t)$$다. 접공간의 직선이 군 위의 곡선(측지선)으로 정확히 옮겨진다. 이것이 지수 사상이다.

![마이크로 리 이론 논문의 exp, log, adjoint 정의 발췌](./paper-microlie-exp-adjoint.png)

<small>원문: Solà, Deray, Atchuthan, arXiv:1812.01537, §II-C. 라이선스: CC BY-NC-SA 4.0(arXiv 표기 기준). 인용 목적 발췌, 번역은 필자.</small>

> 번역: "지수 사상 exp : 𝔪 → ℳ은 리 대수의 원소를 군의 원소로 정확하게 변환한다. 로그 사상은 그 역연산이다. 𝒳에서의 접공간 벡터는 선형 변환을 통해 항등원 ℰ에서의 접공간으로 옮겨질 수 있다. 이 변환을 adjoint라 부른다."

논문은 소문자 exp/log(리 대수의 행렬과 군 사이)와 대문자 Exp/Log(벡터 $$\mathbb{R}^m$$과 군 사이)를 구분한다. 대문자 쪽은 hat/vee를 한 번 끼운 것이다. 구현에서는 대부분 대문자 쪽을 쓴다. 앞의 `so3_exp`가 사실 Exp였다.

adjoint는 "어느 쪽 접공간에서 잰 보정인가"를 바꾸는 행렬이다. `SO(3)`에서는 다음 항등식에서 나온다.

$$
R\,\operatorname{Exp}(\phi)\,R^\top = \operatorname{Exp}(R\phi)
\quad\Rightarrow\quad
\mathrm{Ad}_R = R
$$

몸체 좌표에서 잰 작은 회전 $$\phi$$를 세계 좌표의 작은 회전으로 바꾸려면 $$R$$을 곱하면 된다는 뜻이다. `SE(3)`로 가면 병진이 섞이면서 조금 복잡해진다. 접벡터를 병진 성분 $$\rho$$, 회전 성분 $$\theta$$ 순서 $$\tau = (\rho, \theta)$$로 쓰면

$$
\mathrm{Ad}_T = \begin{bmatrix} R & [t]_\times R \\ 0 & R \end{bmatrix}
$$

이고, 실험에서 $$T\,\operatorname{Exp}(\xi)\,T^{-1}$$과 $$\operatorname{Exp}(\mathrm{Ad}_T\,\xi)$$의 차이는 1.11e-16이었다. 성분 순서를 (회전, 병진)으로 쓰는 교재(Modern Robotics 등)에서는 블록 위치가 바뀌므로, 논문 공식을 옮길 때 이 순서부터 확인해야 한다. 쿼터니언 규약과 똑같은 종류의 함정이다.

`SE(3)`의 Exp도 닫힌 형태가 있다. 회전 부분은 로드리게스 공식 그대로이고, 병진 부분에는 회전하면서 이동한 효과를 담은 행렬 $$V$$가 곱해진다.

$$
\operatorname{Exp}\!\begin{pmatrix}\rho\\ \theta\end{pmatrix} =
\begin{bmatrix} \operatorname{Exp}(\theta) & V(\theta)\rho \\ 0 & 1 \end{bmatrix},
\quad
V(\theta) = I + \frac{1-\cos\vartheta}{\vartheta^2}[\theta]_\times + \frac{\vartheta - \sin\vartheta}{\vartheta^3}[\theta]_\times^2,
\quad \vartheta = \|\theta\|
$$

여기서 $$\rho$$는 곧 이동량이 아니다. 회전하면서 나선을 그리며 움직이는 운동의 "속도"에 가깝고, 실제 이동량은 $$V\rho$$다. 실험 코드에서 이 공식의 병진 부분과 4×4 `expm` 결과의 차이는 4.44e-16이었다. [3장](/blog/robotics-03-forward-kinematics/)의 지수곱(PoE) 순기구학 공식이 이 Exp를 관절마다 하나씩 곱하는 구조다.

### 각속도와 트위스트: 공간 좌표와 몸체 좌표

지금까지는 자세 하나를 다뤘다. 로봇에서는 자세가 시간에 따라 변하므로 속도도 좌표계를 따라 옮겨야 한다. 앞에서 $$R^\top \dot R = [\omega]_\times$$를 봤는데, 곱하는 쪽을 바꾸면 다른 각속도가 나온다.

$$
[\omega_b]_\times = R^\top \dot R, \qquad [\omega_s]_\times = \dot R R^\top, \qquad \omega_s = R\,\omega_b
$$

$$\omega_b$$는 움직이는 물체에 붙은 몸체 좌표에서 잰 각속도이고, IMU의 자이로가 재는 값이 이것이다. $$\omega_s$$는 고정된 공간(세계) 좌표에서 잰 같은 각속도다. 둘은 같은 물리량을 다른 좌표로 적은 것이라 $$R$$ 한 번으로 오간다. 마지막 식은 $$R[\omega_b]_\times R^\top = [R\omega_b]_\times$$에서 바로 나온다.

`SE(3)`에서도 같은 일을 한다. $$T^{-1}\dot T$$와 $$\dot T T^{-1}$$은 모두 $$\mathfrak{se}(3)$$의 원소이고, vee로 6차원 벡터를 꺼낸 것을 트위스트(twist)라 부른다. 이 장의 순서 $$(v, \omega)$$로 쓰면 다음과 같다.

$$
\mathcal{V}_b = (T^{-1}\dot T)^\vee, \qquad
\mathcal{V}_s = (\dot T T^{-1})^\vee, \qquad
\mathcal{V}_s = \mathrm{Ad}_T\,\mathcal{V}_b
$$

해석에서 자주 헷갈리는 것은 공간 트위스트의 선속도 $$v_s$$다. 이 값은 물체 원점의 속도가 아니라, 물체가 무한히 크다고 상상했을 때 지금 세계 원점을 지나는 점의 속도다. 물체 위의 임의의 점 $$p_s$$(세계 좌표)의 속도는 $$\dot p_s = \omega_s \times p_s + v_s$$로 구한다. 몸체 트위스트의 $$v_b$$는 몸체 원점의 속도를 몸체 좌표로 적은 것이라 직관과 더 가깝다.

실험 코드는 $$T(t) = T_{world,cam}\operatorname{Exp}(\xi_0 t)$$로 움직이는 좌표계를 만들고 $$\dot T$$를 중앙 차분으로 구해 세 관계를 확인한다.

```text
몸체 트위스트 V_b - xi0 차이 = 8.16e-11
공간 트위스트 V_s - Ad_T V_b 차이 = 1.98e-11
점 속도 dp/dt vs w_s x p + v_s 차이 = 6.58e-11
```

오른쪽에 Exp를 곱한 운동이므로 몸체 트위스트는 상수 $$\xi_0$$ 그대로이고, 공간 트위스트는 adjoint로 옮긴 값과 차분 오차(1e-11) 수준에서 같다. [4장](/blog/robotics-04-jacobian-inverse-kinematics/)의 공간 자코비안과 물체 자코비안은 이 두 트위스트를 관절 속도의 선형 함수로 쓴 것이다.

힘도 같은 방식으로 옮긴다. 힘 $$f$$와 모멘트 $$m$$을 트위스트와 같은 순서로 모은 6차원 벡터를 렌치(wrench) $$\mathcal{F} = (f, m)$$라 한다. 렌치와 트위스트의 내적 $$\mathcal{F}^\top \mathcal{V}$$는 일률(power)이고, 일률은 어느 좌표계에서 계산해도 같아야 한다. $$\mathcal{F}_a^\top \mathcal{V}_a = \mathcal{F}_b^\top \mathcal{V}_b$$에 $$\mathcal{V}_a = \mathrm{Ad}_{T_{ab}}\mathcal{V}_b$$를 넣으면 다음이 나온다.

$$
\mathcal{F}_b = \mathrm{Ad}_{T_{ab}}^\top\,\mathcal{F}_a
$$

트위스트는 adjoint로, 렌치는 adjoint의 전치로 옮긴다. 손목 힘·토크 센서가 잰 렌치를 손끝 좌표로 옮길 때, 그리고 [16장](/blog/robotics-16-grasping/)에서 접촉점마다 생기는 힘을 물체 중심의 렌치로 모을 때 이 식을 쓴다. 성분 순서를 (회전, 병진)으로 쓰는 Modern Robotics에서는 렌치도 (모멘트, 힘) 순서가 되므로, 트위스트와 렌치의 순서를 반드시 함께 맞춘다.

### ⊕와 ⊖, 섭동의 좌우

이제 "현재 값 + 보정량"을 군 위에서 정의할 수 있다.

![마이크로 리 이론 논문의 plus, minus 연산자 정의 발췌](./paper-microlie-plus-minus.png)

<small>원문: Solà, Deray, Atchuthan, arXiv:1812.01537, §II-E. 라이선스: CC BY-NC-SA 4.0(arXiv 표기 기준). 인용 목적 발췌, 번역은 필자.</small>

> 번역: "plus와 minus는 (휘어진) 다양체의 원소들 사이에 증분을 도입하고, 그것을 (평평한) 접벡터 공간에서 표현할 수 있게 해 준다. ⊕와 ⊖로 표기하며, 이들은 Exp/Log 연산 하나와 합성 하나를 결합한다. 합성이 비가환이기 때문에, 피연산자의 순서에 따라 오른쪽 버전과 왼쪽 버전으로 정의된다."

식으로 쓰면 다음과 같다.

$$
\text{right-}\oplus:\ \mathcal{Y} = \mathcal{X} \oplus \tau = \mathcal{X}\operatorname{Exp}(\tau),
\qquad
\text{right-}\ominus:\ \tau = \mathcal{Y} \ominus \mathcal{X} = \operatorname{Log}(\mathcal{X}^{-1}\mathcal{Y})
$$

$$
\text{left-}\oplus:\ \mathcal{Y} = \tau \oplus \mathcal{X} = \operatorname{Exp}(\tau)\,\mathcal{X}
$$

오른쪽 섭동의 $$\tau$$는 현재 자세의 국소(몸체) 좌표에서 잰 보정이고, 왼쪽 섭동은 전역(세계) 좌표에서 잰 보정이다. 둘은 adjoint로 이어진다: $$\mathcal{X}\operatorname{Exp}(\tau) = \operatorname{Exp}(\mathrm{Ad}_{\mathcal{X}}\tau)\,\mathcal{X}$$. 어느 쪽을 써도 되지만, 한 시스템 안에서 섞으면 자코비안과 공분산이 모두 틀린다. 오차 상태 칼만 필터 논문을 읽을 때 "오차를 어느 쪽에 곱했는가"를 먼저 찾아야 하는 이유다.

작은 보정에 대한 선형화에는 오른쪽 자코비안 $$J_r$$이 쓰인다.

$$
\operatorname{Exp}(\theta + \delta\theta) \approx \operatorname{Exp}(\theta)\operatorname{Exp}(J_r(\theta)\,\delta\theta),
\quad
J_r(\theta) = I - \frac{1-\cos\vartheta}{\vartheta^2}[\theta]_\times + \frac{\vartheta-\sin\vartheta}{\vartheta^3}[\theta]_\times^2
$$

$$V$$와 부호 하나만 다르다는 점이 흥미롭다(실제로 $$V$$는 왼쪽 자코비안이다). 고정한 $$\theta$$와 1e-6 크기의 $$\delta\theta$$로 실험 코드에서 위 근사를 확인하면 차이는 1.59e-14였다.

### 실험: 각속도를 적분하면 회전행렬이 찌그러진다

리 군 구조가 왜 필요한지 가장 직접적으로 보여 주는 것이 적분이다. IMU에서 몸체 각속도 $$\omega(t)$$가 들어오면 자세는 $$\dot R = R[\omega]_\times$$를 따른다. 가장 단순한 전진 오일러 적분과 Exp 적분을 비교한다.

```python
w = omega_body(k * dt + 0.5 * dt)
R_naive = R_naive + R_naive @ hat(w) * dt     # 미분방정식을 그대로 전진 오일러
R_exp   = R_exp @ so3_exp(w * dt)             # 접공간 증분을 군 위에서 합성
```

각속도는 $$\omega(t) = (\sin t,\ 0.8\cos 2t,\ 0.5)$$ rad/s, 간격 0.01초, 20초 동안 적분했다. 기준 해는 간격을 100배 줄인 Exp 적분이다. 단순 적분 결과는 SVD로 가장 가까운 회전행렬에 투영한 뒤 기준 해와 각도를 비교했다.

```text
단순 오일러: ||R^T R - I||_F = 2.648e-01, det = 1.2353, 자세 오차 = 0.006도
exp map    : ||R^T R - I||_F = 4.634e-15, det = 1.000000000000, 자세 오차 = 0.00070도
쿼터니언 단순 적분(정규화 없음): | ||q|| - 1 | = 2.677e-02
```

![단순 오일러 적분과 exp 적분의 직교성 오차 비교](./integration-orthogonality-error.png)

단순 적분의 행렬식은 20초 만에 1.235가 됐다. 더 이상 회전행렬이 아니라, 매 스텝 조금씩 늘어나는 확대 변환이다. 이 행렬로 점을 변환하면 물체가 커진다. 각 스텝에서 $$I + [\omega]_\times dt$$의 특잇값 두 개가 $$\sqrt{1 + \|\omega\|^2 dt^2}$$로 1보다 조금 크기 때문에 생기는 체계적인 팽창이다. Exp 적분은 매 스텝 정확한 회전을 곱하므로 직교성 오차가 부동소수점 반올림 수준(1e-15)에 머문다. 정규화하지 않은 쿼터니언 적분도 길이가 2.7% 늘었다.

하지만 이 결과를 과장하면 안 된다. 단순 적분 결과를 SVD로 회전에 투영하면 자세 오차는 0.006도로 작다. 이 설정에서 단순 적분의 주된 문제는 방향이 틀어지는 것보다 "회전이 아닌 것"을 들고 다니는 데 있다. 실무 코드가 매 스텝 재직교화나 쿼터니언 정규화를 넣는 이유이고, Exp 적분은 그 후처리가 필요 없다. 각속도가 크거나 간격이 길면 방향 오차 자체도 커진다.

### 실험: 회전 추정에서 오일러각과 SO(3) 비교

마지막으로 최적화다. 3차원 점 30개 $$p_i$$와 그 점을 참 회전으로 돌리고 잡음(표준편차 0.01)을 더한 $$q_i$$가 있을 때, $$\sum \|Rp_i - q_i\|^2$$를 최소화하는 $$R$$을 가우스-뉴턴으로 찾는다. 3장 이후 계속 나오는 스캔 정합, 손눈 보정, 포즈 그래프 최적화의 가장 작은 원형이다.

군 위 가우스-뉴턴은 오른쪽 섭동 $$R \leftarrow R\operatorname{Exp}(\delta)$$를 쓴다. 자코비안은 한 줄로 유도된다.

$$
R\operatorname{Exp}(\delta)\,p \approx R(I + [\delta]_\times)p = Rp + R(\delta \times p) = Rp - R[p]_\times\,\delta
\quad\Rightarrow\quad
J_i = -R[p_i]_\times
$$

```python
for p, q in zip(P, Q):
    J = -R @ hat(p)                 # 3x3, 섭동 3개에 대한 잔차 미분
    H += J.T @ J
    g += J.T @ (R @ p - q)
R = R @ so3_exp(-np.linalg.solve(H, g))   # 군 위에서 갱신
```

오일러각 가우스-뉴턴은 같은 잔차를 오일러각으로 미분한다. 연쇄법칙으로 $$J_i^{\text{euler}} = -R[p_i]_\times E(\theta,\phi)$$가 되고, 갱신은 $$e \leftarrow e + \delta$$다. 앞에서 본 $$E$$가 그대로 곱해진다는 점이 핵심이다. 초기값은 (10, 60, 10)도, 참 회전은 yaw 40도, roll −30도에 pitch만 바꿨다.

| 참 pitch | 15회 후 오차 (SO(3) / 오일러) | 마지막 조건수 (SO(3) / 오일러) | 반복 중 최대 조건수 (오일러) |
| --- | --- | --- | --- |
| 45도 | 0.0928도 / 0.0928도 | 1.4 / 5.37 | 12.6 |
| 89.5도 | 0.0975도 / 0.0975도 | 1.4 / 4.49e4 | 4.49e4 |
| 89.99도 | 0.0978도 / 0.0978도 | 1.4 / 3.99e6 | 2.07e8 |

![참 자세 pitch 89.99도에서 오일러각 GN과 SO(3) GN의 오차와 조건수](./rotation-fit-convergence.png)

이 문제에서는 두 방법 모두 잡음 수준(약 0.098도)까지 수렴한다. 오일러각 쪽은 `lstsq`가 거의 특이한 방향을 버려 주기 때문에 발산하지 않았다. 차이는 조건수에서 나온다. SO(3) 쪽은 참 자세와 상관없이 1.4로 일정하다. $$J_i^\top J_i = [p_i]_\times^\top R^\top R [p_i]_\times$$에서 $$R$$이 지워져 점 분포만 남기 때문이다. 오일러각 쪽은 pitch가 90도에 가까워질수록 수만~수백만 배로 커지고, 89.99도에서는 3~5번째 반복의 오차가 0.083, 0.095, 0.086도로 흔들리다 자리를 잡는다.

이 실험은 미지수 3개짜리라 버텼다. 포즈 수백 개가 엮인 SLAM 문제에 이런 블록이 섞이면 선형 풀이기 수렴이 느려지고, 감쇠 계수 조정이 까다로워지고, 공분산 추정이 무의미해진다. Blanco-Claraco의 보고서도 같은 지점을 짚는다.

![Blanco-Claraco 기술 보고서의 상태 벡터 갱신 문제 발췌](./paper-blanco-state-vector.png)

<small>원문: Blanco-Claraco, arXiv:2103.15980, §10.1. 라이선스: CC BY-NC-SA 4.0(arXiv 표기 기준). 인용 목적 발췌, 번역은 필자.</small>

> 번역: "갱신 규칙 x ← x + δ는 세 각도가 유효 범위를 벗어날 수 있음을 뜻한다(매 갱신 후 상태 벡터를 다시 정규화해야 한다). 게다가 한 자유도가 사라지는 짐벌락 문제(§1.2.1.1)가 있다. 자유로운 자유도가 있을 때, 최적화 방법은 퇴화된 해 집합을 따라 움직이려 하다가 갇힐 수 있다."

"get stuck"은 "갇힐 수 있다"로 옮겼다. 위 조건수 그래프가 그 "퇴화된 해 집합", 즉 yaw와 roll이 상쇄되는 방향의 수치적 모습이다. 보고서가 이어서 소개하는 해법이 다양체 위 최적화(optimize on the manifold)이고, 위 SO(3) 가우스-뉴턴이 그 방식이다. Ceres Solver의 `Manifold`, GTSAM의 `retract`/`localCoordinates`, 저자들이 공개한 C++ 라이브러리 [manif](https://github.com/artivis/manif)가 모두 이 구조를 인터페이스로 제공한다.

### SVD 닫힌 해: 반복 없이 푸는 회전 추정

위 문제에는 사실 반복 없이 한 번에 푸는 해가 있다. 1965년 Wahba가 위성 자세 결정 문제로 제기한 형태라 Wahba 문제라고도 부르고, 결정학의 Kabsch(1976), 컴퓨터 비전의 Arun·Huang·Blostein(1987)과 Umeyama(1991)가 같은 해를 정리했다. 목적함수를 전개하면 $$\Vert Rp_i\Vert = \Vert p_i\Vert$$이므로 $$R$$에 의존하는 항은 하나만 남는다.

$$
\sum_i \Vert Rp_i - q_i\Vert^2 = \text{상수} - 2\sum_i q_i^\top R p_i = \text{상수} - 2\operatorname{tr}(R^\top H),
\qquad H = \sum_i q_i p_i^\top
$$

$$H = U\Sigma V^\top$$로 분해하면 $$\operatorname{tr}(R^\top H) = \operatorname{tr}(\Sigma\, V^\top R^\top U)$$다. $$Z = U^\top R V$$는 직교행렬이라 대각 성분이 1을 넘지 못하므로, 이 값은 $$Z = I$$, 즉 $$R = UV^\top$$일 때 최대가 된다. 다만 $$UV^\top$$의 행렬식이 −1이면 반사이므로, 가장 작은 특잇값 방향의 부호를 뒤집는다.

$$
R^\star = U\,\operatorname{diag}\!\big(1,\ 1,\ \det(UV^\top)\big)\,V^\top
$$

```python
def kabsch(P, Q):
    H = Q.T @ P                              # sum q_i p_i^T
    U, _, Vt = np.linalg.svd(H)
    D = np.diag([1.0, 1.0, np.sign(np.linalg.det(U @ Vt))])
    return U @ D @ Vt
```

같은 데이터에서 이 닫힌 해의 오차는 세 경우 각각 0.0928도, 0.0975도, 0.0978도로 가우스-뉴턴 15회 결과와 같고, 두 해의 차이는 1e-14도 수준이다. 그러면 가우스-뉴턴은 왜 필요한가. 닫힌 해는 점 대 점 제곱 거리라는 특정한 목적함수에서만 나온다. 점과 평면 사이 거리를 쓰는 ICP, 카메라 재투영 오차, 포즈 수백 개가 엮인 그래프 최적화에는 닫힌 해가 없고, 이때 군 위의 반복 최적화가 쓰인다. 실무에서는 SVD 해로 초기값을 잡고 다양체 위 가우스-뉴턴으로 다듬는 조합이 흔하다. [8장](/blog/robotics-08-slam/)의 ICP와 [15장](/blog/robotics-15-camera-3d-perception/)의 물체 자세 추정이 이 조합을 쓴다. 병진까지 함께 구할 때는 두 점 집합의 무게중심을 빼고 회전을 구한 뒤 $$t = \bar q - R\bar p$$로 병진을 얻는다.

## 표현 방법 고르기

| 표현 | 숫자 수 | 제약 | 특이점 | 합성 | 보간 | 주로 쓰는 곳 |
| --- | --- | --- | --- | --- | --- | --- |
| 오일러각 | 3 | 없음 | pitch ±90도(ZYX) | 행렬로 바꿔야 함 | 각도 선형 보간은 왜곡 | 사람이 읽는 설정, 로그, UI |
| 회전 벡터 | 3 | 없음 | 2π 주기, π 근처 부호 | Exp/Log 필요 | 작은 범위에서 양호 | 보정량, 각속도 적분, 최적화 증분 |
| 단위 쿼터니언 | 4 | $$\Vert q\Vert = 1$$ | 없음, $$\pm q$$ 이중 덮개 | 곱 하나 | slerp | 필터·시뮬레이터 상태, 메시지 |
| 회전행렬 | 9 | $$R^\top R = I$$, det 1 | 없음 | 행렬 곱 | 직접은 불가 | 점 변환, 기구학, 시각화 |
| 동차변환 | 16 (자유도 6) | 회전 블록 제약 | 없음 | 행렬 곱 | 리 대수에서 | 좌표계 나무, 순기구학 |

줄이면, 상태는 쿼터니언이나 행렬로 저장하고, 변화량은 접공간 3차원 벡터로 계산하고, 사람과 만나는 경계에서만 오일러각을 쓴다. 신경망이 회전을 출력해야 할 때는 고려가 하나 더 있다. Zhou 등의 [On the Continuity of Rotation Representations in Neural Networks](https://arxiv.org/abs/1812.07035)는 4차원 이하 표현이 신경망 출력으로서 불연속성을 갖는다고 보이고, 회전행렬 두 열(6개 숫자)을 출력해 그람-슈미트로 직교화하는 표현을 제안했다.

## 이 장의 핵심 논문

| 논문 | 연도 | 무엇을 바꿨나 | 먼저 읽을 절 | 링크 |
| --- | --- | --- | --- | --- |
| Solà, Quaternion kinematics for the error-state Kalman filter | 2017 | Hamilton·JPL 규약 차이와 쿼터니언 미분·적분, 오차 상태 칼만 필터 유도를 한 문서에 정리 | 1장(정의), 3.1절(규약), 4장(적분) | [arXiv:1711.02508](https://arxiv.org/abs/1711.02508) |
| Solà, Deray, Atchuthan, A micro Lie theory for state estimation in robotics | 2018 (v9 2021) | 추정에 필요한 리 이론만 골라 ⊕/⊖, 자코비안, 공분산 전파를 통일된 표기로 정리 | II장 A~F, Example 3, 부록 B(SO(3)) | [arXiv:1812.01537](https://arxiv.org/abs/1812.01537) |
| Blanco-Claraco, A tutorial on SE(3) transformation parameterizations and on-manifold optimization | 기술 보고서, arXiv 2021 | 오일러각·행렬·쿼터니언 사이 변환과 자코비안, 다양체 위 최적화를 구현 관점에서 정리 | 1~2장, 10장 | [arXiv:2103.15980](https://arxiv.org/abs/2103.15980) |

## 정리

- 로봇 소프트웨어의 공간 계산은 "어느 좌표계 숫자를 어느 좌표계로 바꾸는가"의 연속이다. `T_a_b` 이름 규칙과 안쪽 글자 지우기만으로도 합성 순서 버그(실험에서 0.8 m 오차)를 상당 부분 막는다.
- 회전은 `SO(3)`, 9개 숫자에 3자유도다. 3개 숫자로 줄이면 특이점이 생기고, 오일러각 ZYX에서는 $$\det E = -\cos\theta$$가 pitch 90도에서 0이 된다. 문제는 90도 한 점보다 그 근처의 나쁜 조건수다.
- 로드리게스 공식은 반대칭 행렬의 행렬 지수다. 이 사실이 축-각, 쿼터니언, 리 군을 하나로 잇는다.
- 쿼터니언은 특이점 없이 4개 숫자로 회전을 적지만, Hamilton·JPL 규약과 라이브러리별 성분 순서가 다르다. 순서 착오는 회전 크기를 바꾸지 않아 테스트를 통과하므로, 축까지 비교하는 테스트를 경계면마다 둔다.
- 회전 보간은 slerp로 한다. 오일러각 선형 보간은 실험에서 경로가 1.7배 길고 속도가 세 배 가까이 변했다.
- 추정과 최적화에서는 상태를 군 위에 두고 보정량을 접공간에서 계산한다. Exp 적분은 직교성을 1e-15 수준으로 유지했고, SO(3) 가우스-뉴턴은 자세와 무관하게 조건수 1.4를 유지했다.

공식 하나하나는 어렵지 않은데, 규약과 방향이 맞물려야 비로소 맞는 답이 나오는 분야라는 인상이 강하다. 다음 장부터 관절이 붙기 시작하면 이 장의 변환이 수십 개씩 곱해진다.

## 연습문제

### 기초

1. $$R^\top R = I$$에서 $$\det R = \pm 1$$임을 보이고, $$\det R = -1$$인 행렬의 예를 하나 들어 그것이 왜 물리적 강체 회전이 될 수 없는지 설명하라.
2. `T_world_base`, `T_base_cam`, 카메라 좌표의 점 `p_cam`이 주어졌을 때 `T_cam_world`와 "카메라에서 본 지도 원점의 위치"를 각각 식으로 써라. 실험의 값을 넣어 계산하고 `se3_inv`로 검산하라.
3. x축으로 180도 회전하는 단위 쿼터니언을 Hamilton (w, x, y, z) 순서로 쓰고, 같은 회전을 나타내는 다른 쿼터니언을 하나 더 써라. 두 쿼터니언 사이를 부호 확인 없이 slerp하면 $$t = 0.5$$에서 어떤 회전이 나오는지 계산하라.

### 대학원 수준

4. 행렬 지수 급수 $$\exp([\phi]_\times) = \sum_{k\ge 0} [\phi]_\times^k/k!$$에서 출발해 로드리게스 공식을 유도하라. 힌트: $$[u]_\times^3 = -[u]_\times$$를 먼저 보이고, 홀수 차수와 짝수 차수를 나눠 묶는다.
5. $$R[\omega]_\times R^\top = [R\omega]_\times$$를 보이고, 이로부터 $$R\operatorname{Exp}(\phi)R^\top = \operatorname{Exp}(R\phi)$$와 $$\mathrm{Ad}_R = R$$을 유도하라. 이어서 $$T\,\xi^\wedge\,T^{-1}$$을 블록별로 전개해 `SE(3)`의 adjoint 행렬 $$\begin{bmatrix} R & [t]_\times R \\ 0 & R\end{bmatrix}$$를 얻어라. 접벡터 순서를 (회전, 병진)으로 바꾸면 행렬이 어떻게 달라지는가?
6. 오른쪽 자코비안 $$J_r(\theta)$$를 $$\operatorname{Exp}(\theta + \delta\theta) \approx \operatorname{Exp}(\theta)\operatorname{Exp}(J_r\delta\theta)$$의 정의로부터 유도하라. 힌트: $$J_r(\theta) = \int_0^1 \operatorname{Exp}(-s\theta)\,ds$$ 꼴의 적분 표현에서 출발하면 급수를 다루기 쉽다. 이어서 `experiment.py`의 함수들로 유한차분 검증 코드를 작성하라.
7. 회전 추정 실험의 오일러각 가우스-뉴턴에서 정규방정식이 $$H_{\text{euler}} = E^\top H_{\text{SO(3)}} E$$ 꼴임을 보이고, 조건수가 대략 $$1/\cos^2\theta$$로 커지는 이유를 설명하라. 레벤버그-마쿼트 감쇠를 넣으면 무엇이 좋아지고 무엇이 여전히 해결되지 않는가? 그리고 실험의 SO(3) 조건수 1.4가 왜 참 자세와 무관한지 $$J_i = -R[p_i]_\times$$에서 보여라.

### 풀이 힌트

1. $$\det(R^\top R) = \det(R)^2 = 1$$이다. $$\operatorname{diag}(1, 1, -1)$$은 직교행렬이지만 xy 평면에 대한 거울 반사다. 연속적인 강체 운동은 항등행렬($$\det = 1$$)에서 출발해 행렬식을 연속으로 바꾸므로 −1로 건너뛸 수 없다.
2. $$T_{cam,world} = (T_{world,base}T_{base,cam})^{-1}$$이고, 카메라에서 본 지도 원점은 이 행렬의 병진 부분이다. 실험 값을 넣으면 약 $$(-2.2083,\ 0.1340,\ -1.3359)$$ m다.
3. $$q = (0, 1, 0, 0)$$, 같은 회전은 $$-q = (0, -1, 0, 0)$$이다. 두 쿼터니언의 내적이 −1이라 slerp 공식의 $$\sin\Omega$$가 0이 되어 정의되지 않는다. 짧은 쪽으로 가도록 부호를 맞추면 두 끝이 같은 회전이므로 보간 결과도 내내 같은 회전이다. 실험 코드의 `slerp`가 내적이 음수일 때 부호를 뒤집는 이유다.
5. $$R(\omega \times R^\top v) = (R\omega) \times v$$를 쓰면 첫 항등식이 나온다. adjoint 블록은 $$T\xi^\wedge T^{-1}$$의 회전 블록 $$R[\theta]_\times R^\top$$과 병진 블록 $$R\rho - R[\theta]_\times R^\top t = R\rho + [t]_\times R\theta$$에서 읽는다. 순서를 (회전, 병진)으로 바꾸면 $$[t]_\times R$$ 블록이 왼쪽 아래로 간다.
7. $$J^{\text{euler}}_i = J_i E$$이므로 $$H_{\text{euler}} = E^\top H_{\text{SO(3)}} E$$다. $$E$$의 최소 특잇값이 $$\cos\theta$$ 정도로 줄어들어 조건수에는 그 제곱이 들어간다. 감쇠는 거의 특이한 방향의 갱신을 줄여 발산을 막지만, 그 방향의 해가 정해지지 않는다는 사실 자체는 바꾸지 못한다.

## 더 읽을거리

읽는 순서는 다음을 추천한다.

1. Solà, Deray, Atchuthan, [A micro Lie theory for state estimation in robotics](https://arxiv.org/abs/1812.01537). II장을 먼저 읽고, 부록의 SO(3)와 SE(3) 공식 모음은 구현할 때 옆에 둔다. 공식 구현은 [manif](https://github.com/artivis/manif)에서 확인할 수 있다.
2. Solà, [Quaternion kinematics for the error-state Kalman filter](https://arxiv.org/abs/1711.02508). 3장의 규약 비교는 논문을 읽기 전에 한 번, 구현하다 막힐 때 또 한 번 읽게 된다. 7장 상태 추정과 직접 이어진다.
3. Blanco-Claraco, [A tutorial on SE(3) transformation parameterizations and on-manifold optimization](https://arxiv.org/abs/2103.15980). 표현 사이 변환 자코비안이 필요할 때 사전처럼 쓴다.
4. Lynch, Park, Modern Robotics, 3장(강체 운동). 교재 공개 PDF와 강의 영상이 [공식 페이지](https://hades.mech.northwestern.edu/index.php/Modern_Robotics)에 있다. 다음 장의 PoE 공식이 이 교재 표기를 따른다.
5. Barfoot, State Estimation for Robotics, 행렬 리 군 장. 추정 관점의 더 엄밀한 전개가 필요할 때 읽는다.
6. Lynch, Park, Modern Robotics, 3장의 트위스트와 렌치 절. 이 장의 트위스트·렌치 절을 (회전, 병진) 순서로 다시 전개한다. 점 집합 정합의 SVD 해는 K. S. Arun, T. S. Huang, S. D. Blostein, "Least-Squares Fitting of Two 3-D Point Sets", IEEE TPAMI, 1987과 S. Umeyama, "Least-Squares Estimation of Transformation Parameters Between Two Point Patterns", IEEE TPAMI, 1991에서 원문 유도를 볼 수 있다.
7. 실무 문서: [ROS REP 103](https://www.ros.org/reps/rep-0103.html), [REP 105](https://www.ros.org/reps/rep-0105.html), [SciPy Rotation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.spatial.transform.Rotation.html).

다음 장 [관절 각도에서 손끝 위치로](/blog/robotics-03-forward-kinematics/)에서는 이 장의 동차변환과 Exp를 관절마다 곱해 로봇 팔의 손끝 위치를 계산한다.
