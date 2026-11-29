# 글꼴 라이선스 전수 점검 (font_audit.md)

- 점검 대상: `쇼츠제작` v2 개인용 폴더의 `글꼴/` 13종
- 점검일: 2026-11-28
- 점검 방법: ① 각 글꼴 파일의 이름표(name table)에서 저작권(ID 0)·라이선스(ID 13)·라이선스 주소(ID 14)를 직접 읽고, ② OS/2 `fsType`(임베딩 허용 범위)을 확인하고, ③ 원작자·공식 배포처의 라이선스 안내와 대조했다.
- 결론: **11종 동봉 / 2종 제외**. 판매용 패키지 `글꼴/` 에는 재배포가 확실한 11종만 넣었고, 제외한 2종은 프로그램의 [무료 글꼴 더 받기] 창에서 원작자 공식 페이지로 안내한다.

## 1. 동봉한 글꼴 (11종)

| # | 파일 | 글꼴 이름 | 라이선스 | 파일에 기록된 저작권 | fsType | 판정 |
|---|------|-----------|----------|----------------------|--------|------|
| 1 | BMJUA_ttf.ttf | BM JUA (배민 주아) | SIL OFL 1.1 | WOOWA BROTHERS Corporation, RFN "BM JUA" | 8 (편집 임베딩) | ✅ 동봉 |
| 2 | IBM플렉스산스KR_볼드.ttf | IBM Plex Sans KR Bold | SIL OFL 1.1 | IBM Corp. 2018 | 0 (제한 없음) | ✅ 동봉 |
| 3 | SUIT_엑스트라볼드.ttf | SUIT ExtraBold | SIL OFL 1.1 | Sun, 2022 | 4 (미리보기·인쇄 임베딩) | ✅ 동봉 |
| 4 | 개구_볼드.ttf | Gaegu Bold | SIL OFL 1.1 | The Gaegu Project Authors, 2018 | 0 | ✅ 동봉 |
| 5 | 검은고딕_BlackHanSans.ttf | Black Han Sans | SIL OFL 1.1 | The Black Han Sans Project Authors, 2015 | 0 | ✅ 동봉 |
| 6 | 구기_Gugi.ttf | Gugi | SIL OFL 1.1 | TAE System & Typefaces, 2017 | 0 | ✅ 동봉 |
| 7 | 나눔고딕_엑스트라볼드.ttf | NanumGothic ExtraBold | SIL OFL 1.1 | NHN Corporation, 2011 (Sandoll 제작) | 0 | ✅ 동봉 |
| 8 | 도현_DoHyeon.ttf | Do Hyeon (도현) | SIL OFL 1.1 | The Do Hyeon Project Authors, 2018 | 0 | ✅ 동봉 |
| 9 | 동글_볼드.ttf | Dongle Bold | SIL OFL 1.1 | The Dongle Project Authors, 2021 | 0 | ✅ 동봉 |
| 10 | 베이글팻원_BagelFatOne.ttf | Bagel Fat One | SIL OFL 1.1 | The Bagel Fat Project Authors, 2022 | 0 | ✅ 동봉 |
| 11 | 프리텐다드_엑스트라볼드.otf | Pretendard ExtraBold | SIL OFL 1.1 | Kil Hyung-jin, 2023 | 0 | ✅ 동봉 |

### 왜 이 11종은 안전한가
- **SIL OFL 1.1** 은 "Original or Modified Versions of the Font Software may be bundled, redistributed and/or sold with any software" 라고 정해, **다른 소프트웨어와 묶어 파는 것을 명시적으로 허락**한다. 조건은 ① 저작권 표시와 라이선스 전문을 함께 넣을 것, ② 글꼴만 따로 팔지 않을 것, ③ 예약 글꼴 이름(RFN)이 있는 글꼴을 고쳐 배포할 때 그 이름을 쓰지 않을 것 — 이 세 가지다.
- 이 패키지는 ①·②·③ 을 모두 지켰다: `글꼴/LICENSE_글꼴.txt`(글꼴별 저작권 표시) + `글꼴/OFL-1.1.txt`(전문) 동봉, 글꼴 단독 판매 없음, **글꼴 파일을 고치지 않고 그대로** 넣었으므로 RFN 문제 없음.
- **배민 주아·도현**: 브리프에서는 "재배포 제한 우려"로 예시되었으나, 실제 파일에는 `SIL Open Font License, Version 1.1` 이 박혀 있고(IBM Plex 와 같은 문구), 우아한형제들 공식 안내도 "**본 저작권 안내와 라이선스 전문을 포함해서 다른 소프트웨어와 번들하거나 재배포 또는 판매가 가능합니다. 단, 글꼴 자체를 유료로 판매하는 것은 금지**" 라고 밝히고 있다. 즉 **프로그램과 함께 파는 것은 허락되고, 글꼴만 따로 파는 것만 금지**된다. 두 조건을 모두 지켰으므로 동봉했다(주아는 기본 제목 글꼴이라 빼면 기본 프리셋이 깨지는 문제도 있다). 출처: 우아한형제들 폰트 라이선스 전문(www.woowahan.com/fonts → 라이선스), 한국저작권위원회 공유마당 등록정보("OFL 조건에 따라 해당 폰트를 그대로 판매하지 않는 한 자유롭게 이용 가능").
- **fsType 4·8 (SUIT, 배민 주아)**: `fsType` 은 "문서·전자책에 글꼴을 심을 때"의 허용 범위다. **글꼴 파일을 소프트웨어와 함께 배포하는 것**과는 무관하고, 두 글꼴의 실제 라이선스는 OFL 1.1 이다. (영상에 글자를 그려 넣는 것은 임베딩이 아니라 래스터화라 애초에 제한 대상이 아니다.)
- **나눔고딕**: 파일 안 라이선스 칸에는 회사명만 있고 OFL 문구가 없지만, 네이버(한글한글아름답게)와 Google Fonts 모두 OFL 1.1 로 배포한다. OFL 전문을 함께 넣었으므로 조건을 만족한다.

## 2. 제외한 글꼴 (2종)

| 파일 | 글꼴 | 왜 뺐나 | 구매자가 받는 곳 |
|------|------|---------|------------------|
| 지마켓산스_볼드.ttf | Gmarket Sans Bold | 원작자(지마켓) 라이선스 자체는 OFL 1.1 로 재배포를 허락하지만, **이 파일은 woff 를 FontForge 로 ttf 변환한 것이라 저작권·라이선스 기록이 전부 지워져 있다**(name table 에 ID 0·13·14 없음, 제작 정보는 "FontForge 2.0 : GmarketSansBold : 24-1-2020" 뿐). OFL 은 "복사본마다 저작권 표시와 라이선스를 포함"할 것을 요구하는데, 이 파일에는 붙일 저작권 표시가 없고, 변환 과정에서 무엇이 바뀌었는지도 확인할 수 없어 **그대로 배포하면 조건을 지켰다고 말할 수 없다**. | https://corp.gmarket.com/fonts/ |
| 마포꽃섬.ttf | Mapo Flower Island | 파일에 저작권·라이선스 정보가 **전혀 없다**(name table 에 ID 0·13·14 없음, FontForge 변환본). 마포구 배포 조건 중 재배포·소프트웨어 번들 허용 여부가 확인되지 않아 불명확으로 처리. | https://www.mapo.go.kr/site/main/content/font |

프로그램 창의 **[제목 모양] → [무료 글꼴 더 받기]** 에서 위 공식 페이지로 바로 갈 수 있게 했고, 받은 파일을 `글꼴` 폴더에 넣으면 목록에 바로 나온다.

## 3. 동봉 판정 기준 (다시 확인할 때)

1. 파일 안에 `SIL Open Font License` 문구가 있는가 → 있으면 OFL 1.1 (배포 가능).
2. 없으면 원작자 공식 라이선스가 "소프트웨어와 번들·재배포 허용"을 명시하는가 → 명시하면 동봉 가능, 애매하면 제외.
3. 파일이 woff→ttf 등으로 **변환되어 저작권 표시가 사라진 것**은 제외(변환본 여부는 name table ID 3 의 "FontForge" 흔적으로 확인).
4. 동봉한 글꼴은 `LICENSE_글꼴.txt` + `OFL-1.1.txt` 를 반드시 함께 넣는다(파일을 추가·교체하면 이 문서도 갱신).

## 4. 글꼴 외 저작물

- 프로그램 코드·UI·사용법·프리셋·`배경/가이드_1080x1920.png` 는 제작자(장주영) 본인 저작물로, 판매 패키지에 포함한다.
- 폰트를 프로그램에 넣지 않고 구매자가 직접 받게 한 2종은 이 패키지에 파일이 없으므로 저작권 문제가 없다.
- 오픈소스 소프트웨어 고지는 `THIRD_PARTY_LICENSES.txt` 참고.
