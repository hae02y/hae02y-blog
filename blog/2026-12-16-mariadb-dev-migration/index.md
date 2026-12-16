---
slug: mariadb-dev-migration
title: "MariaDB 11.4에서 11.8로 — 개발 DB를 옮기며 놓치기 쉬웠던 것들"
description: "MariaDB 11.4.9에서 11.8.10으로 개발 데이터를 이관하며 겪은 dialect 불일치, 스냅샷 이후의 데이터 차이, 쓰기 동결과 전환 검증을 정리한다. ERROR 1020과 재시도 경계도 함께 살펴본다."
authors: [haeyoung]
tags: [MariaDB, Database, Migration, Spring Boot, Transactions, Kubernetes]
---

개발 환경을 새로 옮기면서 `MariaDB 11.4.9`의 데이터를 `11.8.10`으로 이관했다. 덤프를 복원하고 API가 켜진 뒤에도 끝나지 않았다. **데이터가 일치하는 시점과 애플리케이션이 그 데이터를 실제로 사용하는 시점이 달랐기 때문**이다.

이번 글은 `pg dev` 이관에서 실제로 겪은 문제와 전환 기준을 정리한다. 내부 주소와 계정은 생략했고, 아래 SQL과 설정은 설명을 위해 재구성한 예제다. 당시 작업 명령을 그대로 붙인 실행 기록이나, 이 글을 쓰며 새로 수행한 DB 실험은 아니다.

## 먼저, 어떤 업그레이드를 했는가

| 구분 | 이번 작업의 실제 범위 |
| --- | --- |
| 기존 개발 원본 | VM에서 사용하던 MariaDB 11.4.9 |
| 이관 대상 | k3s 안에 별도 배치한 MariaDB 11.8.10과 전용 PVC |
| 데이터 이동 | 논리 덤프를 새 서버에 복원하고, 최종 변경분을 대조·병합 |
| 앱 전환 | 연결할 스키마·계정·Secret을 맞춘 뒤 실제 실행 중인 연결 확인 |
| 최종 개발 DB 이름 | 이관용 스키마에서 한 번 더 복원·검증한 `pg_dev` |
| 운영 DB | 이번 개발 이관과 별도. 개발 검증을 운영 업그레이드 완료로 보지 않음 |

즉, 같은 데이터 디렉터리 위에서 패키지만 교체한 작업은 아니었다. 기존 서버를 남기고 **새 서버에 복원한 뒤 쓰기 담당을 넘기는 방식**이었다.

상황을 복잡하게 만든 것은 새 개발 환경이 처음에는 별도 `MySQL`을 사용했다는 점이다. 먼저 그 환경이 가진 데이터를 MariaDB로 옮겼고, 이후 기존 개발 원본의 전체 데이터를 기준으로 전환했다. 따라서 중간에 다음 세 가지를 구분해야 했다.

- 기존 개발 환경에서 계속 바뀌는 **원본**
- 원본을 복원했지만 아직 앱에 연결하지 않은 **준비본**
- 새 개발 API가 실제로 사용하고 있는 **연결된 DB**

셋 모두 테이블 이름이 같다고 같은 상태는 아니다. 준비본에 데이터가 있어도 API가 다른 스키마를 보고 있으면 사용자에게는 보이지 않는다.

## 복원은 먼저 하고, 쓰기 전환은 나중에 했다

![원본 확인, 격리 복원, 최종 쓰기 동결과 대조, 새 앱 활성화, 구 환경 보존 순서의 개발 DB 전환](./cutover-steps.png)

*단계 사이의 간격은 소요 시간을 뜻하지 않는다. 주황색 단계에서 양쪽 쓰기를 멈추고 최종 상태를 맞췄다.*

첫 복원에서는 일관성 있는 논리 덤프를 SSH 스트림으로 전달했다. 로컬 작업 디렉터리에 원문 덤프를 남기지 않았다. 원본과 복원본의 테이블은 각각 87개였고, 컬럼·인덱스·제약조건과 트리거 본문을 대조했다.

이때 원본 서비스의 쓰기는 계속되고 있었다. 한 토큰 테이블의 행 수가 원본과 복원본에서 1개 달랐지만, 서로 다른 시점에 집계한 값만으로 복원 누락이라고 결론 내리지 않았다. 해당 1행 차이의 원인은 그 단계에서 확정하지 않았다.

```bash
# 격리된 리허설용 예제. 접속 정보는 권한을 제한한 옵션 파일로 전달한다.
# source/target 파일에는 서로 다른 서버의 접속 설정이 들어간다.
# --defaults-extra-file은 첫 번째 옵션으로 둔다.
set -o pipefail

mariadb-dump --defaults-extra-file=/secure/source.cnf \
  --single-transaction --quick --hex-blob \
  --routines --events --triggers app_source \
  | mariadb --defaults-extra-file=/secure/target.cnf app_candidate
```

이 예제는 미리 만든 대상 스키마를 가정한다. `--databases`를 붙이지 않아 원본 DB를 선택하는 `USE` 구문을 피하지만, 뷰·루틴·트리거 안의 **스키마 이름을 포함한 참조**까지 자동으로 바꿔 주지는 않는다. 대상 서버는 접근을 제한하고 이벤트 스케줄러와 외부 발송을 비활성화한 상태로 준비해야 한다. 복원 실패로 일부 DDL·데이터만 들어갔다면 그 스키마를 검증 완료본으로 취급하지 않는다.

`--single-transaction`은 `InnoDB` 같은 트랜잭션 엔진의 일관된 읽기에 유용하다. 하지만 덤프 이후의 쓰기를 따라가는 복제 기능은 아니다. 비트랜잭션 테이블과 덤프 중 DDL도 별도로 통제해야 한다. [MariaDB의 mariadb-dump 문서](https://mariadb.com/docs/server/clients-and-utilities/backup-restore-and-import-clients/mariadb-dump)

이 방식은 새 환경에서 구조와 앱 동작을 먼저 검증하고, 마지막 동기화 시간을 따로 확보할 수 있을 때 적합하다. 지속적인 변경을 자동 추적해야 하는 규모라면 복제나 변경 데이터 캡처까지 포함해 전환 방식을 다시 설계해야 한다.

## 첫 번째 문제: DB는 복원됐지만 Hibernate가 기동을 막았다

```yaml
# MariaDB 후보 환경에만 적용하는 설정 예제
spring:
  datasource:
    url: ${DB_URL} # jdbc:mariadb://.../app_candidate
    driver-class-name: org.mariadb.jdbc.Driver
  jpa:
    properties:
      hibernate:
        dialect: org.hibernate.dialect.MariaDBDialect
    hibernate:
      ddl-auto: validate
  sql:
    init:
      mode: never
```

최초 후보 기동에서는 MariaDB에 접속하면서 MySQL dialect를 사용해 스키마 검증에 실패했다. 후보 프로필에 `MariaDBDialect`를 지정한 뒤 기동과 준비 상태, 약관 조회를 확인했다. 위 예제는 MariaDB JDBC 드라이버가 의존성에 포함돼 있다는 전제다.

여기서 `ddl-auto=update`로 바꿔 기동부터 통과시키면 원본과 대조하려던 스키마가 앱 시작 과정에서 바뀔 수 있다. 이번에는 `validate`를 유지하고 실제 DB와 앱 설정을 맞추는 방향으로 처리했다.

연결 호환성은 드라이버 하나로 끝나지 않는다. JDBC URL, dialect, 문자 타입과 시간 정밀도, 초기 데이터 주입 설정을 함께 봐야 한다. 복원본에 기존 관리자가 있는데 초기 관리자 생성기가 다시 실행되는 문제도 별도 검토 대상이었다. 실제 이관 준비에서는 고정 이메일의 시험용 관리자를 초기 생성하던 설정을 제거했다.

트리거 역시 본문만 같으면 끝나는 객체가 아니다. 복원 당시 두 트리거의 `DEFINER`를 대상 환경의 계정으로 매핑했다. 실행 주체와 그 계정의 권한도 검증해야 한다는 뜻이지, 모든 환경에서 특정 관리자 계정으로 치환하라는 권고는 아니다.

## 두 번째 문제: 한 번 맞았던 데이터가 다시 달라졌다

복원 직후 87개 테이블의 확장 체크섬이 모두 일치한 준비본이 있었다. 이후 원본 쓰기가 계속되는 동안 다시 비교하자 82개만 일치했다. 차이가 난 다섯 테이블을 기본 키와 컬럼 값으로 좁혀 비교하니 다음 상태가 확인됐다.

| 당시 대조한 차이 | 확인 결과 |
| --- | ---: |
| 원본에만 존재하는 행 | 5개 |
| 준비본에만 존재하는 행 | 0개 |
| 같은 키지만 값이 다른 행 | 10개 |

이 수치는 **당시 서로 다른 DB에서 읽은 비교 결과**다. 전환 순간의 영구적인 최종값이 아니다. 원본에 있던 컬럼 두 개가 준비본에는 없는 시점도 있어 데이터뿐 아니라 DDL 변경도 다시 반영해야 했다.

```sql
-- 두 환경에서 각각 실행해 구조를 비교하는 예제
SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE,
       IS_NULLABLE, COLUMN_DEFAULT, DATETIME_PRECISION,
       CHARACTER_SET_NAME, COLLATION_NAME, EXTRA
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
ORDER BY TABLE_NAME, ORDINAL_POSITION;

-- 구조·저장 형식이 비교 가능한 테이블의 추가 신호
CHECKSUM TABLE app_candidate.example_record EXTENDED;
```

`CHECKSUM TABLE`은 차이가 나는 테이블을 좁히는 데 썼다. 다만 버전과 행 저장 형식의 차이가 체크섬에 영향을 줄 수 있고, 체크섬 자체도 충돌 가능성이 있다. 엔진을 넘는 비교에서 불일치를 곧바로 데이터 손실로 읽거나, 일치만으로 모든 의미가 같다고 단정하면 안 된다. [MariaDB CHECKSUM TABLE](https://mariadb.com/docs/server/reference/sql-statements/table-statements/checksum-table)

MySQL에서 MariaDB로 옮긴 중간 단계에서는 `DATETIME(6)`의 정밀도를 맞추고 `BIT` 값을 숫자로 정규화한 뒤 원본 행·컬럼을 비교했다. 같은 값이 드라이버에서는 `bytes`, 정수, 날짜 객체 등으로 다르게 표현될 수 있기 때문이다.

비교기는 다음 조건도 가져야 한다.

1. **기본 키로 행을 대응시킨다.** 키가 같아도 업무 식별자가 다르면 충돌로 분리한다.
2. **타입별로 정규화한다.** `NULL`, 빈 문자열, 소수 정밀도와 시간의 소수부를 구별한다.
3. **기본 키 없는 테이블은 중복 개수까지 비교한다.** 집합으로 바꾸면 중복 행이 사라진다.
4. **구조와 다음 자동 증가 값도 확인한다.** 현재 행이 같아도 다음 INSERT가 같은 조건에서 실행되는지는 별개다.
5. **대조 시점과 쓰기 상태를 기록한다.** DB마다 만든 읽기 스냅샷은 두 서버의 시간을 하나로 묶지 않는다.

실제로 공개 개발본의 관리자와 준비본의 관리자가 같은 기본 키를 가지면서 다른 계정인 경우가 있었다. 그 키만 보고 덮어쓰거나 권한을 승계할 수 없었다. 데이터 병합은 행 수 맞추기보다 어떤 행을 같은 대상으로 볼 것인지 정하는 작업에 가까웠다.

## 세 번째 문제: readiness 200이 올바른 DB 연결을 보장하지 않았다

```sql
-- 앱이 사용하는 연결에서 확인해야 한다.
SELECT VERSION() AS server_version,
       DATABASE() AS current_schema,
       CURRENT_USER() AS effective_account,
       @@hostname AS server_host,
       @@port AS server_port;
```

관리자 노트북에서 목표 DB에 접속할 수 있다는 것과 배포된 앱이 그 DB를 사용한다는 것은 다르다. 준비본 전체를 맞춘 시점에도 공개 API는 이전 공개 스키마를 보고 있었다. 준비 상태는 200이었지만 기대한 원본 데이터는 그 연결에 없었다.

전환 설정에서는 **스키마·접속 계정·비밀번호 Secret을 한 묶음으로 선택**하도록 했다. 배포 후에는 실행 중인 Pod 설정과 DB에 실제로 열린 앱 세션을 대조했다. SQL 결과에 담기는 내부 호스트와 계정 정보는 외부 응답이나 공개 로그에 노출하지 않는다.

검증도 한 층씩 나눴다.

| 층 | 확인할 내용 |
| --- | --- |
| 데이터 | 선택한 스키마에 기대한 업무 데이터와 구조가 있는가 |
| 런타임 | 실행 중인 앱의 실제 연결이 그 스키마·계정을 사용하는가 |
| API | 준비 상태뿐 아니라 약관·주요 조회와 합성 데이터의 쓰기·롤백이 동작하는가 |
| 인증 | 비인증 요청이 거절되고, 기존 인증 설정을 새 런타임에서 읽을 수 있는가 |
| 외부 경로 | 기존 호스트명의 TLS, 앱 링크와 콜백, Admin 프록시가 이어지는가 |

실제 전환 과정에서는 구 WAS를 정지한 뒤 기존 Admin 프록시가 이전 포트에 의존해 502를 반환했다. 개발 Admin의 백엔드 목적지를 정식 HTTPS API 주소로 바꾸고 다시 확인했다. DB 이관이 성공해도 그 DB를 사용하는 서비스 경로가 남아 있다는 사례였다.

## ERROR 1020은 별도의 호환성 점검이었다

```sql
SELECT VERSION();
SHOW SESSION VARIABLES LIKE 'tx_isolation';
SHOW SESSION VARIABLES LIKE 'transaction_isolation';
SHOW SESSION VARIABLES LIKE 'innodb_snapshot_isolation';
```

버전 숫자만 적는 대신 **실제 연결의 격리 수준과 스냅샷 설정**을 남겨야 한다. 격리 수준 변수 이름은 버전에 따라 확인하고, 커넥션 풀이 세션 설정을 바꾸는지도 살펴본다.

공식 변수 문서는 `innodb_snapshot_isolation`이 현재 읽기 뷰와 충돌하는 레코드의 잠금 획득을 감지하면 트랜잭션을 롤백한다고 설명한다. 기본값도 11.6.2부터 `ON`으로 바뀌었다. 따라서 11.4와 11.8을 기본 설정으로 비교한다면 이 차이를 확인해야 한다. `BEGIN`만 실행했다고 읽기 뷰가 이미 생긴 것은 아니다. [innodb_snapshot_isolation](https://mariadb.com/docs/server/server-usage/storage-engines/innodb/innodb-system-variables#innodb_snapshot_isolation)

동작을 이해하기 위한 **두 세션의 점검 시나리오**는 다음과 같다. 이번 글에서 아래 예제를 실행한 결과를 제시하는 것은 아니다. 격리된 테스트 DB에서 사용할 수 있는 최소 예제다.

```sql
-- 준비 세션: 테스트 전용 DB에서 한 번 실행
CREATE TABLE snapshot_demo (
    id BIGINT PRIMARY KEY,
    value INT NOT NULL
) ENGINE=InnoDB;
INSERT INTO snapshot_demo VALUES (1, 10);
```

```sql
-- 세션 A
SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ;
SET SESSION innodb_snapshot_isolation = ON;
START TRANSACTION;
SELECT value FROM snapshot_demo WHERE id = 1;
-- 여기서 기다린다. 아래 세션 B가 커밋한 뒤 다음 UPDATE를 실행한다.
```

```sql
-- 세션 B
START TRANSACTION;
UPDATE snapshot_demo SET value = 20 WHERE id = 1;
COMMIT;
```

```sql
-- 세션 A에서 이어 실행
UPDATE snapshot_demo SET value = 30 WHERE id = 1;
-- ERROR 1020 발생 여부와 트랜잭션 종료 상태를 확인한다.
ROLLBACK;
```

`11.4 → 11.8` 가이드도 `REPEATABLE READ`를 사용하는 동시 수정·삭제에서 추가적인 `ERROR 1020`이 발생할 수 있음을 경고한다. 정확한 패치 버전과 실행 순서로 확인할 항목이다. [MariaDB 11.4 → 11.8 업그레이드 가이드](https://mariadb.com/docs/server/server-management/install-and-upgrade-mariadb/upgrading/mariadb-community-server-upgrade-paths/upgrading-from-mariadb-11-4-to-mariadb-11-8)

**이번 개발 이관 기록에서 ERROR 1020 장애를 실제로 겪고 해결했다는 근거는 확인되지 않았다.** 앞서 설명한 준비본의 데이터 차이와 이 오류도 다른 문제다. 하나는 복원 이후 두 DB 사이에 생긴 변경 차이고, 다른 하나는 한 DB 안에서 트랜잭션이 감지하는 충돌이다.

### 재시도는 UPDATE 한 줄이 아니라 업무 트랜잭션 단위로

```text
최대 시도 횟수 안에서 반복:
    새 트랜잭션을 시작한다
    현재 값을 다시 읽고 업무 조건을 다시 판단한다
    변경을 적용하고 커밋한다

    실패하면:
        트랜잭션을 정리한다
        재시도 대상으로 정한 오류인지 확인한다
        횟수가 남았다면 짧은 지연 후 새 트랜잭션으로 돌아간다
        그 외에는 실패를 호출자에게 전달한다
```

이것은 적용을 검토할 때의 의사코드다. 이관 당시 모든 업무에 이런 재시도를 구현했다는 뜻은 아니다.

트랜잭션이 롤백됐다면 앞서 읽은 값과 계산 결과도 새 시도에서 다시 판단해야 한다. `Spring`에서는 재시도 반복문 바깥의 트랜잭션과 안쪽 업무 메서드의 경계를 검토한다. 이미 rollback-only인 트랜잭션 안에서 예외만 잡고 같은 쿼리를 반복하는 방식은 피한다. `TransactionTemplate`이나 별도 프록시 빈 등으로 **각 시도가 실제로 새 트랜잭션을 얻는지** 확인해야 한다. [Spring 프로그램 방식 트랜잭션 관리](https://docs.spring.io/spring-framework/reference/data-access/transaction/programmatic.html)

모든 예외를 무조건 재시도해서도 안 된다. 드라이버 오류 코드와 예외 원인 체인을 확인해 충돌과 업무 오류를 구분하고, 횟수·총 소요 시간을 제한해야 한다. DB 밖으로 이미 보낸 결제·알림은 롤백되지 않으므로 멱등 키나 발송 작업의 분리도 함께 설계한다.

## 최종 전환에서 가장 중요했던 것은 쓰기 담당이었다

최종 개발 도메인 전환에서는 양쪽 쓰기를 동결하고 쓰기 주체가 0인 상태를 확인한 뒤 변경분을 병합했다. 준비본에서 병합·롤백·재병합을 먼저 확인했고, 실제 전환에서는 87개 전체 테이블 대조를 통과했다.

전환 과정에서 사용한 상태는 다음처럼 읽을 수 있다.

| 상태 | 기존 앱 | 새 앱 | 다음 상태로 가는 조건 |
| --- | --- | --- | --- |
| 리허설 | 기존 원본에 쓰기 | 격리된 복원본 검증 | 구조·데이터·앱 호환성 확인 |
| 최종 동기화 | 쓰기 중지 | 쓰기 중지 | 마지막 변경분 병합과 전체 대조 |
| 활성화 | 중지 유지 | 새 DB에 쓰기 | 실제 연결·기능·라우팅 확인 |
| 보존 | 자동 재시작 차단, DB 읽기 전용 | 유일한 쓰기·예약 작업 담당 | 복구 준비와 잔여 의존 경로 확인 |

Pod 수만 줄이는 것으로 끝내지 않았다. GitOps가 앱을 다시 띄우지 않도록 선언 상태를 맞추고, 기존 VM을 다시 배포하는 워크플로도 중지했다. 구 WAS의 자동 재시작을 차단하고 구 DB의 읽기 전용 설정을 재기동 후에도 유지했다. 읽기 전용 설정만 믿는 대신 실제 업무 연결과 권한을 함께 확인했다.

파일은 별도였다. DB의 파일 메타데이터와 로컬 첨부를 나누어 보고, 최종 동기화에서 상대 경로·크기·내용 해시를 대조했다. 암호화된 데이터와 인증 설정을 읽는 런타임 키도 연결 변경과 함께 확인할 대상이었다.

복원본에는 더 이상 서비스에서 노출하면 안 되는 데이터가 다시 들어올 수 있다. 이번에도 탈퇴 상태와 파기 대상 데이터의 처리를 별도 확인한 뒤 전환했다. DB 복사 완료를 개인정보 파기 완료나 모든 백업의 정리 완료와 같은 뜻으로 쓰지 않았다.

## 되돌리기는 연결 문자열 원복으로 끝나지 않는다

새 DB가 아직 쓰기를 받지 않았다면 기존 환경으로 돌아가는 판단이 비교적 단순하다. 새 DB에 쓰기가 생긴 이후에는 조건이 달라진다.

1. 새 앱의 쓰기와 예약 발송을 멈춘다.
2. 전환 이후 생긴 DB 변경과 파일 변경, 이미 수행된 외부 작업을 확인한다.
3. 기존 환경으로 돌릴 데이터와 충돌 처리 방법을 정한다.
4. 역동기화와 검증을 마친 뒤 한쪽 앱만 다시 쓰게 한다.
5. 그다음 라우팅과 배포 자동화를 복구한다.

실제 절차에서도 기존 원본과 백업을 보존했다. 하지만 **보존돼 있다는 것과 복귀가 검증됐다는 것은 다르다.** 새 DB의 변경분을 버린 채 DNS만 돌리면 이전 요청이 성공했는데 데이터는 사라지는 상황을 만들 수 있다.

12월 9일에는 이관용 스키마를 `pg_dev`로 정리할 때도 API 쓰기를 잠시 멈추고 기존 스키마의 앱 쓰기 권한을 회수했다. 새 이름으로 덤프·복원한 뒤 87개 테이블의 확장 체크섬과 전체 DDL을 대조하고, 앱을 재개해 새 연결을 확인했다. 이름을 바꾸는 작업에서도 쓰기 경계는 같았다.

## 패키지 업그레이드와 Galera에서는 별도 절차를 본다

이번 사례를 같은 데이터 디렉터리의 패키지 교체에 그대로 적용할 수는 없다. 공식 `11.4 → 11.8` 가이드는 백업, 패키지 교체와 옵션 파일 정리, 새 서버 시작 후 `mariadb-upgrade` 실행을 안내한다. `wsrep_load_data_splitting`은 제거된 옵션으로 명시돼 있다. 변경 목록과 실제 설정을 함께 확인해야 한다. [공식 업그레이드 절차](https://mariadb.com/docs/server/server-management/install-and-upgrade-mariadb/upgrading/mariadb-community-server-upgrade-paths/upgrading-from-mariadb-11-4-to-mariadb-11-8)

`mariadb-upgrade`는 시스템 테이블과 업그레이드 호환성을 다루는 도구다. 새 서버에 앱 데이터를 복원한 이번 기록에 그 실행을 했다고 덧붙이지 않았으며, 이 도구가 앱의 데이터 일치나 인증·외부 연동까지 검증해 주는 것도 아니다.

또한 **k3s에서 DB Pod를 돌리는 것과 Galera 클러스터를 구성하는 것은 다르다.** 이번 이관 대상은 전용 PVC를 쓰는 단일 MariaDB였다. Galera라면 노드 간 호환성과 지원되는 버전 경로, 상태 동기화를 포함한 해당 업그레이드 절차를 따라야 한다. 일반 서버 교체 순서를 노드별로 반복하는 것만으로 롤링 업그레이드가 성립하지 않는다. [MariaDB 일반 업그레이드 정보의 Galera 구분](https://mariadb.com/docs/server/server-management/install-and-upgrade-mariadb/upgrading/mariadb-community-server-upgrade-paths/general-upgrade-information)

## 다시 한다면 이 목록부터 확인한다

- [ ] 원본·복원본·실제 앱 연결 DB를 각각 식별했는가?
- [ ] 버전, 세션 격리 수준, `innodb_snapshot_isolation`과 옵션 파일을 확인했는가?
- [ ] JDBC 드라이버·dialect를 맞추고 `validate`로 기동했는가?
- [ ] 구조·트리거 실행 주체·타입 정밀도·행 값·자동 증가 값을 대조했는가?
- [ ] 최종 비교 전에 양쪽 앱, 예약 작업, 자동 배포의 쓰기를 통제했는가?
- [ ] 앱이 새 DB에 실제로 연결됐고 기대한 업무 응답을 내는가?
- [ ] 인증·암호화 키·파일·콜백·Admin 프록시도 전환됐는가?
- [ ] 전환 후 쓰기가 생긴 경우의 복귀 절차와 변경분 대조 방법이 있는가?

이번 작업에서 남은 기준은 단순하다. 복원 성공, 앱 기동 성공, 데이터 일치, 쓰기 전환 완료를 각각 확인한다. 버전을 올렸다는 한 문장으로 묶기에는 서로 다른 실패 지점이 있었다.
