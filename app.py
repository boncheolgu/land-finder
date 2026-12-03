import streamlit as st
import pandas as pd
import requests, sqlite3, os, re
from urllib.parse import unquote, quote
from datetime import date
from xml.etree import ElementTree as ET
from pathlib import Path
API='https://apis.data.go.kr/1613000/RTMSDataSvcLandTrade/getRTMSDataSvcLandTrade'
DB=Path(os.getenv('LAND_DB',str(Path(__file__).with_name('land.db'))))
COLS=['지역','주소','지목','용도지역','면적㎡','가격만원','분할가능','URL','메모']
def conn():
    c=sqlite3.connect(DB); c.execute('CREATE TABLE IF NOT EXISTS listings (id INTEGER PRIMARY KEY, region TEXT, address TEXT, kind TEXT, zone TEXT, area REAL, price REAL, split INTEGER, url TEXT, note TEXT)'); return c
def number(v): return float(str(v).replace(',','').strip())
def parse(xml):
    root=ET.fromstring(xml); code=root.findtext('.//resultCode') or root.findtext('.//returnReasonCode')
    if code and code not in ('00','000','0'): raise ValueError('API 오류 코드: '+code)
    rows=[]
    for i in root.findall('.//item'):
        def get(*keys): return next((i.findtext(k).strip() for k in keys if i.findtext(k) and i.findtext(k).strip()),'')
        try: area=number(get('dealArea','거래면적')); price=number(get('dealAmount','거래금액'))
        except ValueError: continue
        if area<=0: continue
        rows.append({'지역':get('umdNm','법정동'),'지번':get('jibun','지번'),'지목':get('landUse','jimok','지목'),'용도지역':get('landUseNm','useDistrict','용도지역'),'면적㎡':area,'가격만원':price,'계약일':f"{get('dealYear','년')}-{get('dealMonth','월').zfill(2)}-{get('dealDay','일').zfill(2)}",'지분':get('shareDealingType','지분거래구분'),'해제':get('cdealType','cdealDay','해제여부','해제사유발생일')})
    return rows,int(root.findtext('.//totalCount') or len(rows))
@st.cache_data(ttl=3600,show_spinner=False)
def fetch(key,code,month):
    rows=[]; page=1
    while True:
        r=requests.get(API,params={'serviceKey':unquote(key),'LAWD_CD':code,'DEAL_YMD':month,'pageNo':page,'numOfRows':1000},timeout=25); r.raise_for_status()
        batch,total=parse(r.content); rows.extend(batch)
        if page*1000>=total: return rows
        if not batch: raise ValueError('페이지 응답이 비어 있습니다')
        page+=1
def metrics(df):
    df=df.copy(); df['면적평']=df['면적㎡']/3.305785; df['평당만원']=df['가격만원']/df['면적평']; return df
def csv_download(df,name): st.download_button('CSV 다운로드',df.to_csv(index=False).encode('utf-8-sig'),name,'text/csv',key=name)
def main():
    st.set_page_config(page_title='Land Finder | 토지 탐색기',layout='wide'); st.title('토지 탐색기'); st.caption('매물 관리 · 실거래가 · 평당가 비교')
    with st.sidebar:
        st.header('검색 조건'); region=st.text_input('지역 키워드','여주'); local=st.text_input('읍면동 키워드',''); budget=st.number_input('최대 매매가 (만원)',min_value=1,value=10000); amin,amax=st.slider('면적 (평)',0,3000,(0,500)); include=st.checkbox('예산 초과 분할 가능 매물 포함',True)
        code=st.text_input('시군구 법정동 코드 (5자리)','41670'); key=st.text_input('공공데이터 API 인증키',value=os.getenv('LAND_API_KEY',''),type='password'); st.markdown('[API 인증키 신청](https://www.data.go.kr/data/15126466/openapi.do)')
    a,b,c=st.tabs(['매물 검색 및 관리','실거래가 조회','가격 비교'])
    with a:
        st.link_button('네이버 부동산 지도 열기','https://fin.land.naver.com/map'); st.link_button('네이버 웹에서 토지 매물 검색','https://search.naver.com/search.naver?query='+quote(f'{region} {local} 토지 매매 분할'))
        st.caption('외부 검색 링크입니다. 네이버 매물 자동 수집은 제공하지 않습니다.')
        with st.expander('네이버 토지 매물 자동 조회 (실험적)'):
            st.warning('비공식 API입니다. 접근 제한 시 중단하며 실시간 호환성은 아직 검증되지 않았습니다.')
            from naver_land import search
            ncode=st.text_input('네이버 법정동 코드 (10자리)', '')
            nlat=st.number_input('검색 중심 위도',33.0,39.0,37.3,format="%.6f")
            nlon=st.number_input('검색 중심 경도',124.0,132.0,127.6,format="%.6f")
            pages=st.slider('최대 페이지',1,5,2)
            if st.button('네이버 매물 조회'):
                st.session_state.pop('naver_rows',None)
                try:
                    st.session_state['naver_rows']=search(ncode,region,nlat,nlon,pages)
                except Exception as e: st.error('조회 실패: '+str(e))
            rows=st.session_state.get('naver_rows',[])
            if rows:
                nd=metrics(pd.DataFrame(rows))
                nd=nd[((nd['가격만원']<=budget)|(include & nd['분할가능'].eq(1))) & nd['면적평'].between(amin,amax)]
                st.dataframe(nd,hide_index=True,column_config={'URL':st.column_config.LinkColumn('원문')})
                csv_download(nd,'naver_listings.csv')
                if st.button('조회된 후보 저장'):
                    with conn() as db:
                        for _,x in nd.iterrows():
                            if not db.execute('SELECT 1 FROM listings WHERE url=?',(x['URL'],)).fetchone():
                                db.execute('INSERT INTO listings(region,address,kind,zone,area,price,split,url,note) VALUES (?,?,?,?,?,?,?,?,?)',tuple(x[k] for k in COLS))
                    st.success('신규 후보 저장 완료')
        with st.expander('매물 직접 등록 / CSV 가져오기'):
            with st.form('add'):
                r=st.text_input('지역',region); addr=st.text_input('주소'); kind=st.text_input('지목'); zone=st.text_input('용도지역'); area=st.number_input('면적 (㎡)',min_value=0.01,value=264.46); price=st.number_input('가격 (만원)',min_value=1.0,value=8000.0); split=st.checkbox('분할매매 명시'); url=st.text_input('원문 URL'); note=st.text_area('메모'); submitted=st.form_submit_button('저장')
                if submitted and addr.strip():
                    with conn() as db: db.execute('INSERT INTO listings(region,address,kind,zone,area,price,split,url,note) VALUES (?,?,?,?,?,?,?,?,?)',(r,addr,kind,zone,area,price,int(split),url,note)); st.success('저장했습니다')
            st.download_button('CSV 양식',pd.DataFrame(columns=COLS).to_csv(index=False).encode('utf-8-sig'),'template.csv')
            upload=st.file_uploader('매물 CSV',type='csv')
            if upload and st.button('CSV 등록'):
                try:
                    data=pd.read_csv(upload).fillna(''); records=[]
                    for _,x in data.iterrows():
                        ar=number(x['면적㎡']); pr=number(x['가격만원'])
                        if not (ar>0 and pr>0): raise ValueError('Invalid area or price')
                        records.append((x['지역'],x['주소'],x['지목'],x['용도지역'],ar,pr,int(str(x['분할가능']).lower() in ['1','true','예','가능','y']),x['URL'],x['메모']))
                    with conn() as db: db.executemany('INSERT INTO listings(region,address,kind,zone,area,price,split,url,note) VALUES (?,?,?,?,?,?,?,?,?)',records)
                    st.success(f'{len(records)}건 등록')
                except Exception: st.error('CSV 양식과 숫자 값을 확인하세요.')
        with conn() as db: df=pd.read_sql_query('SELECT * FROM listings',db)
        df.columns=['ID']+COLS; df=metrics(df); address=(df['지역']+' '+df['주소']).astype(str); match=address.str.contains(region,regex=False)&address.str.contains(local,regex=False); df=df[match & ((df['가격만원']<=budget)|(include & df['분할가능'].eq(1))) & df['면적평'].between(amin,amax)]
        st.session_state['listings']=df; st.dataframe(df,hide_index=True,column_config={'URL':st.column_config.LinkColumn('원문')}); csv_download(df,'listings.csv')
        if not df.empty:
            ids=st.multiselect('삭제할 매물 ID',df.ID.tolist())
            if st.button('선택 삭제',disabled=not ids):
                with conn() as db: db.executemany('DELETE FROM listings WHERE id=?',[(int(i),) for i in ids]); st.rerun()
    with b:
        months=st.slider('최근 조회 개월',1,36,12); exclude=st.checkbox('해제 및 지분거래 제외',True)
        if st.button('실거래가 조회',type='primary'):
            if not key or not re.fullmatch(r'\d{5}',code): st.error('인증키 및 5자리 지역코드를 입력하세요.')
            else:
                rows=[]; errors=[]; now=date.today(); progress=st.progress(0)
                for j in range(months):
                    n=now.year*12+now.month-1-j; m=f'{n//12:04d}{n%12+1:02d}'
                    try: rows.extend(fetch(key,code,m))
                    except Exception as e: errors.append(f'{m}: {type(e).__name__}')
                    progress.progress((j+1)/months)
                st.session_state['trades']=pd.DataFrame(rows); st.session_state['errors']=errors; st.session_state['trade_code']=code
        for e in st.session_state.get('errors',[]): st.warning('조회 실패: '+e)
        t=st.session_state.get('trades',pd.DataFrame()); st.session_state['filtered_trades']=pd.DataFrame()
        if not t.empty:
            st.caption('조회 지역코드: '+st.session_state.get('trade_code','')); t=metrics(t); t=t[t['지역'].str.contains(local,regex=False)&t['면적평'].between(amin,amax)]
            if exclude: t=t[t['해제'].isin(['','N','-']) & t['지분'].isin(['','N','-'])]
            st.session_state['filtered_trades']=t; st.dataframe(t,hide_index=True); csv_download(t,'trades.csv')
            if not t.empty: st.metric('평당가 중앙값 (만원)',f"{t['평당만원'].median():,.1f}"); st.bar_chart(t.groupby('지역')['평당만원'].median())
        else: st.info('조회 결과가 없습니다. 인증키를 입력해 조회하세요.')
    with c:
        t=st.session_state.get('filtered_trades',pd.DataFrame()); d=st.session_state.get('listings',pd.DataFrame())
        if t.empty or d.empty: st.info('매물 등록과 실거래가 조회가 모두 필요합니다.')
        else:
            out=[]
            for _,x in d.iterrows():
                addr=x['지역']+' '+x['주소']; same=t[t['지역'].map(lambda v: bool(v) and v in addr)&t['지목'].eq(x['지목'])&t['용도지역'].eq(x['용도지역'])&t['면적㎡'].between(x['면적㎡']*.5,x['면적㎡']*2)]
                med=same['평당만원'].median(); out.append({'주소':x['주소'],'호가 평당만원':x['평당만원'],'비교 거래수':len(same),'실거래 중앙값':med,'차이 %':(x['평당만원']/med-1)*100 if med>0 else None})
            st.dataframe(pd.DataFrame(out),hide_index=True); st.caption('같은 읍면동·지목·용도지역, 면적 0.5~2배의 신고 거래를 비교합니다. 개별 필지 감정가는 아닙니다.')
if __name__=='__main__': main()
