"""
문제 4. Streamlit 채용공고 대시보드 (Branch_Streamlit)

실행 방법
    pip install -r requirements.txt
    streamlit run streamlit_app.py

기능
    1) [채용공고 수집] 버튼 → 사람인 → 잡코리아 순서로 '데이터분석' 검색 1페이지 수집 → 하나의 DataFrame으로 통합
    2) 수집 출처(사이트)별 공고 수 막대그래프
    3) 키워드 필터: 화면에서 입력한 키워드가 공고 제목에 포함된 공고만 표시 (결과 없으면 안내 문구)
    4) 회사명 정렬: 회사명 기준 오름차순 정렬
    * 사이트가 자동화 접근을 차단한 경우, 화면에서 '제공된 표본 CSV(sample_data/)'를 입력으로 선택할 수 있음
"""
import re
from urllib.parse import quote

import requests
import pandas as pd
import streamlit as st
from bs4 import BeautifulSoup

# ── 설정값 (컬럼명은 코드에 직접 쓰지 않고 변수로 관리) ──────────────────────
SEARCH_KEYWORD = '데이터분석'          # 수집 검색어 (문제 3과 동일)
COLUMNS = ['site', 'company', 'title', 'location', 'career']
SITE_COL = 'site'                     # 출처(사이트) 컬럼
TITLE_COL = 'title'                   # 키워드 필터 대상 컬럼
SORT_COL = 'company'                  # 정렬 기준 컬럼 (회사명)
SAMPLE_FILES = ['sample_data/sample_saramin.csv', 'sample_data/sample_jobkorea.csv']

HEADERS = {
    'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                   '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'),
    'Accept-Language': 'ko-KR,ko;q=0.9',
}
REGION = re.compile(r'((?:서울|경기|인천|부산|대구|광주|대전|울산|세종|강원|충북|충남|전북|전남|경북|경남|제주)(?:\s?[가-힣]+(?:시|구|군))?|전국|재택근무|해외)')
CAREER = re.compile(r'(신입\s?[·/]\s?경력|경력무관|신입|경력\s?\d+\s?(?:~\s?\d+\s?)?년\s?↑?|경력)')


def _text(tag):
    return tag.get_text(' ', strip=True) if tag is not None else ''


# ── 사람인 수집 (Code_Saramin.ipynb와 동일한 로직) ─────────────────────────
def crawl_saramin(keyword, page=1):
    """사람인에서 keyword 검색 결과 채용공고 1페이지를 수집해 DataFrame으로 반환"""
    url = ('https://www.saramin.co.kr/zf_user/search/recruit'
           f'?searchType=search&searchword={quote(keyword)}&recruitPage={page}')
    try:
        res = requests.get(url, headers={**HEADERS, 'Referer': 'https://www.saramin.co.kr/'}, timeout=10)
    except Exception as e:
        st.warning(f'사람인 요청 실패: {e}')
        return pd.DataFrame(columns=COLUMNS)
    if res.status_code != 200:
        st.warning(f'사람인 응답 코드 {res.status_code}: 자동화 접근이 차단되었을 수 있습니다.')
        return pd.DataFrame(columns=COLUMNS)

    soup = BeautifulSoup(res.text, 'html.parser')
    rows = []
    for item in soup.select('div.item_recruit'):
        title_a = item.select_one('.job_tit a') or item.select_one('h2 a')
        corp = item.select_one('.area_corp .corp_name a') or item.select_one('.corp_name')
        conds = [_text(s) for s in item.select('.job_condition > span')]
        if title_a is None:
            continue
        title = (title_a.get('title') or _text(title_a)).strip()
        cond_text = ' '.join(conds)
        location = conds[0] if conds else ''
        if not REGION.search(location):
            m = REGION.search(cond_text)
            location = m.group(1) if m else ''
        career = conds[1] if len(conds) > 1 else ''
        if not CAREER.search(career):
            m = CAREER.search(cond_text)
            career = m.group(1) if m else career
        rows.append({'site': 'Saramin', 'company': _text(corp), 'title': title,
                     'location': location, 'career': career})

    df = pd.DataFrame(rows, columns=COLUMNS)
    if df.empty:
        st.warning('사람인에서 수집된 공고가 없습니다 (차단 또는 페이지 구조 변경 가능성).')
    return df

# ── 잡코리아 수집 (Code_Jobkorea.ipynb와 동일한 로직) ─────────────────────
def _from_text(pattern, text):
    m = pattern.search(text or '')
    return m.group(1).strip() if m else ''


def _parse_cards(soup):
    """구형 목록 마크업 (li.list-post / article.list-item)"""
    rows = []
    for item in soup.select('div.list-default li.list-post, article.list-item'):
        title_a = (item.select_one('a.title') or item.select_one('.information-title a')
                   or item.select_one('a[href*="GI_Read"]'))
        corp = (item.select_one('a.name') or item.select_one('.corp-name-link')
                or item.select_one('.list-section-corp a'))
        if title_a is None:
            continue
        info = _text(item)
        loc = _text(item.select_one('span.loc')) or _from_text(REGION, info)
        exp = _text(item.select_one('span.exp')) or _from_text(CAREER, info)
        rows.append({'site': 'JobKorea', 'company': _text(corp),
                     'title': (title_a.get('title') or _text(title_a)).strip(),
                     'location': loc, 'career': exp})
    return rows


def _parse_links(soup):
    """신형 마크업: 공고 상세 링크(GI_Read)를 기준으로 카드 단위를 찾아 추출"""
    rows, seen = [], set()
    for a in soup.select('a[href*="GI_Read"]'):
        href = a.get('href', '').split('?')[0]
        title = (a.get('title') or _text(a)).strip()
        if href in seen or len(title) < 4:
            continue
        # 공고 1건만 포함하는 가장 바깥 컨테이너까지 올라감
        box, node = a, a
        for _ in range(8):
            parent = node.parent
            if parent is None:
                break
            hrefs = {x.get('href', '').split('?')[0] for x in parent.select('a[href*="GI_Read"]')}
            if len(hrefs) > 1:
                break
            node = box = parent
        seen.add(href)
        # 회사명: 같은 공고 링크 중 제목이 아닌 링크의 텍스트 → 없으면 로고 이미지 alt
        same = [x for x in box.select('a[href*="GI_Read"]') if x.get('href', '').split('?')[0] == href]
        names = [_text(x) for x in same if _text(x) and _text(x) != title]
        company = min(names, key=len) if names else ''
        if not company:
            logo = box.select_one('img[alt]')
            company = logo['alt'].replace('로고', '').strip() if logo else ''
        info = _text(box).replace(title, ' ')   # 제목 속 '신입' 등이 경력으로 잡히지 않도록 제목 제외
        rows.append({'site': 'JobKorea', 'company': company, 'title': title,
                     'location': _from_text(REGION, info), 'career': _from_text(CAREER, info)})
    return rows


def crawl_jobkorea(keyword, page=1):
    """잡코리아에서 keyword 검색 결과 채용공고 1페이지를 수집해 DataFrame으로 반환"""
    url = f'https://www.jobkorea.co.kr/Search/?stext={quote(keyword)}&tabType=recruit&Page_No={page}'
    try:
        res = requests.get(url, headers={**HEADERS, 'Referer': 'https://www.jobkorea.co.kr/'}, timeout=10)
    except Exception as e:
        st.warning(f'잡코리아 요청 실패: {e}')
        return pd.DataFrame(columns=COLUMNS)
    if res.status_code != 200:
        st.warning(f'잡코리아 응답 코드 {res.status_code}: 자동화 접근이 차단되었을 수 있습니다.')
        return pd.DataFrame(columns=COLUMNS)

    soup = BeautifulSoup(res.text, 'html.parser')
    rows = _parse_cards(soup) or _parse_links(soup)
    df = pd.DataFrame(rows, columns=COLUMNS)
    if df.empty:
        st.warning('잡코리아에서 수집된 공고가 없습니다 (차단 또는 페이지 구조 변경 가능성).')
    return df


# ── 데이터 준비 ─────────────────────────────────────────────────────────
def collect_all(keyword):
    """사람인 → 잡코리아 순서로 방문해 수집한 결과를 하나의 DataFrame으로 통합"""
    frames = []
    with st.status('채용공고 수집 중…', expanded=True) as status:
        st.write('① 사람인 수집 중…')
        df_s = crawl_saramin(keyword)
        st.write(f'사람인 {len(df_s)}건')
        st.write('② 잡코리아 수집 중…')
        df_j = crawl_jobkorea(keyword)
        st.write(f'잡코리아 {len(df_j)}건')
        frames = [df_s, df_j]
        status.update(label='수집 완료', state='complete')
    return pd.concat(frames, ignore_index=True)[COLUMNS]


def load_samples():
    """자동화 접근이 차단된 경우: 과제에서 제공된 표본 CSV를 입력으로 사용"""
    return pd.concat([pd.read_csv(p) for p in SAMPLE_FILES], ignore_index=True)[COLUMNS]


# ── 화면 ────────────────────────────────────────────────────────────────
st.set_page_config(page_title='채용공고 대시보드', layout='wide')
st.title('채용공고 대시보드: 사람인 · 잡코리아')
st.caption(f"검색어 '{SEARCH_KEYWORD}' · 각 사이트 검색 결과 1페이지")

source = st.radio('데이터 입력', ['실시간 수집 (사람인 → 잡코리아)', '제공된 표본 CSV (sample_data/, 수집 차단 시)'],
                  horizontal=True)
if st.button('채용공고 수집', type='primary'):
    if source.startswith('실시간'):
        st.session_state['jobs'] = collect_all(SEARCH_KEYWORD)
        st.session_state['source'] = '실시간 수집'
    else:
        st.session_state['jobs'] = load_samples()
        st.session_state['source'] = '표본 CSV'

if 'jobs' not in st.session_state:
    st.info('[채용공고 수집] 버튼을 눌러 데이터를 불러오세요.')
    st.stop()

jobs = st.session_state['jobs']   # 화면이 다시 그려져도 수집 결과 유지

# 1) 통합 결과
st.subheader(f"통합 결과 ({st.session_state['source']}) · 총 {len(jobs)}건")
st.dataframe(jobs, width='stretch', hide_index=True)

# 2) 수집 출처(사이트)별 공고 수
st.subheader('수집 출처(사이트)별 공고 수')
site_counts = jobs[SITE_COL].value_counts().rename_axis(SITE_COL).reset_index(name='공고 수')
col_chart, col_table = st.columns([3, 1])
with col_chart:
    st.bar_chart(site_counts, x=SITE_COL, y='공고 수')
with col_table:
    st.dataframe(site_counts, hide_index=True)

# 3) 키워드 필터 + 회사명 정렬
st.subheader('키워드 필터 · 회사명 정렬')
c1, c2 = st.columns([3, 1])
with c1:
    keyword = st.text_input('공고 제목에 포함될 키워드', placeholder='예: 신입, 인턴, 마케팅')
with c2:
    sort_on = st.checkbox(f'회사명({SORT_COL}) 오름차순 정렬')

view = jobs
if keyword.strip():
    view = view[view[TITLE_COL].astype(str).str.contains(keyword.strip(), case=False, regex=False, na=False)]
if sort_on:
       # (주)·㈜·주식회사 같은 법인 표기를 빼고 실제 회사명 기준으로 정렬
    view = view.sort_values(SORT_COL, ascending=True, kind='stable',
                            key=lambda s: s.astype(str).str.replace(r'\(주\)|㈜|주식회사|\(유\)|\s', '', regex=True))

label = f"키워드 '{keyword.strip()}'" if keyword.strip() else '키워드 없음(전체)'
label += ' · 회사명 오름차순' if sort_on else ''
if view.empty:
    st.warning(f"{label}: 조건에 맞는 공고가 없습니다.")
else:
    st.write(f'{label} · {len(view)}건')
    st.dataframe(view, width='stretch', hide_index=True)
