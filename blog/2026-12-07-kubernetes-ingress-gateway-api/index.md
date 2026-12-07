---
slug: kubernetes-ingress-gateway-api
title: "Ingress와 Gateway API, 같은 요청을 누가 어떻게 보낼까?"
description: "api-dev.example.com을 pg-api:8080으로 연결하는 Ingress와 HTTPRoute를 비교한다. Traefik과 Kong이 두 분류에 들어가는 이유와 라우팅이 실패했을 때 확인할 상태를 짚는다."
authors: [haeyoung]
tags: [Kubernetes, Ingress, Gateway API, Traefik, Networking]
---

브라우저가 `http://api-dev.example.com/orders`를 열었다. 클러스터 안에서 주문 요청을 받을 곳은 `pg-api` 서비스의 `8080` 포트다. 서비스를 만들면 Pod가 바뀌어도 목적지를 같은 이름으로 부를 수 있다. 그러면 **외부에서 들어온 요청의 호스트와 경로를 보고 그 서비스를 고르는 규칙**은 어디에 쓸까?

## Ingress와 Gateway는 각각 무엇인가

**Ingress(인그레스)**는 클러스터 밖에서 들어오는 HTTP·HTTPS 요청을 내부 서비스에 연결하는 규칙을 적는 Kubernetes 리소스다. 이 예제의 규칙을 말로 읽으면 “호스트가 `api-dev.example.com`이고 경로가 `/`로 시작하면 `pg-api:8080`으로 보낸다”가 된다. **Ingress 컨트롤러**는 이 규칙을 읽어 실제 프록시나 로드밸런서에 반영하는 소프트웨어다. Ingress를 YAML로 만들어도 그것을 처리할 컨트롤러가 있어야 요청을 받을 수 있다. [Kubernetes의 Ingress 설명](https://kubernetes.io/docs/concepts/services-networking/ingress/)

네트워크에서 **게이트웨이**는 트래픽이 한 네트워크에서 다른 네트워크로 넘어가는 지점을 뜻한다. Kubernetes에서 **Gateway API**는 이런 진입점과 라우팅을 설정하는 여러 리소스의 모음이고, **`Gateway`**는 그중 진입점 하나를 정의하는 리소스다. 예를 들어 `edge`라는 Gateway에 “80번 포트에서 HTTP 요청을 받는다”는 **리스너**를 둔다. **`HTTPRoute`**에는 “그 리스너에 붙어서 이 호스트와 경로에 맞는 요청을 `pg-api:8080`으로 보낸다”는 규칙을 둔다. **`GatewayClass`**는 그 Gateway를 어떤 구현이 담당하는지 연결한다. 실제 요청은 구현이 준비하거나 구성한 프록시 또는 로드밸런서가 처리한다. [Kubernetes의 Gateway API 설명](https://kubernetes.io/docs/concepts/services-networking/gateway/)

## 같은 서비스에 호스트를 하나 더 연결한다면

`api-dev.example.com`으로만 받던 주문 요청을 `api-test.example.com`으로도 받아 보자. 두 이름 모두 같은 진입점 주소를 가리키고, 서비스와 경로는 그대로라는 조건이다.

| 바꾸는 일 | Ingress | Gateway API |
| --- | --- | --- |
| 새 호스트를 같은 백엔드로 보낸다 | Ingress의 `spec.rules`에 새 호스트와 `pg-api:8080` 백엔드를 한 쌍으로 추가한다. | 리스너가 새 호스트를 이미 허용한다면 HTTPRoute의 `hostnames`에 추가한다. 같은 `backendRefs`를 쓴다. |
| 진입점에서 받을 호스트를 제한한다 | Ingress의 `rules[].host`로 해당 규칙이 매칭할 호스트를 정한다. 공용 프록시 자체의 수신 설정은 컨트롤러 구현을 따른다. | Gateway 리스너의 `hostname`과 HTTPRoute의 `hostnames`가 겹쳐야 한다. 리스너와 경로 규칙을 따로 관리할 수 있다. |
| 여러 팀이 한 진입점을 쓴다 | 각 팀이 Ingress를 만들고, 공용 주소 공유와 충돌 처리 방식을 컨트롤러 설정에서 확인한다. | 플랫폼 팀은 Gateway와 연결을 허용할 네임스페이스를 관리하고, 앱 팀은 그 범위에서 HTTPRoute를 관리할 수 있다. |

**이 글의 YAML에서는 HTTPRoute에 새 이름만 추가하면 절반만 바뀐다.** 아래 `edge` 리스너는 `api-dev.example.com`만 받도록 고정돼 있기 때문이다. 두 이름만 정확히 허용하려면 운영자가 같은 Gateway에 `api-test.example.com`용 리스너를 하나 더 만들고, 앱 팀은 Route의 `parentRefs`에 새 리스너를, `hostnames`에 새 호스트를 추가할 수 있다. 두 호스트에 같은 서비스가 응답해도, **누가 어떤 설정을 바꿀 수 있는지**가 이 지점에서 달라진다.

## 제품 이름만으로는 컨트롤러를 구분할 수 없다

“Envoy Gateway도 인그레스 컨트롤러인가?” 외부 요청을 Kubernetes Service로 보내는 제품을 한 표에 모으면 자연스럽게 나오는 질문이다. 같은 일을 할 수 있다는 것과 같은 Kubernetes 리소스를 읽는다는 것은 서로 다른 이야기다.

예를 들어 `api-dev.example.com/orders` 요청을 `pg-api:8080`으로 보내고 싶다고 하자. 이 규칙을 **Ingress로 쓰고 Traefik이 읽어 적용하면**, 이 구성에서 Traefik의 역할은 Ingress 컨트롤러다. **HTTPRoute로 쓰고 Traefik의 Gateway API 프로바이더가 적용하면**, 같은 제품이 Gateway API 컨트롤러 역할을 한다. 두 설정을 나란히 놓고 요청 한 건을 따라가 보자.

| 이 구성에서의 역할 | 라우팅 의도를 표현하는 Kubernetes 리소스 | 구현 예 |
| --- | --- | --- |
| Ingress 컨트롤러 | `Ingress`의 호스트·경로·백엔드. `IngressClass`로 담당 구현을 선택 | Traefik의 Kubernetes Ingress 프로바이더, Kong Ingress Controller(KIC) |
| Gateway API 컨트롤러 | `GatewayClass`로 구현을 선택하고 `Gateway`의 리스너에 `HTTPRoute`를 연결 | Envoy Gateway, NGINX Gateway Fabric, GKE Gateway 컨트롤러. Traefik과 Kong도 Gateway API 지원 |

Traefik은 라우팅 설정을 어디서 읽는지 프로바이더로 구분한다. Kong은 이름에 *Ingress Controller*가 들어가지만 `HTTPRoute`도 읽어 Kong Gateway 설정으로 변환한다. 따라서 설치할 때에는 사용할 API의 지원 버전과 프로바이더 설정, Gateway 인프라를 누가 준비하는지까지 확인해야 한다. [Traefik Ingress 프로바이더](https://doc.traefik.io/traefik/reference/install-configuration/providers/kubernetes/kubernetes-ingress/) · [Traefik Gateway API](https://doc.traefik.io/traefik/reference/routing-configuration/kubernetes/gateway-api/) · [Kong Ingress Controller와 배포 방식](https://developer.konghq.com/kubernetes-ingress-controller/)

**설정이 흐르는 길과 요청이 흐르는 길**도 구분할 필요가 있다. 컨트롤러는 Kubernetes API에서 원하는 상태를 읽어 프록시나 로드밸런서를 구성한다. 브라우저의 HTTP 요청을 받아 호스트와 경로를 매칭하는 쪽은 그 프록시나 로드밸런서다. GKE Gateway 컨트롤러의 경우 Gateway API 객체를 보고 Google Cloud Load Balancing 리소스를 조정한다. Envoy Gateway와 NGINX Gateway Fabric은 각각 Envoy와 NGINX를 사용한다. [GKE Gateway](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/gateway-api) · [Envoy Gateway](https://gateway.envoyproxy.io/) · [NGINX Gateway Fabric](https://docs.nginx.com/nginx-gateway-fabric/)

## Ingress 한 개에 호스트와 백엔드 적기

두 예제의 조건은 같다. `demo` 네임스페이스에 `pg-api`라는 Service가 있고, Service의 `spec.ports[].port`가 `8080`이다. 요청은 평문 HTTP로 받으며 호스트가 일치하면 `/` 아래 경로를 그대로 넘긴다. 실제 도메인 대신 문서용 `example.com`을 사용했다.

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: pg-api
  namespace: demo
spec:
  ingressClassName: traefik
  rules:
    - host: api-dev.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: pg-api
                port:
                  number: 8080
```

`GET /orders`에 `Host: api-dev.example.com`이 들어오면 호스트와 경로가 모두 맞는다. 이때 `backend.service.port.number`에 쓰는 값은 **Service가 제공하는 포트**다. 예를 들어 Service가 `port: 8080`을 Pod의 `targetPort: 3000`에 연결한다면 위 YAML에는 여전히 `8080`을 적는다.

`ingressClassName: traefik`은 클러스터에 준비된 IngressClass의 이름이다. `kubectl get ingressclass traefik -o yaml`로 그 객체의 `spec.controller`를 확인할 수 있다. 이 클래스를 처리할 컨트롤러와 외부에서 닿을 진입점도 준비되어야 한다. Kubernetes에서 Ingress API는 기능이 동결됐고 새 기능은 Gateway API에서 개발하지만, 기존 Ingress는 계속 사용할 수 있다. [Kubernetes Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/) · [Service 포트와 백엔드 연결](/blog/kubernetes-service-types/)

## Gateway와 HTTPRoute로 같은 규칙 나누기

이번에는 플랫폼 운영자가 HTTP를 받을 `edge` Gateway를 준비하고, 앱 담당자가 `pg-api`의 HTTPRoute를 작성한다고 하자. 둘을 연결하는 필드는 Route 쪽에 있다.

![HTTPRoute pg-api의 parentRefs는 edge Gateway의 http 리스너를, backendRefs는 pg-api Service의 8080 포트를 가리킨다.](./route-refs.webp)

*두 화살표는 HTTPRoute에 저장된 참조다. 왼쪽은 규칙을 설치할 위치, 오른쪽은 일치한 요청의 목적지다.*

```yaml
apiVersion: gateway.networking.k8s.io/v1
kind: Gateway
metadata:
  name: edge
  namespace: demo
spec:
  gatewayClassName: traefik
  listeners:
    - name: http
      protocol: HTTP
      port: 80
      hostname: api-dev.example.com
      allowedRoutes:
        namespaces:
          from: Same
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: pg-api
  namespace: demo
spec:
  parentRefs:
    - name: edge
      sectionName: http
  hostnames:
    - api-dev.example.com
  rules:
    - matches:
        - path:
            type: PathPrefix
            value: /
      backendRefs:
        - name: pg-api
          port: 8080
```

여기서 `gatewayClassName: traefik`은 **GatewayClass**를 찾는다. 앞 예제의 IngressClass와 이름이 같아도 별개의 객체다. Gateway API CRD, 해당 클래스를 담당하는 컨트롤러, 구현이 수용할 수 있는 포트의 리스너가 전제다. 예를 들어 Traefik을 쓸 때는 설치된 entryPoint의 포트와 Gateway 리스너 포트가 맞는지도 확인한다.

HTTPRoute의 `parentRefs[].name`은 Gateway 이름 `edge`를, `sectionName`은 리스너 이름 `http`를 고른다. 리스너의 `allowedRoutes`는 같은 네임스페이스에서 오는 Route만 허용한다. 반대편의 `backendRefs`는 같은 네임스페이스의 Service `pg-api`와 포트 `8080`을 가리킨다. 그래서 이 구성에서도 같은 호스트의 `GET /orders`가 같은 백엔드로 전달된다. [Gateway API의 HTTPRoute 명세](https://gateway-api.sigs.k8s.io/reference/api-spec/main/spec/)

이 분리는 팀 경계에서 쓸모가 있다. 예를 들어 Gateway를 `infra`에 두고 Route를 `demo`에 두려면, Route가 부모의 네임스페이스를 명시하고 리스너도 `demo`의 연결을 허용해야 한다. **Route가 다른 네임스페이스의 Service를 참조**하는 일은 별도의 권한 경계다. 이때는 백엔드 네임스페이스의 소유자가 `ReferenceGrant`로 참조를 허용해야 한다. 리스너에서 Route 연결을 허용하는 것만으로 다른 팀의 Service까지 공개되지는 않는다. [Gateway API 참조 규칙](https://gateway-api.sigs.k8s.io/reference/api-spec/main/spec/)

## 요청이 도착하지 않을 때 확인할 세 경계

YAML을 저장한 뒤에는 **누가 규칙을 맡았는지**, **그 규칙을 적용할 수 있는지**, **백엔드가 실제로 응답하는지**를 차례로 본다. 아래는 예제 환경에서 사용할 조회 명령이다.

```sh
kubectl get ingressclass traefik -o yaml
kubectl -n demo describe ingress pg-api
kubectl get gatewayclass traefik -o yaml
kubectl -n demo get gateway edge -o yaml
kubectl -n demo get httproute pg-api -o yaml
kubectl -n demo get service pg-api -o yaml
kubectl -n demo get endpointslice -l kubernetes.io/service-name=pg-api -o yaml
```

| 관찰한 상태 | 다음 확인 |
| --- | --- |
| Ingress를 만들었는데 진입점에서 규칙을 찾지 못한다 | IngressClass의 `spec.controller`, 컨트롤러가 감시하는 네임스페이스, 실제 요청의 Host와 경로를 대조한다. |
| HTTPRoute가 붙지 않는다 | `status.parents`에서 대상 Gateway의 항목을 고른다. `Accepted=False`이면 `reason`과 `message`를 읽고 리스너 이름·호스트 교집합·허용 네임스페이스를 확인한다. 부모 항목 자체가 비어 있으면 클래스와 컨트롤러부터 확인한다. |
| HTTPRoute의 `ResolvedRefs=False` 또는 응답 실패 | 먼저 Service 이름·포트·참조 권한을 확인한다. `ResolvedRefs=True`여도 EndpointSlice에 준비된 주소가 있는지, 앱이 대상 포트에서 듣는지 따로 확인한다. |

상태를 읽을 때는 `observedGeneration`과 현재 객체의 `metadata.generation`도 대조한다. 이전 설정에 대한 성공 상태를 보고 있을 수 있다. Gateway의 `Programmed=True`는 컨트롤러가 설정을 데이터 평면에 반영했다는 신호다. 앱 응답은 별도로 확인한다. 아래 명령은 테스트 진입점의 IPv4 주소를 `ENTRY_IP`에 넣었을 때 DNS 변경 없이 같은 호스트와 경로로 요청한다. 받은 상태 코드와 응답 본문을 앱의 기대값에 대조하면 된다. [Gateway API 상태 조건](https://gateway-api.sigs.k8s.io/geps/gep-1364/)

```sh
curl -i --resolve "api-dev.example.com:80:${ENTRY_IP}" \
  http://api-dev.example.com/orders
```

## 기존 Ingress에서 옮긴다면

1. **기존 규칙을 펼쳐 놓는다.** 호스트·경로·Service 포트 외에 TLS 인증서, 경로 재작성, 인증, 시간 제한처럼 annotation에 담겨 있는 동작도 적는다. 위 두 예제에서 같게 만든 범위는 평문 HTTP의 호스트·경로·백엔드다.
2. **새 진입점에서 먼저 비교한다.** 별도 테스트 주소에 같은 Host와 경로를 보내 정상 요청과 일치하지 않는 요청의 응답을 모두 비교한다. HTTPS를 사용한다면 인증서와 SNI도 확인한다. 같은 프록시에서 같은 호스트의 두 규칙을 동시에 활성화하면 어느 규칙이 응답했는지 구분하기 어렵다.
3. **확인한 뒤 트래픽을 전환한다.** 이전 진입점과 설정을 복구에 사용할 수 있게 유지하고 오류율과 백엔드 응답을 살핀다. DNS로 전환했다면 되돌릴 때도 캐시 TTL이 영향을 준다.

글에 실은 YAML은 본문에서 추출해 `kubectl kustomize`로 렌더링했다. 렌더링된 세 객체에서 호스트, 경로, Service 이름과 포트를 대조했고, HTTPRoute의 부모와 리스너 이름도 확인했다. 실제 컨트롤러에서 요청을 보내는 단계는 위의 `curl`로 자신의 진입점에서 검증할 수 있다.

“우리 클러스터 앞에 무엇이 있나?”에 답하려면 제품명 다음에 한 문장을 더 붙이면 된다. **어떤 리소스에 규칙을 썼고, 어떤 컨트롤러가 그 규칙을 어디에 반영하는가?** 이 두 가지를 알면 호스트를 바꿀 때 열어야 할 파일과, 요청이 끊겼을 때 처음 볼 상태가 함께 정해진다.
