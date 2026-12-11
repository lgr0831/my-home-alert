"""가짜 수집 결과로 하루치/이틀치 상황을 만든다 (실제 API 대신)."""
import json, sys
from datetime import timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from radar.model import today_kst
t = today_kst(); D = lambda k: (t + timedelta(days=k)).isoformat()
day1 = {
 "lh": [
  dict(source="lh", source_id="0000060001", title="수원당수 A1블록 행복주택 입주자 모집공고", url="https://apply.lh.or.kr/x1", agency="LH", type="행복주택", region="경기도", status="공고중", posted=D(-3), apply_start=None, apply_end=D(1)),
  dict(source="lh", source_id="0000060002", title="2026년 청년 전세임대주택 입주자 모집", url="https://apply.lh.or.kr/x2", agency="LH", type="전세임대", region="전국", status="접수중", posted=D(-10), apply_end=D(20)),
  dict(source="lh", source_id="0000060003", title="서울 강남 행복주택 예비입주자 모집", url="https://apply.lh.or.kr/x3", agency="LH", type="행복주택", region="서울특별시", status="공고중", posted=D(-2), apply_end=D(10)),
  dict(source="lh", source_id="0000060004", title="화성동탄2 단지내 상가 입찰공고", url="https://apply.lh.or.kr/x4", agency="LH", type="상가", region="경기도", status="공고중", posted=D(-1), apply_end=D(5)),
 ],
 "myhome": [
  dict(source="myhome", source_id="MH1", title="수원당수 A-1블록 행복주택 입주자모집공고", url="https://myhome/1", agency="한국토지주택공사", type="행복주택", region="경기도 수원시", status="접수예정", posted=D(-3), apply_start=D(1), apply_end=D(5)),
  dict(source="myhome", source_id="MH2", title="고양장항 신혼희망타운 입주자 모집", url="https://myhome/2", agency="한국토지주택공사", type="신혼희망타운", region="경기도 고양시", status="공고중", posted=D(-5), apply_start=D(3), apply_end=D(7)),
 ],
 "gh": [
  dict(source="gh", source_id="2026120001", title="26년 3차 청년 매입임대주택 예비입주자 모집공고(파주·김포)", url="https://apply.gh.or.kr/l", agency="GH", type="매입임대", region="경기", status="공고중", posted=D(-1), apply_start=D(5), apply_end=D(9)),
 ],
 "applyhome": [],
}
day2 = json.loads(json.dumps(day1))
day2["gh"].append(dict(source="gh", source_id="2026120002", title="용인 기흥 경기행복주택 청년 입주자 모집공고", url="https://apply.gh.or.kr/l2", agency="GH", type="행복주택", region="경기", status="공고중", posted=D(0), apply_start=D(10), apply_end=D(14)))
day2["myhome"].append(dict(source="myhome", source_id="MH3", title="안산 통합공공임대 청년 입주자 모집", url="https://myhome/3", agency="GH", type="통합공공임대", region="경기도 안산시", status="공고중", posted=D(0), apply_start=D(1), apply_end=D(4)))
for name, day in (("day1", day1), ("day2", day2)):
    for k, v in day.items():
        Path(f"tests/fixtures/{name}/{k}.json").write_text(json.dumps(v, ensure_ascii=False))
# day2: applyhome 소스 고장 흉내
Path("tests/fixtures/day2/applyhome.json").unlink()
print("ok")
