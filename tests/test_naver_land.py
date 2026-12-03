import unittest
from unittest.mock import Mock
from naver_land import price_wan, normalize, search

class TestNaver(unittest.TestCase):
    def test_price(self):
        self.assertEqual(price_wan("1억 2,500"),12500)
        self.assertEqual(price_wan("8,000만원"),8000)
        self.assertRaises(ValueError,price_wan,"협의")
    def test_listing(self):
        item={"rletTpCd":"E03","tradTpCd":"A1","atclNo":"123","prc":"1억","spc1":330,"atclFetrDesc":"분할매매 가능"}
        self.assertEqual(normalize(item,"여주")["분할가능"],1)
        item["atclFetrDesc"]="분할매매 불가능"
        self.assertEqual(normalize(item,"여주")["분할가능"],0)
        item["tradTpCd"]="B1"
        self.assertIsNone(normalize(item,"여주"))
    def test_blocked(self):
        client=Mock()
        client.get.return_value.status_code=429
        with self.assertRaisesRegex(ValueError,"접근 제한"):
            search("4167010100","여주",37.3,127.6,session=client)
        self.assertEqual(client.get.call_count,1)
    def test_response(self):
        client=Mock()
        client.get.return_value.status_code=200
        client.get.return_value.json.return_value={"body":[{"rletTpCd":"E03","tradTpCd":"A1","atclNo":"123","prc":"8000","spc1":330}],"more":False}
        self.assertEqual(len(search("4167010100","여주",37.3,127.6,session=client)),1)

if __name__ == "__main__":
    unittest.main()
