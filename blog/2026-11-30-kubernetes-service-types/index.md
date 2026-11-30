---
slug: kubernetes-service-types
title: "쿠버네티스 Service 타입 비교: ClusterIP, NodePort, LoadBalancer로 접속하는 주소"
description: NKS에서 ALB 헬스 체크를 해결한 경험을 바탕으로, 같은 웹 Pod에 ClusterIP와 NodePort로 접근하는 방법과 LoadBalancer의 백엔드 선택, EndpointSlice 점검 순서를 설명한다.
authors:
  - haeyoung
tags:
  - Kubernetes
  - Networking
  - NKS
---

NKS에서 ALB Ingress를 구성했을 때, 백엔드 Service를 기본값인 ClusterIP로 두니 ALB의 헬스 체크가 실패했다. 당시에는 Service 타입을 NodePort로 바꿔 해결했다. 이 경험을 다른 클러스터에도 적용하려면 한 가지를 먼저 알아야 한다. **로드밸런서가 어디로 연결을 시도하는가?** 노드의 포트에 연결할 때와 Pod IP로 바로 연결할 때 필요한 Service 설정이 다르다. [당시 NKS 구축 기록](/blog/nks/)

## 세 타입은 어떤 주소를 제공할까

Pod가 교체되면 IP도 바뀔 수 있다. Service에 `selector`를 지정하면 Kubernetes는 같은 네임스페이스에서 라벨이 일치하는 Pod를 찾아 EndpointSlice에 주소와 준비 상태를 반영한다. 클라이언트는 개별 Pod 목록을 저장해 두는 대신, 자신의 위치에서 닿을 수 있는 주소로 연결한다.

| Service 타입 | 클라이언트가 사용하는 주소 | 이 타입을 고르는 상황 |
| --- | --- | --- |
| ClusterIP (기본값) | 클러스터 안에서 `서비스이름:port` 또는 `ClusterIP:port` | 프런트엔드 Pod가 내부 API를 호출한다. |
| NodePort | 노드에 도달할 수 있는 곳에서 `노드IP:nodePort`. 내부에서는 ClusterIP도 쓴다. | 기존 로드밸런서가 노드를 백엔드로 등록하거나 테스트 장비가 노드 주소로 접속한다. |
| LoadBalancer | 컨트롤러가 할당한 IP 또는 DNS 이름과 Service 포트 | 클라우드나 온프레미스의 로드밸런서 구현에 서비스 진입점 관리를 맡긴다. |

NodePort의 기본 할당 범위는 30000~32767이고 클러스터 설정으로 바꿀 수 있다. 같은 Service의 노드 포트 번호는 노드 간에 동일하다. 다만 사설 노드 IP에 접근할 경로가 있는지, 해당 인터페이스가 NodePort를 받는지, 방화벽이 그 포트를 허용하는지는 별개다. ClusterIP 역시 내부용 주소를 제공할 뿐이다. 어떤 Pod가 내부 API를 호출할 수 있는지 제한하려면 클러스터의 NetworkPolicy 지원과 애플리케이션 인증을 함께 살핀다. [Kubernetes Service](https://kubernetes.io/docs/concepts/services-networking/service/) · [NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/)

## 같은 Pod에 다른 주소로 접속하기

테스트 클러스터에서 nginx 한 개를 띄워 보자. 아래 예제에서 nginx가 듣는 포트는 **80**, 클러스터 안에서 클라이언트가 호출할 Service 포트는 **8080**이다. `kubectl config current-context`로 대상 클러스터를 확인하고, 새 네임스페이스에서 시작한다.

```sh
kubectl create namespace svc-lab
kubectl -n svc-lab create deployment web --image=nginx:stable-alpine
kubectl -n svc-lab rollout status deployment/web
kubectl -n svc-lab expose deployment web --port=8080 --target-port=80
kubectl -n svc-lab get svc web
kubectl -n svc-lab get endpointslice -l kubernetes.io/service-name=web -o yaml
```

Service의 `TYPE`은 `ClusterIP`다. EndpointSlice에서 `endpoints[].addresses`는 Pod IP, `ports[].port`는 80인지 확인한다. `conditions.ready`가 참이면 같은 네임스페이스에서 다음 요청을 보내 보자. 성공하면 nginx 기본 페이지의 HTML이 출력된다.

```sh
kubectl -n svc-lab run client --rm -i --restart=Never --image=busybox:1.36 \
  -- wget -qO- http://web:8080/
```

![노드 IP의 30080 포트와 ClusterIP의 8080 포트가 각각 같은 Pod의 80 포트로 연결된다.](./nodeport-paths.png)

*NodePort를 추가해도 기존 ClusterIP 주소를 계속 쓸 수 있다. 화살표는 각 주소로 접속했을 때의 목적지를 나타낸다.*

같은 Service를 아래 선언으로 갱신한다. `app: web`은 앞에서 생성한 Deployment의 Pod 라벨이다. 예제는 그림과 맞추기 위해 `nodePort: 30080`을 지정했다. 이미 사용 중이거나 클러스터의 허용 범위를 벗어나면 그 한 줄을 빼고 다시 적용한다.

```sh
kubectl apply -f - <<'YAML'
apiVersion: v1
kind: Service
metadata:
  name: web
  namespace: svc-lab
spec:
  type: NodePort
  selector:
    app: web
  ports:
    - port: 8080
      targetPort: 80
      nodePort: 30080
YAML
kubectl -n svc-lab get svc web
kubectl get nodes -o wide
```

`PORT(S)`가 `8080:30080/TCP`라면 노드 IP에 접근 가능한 머신에서 `curl http://<노드-IP>:30080/`로 같은 HTML을 확인한다. 자동 할당을 택했다면 콜론 오른쪽에 표시된 번호를 쓴다. 노드가 VM이나 컨테이너 안에서 실행되는 로컬 환경은 호스트의 `localhost`와 네트워크가 다를 수 있다. 이때 `kubectl -n svc-lab port-forward svc/web 18080:8080`으로 페이지가 열려도, 확인한 경로는 kubectl이 선택한 Pod까지의 터널이다. 노드 포트의 도달 여부는 노드 주소로 따로 확인해야 한다.

## 외부 주소를 기다릴 때 확인할 것

LoadBalancer 타입을 선언하면 Kubernetes에 **로드밸런서를 만들어 달라는 요청**이 저장된다. 이를 처리하는 컨트롤러가 주소를 할당하면 Service의 `status.loadBalancer.ingress`에 IP 또는 호스트 이름이 나타난다. 사설 로드밸런서 설정을 사용하면 그 주소 역시 사설망에서 접근한다.

로드밸런서 구현이 있는 테스트 환경에서는 같은 Service로 다음 단계를 확인할 수 있다. 클라우드에서는 이 명령으로 과금되는 리소스가 생성될 수 있다.

```sh
kubectl -n svc-lab patch svc web -p '{"spec":{"type":"LoadBalancer"}}'
kubectl -n svc-lab get svc web -o wide
kubectl -n svc-lab describe svc web
```

기본 구성에서는 노드 포트를 할당할 수 있고, 노드를 백엔드로 쓰는 로드밸런서는 그 포트로 트래픽을 보낸다. Pod로 직접 라우팅하는 구현은 `spec.allocateLoadBalancerNodePorts: false`를 지원하는 구성에서 노드 포트 할당을 생략할 수 있다. 기존 Service에 이미 할당된 포트는 이 필드를 바꿔도 자동 해제되지 않는다. 앞선 NKS 사례를 재현할 때도 먼저 컨트롤러가 등록한 백엔드 주소와 헬스 체크 포트를 확인하는 편이 정확하다. [로드밸런서 노드 포트 할당](https://kubernetes.io/docs/concepts/services-networking/service/#disabling-load-balancer-nodeport-allocation)

`EXTERNAL-IP`가 `<pending>`이면 `describe`의 Events에서 프로비저닝 진행이나 실패 이유를 본다. 클라우드라면 컨트롤러 권한과 할당량을, 온프레미스나 로컬이라면 주소를 할당할 구현과 주소 풀이 있는지 확인한다. 원인이 풀리면 컨트롤러가 다시 조정하므로 같은 Service의 상태를 관찰하면 된다. 실습을 마치면 이 예제에서 만든 `svc-lab` 네임스페이스를 삭제하고 클라우드 쪽 로드밸런서도 정리됐는지 확인한다.

## Ingress와 Headless Service는 언제 쓸까

**한 도메인의 `/api`와 `/`를 서로 다른 앱으로 보내고 싶다면** HTTP 호스트·경로 규칙을 Ingress에 선언할 수 있다. Ingress 컨트롤러가 규칙을 읽어 각 경로를 백엔드 Service와 포트에 연결한다. 예를 들어 `/api` 규칙이 `web:8080`을 가리킬 때 8080은 Service의 `port`다. 실제 트래픽을 ClusterIP, 노드 포트, 개별 Pod 중 어디로 전달하는지는 컨트롤러와 백엔드 설정에 달려 있다. [Kubernetes Ingress](https://kubernetes.io/docs/concepts/services-networking/ingress/)

**클라이언트가 개별 Pod를 찾아야 한다면** selector가 있는 Service에 `clusterIP: None`을 지정할 수 있다. 일반 ClusterIP Service의 DNS 이름이 가상 IP를 가리키는 것과 달리, 이 Headless Service의 DNS 조회는 백엔드 Pod의 주소들을 돌려준다. 어느 주소에 연결하고 연결이 끊기면 언제 다시 조회할지는 클라이언트가 결정한다. 데이터베이스 멤버처럼 각 인스턴스를 구별해야 할 때 유용하다. [Headless Services](https://kubernetes.io/docs/concepts/services-networking/service/#headless-services)

## 연결이 끊긴 지점을 찾는 순서

1. **Pod가 요청을 받을 수 있는가?** `kubectl -n svc-lab get pods -l app=web -o wide`에서 준비 상태와 IP를 확인한다. 앱이 실제로 듣는 포트와 Service의 `targetPort`도 맞춘다.
2. **Service가 그 Pod를 선택했는가?** EndpointSlice가 비어 있으면 selector와 Pod 라벨을 비교한다. 주소는 있지만 `ready: false`라면 준비 상태부터 살핀다.
3. **클러스터 안에서 Service 이름과 포트로 응답하는가?** 테스트 Pod에서 `web:8080`을 호출한다. 이름으로 실패하고 ClusterIP로 성공하면 DNS를 먼저 본다.
4. **외부 클라이언트가 어느 주소까지 도달하는가?** 내부 요청이 성공하면 NodePort는 노드 IP·포트·방화벽을, LoadBalancer는 할당 주소·백엔드 대상·헬스 체크 결과를 확인한다. 외부 주소가 생겼다는 사실과 백엔드가 정상 응답한다는 사실을 각각 확인할 수 있다. [Kubernetes Service 디버깅](https://kubernetes.io/docs/tasks/debug/debug-application/debug-service/)
