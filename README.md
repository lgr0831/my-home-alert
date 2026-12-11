# my-home-alert · 공고 레이더

LH·GH·마이홈·청약홈(공공지원 민간임대)의 청년 임대 공고를 1시간마다 확인해서,
새 공고가 뜨면 **아이폰 웹 푸시 + 이메일**로 알려 주는 개인용 웹앱입니다.
서버 없이 GitHub Actions(수집)와 GitHub Pages(화면)만 써서 **운영비 0원**입니다.

## 어떻게 동작하나

| 언제 | 무엇을 |
|---|---|
| 매시간 | 4개 소스 수집 → 같은 공고는 하나로 합침 → 등급 분류 |
| 새 1등급 공고 | **즉시** 푸시 + 메일 (수원·용인·화성·성남·오산·의왕, 전국 청년 공고) |
| 새 2등급 공고 | 다음 날 **아침 6:30 요약**에 포함 (그 밖의 경기 청년 공고) |
| 아침 6:30 | 오늘 마감 / 내일 마감 / 내일 접수 시작 / 새 경기 공고 요약 |
| 소스 3회 연속 실패 | **수집 실패 알림** (조용히 놓치는 일 방지) |

3등급(신혼·고령자 등 청년 대상이 아닌 것)과 4등급(서울 등 관심 밖, 토지·상가)은 알림 없이 웹에서만 볼 수 있습니다.
지역·키워드는 `config.yml`에서 바꿉니다.

웹 화면에서는 공고마다 **판정 카드**(나이·무주택·소득 비율·지역 연고)가 붙습니다.
판정에 쓰는 내 조건은 설정 화면에서 입력하며 **그 기기에만 저장**되고 GitHub에는 올라가지 않습니다.

---

## 설치 (약 30분)

### 1. 저장소 만들기
1. GitHub에서 **public** 저장소 `youth-housing-radar`를 만들고 이 폴더 내용을 그대로 올립니다.
   (public이어야 Pages와 Actions가 무료입니다. 인증키·구독 정보는 시크릿에 들어가므로 공개되지 않습니다.)
2. `config.yml`의 `site_url`, `docs/config.js`의 `REPO`를 내 GitHub 아이디로 바꿉니다.

### 2. 공공데이터포털 활용신청 확인
인증키 하나로 되지만 **서비스마다 활용신청이 따로** 필요합니다.
- 한국토지주택공사_분양임대공고문 조회 서비스 (15058530)
- 국토교통부_마이홈포털 공공주택 모집공고 조회 서비스 (15108420)
- 한국부동산원_청약홈 분양정보 조회 서비스 (공공지원 민간임대용) — 안 쓸 거면 `config.yml`에서 `applyhome: false`

### 3. 웹 푸시 키 만들기
```bash
pip install cryptography
python scripts/gen_vapid.py
```
- PUBLIC 값 → `docs/config.js`의 `VAPID_PUBLIC_KEY`
- PRIVATE 값 → 4번의 시크릿 `VAPID_PRIVATE_KEY`

### 4. GitHub 시크릿 등록
저장소 **Settings → Secrets and variables → Actions → New repository secret**

| 이름 | 값 |
|---|---|
| `DATA_GO_KR_KEY` | 공공데이터포털 인증키 (Decoding 키 권장, Encoding 키도 동작) |
| `VAPID_PRIVATE_KEY` | 3번의 PRIVATE 값 |
| `VAPID_SUBJECT` | `mailto:내메일@gmail.com` |
| `SMTP_USER` | 보내는 Gmail 주소 |
| `SMTP_PASSWORD` | Gmail **앱 비밀번호** (구글 계정 → 보안 → 2단계 인증 → 앱 비밀번호) |
| `MAIL_TO` | 받을 메일 주소 (비우면 SMTP_USER로) |
| `PUSH_SUBSCRIPTIONS` | 6번에서 복사한 값 (나중에 등록) |

### 5. GitHub Pages 켜기
**Settings → Pages → Source: Deploy from a branch → main / `docs`** 선택.
잠시 후 `https://내아이디.github.io/youth-housing-radar/` 로 열립니다.

### 6. 아이폰에서 알림 켜기 (iOS 16.4 이상)
1. 사파리로 위 주소 열기 → **공유 → 홈 화면에 추가**
2. 홈 화면의 **공고레이더 아이콘**으로 열기 (사파리 탭에서는 알림을 켤 수 없습니다)
3. 설정 → **이 기기에서 알림 켜기** → 허용
4. 나온 텍스트를 복사해 시크릿 `PUSH_SUBSCRIPTIONS`에 저장

### 7. 첫 실행
**Actions → radar → Run workflow**
- `test-notify` 로 한 번 실행 → 아이폰 푸시와 메일이 둘 다 오는지 확인
- `run` 으로 실행 → 첫 실행은 기준점만 잡고, "진행 중인 공고 N건" 메일을 보냅니다. 그 다음부터 새 공고만 알립니다.

---

## 해외 IP 차단 시: 국내 실행기로 전환

GitHub Actions 기본 서버는 미국에 있습니다. 공공데이터포털·GH가 해외 접속을 막으면
**수집 실패 알림**이 오고, 웹 상단에도 경고가 뜹니다. 그때는 국내 서버를 실행기로 붙입니다(코드 수정 없음).

1. **Oracle Cloud Always Free** 가입 시 홈 리전을 **춘천(ap-chuncheon-1) 또는 서울(ap-seoul-1)** 로 선택
   (홈 리전은 나중에 못 바꿉니다). VM.Standard.E2.1.Micro(AMD, 항상 무료) Ubuntu 인스턴스 생성.
2. 저장소 **Settings → Actions → Runners → New self-hosted runner → Linux** 안내대로 VM에서 설치하고,
   `sudo ./svc.sh install && sudo ./svc.sh start` 로 상시 실행.
3. VM에 `sudo apt install -y python3 python3-venv git` 
4. 저장소 **Settings → Secrets and variables → Actions → Variables** 에 `RUNNER` = `self-hosted` 추가.

이 워크플로는 pull request로는 실행되지 않으므로 public 저장소에 self-hosted 실행기를 붙여도
남이 코드를 돌릴 수 없습니다. 그래도 저장소 설정에서 **외부 기여자 워크플로 승인 필요**를 켜 두세요.

이미 국내에 프록시가 있다면 대신 시크릿 `RADAR_PROXY` (`http://host:port`)만 넣어도 됩니다.

---

## 직접 확인 · 개발

```bash
pip install -r requirements.txt
python tests/test_radar.py                     # 오프라인 테스트
python tests/make_fixtures.py                  # 가짜 공고 데이터
python -m radar.main run --dry-run --fixtures tests/fixtures/day1   # 알림 대신 출력
DATA_GO_KR_KEY=... python -m radar.main run --dry-run               # 실제 수집 (국내 PC에서)
python -m http.server -d docs 8000             # 화면 미리보기
```

## 알아둘 점
- **GH 크롤러**는 공식 API가 없어 목록 표를 읽습니다. GH가 화면을 바꾸면 한 건도 못 읽게 되고, 그때 수집 실패 알림이 옵니다. 주소는 `config.yml`의 `gh.list_urls`에서 고칩니다.
- **LH 목록**에는 접수 시작일이 없어서, 같은 공고가 마이홈에도 있으면 거기서 일정을 채웁니다.
- 마이홈·청약홈 API 응답 필드명은 공개 문서가 부족해 여러 후보 이름을 받도록 만들었습니다. 첫 실제 실행 뒤 웹에서 날짜가 비어 있는 공고가 많으면 Actions 로그를 확인해 주세요.
- GitHub 예약 실행은 몇 분~수십 분 늦을 수 있습니다. 아침 요약이 늦게 오는 경우가 있습니다.
- 판정 카드는 참고용입니다. 소득 기준(행복주택 1인 120%, 국민임대 1인 90% 등)은 공고마다 다르니 최종 자격은 공고문으로 확인하세요.
- 데이터 출처: 공공데이터포털(LH, 국토교통부, 한국부동산원), GH 청약센터.
