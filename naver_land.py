"""Experimental Naver mobile listing adapter. No authentication bypass."""
import re
import time
import requests

BASE = "https://m.land.naver.com/cluster/ajax/articleList"

def price_wan(value):
    s = str(value).replace(",", "").replace(" ", "").replace("만원", "")
    m = re.fullmatch(r"(?:(\d+)억)?(\d+)?", s)
    if not m or not any(m.groups()):
        raise ValueError("Unknown price format")
    return int(m.group(1) or 0)*10000 + int(m.group(2) or 0)

def normalize(item, region):
    if item.get("rletTpCd", item.get("realEstateTypeCode")) not in ("E03", "LND"):
        return None
    if item.get("tradTpCd", item.get("tradeTypeCode")) != "A1":
        return None
    ident = str(item.get("atclNo", item.get("articleNo", "")))
    if not ident.isdigit():
        return None
    try:
        price = price_wan(item.get("prc", item.get("dealOrWarrantPrc", "")))
        area = float(str(item.get("spc1", item.get("area1", ""))).replace(",", ""))
        if not (price > 0 and 0 < area < float("inf")):
            return None
    except (ValueError, TypeError):
        return None
    desc = str(item.get("atclFetrDesc", item.get("articleFeatureDesc", "")) or "")
    split = bool(re.search(r"분할\s*(?:매매\s*)?(?:가능|협의)", desc)) and not bool(re.search(r"불가능|분할\s*불가|분할\s*매매\s*불가|분할\s*협의\s*불가", desc))
    return {"지역":region, "주소":str(item.get("atclNm",item.get("articleName","")) or "") + " (상세 주소 미확인)", "지목":"", "용도지역":"", "면적㎡":area, "가격만원":price, "분할가능":int(split), "URL":"https://fin.land.naver.com/articles/"+ident, "메모":desc}

def search(code, region, lat, lon, pages=2, delta=.025, session=None):
    if not re.fullmatch(r"\d{10}", code):
        raise ValueError("10자리 법정동 코드를 입력하세요.")
    if not (33 <= lat <= 39 and 124 <= lon <= 132 and 0 < delta <= .1 and 1 <= pages <= 5):
        raise ValueError("좌표, 범위 또는 페이지 수 오류")
    client = session or requests.Session()
    rows = {}
    for page in range(1, pages+1):
        response = client.get(BASE, params={"cortarNo":code,"rletTpCd":"E03","tradTpCd":"A1","z":15,"lat":lat,"lon":lon,"btm":lat-delta,"top":lat+delta,"lft":lon-delta,"rgt":lon+delta,"page":page}, timeout=15)
        if response.status_code in (401,403,429):
            raise ValueError("네이버 접근 제한: 자동 요청을 중단했습니다.")
        response.raise_for_status()
        data = response.json()
        if not isinstance(data,dict):
            raise ValueError("예상하지 못한 API 응답")
        items = data.get("body", data.get("articleList"))
        if not isinstance(items,list):
            raise ValueError("매물 목록 응답 형식 변경 또는 접근 제한")
        if items and not any(normalize(item,region) for item in items):
            raise ValueError("토지 매매 필드 또는 응답 형식을 확인해야 합니다.")
        for item in items:
            row = normalize(item,region)
            if row: rows[row["URL"]] = row
        if not items or data.get("more") in (False,0,"false") or data.get("isMoreData") is False: break
        if page < pages: time.sleep(1)
    return list(rows.values())
