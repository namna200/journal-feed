# Journal Feed — 관심 저널 새 논문 페이지

Demography, JMF, ASR, JHSB의 새 논문을 매일 자동으로 모아서 보여주는 개인 페이지입니다.

- 저널 메뉴(전체 / 저널별)와 검색
- 제목·초록 한글/영어 전환 (자동 번역)
- 초록 펼쳐보기, 원문(DOI) 링크
- 매일 한국시간 오전 6시 자동 업데이트 (GitHub Actions)

## 저널을 바꾸고 싶을 때

`journals.json`의 `journals` 목록을 수정합니다. `key`(영문 소문자, 중복 없이), 표시 이름(`short`), 전체 이름(`name`), 저널의 ISSN(인쇄판·온라인판)을 적으면 됩니다. 탭은 자동으로 만들어집니다.

## 알아두면 좋은 점

- 처음에는 최근 120일 논문을 가져옵니다 (`initial_days`). 이후에는 새 논문이 누적됩니다.
- 출판사에 따라 초록이 제공되지 않는 논문이 있습니다. 이 경우 원문 링크로 확인하세요.
- 번역은 무료 Google 번역(deep-translator)을 씁니다. 학술 용어가 어색할 수 있습니다.
- 원문 링크는 출판사 페이지로 연결됩니다. 학교 밖에서는 고려대 도서관(library.korea.ac.kr)을 통해 접속하세요.
- 논문 정보는 OpenAlex(부족한 초록은 Crossref)에서 가져옵니다. 수집이 실패하면 Actions 탭의 로그를 확인하세요. 오류가 계속되면 저장소 Settings → Secrets and variables → Actions → Variables에 `CONTACT_EMAIL`(본인 이메일)을 등록해 보세요.
